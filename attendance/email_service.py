"""
Servicio de envío de correos para el módulo Control de Asistencia.

Lee los parámetros SMTP y las plantillas desde la tabla `configuracion`.
Las plantillas usan marcadores {clave} que se sustituyen por datos del alumno.
"""
import html
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr

from .models import Configuracion, CorreoEnviado

logger = logging.getLogger(__name__)


def _config_smtp():
    """Devuelve dict con host, puerto, usuario, contraseña y remitente."""
    try:
        puerto = int(Configuracion.obtener('smtp_port', '587') or 587)
    except (TypeError, ValueError):
        puerto = 587
    return {
        'host': Configuracion.obtener('smtp_host', ''),
        'port': puerto,
        'user': Configuracion.obtener('smtp_user', ''),
        'password': Configuracion.obtener('smtp_password', ''),
        'from': Configuracion.obtener('smtp_from', 'no-reply@smartpass.cl'),
    }


def _notificaciones_activas() -> bool:
    return Configuracion.obtener('notificaciones_activas', '1') == '1'


def _render_plantilla(plantilla, valores):
    """Sustituye los marcadores {clave} por los valores dados.

    El resultado se incrusta como HTML en el cuerpo del correo (ver
    `_enviar`), así que cada valor se escapa: nombre, apellido y datos del
    apoderado provienen de datos que el propio estudiante puede escribir al
    registrarse o completar su ficha, y sin escapar permitirían inyectar
    HTML/JS en el correo enviado al apoderado.
    """
    texto = plantilla or ''
    for k, v in valores.items():
        texto = texto.replace('{' + k + '}', html.escape(str(v or '')))
    return texto


def _obtener_datos_alumno(alumno, bloque=None):
    """Datos mínimos del alumno + curso + bloque para las plantillas."""
    from .models import Alumno, Curso
    curso = Curso.obtener(alumno.curso_id) if alumno.curso_id else None
    datos = {
        'apoderado': alumno.apoderado_nombre,
        'apellido': '',
        'alumno': '',
        'curso': curso.nombre if curso else '',
        'nivel': curso.nivel if curso else '',
        'bloque': bloque.nombre if bloque else '',
        'hora': '',
        'run': alumno.run or '',
    }
    from database import db_cursor
    try:
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT nombre, apellido FROM usuarios WHERE id = %s", (alumno.usuario_id,))
            row = cur.fetchone()
            if row:
                datos['alumno'] = f"{row['nombre']} {row['apellido']}"
                datos['apellido'] = row['apellido']
    except Exception as e:
        logger.error("No se pudieron obtener datos del usuario para correo: %s", e)
    return datos


def _enviar_smtp(subject, cuerpo_html, destinatario):
    cfg = _config_smtp()
    if not cfg['host']:
        raise ValueError("Servidor SMTP no configurado (configuracion.smtp_host)")

    msg = MIMEMultipart('alternative')
    msg['Subject'] = subject
    msg['From'] = formataddr(('SmartPass', cfg['from']))
    msg['To'] = destinatario
    msg.attach(MIMEText(cuerpo_html, 'html', 'utf-8'))

    # Puerto 465 -> conexión TLS implícita (SMTP_SSL).
    # Cualquier otro puerto -> SMTP estándar con STARTTLS cuando está disponible.
    if cfg['port'] == 465:
        with smtplib.SMTP_SSL(cfg['host'], cfg['port'], timeout=15) as server:
            if cfg['user']:
                server.login(cfg['user'], cfg['password'])
            server.sendmail(cfg['from'], [destinatario], msg.as_string())
    else:
        with smtplib.SMTP(cfg['host'], cfg['port'], timeout=15) as server:
            server.ehlo()
            if server.has_extn('starttls'):
                server.starttls()
                server.ehlo()
            if cfg['user']:
                server.login(cfg['user'], cfg['password'])
            server.sendmail(cfg['from'], [destinatario], msg.as_string())


def enviar_correo_ausencia(alumno, bloque):
    """
    Envía el correo de AUSENCIA al apoderado y registra el resultado en el historial.
    Devuelve True/False según el envío.
    """
    return _enviar(tipo='AUSENCIA', alumno=alumno, bloque=bloque,
                   clave_plantilla='plantilla_correo_ausencia', bloque_nombre=bloque.nombre)


def enviar_correo_fuga(alumno, bloque):
    """
    Envía el correo de POSIBLE FUGA INTERNA al apoderado y registra el resultado.
    """
    return _enviar(tipo='POSIBLE_FUGA', alumno=alumno, bloque=bloque,
                   clave_plantilla='plantilla_correo_fuga', bloque_nombre=bloque.nombre)


def _enviar(tipo, alumno, bloque, clave_plantilla, bloque_nombre, correo_id=None):
    if not _notificaciones_activas():
        logger.info("Notificaciones desactivadas; se omite correo de %s para alumno %s",
                    tipo, alumno.id)
        return False

    if not alumno.apoderado_email:
        logger.warning("Alumno %s sin correo de apoderado; no se envía %s", alumno.id, tipo)
        return False

    valores = _obtener_datos_alumno(alumno, bloque)
    plantilla = Configuracion.obtener(clave_plantilla, '')
    cuerpo = _render_plantilla(plantilla, valores)

    asunto = {
        'AUSENCIA': f"Falta de registro de ingreso - {valores['alumno']}",
        'POSIBLE_FUGA': f"Posible fuga interna - {valores['alumno']}",
    }.get(tipo, 'Notificación SmartPass')

    cuerpo_html = f"""
    <div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;
                border:1px solid #e5e7eb;border-radius:12px;overflow:hidden">
      <div style="background:#6366f1;color:#fff;padding:16px 24px">
        <strong>SmartPass</strong> · notificación {tipo == 'POSIBLE_FUGA' and 'de posible fuga interna' or 'de ausencia'}
      </div>
      <div style="padding:24px;color:#0f172a">
        <p style="margin:0 0 12px">{cuerpo}</p>
        <p style="color:#64748b;font-size:12px;margin-top:16px">
          Curso: {valores['curso']} · Bloque: {bloque_nombre}
        </p>
      </div>
    </div>
    """

    try:
        _enviar_smtp(asunto, cuerpo_html, alumno.apoderado_email)
        if correo_id:
            CorreoEnviado.actualizar_resultado(correo_id, 'ENVIADO', asunto=asunto)
        else:
            CorreoEnviado.registrar(alumno.id, tipo, alumno.apoderado_email, asunto, 'ENVIADO')
        logger.info("Correo %s enviado a %s (alumno %s)", tipo, alumno.apoderado_email, alumno.id)
        return True
    except Exception as e:
        if correo_id:
            CorreoEnviado.actualizar_resultado(correo_id, 'ERROR', str(e), asunto)
        else:
            CorreoEnviado.registrar(alumno.id, tipo, alumno.apoderado_email, asunto, 'ERROR', str(e))
        logger.error("Error enviando correo %s a %s: %s", tipo, alumno.apoderado_email, e)
        return False


def reenviar(correo_id):
    """Reintenta el envío de un correo registrado, actualizando el mismo registro.

    Determina el bloque según el tipo (AUSENCIA -> bloque de ingreso de esa
    fecha; POSIBLE_FUGA -> primer bloque de clase) y el destinatario desde el
    propio registro, sin duplicar entradas en el historial.
    Devuelve (ok: bool, mensaje: str).
    """
    from calendar import weekday as _weekday
    from datetime import date as _date
    from .models import CorreoEnviado, Alumno, Bloque

    reg = CorreoEnviado.obtener(correo_id)
    if not reg:
        return False, 'El registro de correo no existe'

    alumno = Alumno.buscar_por_id(reg['alumno_id']) if reg.get('alumno_id') else None
    if not alumno:
        return False, 'El alumno asociado al correo ya no existe'
    if not alumno.apoderado_email:
        return False, 'El alumno no tiene correo de apoderado configurado'

    fecha = reg['fecha_hora'].date() if reg.get('fecha_hora') else _date.today()
    dow = int(_weekday(fecha.year, fecha.month, fecha.day))
    bloques = Bloque.listar_dia(dow)
    if not bloques:
        return False, 'No hay bloques configurados para la fecha del correo'

    if reg['tipo'] == 'AUSENCIA':
        bloque = next((b for b in bloques if b.tipo == 'ingreso'), bloques[0])
    else:
        bloque = next((b for b in bloques if b.tipo == 'bloque'), bloques[0])

    tipo = reg['tipo']
    clave = 'plantilla_correo_ausencia' if tipo == 'AUSENCIA' else 'plantilla_correo_fuga'
    if not _notificaciones_activas():
        return False, 'Las notificaciones por correo están desactivadas en la configuración'

    ok = _enviar(tipo=tipo, alumno=alumno, bloque=bloque,
                 clave_plantilla=clave, bloque_nombre=bloque.nombre, correo_id=correo_id)
    return (True, 'Correo reenviado correctamente') if ok else \
        (False, 'Fallo al reenviar el correo (revisa la configuración SMTP)')