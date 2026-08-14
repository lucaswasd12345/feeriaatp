from flask import Flask
from config import Config
from database import init_pool
from security import init_csrf
from auth import auth_bp
from admin import admin_bp
from attendance import attendance_bp
import logging
import os

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    # Debug de Flask controlado por FLASK_DEBUG (1 en .env). Se fija aquí para
    # que el guard del scheduler distinga correctamente el proceso padre del
    # reloader de Werkzeug cuando el modo debug está activo.
    app.debug = os.environ.get('FLASK_DEBUG', '0') == '1'

    try:
        with app.app_context():
            init_pool()
    except Exception as e:
        logger.error(f"No se pudo iniciar el pool de base de datos en el arranque: {e}")
        logger.warning("La aplicación intentará reconectarse bajo demanda en cada petición.")

    app.register_blueprint(auth_bp, url_prefix='')
    app.register_blueprint(admin_bp)
    app.register_blueprint(attendance_bp)

    # Protección CSRF global (valida todo POST) + token en plantillas
    init_csrf(app)

    @app.after_request
    def _cabeceras_seguridad(response):
        """Cabeceras de defensa en profundidad, sin efecto sobre recursos
        externos (CDN de Bootstrap/Chart.js/fuentes) ni sobre scripts/estilos
        inline: no se agrega Content-Security-Policy porque construirla bien
        requeriría auditar visualmente cada plantilla en un navegador para no
        romper el escáner QR u otras vistas.
        """
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'DENY')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.headers.setdefault('Permissions-Policy', 'camera=(self), geolocation=(), microphone=()')
        return response

    # Filtro Jinja para formatear horas (TIME de MySQL llega como timedelta)
    import datetime
    @app.template_filter('fmt_hora')
    def fmt_hora(value):
        if value is None:
            return '—'
        if isinstance(value, datetime.timedelta):
            total = int(value.total_seconds())
            h, rem = divmod(total, 3600)
            m = rem // 60
            s = rem % 60
            base = f"{h:02d}:{m:02d}"
            return f"{base}:{s:02d}" if s else base
        if isinstance(value, datetime.time):
            return value.strftime('%H:%M:%S')
        return str(value)

    # Scheduler de asistencia: inicia en segundo plano solo en el proceso que
    # realmente sirve peticiones (evita doble arranque con el reloader de debug
    # y con múltiples workers).
    if not app.debug or os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        try:
            from attendance.scheduler import scheduler
            with app.app_context():
                scheduler.start()
            logger.info("Scheduler de asistencia iniciado.")
        except Exception as e:
            logger.error(f"No se pudo iniciar el scheduler de asistencia: {e}")

    logger.info("Aplicación Flask inicializada con éxito.")
    return app


app = create_app()

if __name__ == '__main__':
    # Debug DESACTIVADO por defecto; activar solo en desarrollo con FLASK_DEBUG=1
    app.run(debug=os.environ.get('FLASK_DEBUG', '0') == '1')
