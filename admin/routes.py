from flask import render_template, redirect, url_for, request, flash, session, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from math import ceil
import logging
import uuid

from . import admin_bp
from auth.decorators import admin_required
from auth.models import Usuario, CodigoQR
from auth.qr_handler import generar_codigo_qr_base64
from attendance.models import Auditoria, Alumno, Curso, Notificacion
from security import email_valido

logger = logging.getLogger(__name__)


def _ultimo_admin_es(user_id):
    """True si el usuario indicado es el último administrador activo del sistema."""
    return (Usuario.contar_administradores() <= 1
            and Usuario.buscar_por_id(user_id).rol == 'administrador')


@admin_bp.route('/')
@admin_required
def index():
    return redirect(url_for('admin.dashboard'))


@admin_bp.route('/dashboard')
@admin_required
def dashboard():
    total_usuarios = Usuario.contar_usuarios()
    total_administradores = Usuario.contar_administradores()
    total_qrs = CodigoQR.contar_total()
    usuarios_recientes = Usuario.obtener_recientes(5)
    total_alumnos = Alumno.contar_todos()
    total_cursos = len(Curso.listar_todos())
    notificaciones_no_leidas = Notificacion.contar_no_leidas()
    auditoria_reciente = Auditoria.listar(limite=5)
    total_auditoria = Auditoria.contar()
    return render_template('admin/dashboard.html',
                           total_usuarios=total_usuarios,
                           total_administradores=total_administradores,
                           total_qrs=total_qrs,
                           usuarios_recientes=usuarios_recientes,
                           total_alumnos=total_alumnos,
                           total_cursos=total_cursos,
                           notificaciones_no_leidas=notificaciones_no_leidas,
                           auditoria_reciente=auditoria_reciente,
                           total_auditoria=total_auditoria)


@admin_bp.route('/usuarios')
@admin_required
def listar_usuarios():
    pagina = request.args.get('pagina', 1, type=int)
    busqueda = request.args.get('busqueda', '').strip()
    orden = request.args.get('orden', 'created_at')
    direccion = request.args.get('direccion', 'DESC')
    limite = 10
    offset = (pagina - 1) * limite

    if busqueda:
        usuarios = Usuario.buscar(busqueda, offset, limite)
        total = Usuario.contar_busqueda(busqueda)
    else:
        usuarios = Usuario.listar_todos(offset, limite, orden, direccion)
        total = Usuario.contar_usuarios()

    total_paginas = max(1, ceil(total / limite))
    return render_template('admin/usuarios.html',
                           usuarios=usuarios,
                           pagina=pagina,
                           total_paginas=total_paginas,
                           total=total,
                           busqueda=busqueda,
                           orden=orden,
                           direccion=direccion)


@admin_bp.route('/usuarios/crear', methods=['POST'])
@admin_required
def crear_usuario():
    """Crea una cuenta de usuario desde el panel (con su QR incluido).

    Evita duplicados de email/username y valida contraseña (mín. 8).
    """
    nombre = request.form.get('nombre', '').strip()
    apellido = request.form.get('apellido', '').strip()
    email = request.form.get('email', '').strip()
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    rol = request.form.get('rol', 'usuario')

    if rol not in ('administrador', 'usuario', 'inspector'):
        rol = 'usuario'

    if not all([nombre, apellido, email, username, password]):
        flash('Todos los campos son obligatorios.', 'error')
        return redirect(url_for('admin.listar_usuarios'))

    if not email_valido(email):
        flash('Ingresa un correo electrónico válido.', 'error')
        return redirect(url_for('admin.listar_usuarios'))

    if len(password) < 8:
        flash('La contraseña debe tener al menos 8 caracteres.', 'error')
        return redirect(url_for('admin.listar_usuarios'))

    try:
        if (Usuario.buscar_por_email(email) is not None
                or Usuario.buscar_por_username(username) is not None):
            flash('El correo o el usuario ya está en uso.', 'error')
            return redirect(url_for('admin.listar_usuarios'))

        password_hash = generate_password_hash(password)
        user_id = Usuario.crear(nombre, apellido, email, username, password_hash, rol)

        qr_uuid = str(uuid.uuid4())
        imagen_base64 = generar_codigo_qr_base64(qr_uuid)
        CodigoQR.crear(user_id, 'Credencial Digital', qr_uuid, imagen_base64)

        Auditoria.registrar(session['user_id'], 'CREAR_USUARIO',
                            f"Usuario #{user_id} @{username} ({rol})", request.remote_addr)
        flash(f'Usuario «{nombre} {apellido}» creado con su QR.', 'success')
    except Exception:
        logger.exception("Error creando usuario desde el panel")
        flash('Ocurrió un error inesperado al crear el usuario.', 'error')
    return redirect(url_for('admin.listar_usuarios'))


@admin_bp.route('/usuarios/<int:user_id>/generar-qr', methods=['POST'])
@admin_required
def generar_qr_usuario(user_id):
    """Genera un QR a un usuario que aún no lo tiene."""
    usuario = Usuario.buscar_por_id(user_id)
    if not usuario:
        flash('Usuario no encontrado.', 'error')
        return redirect(url_for('admin.listar_usuarios'))
    try:
        if CodigoQR.obtener_por_usuario(user_id):
            flash('El usuario ya tiene un código QR.', 'info')
            return redirect(url_for('admin.detalle_usuario', user_id=user_id))
        qr_uuid = str(uuid.uuid4())
        imagen_base64 = generar_codigo_qr_base64(qr_uuid)
        CodigoQR.crear(user_id, 'Credencial Digital', qr_uuid, imagen_base64)
        Auditoria.registrar(session['user_id'], 'GENERAR_QR',
                            f"QR generado para usuario #{user_id} @{usuario.username}",
                            request.remote_addr)
        flash('Código QR generado correctamente.', 'success')
    except Exception:
        logger.exception("Error generando QR para usuario #%s", user_id)
        flash('No se pudo generar el QR.', 'error')
    return redirect(url_for('admin.detalle_usuario', user_id=user_id))


@admin_bp.route('/usuarios/<int:user_id>')
@admin_required
def detalle_usuario(user_id):
    usuario = Usuario.buscar_por_id(user_id)
    if not usuario:
        flash('Usuario no encontrado.', 'error')
        return redirect(url_for('admin.listar_usuarios'))
    codigo_qr = CodigoQR.obtener_por_usuario(user_id)
    return render_template('admin/usuario_detalle.html', usuario=usuario, codigo_qr=codigo_qr)


@admin_bp.route('/usuarios/<int:user_id>/cambiar-rol', methods=['POST'])
@admin_required
def cambiar_rol(user_id):
    nuevo_rol = request.form.get('rol')
    if nuevo_rol not in ('administrador', 'usuario', 'inspector'):
        flash('Rol inválido.', 'error')
        return redirect(url_for('admin.detalle_usuario', user_id=user_id))
    try:
        usuario = Usuario.buscar_por_id(user_id)
        if not usuario:
            flash('Usuario no encontrado.', 'error')
            return redirect(url_for('admin.listar_usuarios'))
        # No permitir que el último administrador se degrade a sí mismo ni a otro admin.
        if nuevo_rol != 'administrador' and usuario.rol == 'administrador':
            if _ultimo_admin_es(user_id):
                flash('No puedes quitar el rol de administrador al último administrador del sistema.', 'error')
                return redirect(url_for('admin.detalle_usuario', user_id=user_id))
        Usuario.actualizar_rol(user_id, nuevo_rol)
        Auditoria.registrar(session['user_id'], 'CAMBIAR_ROL',
                            f"Usuario #{user_id} ({usuario.username}): {usuario.rol} -> {nuevo_rol}",
                            request.remote_addr)
        flash('Rol actualizado correctamente.', 'success')
    except Exception:
        logger.exception("Error cambiando rol")
        flash('Error al actualizar el rol.', 'error')
    return redirect(url_for('admin.detalle_usuario', user_id=user_id))


@admin_bp.route('/usuarios/<int:user_id>/eliminar', methods=['POST'])
@admin_required
def eliminar_usuario(user_id):
    if user_id == session['user_id']:
        flash('No puedes eliminar tu propia cuenta.', 'error')
        return redirect(url_for('admin.listar_usuarios'))
    try:
        usuario = Usuario.buscar_por_id(user_id)
        if not usuario:
            flash('Usuario no encontrado.', 'error')
            return redirect(url_for('admin.listar_usuarios'))
        if usuario.rol == 'administrador' and _ultimo_admin_es(user_id):
            flash('No puedes desactivar al último administrador del sistema.', 'error')
            return redirect(url_for('admin.listar_usuarios'))
        Usuario.eliminar(user_id)
        Auditoria.registrar(session['user_id'], 'DESACTIVAR_USUARIO',
                            f"Cuenta #{user_id} ({usuario.username}) desactivada",
                            request.remote_addr)
        flash('Usuario desactivado. Su historial se conserva y puede reactivarse.', 'success')
    except Exception:
        logger.exception("Error desactivando usuario")
        flash('Error al desactivar el usuario.', 'error')
    return redirect(url_for('admin.listar_usuarios'))


@admin_bp.route('/usuarios/<int:user_id>/reactivar', methods=['POST'])
@admin_required
def reactivar_usuario(user_id):
    try:
        Usuario.reactivar(user_id)
        Auditoria.registrar(session['user_id'], 'REACTIVAR_USUARIO',
                            f"Cuenta #{user_id} reactivada", request.remote_addr)
        flash('Usuario reactivado correctamente.', 'success')
    except Exception:
        logger.exception("Error reactivando usuario")
        flash('Error al reactivar el usuario.', 'error')
    return redirect(url_for('admin.detalle_usuario', user_id=user_id))


@admin_bp.route('/usuarios/<int:user_id>/restablecer-contrasena', methods=['POST'])
@admin_required
def restablecer_contrasena(user_id):
    """Restablece la contraseña de un usuario (el usuario debe cambiarla luego).

    Reutiliza Usuario.cambiar_contrasena: no crea tablas ni columnas nuevas.
    """
    usuario = Usuario.buscar_por_id(user_id)
    if not usuario:
        flash('Usuario no encontrado.', 'error')
        return redirect(url_for('admin.listar_usuarios'))

    nueva = request.form.get('nueva_contrasena', '')
    confirmar = request.form.get('confirmar_contrasena', '')

    if len(nueva) < 8:
        flash('La contraseña debe tener al menos 8 caracteres.', 'error')
        return redirect(url_for('admin.detalle_usuario', user_id=user_id))
    if nueva != confirmar:
        flash('Las contraseñas no coinciden.', 'error')
        return redirect(url_for('admin.detalle_usuario', user_id=user_id))

    try:
        Usuario.cambiar_contrasena(user_id, generate_password_hash(nueva))
        Auditoria.registrar(session['user_id'], 'RESTABLECER_CONTRASENA',
                            f"Contraseña restablecida para #{user_id} ({usuario.username})",
                            request.remote_addr)
        flash(f'Contraseña de {usuario.nombre} {usuario.apellido} restablecida.', 'success')
    except Exception:
        logger.exception("Error restableciendo contraseña de usuario #%s", user_id)
        flash('Error al restablecer la contraseña.', 'error')
    return redirect(url_for('admin.detalle_usuario', user_id=user_id))


@admin_bp.route('/usuarios/<int:user_id>/regenerar-qr', methods=['POST'])
@admin_required
def regenerar_qr_usuario(user_id):
    try:
        CodigoQR.regenerar(user_id)
        Auditoria.registrar(session['user_id'], 'REGENERAR_QR',
                            f"QR de usuario #{user_id}", request.remote_addr)
        flash('Código QR regenerado correctamente.', 'success')
    except Exception:
        logger.exception("Error regenerando QR")
        flash('Error al regenerar el código QR.', 'error')
    return redirect(url_for('admin.detalle_usuario', user_id=user_id))


@admin_bp.route('/qrs')
@admin_required
def listar_qrs():
    pagina = request.args.get('pagina', 1, type=int)
    limite = 15
    offset = (pagina - 1) * limite
    qrs = CodigoQR.listar_todos(offset, limite)
    total = CodigoQR.contar_total()
    total_paginas = max(1, ceil(total / limite))
    return render_template('admin/qrs.html', qrs=qrs, pagina=pagina, total_paginas=total_paginas, total=total)


@admin_bp.route('/qrs/<int:qr_id>/eliminar', methods=['POST'])
@admin_required
def eliminar_qr(qr_id):
    try:
        CodigoQR.eliminar_por_admin(qr_id)
        Auditoria.registrar(session['user_id'], 'ELIMINAR_QR',
                            f"QR #{qr_id}", request.remote_addr)
        flash('Código QR eliminado correctamente.', 'success')
    except Exception:
        logger.exception("Error eliminando QR")
        flash('Error al eliminar el código QR.', 'error')
    return redirect(url_for('admin.listar_qrs'))


@admin_bp.route('/qrs/<int:qr_id>/regenerar', methods=['POST'])
@admin_required
def regenerar_qr_por_id(qr_id):
    qr = CodigoQR.buscar_por_id(qr_id)
    if not qr:
        flash('Código QR no encontrado.', 'error')
        return redirect(url_for('admin.listar_qrs'))
    try:
        CodigoQR.regenerar(qr.usuario_id)
        Auditoria.registrar(session['user_id'], 'REGENERAR_QR',
                            f"QR #{qr_id} (usuario #{qr.usuario_id})", request.remote_addr)
        flash('Código QR regenerado correctamente.', 'success')
    except Exception:
        logger.exception("Error regenerando QR")
        flash('Error al regenerar el código QR.', 'error')
    return redirect(url_for('admin.listar_qrs'))


@admin_bp.route('/configuracion')
@admin_required
def configuracion():
    total_usuarios = Usuario.contar_usuarios()
    total_administradores = Usuario.contar_administradores()
    total_qrs = CodigoQR.contar_total()
    usuarios_recientes = Usuario.obtener_recientes(5)
    return render_template('admin/configuracion.html',
                           total_usuarios=total_usuarios,
                           total_administradores=total_administradores,
                           total_qrs=total_qrs,
                           usuarios_recientes=usuarios_recientes)
