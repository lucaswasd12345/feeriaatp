"""
Seguridad: protección CSRF global y limitador de intentos por IP.

CSRF: cada sesión tiene un token aleatorio. Todo request POST debe incluirlo
por formulario (campo `_csrf_token`) o por cabecera (`X-CSRF-Token`). Sin un
token válido la petición se rechaza, impidiendo ataques cross-site request
forgery.

Rate limiting: limitador simple en memoria por IP (ventana deslizante) para
login y registro.
"""
import re
import secrets
import threading
import time

from flask import session, request, jsonify, flash, redirect, url_for

EMAIL_REGEX = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')


def email_valido(email):
    """Valida el formato básico de un correo electrónico."""
    return bool(email) and bool(EMAIL_REGEX.match(email))


def init_csrf(app):
    """Registra la protección CSRF global y el token disponible en plantillas."""

    @app.before_request
    def _proteger_csrf():
        if request.method != 'POST':
            return None
        token_enviado = (request.form.get('_csrf_token')
                         or request.headers.get('X-CSRF-Token'))
        token_sesion = session.get('_csrf_token')
        if (not token_sesion or not token_enviado
                or not secrets.compare_digest(token_sesion, token_enviado)):
            if request.is_json or request.path.startswith('/asistencia/scan'):
                return jsonify({
                    'ok': False,
                    'tipo': 'CSRF',
                    'mensaje': 'Token de seguridad inválido. Recarga la página e intenta de nuevo.',
                }), 400
            flash('Tu sesión de seguridad expiró. Vuelve a intentarlo.', 'error')
            return redirect(request.referrer or url_for('auth.login'))

    @app.context_processor
    def _inyectar_csrf():
        def csrf_token():
            if '_csrf_token' not in session:
                session['_csrf_token'] = secrets.token_urlsafe(32)
            return session['_csrf_token']
        return {'csrf_token': csrf_token}


class RateLimiter:
    """Limita peticiones por clave (p. ej. IP) en una ventana deslizante."""

    # Cada cuántas llamadas se purgan claves totalmente vencidas del diccionario.
    # Sin esto, cada IP distinta que alguna vez pega dejaba una entrada
    # residente en memoria para siempre en un proceso de larga duración.
    _INTERVALO_LIMPIEZA = 200

    def __init__(self, max_attempts, window_seconds):
        self.max_attempts = max_attempts
        self.window = window_seconds
        self._registros = {}
        self._lock = threading.Lock()
        self._contador = 0

    def permitir(self, clave):
        ahora = time.time()
        with self._lock:
            self._contador += 1
            if self._contador >= self._INTERVALO_LIMPIEZA:
                self._contador = 0
                self._purgar_vencidas(ahora)

            lista = self._registros.get(clave, [])
            lista = [t for t in lista if ahora - t < self.window]
            if len(lista) >= self.max_attempts:
                self._registros[clave] = lista
                return False
            lista.append(ahora)
            self._registros[clave] = lista
            return True

    def _purgar_vencidas(self, ahora):
        vencidas = [k for k, tiempos in self._registros.items()
                    if not any(ahora - t < self.window for t in tiempos)]
        for k in vencidas:
            del self._registros[k]


login_limiter = RateLimiter(10, 900)
register_limiter = RateLimiter(5, 3600)