from contextlib import contextmanager

import mysql.connector
from mysql.connector import pooling
from config import Config
import logging

# Configurar logs básicos para ver errores de conexión
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configuración del pool tomada desde la clase Config
db_config = {
    "host": Config.MYSQL_HOST,
    "user": Config.MYSQL_USER,
    "password": Config.MYSQL_PASSWORD,
    "database": Config.MYSQL_DB,
    "port": Config.MYSQL_PORT
}

connection_pool = None

def init_pool():
    """Inicializa el pool de conexiones de MySQL."""
    global connection_pool
    try:
        connection_pool = mysql.connector.pooling.MySQLConnectionPool(
            pool_name="mypool",
            pool_size=5,             # Número de conexiones simultáneas persistentes
            **db_config
        )
        logger.info("Pool de conexiones de MySQL inicializado con éxito.")
    except mysql.connector.Error as err:
        logger.error(f"Error al inicializar el pool de conexiones de MySQL: {err}")
        raise err

def get_db_connection():
    """
    Obtiene una conexión limpia del pool.
    Si el pool no ha sido inicializado, se inicializa automáticamente.
    """
    global connection_pool
    if connection_pool is None:
        init_pool()
    
    try:
        connection = connection_pool.get_connection()
        return connection
    except mysql.connector.Error as err:
        logger.error(f"No se pudo obtener una conexión del pool: {err}")
        raise err


@contextmanager
def db_cursor(dictionary=False, commit=False):
    """Entrega un cursor listo para usar y cierra conexión/cursor al salir.

    Centraliza el patrón repetido en los modelos (obtener conexión, abrir
    cursor, hacer commit/rollback, cerrar en el finally). Con ``commit=True``
    confirma la transacción al terminar sin errores y revierte si algo falla.

    Uso:
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM tabla")
            return cur.fetchall()
    """
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=dictionary)
    try:
        yield cursor
        if commit:
            connection.commit()
    except mysql.connector.Error:
        if commit:
            connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
