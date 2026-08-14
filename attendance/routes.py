"""
Rutas del módulo Control de Asistencia.

- /asistencia        : vista de escaneo para inspectoría (cámara en vivo).
- /asistencia/scan   : endpoint JSON que procesa cada lectura de QR.
- /asistencia/estado : estado en vivo del bloque (conteos) para el escáner.
"""
import logging
import time
from datetime import datetime, timedelta

from flask import (Blueprint, render_template, request, jsonify, session,
                   redirect, url_for)
from functools import wraps

from . import attendance_bp
from .models import (Alumno, Bloque, Asistencia, Escaneo, Configuracion,
                     Curso, dia_semana_hoy, hora_actual, hoy)
from auth.models import Usuario, CodigoQR

logger = logging.getLogger(__name__)


def inspector_required(f):
    """Permite el acceso solo a inspectores y administradores."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('auth.login'))
        rol = session.get('user_rol')
        if rol not in ('administrador', 'inspector'):
            return redirect(url_for('auth.dashboard'))
        return f(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# Vista de escaneo (inspectoría)
# ---------------------------------------------------------------------------
@attendance_bp.route('/asistencia')
@inspector_required
def vista_escaneo():
    bloque = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())
    conteos = Asistencia.resumen_dia(hoy())
    pendientes_ingreso = Asistencia.total_pendientes_ingreso(hoy())
    config = {
        'hora_limite': Configuracion.obtener('hora_limite_ingreso', '08:30'),
    }
    return render_template('inspector/escaneo.html',
                           bloque=bloque,
                           conteos=conteos,
                           pendientes_ingreso=pendientes_ingreso,
                           config=config,
                           fecha=hoy())


# ---------------------------------------------------------------------------
# Estado en vivo para el escáner
# ---------------------------------------------------------------------------
@attendance_bp.route('/asistencia/estado')
@inspector_required
def estado_en_vivo():
    bloque = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())
    conteos = Asistencia.resumen_dia(hoy())
    presente_bloque = Asistencia.conteo_por_estado(hoy(), 'PRESENTE')
    ausentes = Asistencia.conteo_por_estado(hoy(), 'AUSENTE')
    pendientes_ingreso = Asistencia.total_pendientes_ingreso(hoy())
    return jsonify({
        'fecha': hoy().isoformat(),
        'hora': datetime.now().strftime('%H:%M:%S'),
        'bloque': {
            'nombre': bloque.nombre if bloque else None,
            'tipo': bloque.tipo if bloque else None,
        },
        'presentes': presente_bloque,
        'ausentes': ausentes,
        'pendientes': pendientes_ingreso,
        'conteos': conteos,
    })


# ---------------------------------------------------------------------------
# Procesamiento de un escaneo de QR
# ---------------------------------------------------------------------------
@attendance_bp.route('/asistencia/scan', methods=['POST'])
@inspector_required
def procesar_scan():
    inicio = time.time()
    data = request.get_json(silent=True) or {}
    contenido = (data.get('contenido') or '').strip()
    inspector_id = session.get('user_id')
    logger.info("Escaneo recibido: contenido=%r inspector_id=%s", contenido, inspector_id)

    if not contenido:
        return jsonify({'ok': False, 'tipo': 'VACIO',
                        'mensaje': 'QR vacío o no legible.'})

    # 1. Identidad por contenido exacto (fuente de verdad: codigos_qr).
    #    No se exige ningún formato (UUID/URL/texto): si el texto escaneado
    #    existe en la tabla, la credencial es válida.
    codigo_qr = CodigoQR.buscar_por_contenido(contenido)
    if not codigo_qr:
        Escaneo.registrar(contenido, 'INEXISTENTE', None, inspector_id, None)
        logger.warning("QR inexistente: contenido=%r", contenido)
        return jsonify({'ok': False, 'tipo': 'INEXISTENTE',
                        'mensaje': 'El código QR no existe en el sistema.'})

    # 2. Usuario dueño de la credencial
    usuario = Usuario.buscar_por_id(codigo_qr.usuario_id)
    if not usuario:
        Escaneo.registrar(contenido, 'INEXISTENTE', None, inspector_id, None)
        logger.warning("QR pertenece a un usuario inexistente: contenido=%r usuario_id=%s",
                       contenido, codigo_qr.usuario_id)
        return jsonify({'ok': False, 'tipo': 'INEXISTENTE',
                        'mensaje': 'El código QR pertenece a una cuenta que ya no existe.'})

    if not usuario.activo:
        Escaneo.registrar(contenido, 'INEXISTENTE', None, inspector_id, None)
        logger.warning("QR pertenece a una cuenta desactivada: contenido=%r usuario_id=%s",
                       contenido, codigo_qr.usuario_id)
        return jsonify({'ok': False, 'tipo': 'INEXISTENTE',
                        'mensaje': 'La cuenta asociada a este QR está desactivada.'})

    # 3. Bloque actual (puede no existir si fuera de horario)
    bloque = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())

    # 4. Datos académicos del alumno (el curso es obligatorio).
    alumno = Alumno.buscar_por_usuario_id(usuario.id)

    # 5. Si la cuenta aún no está vinculada a un alumno (o no tiene curso),
    #    no se puede registrar asistencia: el curso es obligatorio. Se le pide
    #    al estudiante seleccionar su curso (primera sesión).
    if not alumno:
        Escaneo.registrar(contenido, 'VALIDO', None, inspector_id,
                          bloque.id if bloque else None)
        payload = _payload_alumno(alumno, usuario, codigo_qr, bloque,
                                  estado='SIN_CURSO')
        logger.warning("QR válido pero cuenta sin curso asignado: usuario_id=%s", usuario.id)
        return jsonify({
            'ok': False,
            'tipo': 'SIN_CURSO',
            'mensaje': (f'La cuenta pertenece a {payload["nombre"]}, pero aún no tiene '
                        f'curso asignado. Debe seleccionar su curso al iniciar sesión '
                        f'o el administrador debe asignárselo en "Gestión de Alumnos".'),
            'alumno': payload,
        })

    # 6. Bloque actual. Si hay un bloque vigente, el escaneo se registra contra él.
    #    Si no hay ningún bloque en horario (fuera del horario escolar), el escaneo
    #    se registra igualmente contra el bloque de ingreso del día: un QR válido
    #    SIEMPRE guarda la asistencia. Antes se devolvía FUERA_DE_HORARIO sin guardar
    #    nada y el alumno permanecía sin estado (o AUSENTE por el corte del scheduler).
    fuera_de_horario = bloque is None
    bloque_destino = bloque
    if not bloque_destino:
        bloques_dia = Bloque.listar_dia(dia_semana_hoy())
        bloque_destino = next((b for b in bloques_dia if b.tipo == 'ingreso'), None)
        if not bloque_destino and bloques_dia:
            bloque_destino = bloques_dia[0]
        if not bloque_destino:
            # No hay ningún bloque configurado para el día (p. ej. fin de semana).
            Escaneo.registrar(contenido, 'VALIDO', alumno.id, inspector_id, None)
            return jsonify({'ok': False, 'tipo': 'FUERA_DE_HORARIO',
                            'mensaje': 'No hay bloques de escaneo configurados para hoy.',
                            'alumno': _payload_alumno(alumno, usuario, codigo_qr, None,
                                                      estado='FUERA_DE_HORARIO')})

    # 7. Evitar doble registro en el mismo bloque
    if not Asistencia.obtener_admite_escaneo(alumno.id, bloque_destino.id, hoy()):
        Escaneo.registrar(contenido, 'DUPLICADO', alumno.id, inspector_id, bloque_destino.id)
        return jsonify({'ok': False, 'tipo': 'DUPLICADO',
                        'mensaje': 'Asistencia ya registrada en este bloque.',
                        'alumno': _payload_alumno(alumno, usuario, codigo_qr, bloque_destino,
                                                  estado='DUPLICADO')})

    # 8. Registrar asistencia como PRESENTE (con su curso y bloque).
    #    Fuera del horario de bloques no aplica el cálculo de retraso: el escaneo
    #    se registra como PRESENTE sin minutos de retraso.
    retraso = 0 if fuera_de_horario else _minutos_retraso(bloque_destino)
    try:
        Asistencia.crear_presente(alumno.id, bloque_destino.id, hoy(), hora_actual(),
                                  inspector_id, retraso,
                                  curso_id=alumno.curso_id)
    except Exception as e:
        logger.exception("Error registrando asistencia: contenido=%r alumno_id=%s",
                         contenido, alumno.id)
        return jsonify({'ok': False, 'tipo': 'ERROR',
                        'mensaje': 'Error interno al registrar la asistencia. Inténtalo de nuevo.'})

    Escaneo.registrar(contenido, 'VALIDO', alumno.id, inspector_id, bloque_destino.id)
    logger.info("Asistencia PRESENTE registrada: alumno_id=%s bloque_id=%s curso_id=%s "
                "fuera_de_horario=%s", alumno.id, bloque_destino.id, alumno.curso_id,
                fuera_de_horario)
    logger.info("Escaneo resuelto en %.1f ms", (time.time() - inicio) * 1000)

    return jsonify({
        'ok': True,
        'tipo': 'PRESENTE',
        'mensaje': ('Asistencia registrada correctamente' if not fuera_de_horario
                    else 'Asistencia registrada (fuera del horario de bloques).'),
        'alumno': _payload_alumno(alumno, usuario, codigo_qr, bloque_destino,
                                  estado='PRESENTE',
                                  minutos_retraso=retraso),
    })


def _payload_alumno(alumno, usuario, codigo_qr, bloque, estado=None, minutos_retraso=None):
    """Construye el JSON de la ficha emergente del alumno.

    ``alumno`` puede ser ``None`` (cuenta sin vínculo académico). La identidad
    siempre proviene del usuario dueño del QR; los campos académicos (RUN,
    curso, fotografía, asistencia, apoderado) se completan desde ``alumnos`` cuando existen.
    Cada dato ausente se reporta de forma específica, nunca como "—"/null genérico.

    ``minutos_retraso`` fuerza el valor mostrado (p. ej. 0 para escaneos fuera
    del horario de bloques); si es ``None`` se calcula desde el bloque.
    """
    ahora = datetime.now()
    
    # Nombre completo: usar apellido_paterno/materno del alumno + nombre del usuario
    if alumno and alumno.apellido_paterno:
        nombre_completo = ' '.join(filter(None, [
            alumno.apellido_paterno,
            alumno.apellido_materno,
            usuario.nombre
        ])).strip()
    else:
        nombre_completo = f"{usuario.nombre} {usuario.apellido}".strip()
    
    nombre_completo = nombre_completo or 'Nombre no registrado'
    
    retraso = (minutos_retraso if minutos_retraso is not None
               else (_minutos_retraso(bloque) if bloque else 0))
    
    # Curso (el curso es obligatorio; nunca mostrar "Sin curso asignado"
    # cuando el alumno ya tiene uno). Se usa nombre_curso (p. ej. "3° Medio B").
    if alumno and alumno.curso_id:
        curso = Curso.obtener(alumno.curso_id)
        curso_str = curso.str if curso else 'Sin curso asignado'
    else:
        curso_str = 'Sin curso asignado'

    payload = {
        'id': alumno.id if alumno else usuario.id,
        'usuario_id': usuario.id,
        'nombre': nombre_completo,
        'nombre_usuario': usuario.nombre,
        'apellido_paterno': alumno.apellido_paterno if alumno else '',
        'apellido_materno': alumno.apellido_materno if alumno else '',
        'run': (alumno.run if alumno and alumno.run else 'RUN no registrado'),
        'codigo_estudiante': (alumno.codigo_estudiante if alumno and alumno.codigo_estudiante else 'Sin código'),
        'curso': curso_str,
        'fecha_ingreso': (alumno.fecha_ingreso.strftime('%d/%m/%Y') if alumno and alumno.fecha_ingreso else 'Sin fecha'),
        'email': usuario.email or 'Correo no registrado',
        'foto': (alumno.foto_base64 if alumno and alumno.foto_base64 else None),
        'hora': ahora.strftime('%H:%M:%S'),
        'fecha': ahora.strftime('%d/%m/%Y'),
        'estado': estado,
        'uuid': codigo_qr.contenido,
        'bloque': bloque.nombre if bloque else 'Sin bloque activo',
        'minutos_retraso': retraso,
    }

    # Apoderado
    if alumno:
        payload['apoderado'] = {
            'nombre': alumno.apoderado_nombre or 'No registrado',
            'email': alumno.apoderado_email or 'No registrado',
            'telefono': alumno.apoderado_telefono or 'No registrado',
        }
    else:
        payload['apoderado'] = {
            'nombre': 'No registrado',
            'email': 'No registrado',
            'telefono': 'No registrado',
        }

    if alumno:
        asistencias = Asistencia.contar_presentes_totales(alumno.id)
        porcentaje = Asistencia.porcentaje_asistencia(alumno.id)
        ultima = Asistencia.ultima_asistencia_x_fecha(alumno.id)
        payload['asistencias'] = asistencias
        payload['porcentaje'] = (f'{porcentaje}%' if porcentaje is not None
                                 else 'Sin datos de asistencia')
        payload['ultima_asistencia'] = (ultima.strftime('%d/%m/%Y') if ultima
                                        else 'Sin ingresos registrados')
    else:
        payload['asistencias'] = 0
        payload['porcentaje'] = 'Sin datos de asistencia'
        payload['ultima_asistencia'] = 'Sin ingresos registrados'

    return payload


# ---------------------------------------------------------------------------
# Consulta de estudiantes (Inspectoría, sin QR)
# ---------------------------------------------------------------------------
@attendance_bp.route('/asistencia/consultar')
@inspector_required
def consultar_estudiante():
    """Búsqueda por nombre, RUN o código para verificar identidad y estado.

    Permite a Inspectoría identificar a un alumno que no lleva su QR (p. ej.
    verificar su foto, curso y si ya registró ingreso el día de hoy).
    """
    termino = request.args.get('q', '').strip()
    resultados = []
    if termino:
        resultados = Alumno.buscar_consulta(termino)
        for r in resultados:
            r['hoy'] = Asistencia.listar_historial(
                0, 20, fecha=hoy().isoformat(), alumno_id=r['alumno_id'])
    return render_template('inspector/consultar.html',
                           termino=termino,
                           resultados=resultados)


def _minutos_retraso(bloque):
    """Minutos de retraso si el escaneo ocurre después de la hora de inicio del bloque."""
    inicio = bloque.hora_inicio
    # mysql-connector devuelve columnas TIME como datetime.timedelta
    if isinstance(inicio, timedelta):
        segundos = int(inicio.total_seconds())
        horas = segundos // 3600
        minutos = (segundos % 3600) // 60
        inicio = datetime.time(horas, minutos)
    ahora = datetime.now().time().replace(microsecond=0)
    diff = (datetime.combine(datetime.today(), ahora) -
            datetime.combine(datetime.today(), inicio)).total_seconds() / 60
    return max(0, int(diff))
