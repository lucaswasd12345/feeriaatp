import secrets
import uuid
import logging
from math import ceil

from flask import render_template, redirect, url_for, request, flash, session
from werkzeug.security import generate_password_hash, check_password_hash

from . import auth_bp
from .decorators import login_required
from .models import Usuario, CodigoQR
from .qr_handler import generar_codigo_qr_base64
from attendance.models import Alumno, Curso, Asistencia, Estadistica
from security import login_limiter, register_limiter, email_valido

logger = logging.getLogger(__name__)

# Hash de referencia usado cuando el usuario no existe, para que
# check_password_hash() se ejecute igual y el tiempo de respuesta del login
# no delate (por temporización) si una cuenta existe o no.
_DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32))


def _alumno_incompleto(alumno):
    """True si el estudiante aún no completa su ficha (curso, RUN y apoderado)."""
    if not alumno:
        return True
    return not alumno.curso_id or not alumno.run or not alumno.apoderado_nombre


def _destino_segun_rol():
    """Devuelve el endpoint de destino según el rol del usuario en sesión.

    Los estudiantes (rol 'usuario') deben completar su ficha (curso, RUN,
    apoderado): si no lo tienen, van primero a la pantalla de completar perfil.
    """
    rol = session.get('user_rol')
    if rol == 'administrador':
        return url_for('admin.dashboard')
    if rol == 'inspector':
        return url_for('attendance.vista_escaneo')
    # Estudiante: si su ficha está incompleta, debe completarla.
    alumno = Alumno.buscar_por_usuario_id(session['user_id'])
    if _alumno_incompleto(alumno):
        return url_for('auth.completar_perfil')
    return url_for('auth.dashboard')


@auth_bp.route('/')
def index():
    if 'user_id' in session:
        return redirect(_destino_segun_rol())
    return redirect(url_for('auth.login'))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect(_destino_segun_rol())

    if request.method == 'POST':
        if not register_limiter.permitir(request.remote_addr or 'desconocido'):
            flash('Demasiados intentos de registro. Intenta de nuevo más tarde.', 'error')
            return render_template('register.html')

        nombre = request.form.get('nombre', '').strip()
        apellido = request.form.get('apellido', '').strip()
        email = request.form.get('email', '').strip()
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        if not all([nombre, apellido, email, username, password, confirm_password]):
            flash('Todos los campos son obligatorios.', 'error')
            return render_template('register.html')

        if not email_valido(email):
            flash('Por favor ingresa un correo electrónico válido.', 'error')
            return render_template('register.html')

        if len(username) < 4:
            flash('El nombre de usuario debe tener al menos 4 caracteres.', 'error')
            return render_template('register.html')

        if len(password) < 8:
            flash('La contraseña debe tener al menos 8 caracteres.', 'error')
            return render_template('register.html')

        if password != confirm_password:
            flash('Las contraseñas no coinciden.', 'error')
            return render_template('register.html')

        try:
            if (Usuario.buscar_por_email(email) is not None
                    or Usuario.buscar_por_username(username) is not None):
                # Mensaje genérico: no revela si el correo o el usuario ya existen.
                flash('El correo o el usuario ya está en uso.', 'error')
                return render_template('register.html')

            password_hash = generate_password_hash(password)

            # Todos los registros públicos son estudiantes (rol 'usuario').
            # Los roles especiales (inspector/administrador) los asigna el admin.
            user_id = Usuario.crear(nombre, apellido, email, username, password_hash, 'usuario')

            qr_uuid = str(uuid.uuid4())
            imagen_base64 = generar_codigo_qr_base64(qr_uuid)
            CodigoQR.crear(user_id, 'Credencial Digital', qr_uuid, imagen_base64)

            flash('¡Registro completado con éxito! Ahora puedes iniciar sesión.', 'success')
            return redirect(url_for('auth.login'))

        except Exception as e:
            logger.exception("Error de base de datos en registro")
            flash('Ocurrió un error inesperado al procesar el registro.', 'error')
            return render_template('register.html')

    return render_template('register.html')


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(_destino_segun_rol())

    if request.method == 'POST':
        if not login_limiter.permitir(request.remote_addr or 'desconocido'):
            flash('Demasiados intentos de inicio de sesión. Espera unos minutos e intenta de nuevo.', 'error')
            return render_template('login.html')

        username_or_email = request.form.get('username_or_email', '').strip()
        password = request.form.get('password', '')

        if not username_or_email or not password:
            flash('Por favor ingresa tus credenciales completas.', 'error')
            return render_template('login.html')

        try:
            user = Usuario.buscar_por_username_o_email(username_or_email)

            # Se valida la contraseña antes de revisar el estado para no revelar
            # si la cuenta existe o fue desactivada. Si no existe, se verifica
            # igual contra un hash señuelo: así el tiempo de respuesta no
            # delata (por temporización) si la cuenta existe o no.
            hash_a_verificar = user.password_hash if user else _DUMMY_PASSWORD_HASH
            password_valida = check_password_hash(hash_a_verificar, password)
            if user and user.activo and password_valida:
                session.permanent = True
                session['user_id'] = user.id
                session['user_nombre'] = user.nombre
                session['user_apellido'] = user.apellido
                session['user_username'] = user.username
                session['user_email'] = user.email
                session['user_rol'] = user.rol

                flash(f'¡Bienvenido de nuevo, {user.nombre}!', 'success')

                return redirect(_destino_segun_rol())
            else:
                flash('Credenciales incorrectas. Verifica tus datos e intenta nuevamente.', 'error')

        except Exception as e:
            logger.exception("Error de base de datos en login")
            flash('Ocurrió un error al procesar el inicio de sesión.', 'error')

    return render_template('login.html')


@auth_bp.route('/dashboard')
@login_required
def dashboard():
    user = Usuario.buscar_por_id(session['user_id'])
    if not user:
        session.clear()
        flash('Tu usuario ya no se encuentra activo.', 'error')
        return redirect(url_for('auth.login'))
    alumno = Alumno.buscar_por_usuario_id(session['user_id'])
    # Un estudiante con la ficha incompleta debe completarla antes de ver su
    # panel, igual que en el login (_destino_segun_rol) y en /mi-asistencia;
    # antes solo se exigía al iniciar sesión, así que visitar /dashboard
    # directamente (marcador, botón atrás) mostraba un panel vacío sin
    # guiar a completar el perfil. No aplica a admin/inspector (nunca
    # tienen ficha de alumno).
    if session.get('user_rol') == 'usuario' and _alumno_incompleto(alumno):
        return redirect(url_for('auth.completar_perfil'))
    codigo_qr = CodigoQR.obtener_por_usuario(session['user_id'])
    total_usuarios = Usuario.contar_usuarios()
    total_qrs = CodigoQR.contar_total()
    curso = None
    if alumno and alumno.curso_id:
        curso = Curso.obtener(alumno.curso_id)

    # Estadísticas personales de asistencia (solo si es estudiante vinculado).
    asistencia = None
    if alumno:
        asistencia = {
            'presentes': Asistencia.contar_presentes_totales(alumno.id),
            'total': Asistencia.contar_total_alumno(alumno.id),
            'porcentaje': Asistencia.porcentaje_asistencia(alumno.id),
            'ultima': Asistencia.ultima_asistencia_x_fecha(alumno.id),
        }

    return render_template('dashboard.html', codigo_qr=codigo_qr,
                           total_usuarios=total_usuarios, total_qrs=total_qrs,
                           alumno=alumno, curso=curso, asistencia=asistencia)


@auth_bp.route('/mi-asistencia')
@login_required
def mi_asistencia():
    """Historial de asistencia propio del estudiante (sus propios escaneos).

    Reutiliza el listado paginado del historial (Asistencia.listar_historial)
    filtrando por el alumno vinculado a la cuenta; no crea tablas ni columnas.
    """
    alumno = Alumno.buscar_por_usuario_id(session['user_id'])
    if not alumno:
        flash('Debes completar tu ficha (curso, RUN y apoderado) para ver tu asistencia.', 'error')
        return redirect(url_for('auth.completar_perfil'))

    pagina = request.args.get('pagina', 1, type=int)
    limite = 15
    offset = (pagina - 1) * limite

    registros = Asistencia.listar_historial(offset, limite, alumno_id=alumno.id)
    total = Asistencia.contar_historial(alumno_id=alumno.id)
    total_paginas = max(1, ceil(total / limite))

    # Tendencia de los últimos 30 días de ingreso, para el gráfico personal
    # (mismo criterio que usa el resto del sistema: estado del bloque de
    # ingreso de cada día).
    tendencia = [{'fecha': r['fecha'].strftime('%d/%m'), 'estado': r['estado']}
                 for r in Estadistica.asistencia_diaria_alumno(alumno.id, 30)]

    return render_template('mi_asistencia.html',
                           registros=registros,
                           pagina=pagina,
                           total_paginas=total_paginas,
                           total=total,
                           presentes=Asistencia.contar_presentes_totales(alumno.id),
                           porcentaje=Asistencia.porcentaje_asistencia(alumno.id),
                           ultima=Asistencia.ultima_asistencia_x_fecha(alumno.id),
                           alumno=alumno,
                           tendencia=tendencia)


@auth_bp.route('/seleccionar-curso')
@login_required
def seleccionar_curso():
    """Alias: el mini formulario antiguo ahora lleva a completar el perfil completo."""
    return redirect(url_for('auth.completar_perfil'))


@auth_bp.route('/completar-perfil', methods=['GET', 'POST'])
@login_required
def completar_perfil():
    """Pantalla obligatoria la primera vez: el estudiante completa su ficha.

    Campos: curso, RUN, código único (auto-generado) y apoderado
    (nombre, correo y teléfono). Solo aplica al rol 'usuario'. Una vez
    completa la ficha, ya no se vuelve a mostrar.
    """
    alumno = Alumno.buscar_por_usuario_id(session['user_id'])
    if not _alumno_incompleto(alumno):
        return redirect(url_for('auth.dashboard'))

    if request.method == 'POST':
        curso_id = request.form.get('curso_id', type=int)
        run = request.form.get('run', '').strip()
        apoderado_nombre = request.form.get('apoderado_nombre', '').strip()
        apoderado_email = request.form.get('apoderado_email', '').strip()
        apoderado_telefono = request.form.get('apoderado_telefono', '').strip()

        from attendance.models import validar_run
        errores = []
        if not curso_id:
            errores.append('Debes seleccionar un curso.')
        else:
            curso = Curso.obtener(curso_id)
            if not curso:
                errores.append('El curso seleccionado no es válido.')
        if not run:
            errores.append('Debes ingresar tu RUN.')
        elif not validar_run(run):
            errores.append('El RUN ingresado no es válido.')
        if not apoderado_nombre:
            errores.append('Debes ingresar el nombre del apoderado.')
        if not apoderado_email:
            errores.append('Debes ingresar el correo del apoderado.')
        if not apoderado_telefono:
            errores.append('Debes ingresar el teléfono del apoderado.')

        if errores:
            for e in errores:
                flash(e, 'error')
            niveles = Curso.listar_niveles()
            cursos = Curso.listar_todos()
            return render_template('completar_perfil.html', niveles=niveles,
                                   cursos=cursos, alumno=alumno,
                                   codigo_estudiante=alumno.codigo_estudiante if alumno else None)

        try:
            Alumno.completar_perfil(session['user_id'], curso_id, run,
                                    apoderado_nombre, apoderado_email,
                                    apoderado_telefono)
            flash('Tu ficha quedó completa. ¡Bienvenido a SmartPass!', 'success')
            return redirect(url_for('auth.dashboard'))
        except Exception:
            logger.exception("Error guardando ficha del estudiante")
            flash('No se pudo guardar tu ficha. Inténtalo de nuevo.', 'error')

    niveles = Curso.listar_niveles()
    cursos = Curso.listar_todos()
    return render_template('completar_perfil.html', niveles=niveles,
                           cursos=cursos, alumno=alumno,
                           codigo_estudiante=alumno.codigo_estudiante if alumno else None)


@auth_bp.route('/cambiar-contrasena', methods=['POST'])
@login_required
def cambiar_contrasena():
    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')

    if not current_password or not new_password or not confirm_password:
        flash('Todos los campos son obligatorios.', 'error')
        return redirect(url_for('auth.dashboard'))

    if len(new_password) < 8:
        flash('La nueva contraseña debe tener al menos 8 caracteres.', 'error')
        return redirect(url_for('auth.dashboard'))

    if new_password != confirm_password:
        flash('Las contraseñas nuevas no coinciden.', 'error')
        return redirect(url_for('auth.dashboard'))

    try:
        user = Usuario.buscar_por_id(session['user_id'])
        if not user or not check_password_hash(user.password_hash, current_password):
            flash('La contraseña actual es incorrecta.', 'error')
            return redirect(url_for('auth.dashboard'))

        Usuario.cambiar_contrasena(session['user_id'], generate_password_hash(new_password))
        flash('Contraseña actualizada correctamente.', 'success')
    except Exception:
        logger.exception("Error cambiando contraseña")
        flash('Error al cambiar la contraseña.', 'error')

    return redirect(url_for('auth.dashboard'))


@auth_bp.route('/logout')
def logout():
    session.clear()
    flash('Has cerrado sesión correctamente. ¡Hasta pronto!', 'success')
    return redirect(url_for('auth.login'))
