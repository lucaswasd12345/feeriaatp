import uuid
from database import get_db_connection
import mysql.connector
from .qr_handler import generar_codigo_qr_base64


class Usuario:
    def __init__(self, id, nombre, apellido, email, username, password_hash,
                 created_at=None, rol='usuario', activo=1):
        self.id = id
        self.nombre = nombre
        self.apellido = apellido
        self.email = email
        self.username = username
        self.password_hash = password_hash
        self.rol = rol
        self.activo = activo
        self.created_at = created_at

    @staticmethod
    def crear(nombre, apellido, email, username, password_hash, rol='usuario'):
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = """
                INSERT INTO usuarios (nombre, apellido, email, username, password_hash, rol)
                VALUES (%s, %s, %s, %s, %s, %s)
            """
            cursor.execute(query, (nombre, apellido, email, username, password_hash, rol))
            connection.commit()
            return cursor.lastrowid
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def buscar_por_email(email):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM usuarios WHERE email = %s"
            cursor.execute(query, (email,))
            resultado = cursor.fetchone()
            if resultado:
                return Usuario(**resultado)
            return None
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def buscar_por_username(username):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM usuarios WHERE username = %s"
            cursor.execute(query, (username,))
            resultado = cursor.fetchone()
            if resultado:
                return Usuario(**resultado)
            return None
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def buscar_por_username_o_email(username_o_email):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM usuarios WHERE username = %s OR email = %s"
            cursor.execute(query, (username_o_email, username_o_email))
            resultado = cursor.fetchone()
            if resultado:
                return Usuario(**resultado)
            return None
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def buscar_por_id(user_id):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM usuarios WHERE id = %s"
            cursor.execute(query, (user_id,))
            resultado = cursor.fetchone()
            if resultado:
                return Usuario(**resultado)
            return None
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def actualizar_rol(user_id, nuevo_rol):
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = "UPDATE usuarios SET rol = %s WHERE id = %s"
            cursor.execute(query, (nuevo_rol, user_id))
            connection.commit()
            return cursor.rowcount > 0
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def cambiar_contrasena(user_id, nueva_password_hash):
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = "UPDATE usuarios SET password_hash = %s WHERE id = %s"
            cursor.execute(query, (nueva_password_hash, user_id))
            connection.commit()
            return cursor.rowcount > 0
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def eliminar(user_id):
        """Eliminación lógica (soft delete): desactiva la cuenta.

        Conserva el historial de asistencias y escaneos (no borra en cascada)
        y permite reactivar la cuenta después.
        """
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = "UPDATE usuarios SET activo = 0 WHERE id = %s"
            cursor.execute(query, (user_id,))
            connection.commit()
            return cursor.rowcount > 0
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def reactivar(user_id):
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = "UPDATE usuarios SET activo = 1 WHERE id = %s"
            cursor.execute(query, (user_id,))
            connection.commit()
            return cursor.rowcount > 0
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def contar_usuarios():
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM usuarios")
            return cursor.fetchone()[0]
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def contar_administradores():
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM usuarios WHERE rol = 'administrador'")
            return cursor.fetchone()[0]
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def obtener_recientes(limite=5):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM usuarios ORDER BY created_at DESC LIMIT %s"
            cursor.execute(query, (limite,))
            return [Usuario(**res) for res in cursor.fetchall()]
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def listar_todos(offset=0, limite=10, orden='created_at', direccion='DESC'):
        columnas_validas = {'id', 'nombre', 'apellido', 'email', 'username', 'rol', 'created_at'}
        if orden not in columnas_validas:
            orden = 'created_at'
        direccion = 'ASC' if direccion.upper() == 'ASC' else 'DESC'
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = f"SELECT * FROM usuarios ORDER BY {orden} {direccion} LIMIT %s OFFSET %s"
            cursor.execute(query, (limite, offset))
            return [Usuario(**res) for res in cursor.fetchall()]
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def buscar(termino, offset=0, limite=10):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            like = f"%{termino}%"
            query = """
                SELECT * FROM usuarios
                WHERE nombre LIKE %s OR apellido LIKE %s OR email LIKE %s OR username LIKE %s
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
            """
            cursor.execute(query, (like, like, like, like, limite, offset))
            return [Usuario(**res) for res in cursor.fetchall()]
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def contar_busqueda(termino):
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            like = f"%{termino}%"
            query = """
                SELECT COUNT(*) FROM usuarios
                WHERE nombre LIKE %s OR apellido LIKE %s OR email LIKE %s OR username LIKE %s
            """
            cursor.execute(query, (like, like, like, like))
            return cursor.fetchone()[0]
        finally:
            cursor.close()
            connection.close()


class CodigoQR:
    def __init__(self, id, usuario_id, nombre, contenido, imagen_base64, created_at=None):
        self.id = id
        self.usuario_id = usuario_id
        self.nombre = nombre
        self.contenido = contenido
        self.imagen_base64 = imagen_base64
        self.created_at = created_at

    @staticmethod
    def crear(usuario_id, nombre, contenido, imagen_base64):
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = """
                INSERT INTO codigos_qr (usuario_id, nombre, contenido, imagen_base64)
                VALUES (%s, %s, %s, %s)
            """
            cursor.execute(query, (usuario_id, nombre, contenido, imagen_base64))
            connection.commit()
            return cursor.lastrowid
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def regenerar(user_id):
        nuevo_uuid = str(uuid.uuid4())
        imagen_base64 = generar_codigo_qr_base64(nuevo_uuid)
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = """
                UPDATE codigos_qr
                SET nombre = 'Credencial Digital', contenido = %s, imagen_base64 = %s, created_at = NOW()
                WHERE usuario_id = %s
            """
            cursor.execute(query, (nuevo_uuid, imagen_base64, user_id))
            connection.commit()
            return cursor.rowcount > 0
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def buscar_por_usuario(usuario_id):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM codigos_qr WHERE usuario_id = %s ORDER BY created_at DESC"
            cursor.execute(query, (usuario_id,))
            resultados = cursor.fetchall()
            return [CodigoQR(**res) for res in resultados]
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def obtener_por_usuario(usuario_id):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM codigos_qr WHERE usuario_id = %s"
            cursor.execute(query, (usuario_id,))
            resultado = cursor.fetchone()
            if resultado:
                return CodigoQR(**resultado)
            return None
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def buscar_por_id(qr_id):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM codigos_qr WHERE id = %s"
            cursor.execute(query, (qr_id,))
            resultado = cursor.fetchone()
            if resultado:
                return CodigoQR(**resultado)
            return None
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def buscar_por_contenido(contenido):
        """Busca un código QR por su contenido exacto (el texto escaneado).

        Es la fuente de verdad de la identidad: si el texto existe en codigos_qr,
        la credencial es válida, independientemente de si el usuario está o no
        vinculado como alumno en la tabla ``alumnos``.
        """
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = "SELECT * FROM codigos_qr WHERE contenido = %s LIMIT 1"
            cursor.execute(query, (contenido,))
            resultado = cursor.fetchone()
            if resultado:
                return CodigoQR(**resultado)
            return None
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def eliminar(qr_id, usuario_id):
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = "DELETE FROM codigos_qr WHERE id = %s AND usuario_id = %s"
            cursor.execute(query, (qr_id, usuario_id))
            connection.commit()
            return cursor.rowcount > 0
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def eliminar_por_admin(qr_id):
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            query = "DELETE FROM codigos_qr WHERE id = %s"
            cursor.execute(query, (qr_id,))
            connection.commit()
            return cursor.rowcount > 0
        except mysql.connector.Error as err:
            connection.rollback()
            raise err
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def contar_total():
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM codigos_qr")
            return cursor.fetchone()[0]
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def listar_todos(offset=0, limite=10):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            query = """
                SELECT cq.*, u.nombre as usuario_nombre, u.apellido as usuario_apellido, u.email as usuario_email
                FROM codigos_qr cq
                JOIN usuarios u ON u.id = cq.usuario_id
                ORDER BY cq.created_at DESC
                LIMIT %s OFFSET %s
            """
            cursor.execute(query, (limite, offset))
            resultados = cursor.fetchall()
            qrs = []
            for res in resultados:
                # Solo los campos del modelo CodigoQR; los extras se asignan después
                campos = {k: res[k] for k in
                          ('id', 'usuario_id', 'nombre', 'contenido', 'imagen_base64', 'created_at')}
                qr = CodigoQR(**campos)
                qr.usuario_nombre = res.get('usuario_nombre')
                qr.usuario_apellido = res.get('usuario_apellido')
                qr.usuario_email = res.get('usuario_email')
                qrs.append(qr)
            return qrs
        finally:
            cursor.close()
            connection.close()
