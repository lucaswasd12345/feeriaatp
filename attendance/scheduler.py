"""
Scheduler del módulo Control de Asistencia.

Proceso en segundo plano (hilo daemon) que ejecuta los controles automáticos:

1. CORTE DE INGRESO (08:30)
   - Marca AUSENTE a quienes no registraron ingreso.
   - Envía correo al apoderado (si hay apoderado_email y notificaciones activas).
   - Registra en el historial (correos_enviados) que el correo fue enviado.

2. CONTROL POST-RECREO
   - Al terminar el recreo, marca PENDIENTE a los alumnos presentes en el
     ingreso que aún no escanean el nuevo bloque.
   - Tras transcurrir `tiempo_maximo_ingreso_clases` minutos sin escanear,
     cambia a POSIBLE_FUGA, envía correo al apoderado y genera notificación
     para Inspectoría (visible al instante en el panel).

Ejecución: cada intervalo comprueba el estado; los cortes se hacen UNA vez por
bloque/fecha (guardado implícito por la UNIQUE(alumno, bloque, fecha) y por
marcas como fuga_notificada).

NOTA: En entornos de producción con varios workers se recomienda sustituir este
hilo por APScheduler o una tarea cron, para evitar ejecuciones duplicadas.
"""
import logging
import threading
import time
from datetime import datetime

from .models import (Configuracion, Bloque, Asistencia, Alumno, Notificacion,
                     CorreoEnviado, dia_semana_hoy, hora_actual, hoy)
from . import email_service

logger = logging.getLogger(__name__)

INTERVALO_SEGUNDOS = 30
# Hora límite de ingreso por defecto (usada si no hay configuracion.hora_limite_ingreso).
HORA_CORTE_INGRESO = "08:30"
LOCK = threading.Lock()

# Bloques (fecha, bloque_id) en los que ya se marcó PENDIENTE post-recreo.
# Evita reintentos en cada ciclo del scheduler dentro del mismo bloque.
_pendientes_marcados = set()


# ---------------------------------------------------------------------------
# Núcleo de los procesos
# ---------------------------------------------------------------------------
def ejecutar_corte_ingreso(fecha=None):
    """
    Marca AUSENTE a los alumnos sin ingreso en el bloque de ingreso de la fecha
    y envía el correo de ausencia a los apoderados.
    """
    from datetime import date as date_type
    fecha = fecha or hoy()

    bloque_ingreso = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())
    if not bloque_ingreso or bloque_ingreso.tipo != 'ingreso':
        bloques_dia = Bloque.listar_dia(dia_semana_hoy())
        bloque_ingreso = next((b for b in bloques_dia if b.tipo == 'ingreso'), None)
    if not bloque_ingreso:
        logger.warning("No existe bloque de ingreso configurado para hoy; se omite corte.")
        return 0

    ausentes = Asistencia.asistencias_para_marcar_ausentes(fecha, bloque_ingreso.id)
    # Una sola consulta para todos los alumnos en vez de Alumno.buscar_por_id()
    # dentro del bucle (N+1: antes eran N consultas JOIN, una por ausente).
    alumnos_por_id = Alumno.buscar_por_ids(ausentes)
    for alumno_id in ausentes:
        try:
            Asistencia.crear_estado(alumno_id, bloque_ingreso.id, fecha,
                                    'AUSENTE', inspector_id=None)
            alumno = alumnos_por_id.get(alumno_id)
            if alumno and alumno.apoderado_email:
                email_service.enviar_correo_ausencia(alumno, bloque_ingreso)
            else:
                CorreoEnviado.registrar(alumno_id, 'AUSENCIA',
                                        (alumno.apoderado_email or 'Sin correo de apoderado'),
                                        'Falta de registro de ingreso',
                                        'ERROR', 'Sin correo de apoderado')
        except Exception as e:
            logger.error("Error marcando ausente a alumno %s: %s", alumno_id, e)
    if ausentes:
        # Notificación agregada para Inspectoría (evita inundar el panel).
        Notificacion.crear(None, 'AUSENCIA',
                           f"{len(ausentes)} alumnos no registraron ingreso "
                           f"el {fecha.strftime('%d/%m/%Y')}. Revisar corte de ingreso.")
    logger.info("Corte de ingreso ejecutado: %d alumnos marcados AUSENTE", len(ausentes))
    return len(ausentes)


def ejecutar_marcar_pendientes(fecha=None):
    """
    Tras un recreo, marca PENDIENTE (una sola vez por bloque/fecha) a los
    alumnos que sí ingresaron hoy pero aún no escanean el bloque de clase.

    Solo aplica cuando el bloque de clase actual está precedido por un recreo:
    si un alumno llega durante el primer bloque o un bloque normal sin recreo
    previo, escanea directamente y su asistencia se registra como PRESENTE
    (con retraso), sin pasos intermedios.
    """
    fecha = fecha or hoy()
    # Evitar que el conjunto crezca sin límite: descartar claves de días anteriores.
    for clave_vieja in [c for c in _pendientes_marcados if c[0] != fecha]:
        _pendientes_marcados.discard(clave_vieja)

    bloque = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())
    if not bloque or bloque.tipo != 'bloque':
        return 0

    predecesor = Bloque.predecesor(dia_semana_hoy(), bloque)
    if not predecesor or predecesor.tipo != 'recreo':
        return 0

    clave = (fecha, bloque.id)
    if clave in _pendientes_marcados:
        return 0

    alumnos = Asistencia.sin_registro_bloque(fecha, bloque.id, solo_ingresados_hoy=True)
    creados = 0
    for alumno_id in alumnos:
        try:
            Asistencia.crear_estado(alumno_id, bloque.id, fecha, 'PENDIENTE')
            creados += 1
        except Exception as e:
            logger.error("Error marcando PENDIENTE a alumno %s: %s", alumno_id, e)
    if creados:
        _pendientes_marcados.add(clave)
        logger.info("Post-recreo: %d alumnos marcados PENDIENTE en bloque %s",
                    creados, bloque.nombre)
    return creados


def ejecutar_detectar_fugas(fecha=None):
    """
    Convierte PENDIENTE -> POSIBLE_FUGA cuando ya pasó el tiempo máximo de
    tolerancia. Envía correo al apoderado y crea notificación para Inspectoría.
    """
    fecha = fecha or hoy()
    tolerancia = int(Configuracion.obtener('tiempo_maximo_ingreso_clases', '10') or 10)
    bloque = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())
    if not bloque or bloque.tipo in ('recreo', 'ingreso'):
        return 0

    pendientes = Asistencia.pendientes_para_fuga(fecha, bloque.id, tolerancia)
    # Una sola consulta para todos los alumnos en vez de Alumno.buscar_por_id()
    # dentro del bucle (N+1: antes eran N consultas JOIN, una por pendiente).
    alumnos_por_id = Alumno.buscar_por_ids([alumno_id for _, alumno_id in pendientes])
    fugas = 0
    for asistencia_id, alumno_id in pendientes:
        try:
            Asistencia.actualizar_estado(asistencia_id, 'POSIBLE_FUGA')

            alumno = alumnos_por_id.get(alumno_id)
            # _fuga_ya_notificada se re-consulta a propósito (no se puede
            # traer junto a `pendientes` de antemano): protege contra que
            # dos ejecuciones concurrentes del scheduler (hilo automático +
            # botón "Ejecutar ahora") envíen el correo dos veces.
            if alumno and not _fuga_ya_notificada(alumno_id, bloque.id, fecha):
                email_service.enviar_correo_fuga(alumno, bloque)
                # Notificación en vivo para Inspectoría. alumno.usuario_nombre/
                # usuario_apellido ya vienen del JOIN de Alumno.buscar_por_ids
                # (antes _nombre_alumno() repetía esa misma consulta).
                nombre_alumno = f"{alumno.usuario_nombre} {alumno.usuario_apellido}"
                mensaje = (f"{alumno.apoderado_nombre or 'Alumno'} ({nombre_alumno}) "
                           f"no ingresó a la sala tras el recreo. Bloque: {bloque.nombre}. "
                           f"Estado: POSIBLE FUGA INTERNA.")
                Notificacion.crear(alumno_id, 'POSIBLE_FUGA_INTERNA', mensaje)
                Asistencia.marcar_fuga_notificada(alumno_id, bloque.id, fecha)
            fugas += 1
        except Exception as e:
            logger.error("Error marcando fuga para asistencia %s: %s", asistencia_id, e)
    if fugas:
        logger.warning("Posibles fugas internas detectadas: %d", fugas)
    return fugas


def _fuga_ya_notificada(alumno_id, bloque_id, fecha):
    from database import db_cursor
    with db_cursor() as cur:
        cur.execute(
            "SELECT fuga_notificada FROM asistencias WHERE alumno_id=%s AND bloque_id=%s AND fecha=%s",
            (alumno_id, bloque_id, fecha))
        row = cur.fetchone()
        return bool(row and row[0])


def ejecutar_todo():
    """Ejecuta los tres procesos (usado por el botón 'Ejecutar ahora' y el loop)."""
    with LOCK:
        return {
            'ausentes': ejecutar_corte_ingreso(),
            'pendientes': ejecutar_marcar_pendientes(),
            'fugas': ejecutar_detectar_fugas(),
        }


# ---------------------------------------------------------------------------
# Bucle del hilo
# ---------------------------------------------------------------------------
def _run_loop(stop_event):
    """Bucle principal del scheduler."""
    logger.info("Scheduler de asistencia iniciado (intervalo %ds)", INTERVALO_SEGUNDOS)
    ultimo_corte = None
    while not stop_event.is_set():
        try:
            ahora = datetime.now()
            hora_str = ahora.strftime("%H:%M")

            # La hora de corte se lee de la configuración (si la cambió el admin
            # en Configuración, el scheduler la respeta).
            hora_corte = str(Configuracion.obtener('hora_limite_ingreso',
                                                    HORA_CORTE_INGRESO) or HORA_CORTE_INGRESO)

            # Corte de ingreso: una sola vez por día, a la hora límite o después.
            if hora_str >= hora_corte and ultimo_corte != ahora.date():
                ejecutar_corte_ingreso()
                ultimo_corte = ahora.date()

            # Control post-recreo: cada ciclo marca pendientes y detecta fugas.
            ejecutar_marcar_pendientes()
            ejecutar_detectar_fugas()
        except Exception as e:
            logger.error("Error en ciclo del scheduler: %s", e)
        stop_event.wait(INTERVALO_SEGUNDOS)


class Scheduler:
    def __init__(self):
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=_run_loop, args=(self._stop,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)


scheduler = Scheduler()