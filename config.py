import os
from dotenv import load_dotenv

# Cargar variables de entorno desde el archivo .env si existe
load_dotenv()


class Config:
    """Configuración base de la aplicación Flask."""
    # Clave secreta para firmar las sesiones criptográficamente.
    # Es OBLIGATORIA en entorno (sin fallback hardcodeado): si falta, la app
    # no arranca. Generar una con:
    #   python -c "import secrets; print(secrets.token_urlsafe(48))"
    SECRET_KEY = os.environ.get('SECRET_KEY')
    if not SECRET_KEY:
        raise RuntimeError(
            "SECRET_KEY no está definida. Crea un archivo .env con "
            "SECRET_KEY=<clave segura> (genera una con: "
            "python -c \"import secrets; print(secrets.token_urlsafe(48))\").")

    # Configuración de la Base de Datos MySQL
    MYSQL_HOST = os.environ.get('MYSQL_HOST', 'localhost')
    MYSQL_USER = os.environ.get('MYSQL_USER', 'root')
    MYSQL_PASSWORD = os.environ.get('MYSQL_PASSWORD', '')
    MYSQL_DB = os.environ.get('MYSQL_DB', 'auth_system')
    MYSQL_PORT = int(os.environ.get('MYSQL_PORT', 3306))

    # Duración de la sesión (30 minutos)
    PERMANENT_SESSION_LIFETIME = 1800

    # Endurecimiento de cookies de sesión
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    # Activar SESSION_COOKIE_SECURE=1 en .env cuando se sirva por HTTPS
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', '0') == '1'