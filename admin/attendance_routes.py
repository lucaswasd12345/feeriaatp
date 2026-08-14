"""
Rutas administrativas del módulo Control de Asistencia.

Se registran sobre admin_bp (mismo prefijo /admin) para integrarse al panel
existente sin crear un nuevo blueprint:
  /admin/asistencia            - dashboard de asistencia
  /admin/asistencia/historial  - historial de escaneos / incidentes / correos
  /admin/asistencia/notificaciones - panel en vivo de Inspectoría
  /admin/asistencia/alumnos    - gestión de alumnos (vínculo cuenta+curso)
  /admin/asistencia/bloques    - calendario de bloques horarios
  /admin/asistencia/configuracion - SMTP, límites, plantillas y notificaciones
"""
from math import ceil
from datetime import datetime
import csv
import io
import logging

from flask import (render_template, redirect, url_for, request, flash,
                   session, jsonify, Response)

from . import admin_bp
from auth.decorators import admin_required
from auth.models import Usuario
from attendance.models import (Alumno, Curso, Bloque, Asistencia,
                               Notificacion, CorreoEnviado, Escaneo,
                               Auditoria, Configuracion, Estadistica,
                               dia_semana_hoy, hora_actual, hoy,
                               validar_run, normalizar_run)
from attendance.scheduler import ejecutar_todo
from attendance import email_service

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# DASHBOARD DE ASISTENCIA
# ---------------------------------------------------------------------------
def _serializar_diaria(rows):
    return [{'fecha': r['fecha'].strftime('%d/%m') if r['fecha'] else '',
             'presentes': r['presentes']} for r in rows]


def _serializar_por_curso(rows):
    return [{'nombre': r['nombre'], 'nivel': r['nivel'], 'presentes': r['presentes']}
            for r in rows]


def _serializar_semanal(rows):
    nombres = {2: 'Lun', 3: 'Mar', 4: 'Mié', 5: 'Jue', 6: 'Vie', 7: 'Sáb', 1: 'Dom'}
    return [{'dow': nombres.get(r['dow'], r['dow']), 'presentes': r['presentes']}
            for r in rows]


def _serializar_mensual(rows):
    return [{'dia': r['dia'], 'presentes': r['presentes']} for r in rows]


@admin_bp.route('/asistencia')
@admin_required
def dashboard_asistencia():
    fecha = hoy()
    resumen = Asistencia.resumen_dia(fecha)
    bloque = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())

    umbral = Configuracion.obtener('minutos_umbral_fuga_interna', '15')
    try:
        umbral_fuga = int(umbral or 15)
    except (TypeError, ValueError):
        umbral_fuga = 15

    stats = {
        'presentes': resumen['PRESENTE'],
        'ausentes': resumen['AUSENTE'],
        'pendientes': resumen['PENDIENTE'],
        'fugas': len(Asistencia.fugas_en_vivo(fecha, umbral_fuga, bloque=bloque)),
        'retrasos': resumen['RETRASOS'],
        'correos_hoy': CorreoEnviado.contar_hoy(),
        'escaneos_hoy': Escaneo.contar_hoy(),
        'alumnos_activos': Estadistica.alumnos_activos(),
    }

    graficos = {
        'diaria': _serializar_diaria(Estadistica.asistencia_diaria(7)),
        'por_curso': _serializar_por_curso(Estadistica.asistencia_por_curso(fecha)),
        'semanal': _serializar_semanal(Estadistica.asistencia_semanal(1)),
        'mensual': _serializar_mensual(Estadistica.asistencia_mensual(1)),
    }

    notificaciones = Notificacion.listar_no_leidas(8)

    return render_template('admin/asistencia_dashboard.html',
                           stats=stats,
                           graficos=graficos,
                           bloque=bloque,
                           notificaciones=notificaciones,
                           fecha=fecha)


@admin_bp.route('/asistencia/datos')
@admin_required
def asistencia_datos_json():
    """JSON con estadísticas para refrescar el dashboard vía JS."""
    fecha = hoy()
    resumen = Asistencia.resumen_dia(fecha)
    return jsonify({
        'stats': {
            'presentes': resumen['PRESENTE'],
            'ausentes': resumen['AUSENTE'],
            'pendientes': resumen['PENDIENTE'],
            'fugas': resumen['POSIBLE_FUGA'],
            'retrasos': resumen['RETRASOS'],
            'correos_hoy': CorreoEnviado.contar_hoy(),
            'escaneos_hoy': Escaneo.contar_hoy(),
        },
        'notificaciones_no_leidas': Notificacion.contar_no_leidas(),
        'notificaciones': [_notificacion_json(n)
                           for n in Notificacion.listar_no_leidas(8)],
    })


def _hora_corta(valor):
    """Convierte una columna TIME (timedelta) o datetime a cadena HH:MM."""
    if valor is None:
        return ''
    if hasattr(valor, 'strftime'):
        return valor.strftime('%H:%M')
    try:
        total = int(valor.total_seconds())
        return f"{total // 3600:02d}:{(total % 3600) // 60:02d}"
    except Exception:
        return str(valor)[:5]


def _fecha_hora_corta(valor):
    if valor is None:
        return ''
    try:
        return valor.strftime('%d/%m %H:%M')
    except Exception:
        return ''


def _notificacion_json(n):
    """Serializa una notificación (dict de DB) a JSON seguro.

    Convierte las fechas a cadena: el proveedor JSON de Flask no serializa
    objetos datetime y el endpoint /asistencia/datos terminaba en 500 tan
    pronto existía una notificación sin leer.
    """
    return {
        'id': n['id'],
        'alumno_nombre': n.get('alumno_nombre'),
        'alumno_apellido': n.get('alumno_apellido'),
        'curso_nombre': n.get('curso_nombre'),
        'mensaje': n.get('mensaje'),
        'tipo': n.get('tipo'),
        'leida': bool(n.get('leida')),
        'fecha_hora': _fecha_hora_corta(n.get('fecha_hora')),
    }


def _detalle_fila(r):
    hora = r.get('hora_ultimo')
    if hora is None:
        hora = r.get('hora_ingreso')
    return {
        'alumno_id': r['alumno_id'],
        'alumno_nombre': r['alumno_nombre'],
        'alumno_apellido': r['alumno_apellido'],
        'run': r.get('alumno_run') or '',
        'codigo': r.get('codigo_estudiante') or '',
        'curso': r.get('curso_nombre') or 'Sin curso',
        'nivel': r.get('curso_nivel') or '',
        'hora': _hora_corta(hora),
        'minutos_retraso': int(r.get('minutos_retraso') or 0),
        'minutos_transcurridos': r.get('minutos_transcurridos'),
        'origen': r.get('origen'),
        'bloque': r.get('bloque_nombre') or '',
        'marcado_en': _hora_corta(r.get('marcado_en')),
    }


@admin_bp.route('/asistencia/datos-detalle')
@admin_required
def asistencia_detalle_json():
    """Listados detallados por tarjeta (modales) del dashboard de asistencia."""
    fecha = hoy()
    umbral = Configuracion.obtener('minutos_umbral_fuga_interna', '15')
    try:
        umbral_fuga = int(umbral or 15)
    except (TypeError, ValueError):
        umbral_fuga = 15

    correos = CorreoEnviado.listar_hoy()
    escaneos = Escaneo.listar_hoy()

    return jsonify({
        'fecha': fecha.isoformat(),
        'umbral_fuga': umbral_fuga,
        'cursos': [{'id': c.id, 'nombre': c.str} for c in Curso.listar_todos()],
        'detalles': {
            'presentes': [_detalle_fila(r) for r
                          in Asistencia.detalle_estado_dia(fecha, 'PRESENTE')],
            'ausentes': [_detalle_fila(r) for r
                         in Asistencia.detalle_estado_dia(fecha, 'AUSENTE')],
            'retrasos': [_detalle_fila(r) for r
                         in Asistencia.detalle_estado_dia(fecha, 'PRESENTE',
                                                          solo_retrasados=True)],
            'pendientes': [_detalle_fila(r) for r
                           in Asistencia.detalle_estado_dia(fecha, 'PENDIENTE')],
            'fugas': [_detalle_fila(r) for r
                      in Asistencia.fugas_en_vivo(fecha, umbral_fuga)],
            'correos': [
                {
                    'id': ce['id'],
                    'alumno_nombre': ce.get('alumno_nombre') or 'Información no asociada',
                    'alumno_apellido': ce.get('alumno_apellido') or '',
                    'curso': ce.get('curso_nombre') or '',
                    'tipo': ce['tipo'],
                    'destinatario': ce['destinatario'],
                    'asunto': ce.get('asunto') or '',
                    'estado': ce['estado'],
                    'fecha_hora': _fecha_hora_corta(ce['fecha_hora']),
                } for ce in correos],
            'escaneos': [
                {
                    'id': esc['id'],
                    'contenido': (esc['contenido_qr'] or '')[:24],
                    'resultado': esc['resultado'],
                    'alumno_nombre': esc.get('alumno_nombre') or 'QR no válido',
                    'alumno_apellido': esc.get('alumno_apellido') or '',
                    'curso': esc.get('curso_nombre') or '',
                    'inspector': (esc.get('inspector_nombre') or 'Sistema') + ' '
                                 + (esc.get('inspector_apellido') or ''),
                    'bloque': esc.get('bloque_nombre') or 'Fuera de horario',
                    'fecha_hora': _fecha_hora_corta(esc['fecha_hora']),
                } for esc in escaneos],
        },
    })


# ---------------------------------------------------------------------------
# HISTORIAL
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/historial')
@admin_required
def historial_asistencia():
    pagina = request.args.get('pagina', 1, type=int)
    limite = 25
    offset = (pagina - 1) * limite

    fecha = request.args.get('fecha', '').strip() or None
    estado = request.args.get('estado', '').strip() or None
    alumno_id = request.args.get('alumno_id', type=int)
    curso_id = request.args.get('curso_id', type=int)

    registros = Asistencia.listar_historial(offset, limite, fecha, estado, alumno_id, curso_id)
    total = Asistencia.contar_historial(fecha, estado, alumno_id, curso_id)
    total_paginas = max(1, ceil(total / limite))

    correos = CorreoEnviado.listar(20)
    auditorias = Auditoria.listar(20)

    # Selector de alumno para el filtro + datos del alumno filtrado (banner).
    alumnos_opciones = Alumno.listar_todos()
    alumno_seleccionado = Alumno.buscar_por_id(alumno_id) if alumno_id else None
    cursos_opciones = Curso.listar_todos()

    return render_template('admin/asistencia_historial.html',
                           registros=registros,
                           correos=correos,
                           auditorias=auditorias,
                           pagina=pagina,
                           total_paginas=total_paginas,
                           total=total,
                           fecha=fecha or '',
                           estado=estado or '',
                           alumno_id=alumno_id,
                           curso_id=curso_id,
                           alumnos_opciones=alumnos_opciones,
                           alumno_seleccionado=alumno_seleccionado,
                           cursos_opciones=cursos_opciones)


@admin_bp.route('/asistencia/historial/exportar')
@admin_required
def exportar_historial_csv():
    """Exporta el historial de asistencia a CSV (respeta los filtros activos).

    Usa los mismos datos del historial; no duplica ni crea estructuras.
    Delimitador ';' (Excel es-ES) + BOM UTF-8 para acentos.
    """
    fecha = request.args.get('fecha', '').strip() or None
    estado = request.args.get('estado', '').strip() or None
    alumno_id = request.args.get('alumno_id', type=int)
    curso_id = request.args.get('curso_id', type=int)

    registros = Asistencia.listar_historial(0, 500000, fecha, estado, alumno_id, curso_id)

    salida = io.StringIO()
    salida.write('\ufeff')
    writer = csv.writer(salida, delimiter=';')
    writer.writerow(['Fecha', 'Hora', 'Alumno', 'RUN', 'Curso', 'Bloque',
                     'Inspector', 'Estado', 'Retraso (min)'])
    for r in registros:
        writer.writerow([
            r['fecha'].strftime('%d/%m/%Y') if r.get('fecha') else '',
            _hora_corta(r.get('hora')),
            f"{r.get('alumno_nombre') or ''} {r.get('alumno_apellido') or ''}".strip(),
            r.get('alumno_run') or '',
            r.get('curso_nombre') or '',
            r.get('bloque_nombre') or 'Sin bloque',
            f"{r.get('inspector_nombre') or 'Auto'} {r.get('inspector_apellido') or ''}".strip(),
            r.get('estado') or '',
            r.get('minutos_retraso') or 0,
        ])

    nombre = f"historial_asistencia_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return Response(
        salida.getvalue(),
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename={nombre}'})


# ---------------------------------------------------------------------------
# CORRECCIÓN DE ASISTENCIA (editar / eliminar registros)
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/asistencias/<int:asistencia_id>/estado', methods=['POST'])
@admin_required
def corregir_asistencia(asistencia_id):
    nuevo_estado = request.form.get('estado', '').strip().upper()
    registro = Asistencia.obtener(asistencia_id)
    if not registro:
        flash('Registro de asistencia no encontrado.', 'error')
        return redirect(url_for('admin.historial_asistencia'))
    try:
        Asistencia.corregir_estado(asistencia_id, nuevo_estado, session['user_id'])
        Auditoria.registrar(session['user_id'], 'CORREGIR_ASISTENCIA',
                            f"Asistencia #{asistencia_id} (alumno {registro.alumno_id}, "
                            f"bloque {registro.bloque_id}, {registro.fecha}): "
                            f"{registro.estado} -> {nuevo_estado}",
                            request.remote_addr)
        flash(f'Asistencia corregida a {nuevo_estado}.', 'success')
    except Exception:
        logger.exception("Error corrigiendo asistencia #%s", asistencia_id)
        flash('No se pudo corregir el registro. Verifica el estado e intenta de nuevo.', 'error')
    return redirect(request.referrer or url_for('admin.historial_asistencia'))


@admin_bp.route('/asistencia/asistencias/<int:asistencia_id>/eliminar', methods=['POST'])
@admin_required
def eliminar_asistencia(asistencia_id):
    registro = Asistencia.obtener(asistencia_id)
    if not registro:
        flash('Registro de asistencia no encontrado.', 'error')
        return redirect(url_for('admin.historial_asistencia'))
    try:
        Asistencia.eliminar_registro(asistencia_id)
        Auditoria.registrar(session['user_id'], 'ELIMINAR_ASISTENCIA',
                            f"Asistencia #{asistencia_id} eliminada (alumno {registro.alumno_id}, "
                            f"bloque {registro.bloque_id}, {registro.fecha})",
                            request.remote_addr)
        flash('Registro de asistencia eliminado.', 'success')
    except Exception:
        logger.exception("Error eliminando asistencia #%s", asistencia_id)
        flash('No se pudo eliminar el registro. Intenta de nuevo.', 'error')
    return redirect(request.referrer or url_for('admin.historial_asistencia'))


@admin_bp.route('/asistencia/asistencias/<int:asistencia_id>/justificar', methods=['POST'])
@admin_required
def justificar_asistencia(asistencia_id):
    """Marca una ausencia como justificada (estado AUSENTE + motivo).

    No crea un estado nuevo ni cambia las estadísticas: la columna
    `justificacion` guarda el motivo y el historial muestra la insignia.
    """
    justificacion = request.form.get('justificacion', '').strip()
    registro = Asistencia.obtener(asistencia_id)
    if not registro:
        flash('Registro de asistencia no encontrado.', 'error')
        return redirect(request.referrer or url_for('admin.historial_asistencia'))
    if not justificacion:
        flash('Debes indicar el motivo de la justificación.', 'error')
        return redirect(request.referrer or url_for('admin.historial_asistencia'))
    try:
        Asistencia.justificar(asistencia_id, justificacion, session['user_id'])
        Auditoria.registrar(session['user_id'], 'JUSTIFICAR_AUSENCIA',
                            f"Asistencia #{asistencia_id} (alumno {registro.alumno_id}, "
                            f"bloque {registro.bloque_id}, {registro.fecha}) "
                            f"justificada: {justificacion}",
                            request.remote_addr)
        flash('Ausencia justificada correctamente.', 'success')
    except Exception:
        logger.exception("Error justificando asistencia #%s", asistencia_id)
        flash('No se pudo justificar la ausencia.', 'error')
    return redirect(request.referrer or url_for('admin.historial_asistencia'))


@admin_bp.route('/asistencia/correos/<int:correo_id>/reintentar', methods=['POST'])
@admin_required
def reintentar_correo(correo_id):
    """Reintenta un correo fallido, actualizando el mismo registro."""
    try:
        ok, mensaje = email_service.reenviar(correo_id)
        if ok:
            Auditoria.registrar(session['user_id'], 'REINTENTAR_CORREO',
                                f"Correo #{correo_id} reenviado correctamente",
                                request.remote_addr)
            flash('Correo reenviado correctamente.', 'success')
        else:
            flash(f'No se pudo reenviar el correo: {mensaje}', 'error')
    except Exception:
        logger.exception("Error reintentando correo #%s", correo_id)
        flash('Error al reintentar el correo.', 'error')
    return redirect(request.referrer or url_for('admin.historial_asistencia'))


@admin_bp.route('/asistencia/cursos')
@admin_required
def asistencia_por_curso():
    """Hoja de asistencia del día por curso (libro de clases diario)."""
    from datetime import date as date_type
    cursos = Curso.listar_todos()
    curso_id = request.args.get('curso_id', type=int)
    fecha_str = request.args.get('fecha', '').strip()
    try:
        fecha = date_type.fromisoformat(fecha_str) if fecha_str else hoy()
    except ValueError:
        fecha = hoy()

    filas = []
    curso = None
    if curso_id:
        filas = Asistencia.hoja_curso(fecha, curso_id)
        curso = Curso.obtener(curso_id)

    return render_template('admin/asistencia_cursos.html',
                           cursos=cursos,
                           curso=curso,
                           curso_id=curso_id,
                           fecha=fecha,
                           filas=filas)


# ---------------------------------------------------------------------------
# ALUMNOS EN RIESGO (repitencia por inasistencia)
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/riesgo')
@admin_required
def alumnos_en_riesgo():
    """Alumnos con % de asistencia bajo el umbral configurado.

    Reutiliza Asistencia.listar_riesgo() (misma definición de % que ve el
    propio alumno en su panel) y el umbral configurable en
    /admin/asistencia/configuracion (clave `umbral_riesgo_asistencia`,
    mismo patrón que `minutos_umbral_fuga_interna`).
    """
    umbral = Configuracion.obtener('umbral_riesgo_asistencia', '85')
    try:
        umbral = int(umbral or 85)
    except (TypeError, ValueError):
        umbral = 85
    alumnos = Asistencia.listar_riesgo(umbral)
    return render_template('admin/asistencia_riesgo.html', alumnos=alumnos, umbral=umbral)


# ---------------------------------------------------------------------------
# NOTIFICACIONES (Inspectoría)
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/notificaciones')
@admin_required
def notificaciones_asistencia():
    pagina = request.args.get('pagina', 1, type=int)
    limite = 20
    offset = (pagina - 1) * limite
    lista = Notificacion.listar(limite, offset)
    return render_template('admin/asistencia_notificaciones.html',
                           notificaciones=lista,
                           no_leidas=Notificacion.contar_no_leidas())


@admin_bp.route('/asistencia/notificaciones/<int:notif_id>/leida', methods=['POST'])
@admin_required
def marcar_notificacion_leida(notif_id):
    Notificacion.marcar_leida(notif_id)
    return redirect(url_for('admin.notificaciones_asistencia'))


@admin_bp.route('/asistencia/notificaciones/marcar-todas', methods=['POST'])
@admin_required
def marcar_todas_notificaciones_leidas():
    try:
        total = Notificacion.marcar_todas_leidas()
        Auditoria.registrar(session['user_id'], 'MARCAR_NOTIFICACIONES',
                            f"{total} notificaciones marcadas como leídas",
                            request.remote_addr)
        flash(f'{total} notificaciones marcadas como leídas.', 'success')
    except Exception:
        logger.exception("Error marcando todas las notificaciones")
        flash('No se pudieron marcar las notificaciones.', 'error')
    return redirect(url_for('admin.notificaciones_asistencia'))


# ---------------------------------------------------------------------------
# GESTIÓN DE ALUMNOS
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/alumnos')
@admin_required
def listar_alumnos():
    alumnos = Alumno.listar_todos()
    cursos = Curso.listar_todos()
    usuarios_sin_alumno = Usuario.listar_todos(0, 500)
    # Filtrar solo cuentas que ya tienen QR y no están vinculadas a un alumno
    alumnos_ids = {a['usuario_id'] for a in alumnos}
    disponibles = [u for u in usuarios_sin_alumno
                   if u.id not in alumnos_ids]
    return render_template('admin/asistencia_alumnos.html',
                           alumnos=alumnos,
                           cursos=cursos,
                           disponibles=disponibles)


@admin_bp.route('/asistencia/alumnos/crear', methods=['POST'])
@admin_required
def crear_alumno():
    usuario_id = request.form.get('usuario_id', type=int)
    curso_id = request.form.get('curso_id', type=int)
    run = request.form.get('run', '').strip()
    apellido_paterno = request.form.get('apellido_paterno', '').strip()
    apellido_materno = request.form.get('apellido_materno', '').strip()
    codigo_estudiante = request.form.get('codigo_estudiante', '').strip()
    fecha_ingreso = request.form.get('fecha_ingreso', '').strip()
    activo = 1 if request.form.get('activo') == 'on' else 0
    apoderado_nombre = request.form.get('apoderado_nombre', '').strip()
    apoderado_email = request.form.get('apoderado_email', '').strip()
    apoderado_telefono = request.form.get('apoderado_telefono', '').strip()
    foto_base64 = request.form.get('foto_base64', '').strip() or None

    if not usuario_id:
        flash('Debes seleccionar una cuenta de usuario.', 'error')
        return redirect(url_for('admin.listar_alumnos'))

    if not curso_id:
        flash('El curso es obligatorio: cada alumno debe pertenecer a un curso.', 'error')
        return redirect(url_for('admin.listar_alumnos'))

    if run and not validar_run(run):
        flash('El RUN ingresado no es válido.', 'error')
        return redirect(url_for('admin.listar_alumnos'))
    run = normalizar_run(run) if run else run

    try:
        if not codigo_estudiante:
            codigo_estudiante = Alumno.generar_codigo_estudiante()
        Alumno.crear(usuario_id, curso_id, run,
                     apellido_paterno, apellido_materno,
                     codigo_estudiante or None,
                     fecha_ingreso or None,
                     activo,
                     apoderado_nombre, apoderado_email,
                     apoderado_telefono, foto_base64)
        Auditoria.registrar(session['user_id'], 'CREAR_ALUMNO',
                            f"Vinculado usuario #{usuario_id} a curso #{curso_id}",
                            request.remote_addr)
        flash('Alumno creado correctamente.', 'success')
    except Exception:
        logger.exception("Error creando alumno para usuario #%s", usuario_id)
        flash('No se pudo crear el alumno. Revisa que la cuenta y el curso sean válidos.', 'error')
    return redirect(url_for('admin.listar_alumnos'))


@admin_bp.route('/asistencia/alumnos/<int:alumno_id>/editar', methods=['POST'])
@admin_required
def editar_alumno(alumno_id):
    alumno = Alumno.buscar_por_id(alumno_id)
    if not alumno:
        flash('Alumno no encontrado.', 'error')
        return redirect(url_for('admin.listar_alumnos'))

    curso_id = request.form.get('curso_id', type=int)
    run = request.form.get('run', '').strip()
    apellido_paterno = request.form.get('apellido_paterno', '').strip()
    apellido_materno = request.form.get('apellido_materno', '').strip()
    codigo_estudiante = request.form.get('codigo_estudiante', '').strip()
    fecha_ingreso = request.form.get('fecha_ingreso', '').strip()
    activo = 1 if request.form.get('activo') == 'on' else 0
    apoderado_nombre = request.form.get('apoderado_nombre', '').strip()
    apoderado_email = request.form.get('apoderado_email', '').strip()
    apoderado_telefono = request.form.get('apoderado_telefono', '').strip()
    foto_base64 = request.form.get('foto_base64', '').strip() or alumno.foto_base64

    if run and not validar_run(run):
        flash('El RUN ingresado no es válido.', 'error')
        return redirect(url_for('admin.listar_alumnos'))
    run = normalizar_run(run) if run else run

    try:
        Alumno.actualizar(alumno_id, curso_id, run,
                          apellido_paterno, apellido_materno,
                          codigo_estudiante or None,
                          fecha_ingreso or None,
                          activo,
                          apoderado_nombre, apoderado_email,
                          apoderado_telefono, foto_base64)
        Auditoria.registrar(session['user_id'], 'EDITAR_ALUMNO',
                            f"Editado alumno #{alumno_id}", request.remote_addr)
        flash('Alumno actualizado correctamente.', 'success')
    except Exception:
        logger.exception("Error actualizando alumno #%s", alumno_id)
        flash('No se pudo actualizar el alumno. Intenta de nuevo.', 'error')
    return redirect(url_for('admin.listar_alumnos'))


@admin_bp.route('/asistencia/alumnos/<int:alumno_id>/eliminar', methods=['POST'])
@admin_required
def eliminar_alumno(alumno_id):
    try:
        Alumno.eliminar(alumno_id)
        Auditoria.registrar(session['user_id'], 'ELIMINAR_ALUMNO',
                            f"Eliminado alumno #{alumno_id}", request.remote_addr)
        flash('Alumno eliminado (la cuenta de usuario se conserva).', 'success')
    except Exception:
        logger.exception("Error eliminando alumno #%s", alumno_id)
        flash('No se pudo eliminar el alumno. Intenta de nuevo.', 'error')
    return redirect(url_for('admin.listar_alumnos'))


@admin_bp.route('/asistencia/alumnos/curso', methods=['POST'])
@admin_required
def crear_curso():
    nombre = request.form.get('nombre', '').strip()
    nivel = request.form.get('nivel', '').strip()
    if not nombre or not nivel:
        flash('Nombre y nivel son obligatorios.', 'error')
        return redirect(url_for('admin.listar_alumnos'))
    try:
        Curso.crear(nombre, nivel)
        Auditoria.registrar(session['user_id'], 'CREAR_CURSO', f"{nombre} ({nivel})",
                            request.remote_addr)
        flash('Curso creado.', 'success')
    except Exception:
        logger.exception("Error creando curso %s", nombre)
        flash('No se pudo crear el curso (quizás ya existe uno con ese nombre).', 'error')
    return redirect(url_for('admin.listar_alumnos'))


@admin_bp.route('/asistencia/cursos/<int:curso_id>/editar', methods=['POST'])
@admin_required
def editar_curso(curso_id):
    """Edita un curso (nombre, nivel, paralelo y activo)."""
    curso = Curso.obtener(curso_id)
    if not curso:
        flash('Curso no encontrado.', 'error')
        return redirect(url_for('admin.listar_alumnos'))
    nombre = request.form.get('nombre', '').strip()
    nivel = request.form.get('nivel', '').strip()
    paralelo = request.form.get('paralelo', '').strip()
    activo = 1 if request.form.get('activo') == 'on' else 0
    if not nombre or not nivel:
        flash('Nombre y nivel son obligatorios.', 'error')
        return redirect(url_for('admin.listar_alumnos'))
    try:
        Curso.actualizar(curso_id, nombre, nivel, paralelo, activo)
        Auditoria.registrar(session['user_id'], 'EDITAR_CURSO',
                            f"#{curso_id} {nombre} ({nivel})",
                            request.remote_addr)
        flash('Curso actualizado.', 'success')
    except Exception:
        logger.exception("Error editando curso #%s", curso_id)
        flash('No se pudo actualizar el curso (quizás ya existe uno con ese nombre).', 'error')
    return redirect(url_for('admin.listar_alumnos'))


@admin_bp.route('/asistencia/cursos/<int:curso_id>/eliminar', methods=['POST'])
@admin_required
def eliminar_curso(curso_id):
    """Desactiva un curso (soft delete; conserva registros históricos)."""
    curso = Curso.obtener(curso_id)
    if not curso:
        flash('Curso no encontrado.', 'error')
        return redirect(url_for('admin.listar_alumnos'))
    try:
        Curso.eliminar(curso_id)
        Auditoria.registrar(session['user_id'], 'DESACTIVAR_CURSO',
                            f"#{curso_id} {curso.nombre}", request.remote_addr)
        flash(f'Curso «{curso.nombre}» desactivado.', 'success')
    except Exception:
        logger.exception("Error desactivando curso #%s", curso_id)
        flash('No se pudo desactivar el curso.', 'error')
    return redirect(url_for('admin.listar_alumnos'))


@admin_bp.route('/asistencia/cursos/<int:curso_id>/reactivar', methods=['POST'])
@admin_required
def reactivar_curso(curso_id):
    try:
        Curso.reactivar(curso_id)
        Auditoria.registrar(session['user_id'], 'REACTIVAR_CURSO',
                            f"Curso #{curso_id}", request.remote_addr)
        flash('Curso reactivado.', 'success')
    except Exception:
        logger.exception("Error reactivando curso #%s", curso_id)
        flash('No se pudo reactivar el curso.', 'error')
    return redirect(url_for('admin.listar_alumnos'))


# ---------------------------------------------------------------------------
# BLOQUES HORARIOS
# ---------------------------------------------------------------------------
DIAS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']

@admin_bp.route('/asistencia/bloques')
@admin_required
def bloques_asistencia():
    bloques_por_dia = {i: Bloque.listar_dia(i) for i in range(7)}
    return render_template('admin/asistencia_bloques.html',
                           bloques_por_dia=bloques_por_dia,
                           dias=DIAS)


@admin_bp.route('/asistencia/bloques/crear', methods=['POST'])
@admin_required
def crear_bloque():
    dia = request.form.get('dia_semana', type=int)
    tipo = request.form.get('tipo', 'bloque')
    nombre = request.form.get('nombre', '').strip()
    hora_inicio = request.form.get('hora_inicio', '').strip()
    hora_fin = request.form.get('hora_fin', '').strip()
    orden = request.form.get('orden', 0, type=int)

    if not all([nombre, hora_inicio, hora_fin]) or not (0 <= dia <= 6):
        flash('Datos incompletos para crear el bloque.', 'error')
        return redirect(url_for('admin.bloques_asistencia'))

    try:
        Bloque.crear(dia, tipo, nombre, hora_inicio, hora_fin, orden)
        Auditoria.registrar(session['user_id'], 'CREAR_BLOQUE',
                            f"{DIAS[dia]} {nombre} {hora_inicio}-{hora_fin}",
                            request.remote_addr)
        flash('Bloque creado.', 'success')
    except Exception:
        logger.exception("Error creando bloque %s", nombre)
        flash('No se pudo crear el bloque (verifica que el día, tipo y orden no existan ya).', 'error')
    return redirect(url_for('admin.bloques_asistencia'))


@admin_bp.route('/asistencia/bloques/<int:bloque_id>/eliminar', methods=['POST'])
@admin_required
def eliminar_bloque(bloque_id):
    try:
        Bloque.eliminar(bloque_id)
        Auditoria.registrar(session['user_id'], 'ELIMINAR_BLOQUE',
                            f"Bloque #{bloque_id}", request.remote_addr)
        flash('Bloque eliminado.', 'success')
    except Exception:
        logger.exception("Error eliminando bloque #%s", bloque_id)
        flash('No se pudo eliminar el bloque. Intenta de nuevo.', 'error')
    return redirect(url_for('admin.bloques_asistencia'))


@admin_bp.route('/asistencia/bloques/<int:bloque_id>/editar', methods=['POST'])
@admin_required
def editar_bloque(bloque_id):
    """Edita un bloque horario existente (día, tipo, horas, orden y activo)."""
    dia = request.form.get('dia_semana', type=int)
    tipo = request.form.get('tipo', 'bloque')
    nombre = request.form.get('nombre', '').strip()
    hora_inicio = request.form.get('hora_inicio', '').strip()
    hora_fin = request.form.get('hora_fin', '').strip()
    orden = request.form.get('orden', 0, type=int)
    activo = 1 if request.form.get('activo') == 'on' else 0

    if not all([nombre, hora_inicio, hora_fin]) or not (0 <= dia <= 6):
        flash('Datos incompletos para editar el bloque.', 'error')
        return redirect(url_for('admin.bloques_asistencia'))

    try:
        Bloque.actualizar(bloque_id, dia, tipo, nombre, hora_inicio, hora_fin, orden, activo)
        Auditoria.registrar(session['user_id'], 'EDITAR_BLOQUE',
                            f"#{bloque_id} {DIAS[dia]} {nombre} {hora_inicio}-{hora_fin}",
                            request.remote_addr)
        flash('Bloque actualizado.', 'success')
    except Exception:
        logger.exception("Error editando bloque #%s", bloque_id)
        flash('No se pudo actualizar el bloque.', 'error')
    return redirect(url_for('admin.bloques_asistencia'))


# ---------------------------------------------------------------------------
# ESCANEOS (auditoría de lecturas)
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/escaneos')
@admin_required
def listar_escaneos():
    """Historial de lecturas de QR (válidas, inexistentes, inválidas y duplicados)."""
    pagina = request.args.get('pagina', 1, type=int)
    limite = 25
    offset = (pagina - 1) * limite
    resultado = request.args.get('resultado', '').strip() or None
    fecha = request.args.get('fecha', '').strip() or None

    escaneos = Escaneo.listar(limite, offset, resultado, fecha)
    total = Escaneo.contar(resultado, fecha)
    total_paginas = max(1, ceil(total / limite))
    return render_template('admin/asistencia_escaneos.html',
                           escaneos=escaneos,
                           pagina=pagina,
                           total_paginas=total_paginas,
                           total=total,
                           resultado=resultado or '',
                           fecha=fecha or '')


# ---------------------------------------------------------------------------
# AUDITORÍA (acciones administrativas)
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/auditoria')
@admin_required
def listar_auditoria():
    """Auditoría completa de acciones administrativas, con paginación."""
    pagina = request.args.get('pagina', 1, type=int)
    limite = 50
    offset = (pagina - 1) * limite
    registros = Auditoria.listar(limite, offset)
    total = Auditoria.contar()
    total_paginas = max(1, ceil(total / limite))
    return render_template('admin/asistencia_auditoria.html',
                           registros=registros,
                           pagina=pagina,
                           total_paginas=total_paginas,
                           total=total)


# ---------------------------------------------------------------------------
# CONFIGURACIÓN DEL MÓDULO
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/configuracion')
@admin_required
def configuracion_asistencia():
    config = {c['clave']: c for c in Configuracion.listar_todas()}
    return render_template('admin/asistencia_configuracion.html', config=config)


@admin_bp.route('/asistencia/configuracion/guardar', methods=['POST'])
@admin_required
def guardar_configuracion():
    campos = [
        'hora_limite_ingreso', 'duracion_bloque', 'duracion_recreo',
        'tiempo_maximo_ingreso_clases', 'umbral_riesgo_asistencia', 'notificaciones_activas',
        'smtp_host', 'smtp_port', 'smtp_user', 'smtp_password', 'smtp_from',
        'plantilla_correo_ausencia', 'plantilla_correo_fuga',
    ]
    for campo in campos:
        if campo == 'smtp_password':
            # La contraseña nunca se reenvía al formulario; solo se actualiza
            # si el admin escribe una nueva.
            valor = request.form.get(campo, '').strip()
            if not valor:
                continue
        else:
            valor = request.form.get(campo, '')
        if campo == 'notificaciones_activas':
            valor = '1' if valor == 'on' else '0'
        Configuracion.establecer(campo, valor, None)

    Auditoria.registrar(session['user_id'], 'GUARDAR_CONFIGURACION',
                        'Configuración del módulo actualizada', request.remote_addr)
    flash('Configuración guardada correctamente.', 'success')
    return redirect(url_for('admin.configuracion_asistencia'))


# ---------------------------------------------------------------------------
# ACCIONES MANUALES / PRUEBA
# ---------------------------------------------------------------------------
@admin_bp.route('/asistencia/ejecutar', methods=['POST'])
@admin_required
def ejecutar_procesos():
    try:
        resultado = ejecutar_todo()
        Auditoria.registrar(session['user_id'], 'EJECUTAR_PROCESOS',
                            str(resultado), request.remote_addr)
        flash(f"Procesos ejecutados. Ausentes: {resultado['ausentes']}, "
              f"Pendientes: {resultado['pendientes']}, Fugas: {resultado['fugas']}",
              'success')
    except Exception:
        logger.exception("Error ejecutando procesos automáticos")
        flash('Error al ejecutar los procesos. Revisa los logs del servidor.', 'error')
    return redirect(url_for('admin.dashboard_asistencia'))