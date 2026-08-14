"""Decoradores de control de acceso, compartidos por todos los blueprints."""
from functools import wraps

from flask import session, redirect, url_for, flash


def login_required(f):
    """Exige una sesión iniciada (cualquier rol)."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Acceso denegado. Por favor inicia sesión primero.', 'error')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    """Exige sesión iniciada con rol 'administrador'."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Acceso denegado. Por favor inicia sesión.', 'error')
            return redirect(url_for('auth.login'))
        if session.get('user_rol') != 'administrador':
            flash('No tienes permisos para acceder a esta sección.', 'error')
            return redirect(url_for('auth.dashboard'))
        return f(*args, **kwargs)
    return decorated_function


def inspector_required(f):
    """Exige sesión iniciada con rol 'administrador' o 'inspector'."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('auth.login'))
        if session.get('user_rol') not in ('administrador', 'inspector'):
            return redirect(url_for('auth.dashboard'))
        return f(*args, **kwargs)
    return decorated_function
