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
