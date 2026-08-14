from flask import Blueprint

# Definir el Blueprint para autenticación
# El primer argumento es el nombre del Blueprint usado en url_for (ej. url_for('auth.login'))
auth_bp = Blueprint('auth', __name__)

# Importar las rutas asociadas a este Blueprint al final para evitar importación circular
from . import routes
