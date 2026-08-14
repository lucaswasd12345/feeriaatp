import uuid
from database import db_cursor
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
        with db_cursor(commit=True) as cur:
            cur.execute(
                """INSERT INTO usuarios (nombre, apellido, email, username, password_hash, rol)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (nombre, apellido, email, username, password_hash, rol))
            return cur.lastrowid

    @staticmethod
    def buscar_por_email(email):
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM usuarios WHERE email = %s", (email,))
            resultado = cur.fetchone()
            return Usuario(**resultado) if resultado else None

    @staticmethod
    def buscar_por_username(username):
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM usuarios WHERE username = %s", (username,))
            resultado = cur.fetchone()
            return Usuario(**resultado) if resultado else None

    @staticmethod
    def buscar_por_username_o_email(username_o_email):
        """Busca por username o email (usada en cada intento de login).

        UNION de dos búsquedas indexadas en vez de un OR entre columnas con
        UNIQUE KEY distintas: con OR, MySQL no siempre usa ningún índice y
        cae a un escaneo completo de la tabla (verificado con EXPLAIN en
        MySQL 8.0: type=ALL); con UNION, cada mitad es una búsqueda directa
        por índice (type=const).
        """
        with db_cursor(dictionary=True) as cur:
            cur.execute(
                """SELECT * FROM usuarios WHERE username = %s
                   UNION
                   SELECT * FROM usuarios WHERE email = %s
                   LIMIT 1""",
                (username_o_email, username_o_email))
            resultado = cur.fetchone()
            return Usuario(**resultado) if resultado else None

    @staticmethod
    def buscar_por_id(user_id):
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM usuarios WHERE id = %s", (user_id,))
            resultado = cur.fetchone()
            return Usuario(**resultado) if resultado else None

    @staticmethod
    def actualizar_rol(user_id, nuevo_rol):
        with db_cursor(commit=True) as cur:
            cur.execute("UPDATE usuarios SET rol = %s WHERE id = %s", (nuevo_rol, user_id))
            return cur.rowcount > 0

    @staticmethod
    def cambiar_contrasena(user_id, nueva_password_hash):
        with db_cursor(commit=True) as cur:
            cur.execute("UPDATE usuarios SET password_hash = %s WHERE id = %s",
                       (nueva_password_hash, user_id))
            return cur.rowcount > 0

    @staticmethod
    def eliminar(user_id):
        """Eliminación lógica (soft delete): desactiva la cuenta.

        Conserva el historial de asistencias y escaneos (no borra en cascada)
        y permite reactivar la cuenta después.
        """
        with db_cursor(commit=True) as cur:
            cur.execute("UPDATE usuarios SET activo = 0 WHERE id = %s", (user_id,))
            return cur.rowcount > 0

    @staticmethod
    def reactivar(user_id):
        with db_cursor(commit=True) as cur:
            cur.execute("UPDATE usuarios SET activo = 1 WHERE id = %s", (user_id,))
            return cur.rowcount > 0

    @staticmethod
    def contar_usuarios():
        with db_cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM usuarios")
            return cur.fetchone()[0]

    @staticmethod
    def contar_administradores():
        with db_cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM usuarios WHERE rol = 'administrador'")
            return cur.fetchone()[0]

    @staticmethod
    def obtener_recientes(limite=5):
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM usuarios ORDER BY created_at DESC LIMIT %s", (limite,))
            return [Usuario(**res) for res in cur.fetchall()]

    @staticmethod
    def listar_todos(offset=0, limite=10, orden='created_at', direccion='DESC'):
        columnas_validas = {'id', 'nombre', 'apellido', 'email', 'username', 'rol', 'created_at'}
        if orden not in columnas_validas:
            orden = 'created_at'
        direccion = 'ASC' if direccion.upper() == 'ASC' else 'DESC'
        with db_cursor(dictionary=True) as cur:
            cur.execute(
                f"SELECT * FROM usuarios ORDER BY {orden} {direccion} LIMIT %s OFFSET %s",
                (limite, offset))
            return [Usuario(**res) for res in cur.fetchall()]

    @staticmethod
    def buscar(termino, offset=0, limite=10):
        with db_cursor(dictionary=True) as cur:
            like = f"%{termino}%"
            cur.execute(
                """SELECT * FROM usuarios
                   WHERE nombre LIKE %s OR apellido LIKE %s OR email LIKE %s OR username LIKE %s
                   ORDER BY created_at DESC
                   LIMIT %s OFFSET %s""",
                (like, like, like, like, limite, offset))
            return [Usuario(**res) for res in cur.fetchall()]

    @staticmethod
    def contar_busqueda(termino):
        with db_cursor() as cur:
            like = f"%{termino}%"
            cur.execute(
                """SELECT COUNT(*) FROM usuarios
                   WHERE nombre LIKE %s OR apellido LIKE %s OR email LIKE %s OR username LIKE %s""",
                (like, like, like, like))
            return cur.fetchone()[0]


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
        with db_cursor(commit=True) as cur:
            cur.execute(
                """INSERT INTO codigos_qr (usuario_id, nombre, contenido, imagen_base64)
                   VALUES (%s, %s, %s, %s)""",
                (usuario_id, nombre, contenido, imagen_base64))
            return cur.lastrowid

    @staticmethod
    def regenerar(user_id):
        nuevo_uuid = str(uuid.uuid4())
        imagen_base64 = generar_codigo_qr_base64(nuevo_uuid)
        with db_cursor(commit=True) as cur:
            cur.execute(
                """UPDATE codigos_qr
                   SET nombre = 'Credencial Digital', contenido = %s, imagen_base64 = %s, created_at = NOW()
                   WHERE usuario_id = %s""",
                (nuevo_uuid, imagen_base64, user_id))
            return cur.rowcount > 0

    @staticmethod
    def buscar_por_usuario(usuario_id):
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM codigos_qr WHERE usuario_id = %s ORDER BY created_at DESC",
                       (usuario_id,))
            return [CodigoQR(**res) for res in cur.fetchall()]

    @staticmethod
    def obtener_por_usuario(usuario_id):
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM codigos_qr WHERE usuario_id = %s", (usuario_id,))
            resultado = cur.fetchone()
            return CodigoQR(**resultado) if resultado else None

    @staticmethod
    def buscar_por_id(qr_id):
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM codigos_qr WHERE id = %s", (qr_id,))
            resultado = cur.fetchone()
            return CodigoQR(**resultado) if resultado else None

    @staticmethod
    def buscar_por_contenido(contenido):
        """Busca un código QR por su contenido exacto (el texto escaneado).

        Es la fuente de verdad de la identidad: si el texto existe en codigos_qr,
        la credencial es válida, independientemente de si el usuario está o no
        vinculado como alumno en la tabla ``alumnos``.
        """
        with db_cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM codigos_qr WHERE contenido = %s LIMIT 1", (contenido,))
            resultado = cur.fetchone()
            return CodigoQR(**resultado) if resultado else None

    @staticmethod
    def eliminar(qr_id, usuario_id):
        with db_cursor(commit=True) as cur:
            cur.execute("DELETE FROM codigos_qr WHERE id = %s AND usuario_id = %s",
                       (qr_id, usuario_id))
            return cur.rowcount > 0

    @staticmethod
    def eliminar_por_admin(qr_id):
        with db_cursor(commit=True) as cur:
            cur.execute("DELETE FROM codigos_qr WHERE id = %s", (qr_id,))
            return cur.rowcount > 0

    @staticmethod
    def contar_total():
        with db_cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM codigos_qr")
            return cur.fetchone()[0]

    @staticmethod
    def listar_todos(offset=0, limite=10):
        with db_cursor(dictionary=True) as cur:
            cur.execute(
                """SELECT cq.*, u.nombre as usuario_nombre, u.apellido as usuario_apellido, u.email as usuario_email
                   FROM codigos_qr cq
                   JOIN usuarios u ON u.id = cq.usuario_id
                   ORDER BY cq.created_at DESC
                   LIMIT %s OFFSET %s""",
                (limite, offset))
            resultados = cur.fetchall()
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
