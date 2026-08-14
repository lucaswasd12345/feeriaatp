"""
Modelos del módulo Control de Asistencia.

Cada clase agrupa consultas SQL parametrizadas sobre las tablas del módulo.
Sigue el patrón de auth/models.py: métodos estáticos + pool de conexiones.
"""
import uuid
import re
from datetime import datetime, date, time as dtime, timedelta
from calendar import weekday, MONDAY

from database import get_db_connection
import mysql.connector

from config import Config


# ---------------------------------------------------------------------------
# Utilidades de fechas
# ---------------------------------------------------------------------------
def hoy() -> date:
    return date.today()


def dia_semana_hoy() -> int:
    """0 = lunes ... 6 = domingo (mismo criterio que la columna bloques.dia_semana)."""
    return int(weekday(hoy().year, hoy().month, hoy().day))


def hora_actual() -> dtime:
    return datetime.now().time().replace(microsecond=0)


# ---------------------------------------------------------------------------
# Utilidades RUT / código estudiante
# ---------------------------------------------------------------------------
def validar_run(run: str) -> bool:
    """Valida un RUN chileno (8 dígitos + dígito verificador y opcional 'K')."""
    if not run:
        return False
    limpio = re.sub(r'[^0-9kK]', '', run)
    if not (8 <= len(limpio) <= 9):
        return False
    digito_verificador = limpio[-1].upper()
    cuerpo = limpio[:-1]
    suma = 0
    multiplo = 2
    for d in reversed(cuerpo):
        suma += int(d) * multiplo
        multiplo = 2 if multiplo == 7 else multiplo + 1
    resto = suma % 11
    dv_calc = 11 - resto
    dv_calc = 0 if dv_calc == 11 else ('K' if dv_calc == 10 else str(dv_calc))
    return dv_calc == digito_verificador or (digito_verificador == 'K' and dv_calc == 'K')


def normalizar_run(run: str) -> str:
    """Devuelve el RUN con formato 12345678-K (sin puntos, con guión)."""
    if not run:
        return ''
    limpio = re.sub(r'[^0-9kK]', '', run)
    if len(limpio) < 2:
        return limpio
    return f"{limpio[:-1]}-{limpio[-1].upper()}"


def _normalizar_hora(valor):
    """Convierte un timedelta (TIME de MySQL) o str a datetime.time."""
    if valor is None:
        return None
    if isinstance(valor, dtime):
        return valor
    if isinstance(valor, timedelta):
        total = int(valor.total_seconds())
        horas = total // 3600
        minutos = (total % 3600) // 60
        segundos = total % 60
        return dtime(horas % 24, minutos, segundos)
    if isinstance(valor, str):
        partes = valor.split(':')
        if len(partes) >= 2:
            return dtime(int(partes[0]), int(partes[1]),
                         int(partes[2]) if len(partes) > 2 else 0)
    return valor


# ---------------------------------------------------------------------------
# CONFIGURACIÓN
# ---------------------------------------------------------------------------
class Configuracion:
    """Acceso tipo clave/valor a la tabla configuracion."""

    @staticmethod
    def obtener(clave, default=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT valor FROM configuracion WHERE clave = %s", (clave,))
            row = cur.fetchone()
            return row[0] if row else default
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def establecer(clave, valor, descripcion=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO configuracion (clave, valor, descripcion)
                   VALUES (%s, %s, %s)
                   ON DUPLICATE KEY UPDATE valor = %s, descripcion = %s""",
                (clave, valor, descripcion, valor, descripcion))
            conn.commit()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_todas():
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT clave, valor, descripcion FROM configuracion ORDER BY clave")
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# CURSO
# ---------------------------------------------------------------------------
class Curso:
    """Curso del colegio. Estructura: id, nivel, paralelo, nombre_curso, activo.

    Se conserva la columna ``nombre`` (sinónimo de ``nombre_curso``) para
    compatibilidad con consultas existentes.
    """

    def __init__(self, id, nombre, nivel, paralelo=None, nombre_curso=None,
                 activo=1, created_at=None):
        self.id = id
        self.nombre = nombre or nombre_curso
        self.nivel = nivel
        self.paralelo = paralelo
        self.nombre_curso = nombre_curso or nombre or nivel
        self.activo = activo
        self.created_at = created_at

    @property
    def str(self):
        """Nombre presentable del curso, p. ej. '3° Medio B'."""
        return self.nombre_curso or self.nombre or f"{self.nivel} {self.paralelo or ''}".strip()

    @staticmethod
    def crear(nombre, nivel, paralelo=None, nombre_curso=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "INSERT INTO cursos (nombre, nivel, paralelo, nombre_curso) VALUES (%s, %s, %s, %s)",
                (nombre_curso or nombre, nivel, paralelo, nombre_curso or nombre))
            conn.commit()
            return cur.lastrowid
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_todos():
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT * FROM cursos ORDER BY nivel, paralelo, nombre_curso")
            return [Curso(**r) for r in cur.fetchall()]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_niveles():
        """Niveles distintos (p. ej. '7° Básico', '1° Medio') para el selector inicial."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT DISTINCT nivel FROM cursos
                   WHERE activo = 1 ORDER BY nivel""")
            return [r['nivel'] for r in cur.fetchall()]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_por_nivel(nivel):
        """Cursos (paralelos) de un nivel para el selector inicial."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT * FROM cursos
                   WHERE activo = 1 AND nivel = %s
                   ORDER BY paralelo""", (nivel,))
            return [Curso(**r) for r in cur.fetchall()]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def obtener(id):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT * FROM cursos WHERE id = %s", (id,))
            row = cur.fetchone()
            return Curso(**row) if row else None
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def actualizar(curso_id, nombre, nivel, paralelo=None, nombre_curso=None, activo=1):
        """Actualiza los datos de un curso (usa nombre_curso como nombre mostrable)."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """UPDATE cursos
                   SET nombre=%s, nivel=%s, paralelo=%s, nombre_curso=%s, activo=%s
                   WHERE id=%s""",
                (nombre_curso or nombre, nivel, paralelo or None,
                 nombre_curso or nombre, activo, curso_id))
            conn.commit()
            return cur.rowcount > 0
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def eliminar(curso_id):
        """Desactiva un curso (soft delete). Los registros históricos se conservan."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE cursos SET activo=0 WHERE id=%s", (curso_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def reactivar(curso_id):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE cursos SET activo=1 WHERE id=%s", (curso_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# ALUMNO
# ---------------------------------------------------------------------------
class Alumno:
    def __init__(self, id, usuario_id, curso_id=None, run=None,
                 apellido_paterno=None, apellido_materno=None,
                 codigo_estudiante=None, fecha_ingreso=None, activo=1,
                 apoderado_nombre=None, apoderado_email=None,
                 apoderado_telefono=None, foto_base64=None, created_at=None):
        self.id = id
        self.usuario_id = usuario_id
        self.curso_id = curso_id
        self.run = run
        self.apellido_paterno = apellido_paterno
        self.apellido_materno = apellido_materno
        self.codigo_estudiante = codigo_estudiante
        self.fecha_ingreso = fecha_ingreso
        self.activo = activo
        self.apoderado_nombre = apoderado_nombre
        self.apoderado_email = apoderado_email
        self.apoderado_telefono = apoderado_telefono
        self.foto_base64 = foto_base64
        self.created_at = created_at

    @property
    def nombre_completo(self):
        """Nombre completo formal: apellido_paterno + apellido_materno + nombre (desde usuario)."""
        # El nombre viene del usuario, se setea externamente via join
        partes = []
        if self.apellido_paterno:
            partes.append(self.apellido_paterno)
        if self.apellido_materno:
            partes.append(self.apellido_materno)
        if hasattr(self, 'usuario_nombre') and self.usuario_nombre:
            partes.append(self.usuario_nombre)
        return ' '.join(partes) if partes else 'Sin nombre'

    @staticmethod
    def crear(usuario_id, curso_id=None, run=None,
              apellido_paterno=None, apellido_materno=None,
              codigo_estudiante=None, fecha_ingreso=None, activo=1,
              apoderado_nombre=None, apoderado_email=None,
              apoderado_telefono=None, foto_base64=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO alumnos
                   (usuario_id, curso_id, run, apellido_paterno, apellido_materno,
                    codigo_estudiante, fecha_ingreso, activo,
                    apoderado_nombre, apoderado_email, apoderado_telefono, foto_base64)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (usuario_id, curso_id, run or None, apellido_paterno, apellido_materno,
                 codigo_estudiante, fecha_ingreso, activo,
                 apoderado_nombre, apoderado_email, apoderado_telefono, foto_base64))
            conn.commit()
            return cur.lastrowid
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def asignar_curso(usuario_id, curso_id):
        """Asigna un curso a un alumno; crea el alumno si aún no existe.

        Devuelve el id del alumno. Es el punto único por el que un estudiante
        selecciona su curso al iniciar sesión por primera vez.
        """
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT id, curso_id FROM alumnos WHERE usuario_id = %s", (usuario_id,))
            row = cur.fetchone()
            if row:
                cur.execute("UPDATE alumnos SET curso_id = %s WHERE id = %s", (curso_id, row['id']))
                conn.commit()
                return row['id']
            cur.execute(
                """INSERT INTO alumnos (usuario_id, curso_id, fecha_ingreso, activo)
                   VALUES (%s, %s, CURDATE(), 1)""", (usuario_id, curso_id))
            conn.commit()
            return cur.lastrowid
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def generar_codigo_estudiante():
        """Genera un código único e irrepetible de identificación interna.

        Prefijo 'SP' + cadena aleatoria (no usa RUN ni el UUID del QR, por lo
        que es un identificador adicional del sistema).
        """
        while True:
            codigo = 'SP' + uuid.uuid4().hex[:10].upper()
            conn = get_db_connection()
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT COUNT(*) FROM alumnos WHERE codigo_estudiante = %s", (codigo,))
                if cur.fetchone()[0] == 0:
                    return codigo
            finally:
                cur.close()
                conn.close()

    @staticmethod
    def completar_perfil(usuario_id, curso_id, run, apoderado_nombre,
                         apoderado_email, apoderado_telefono):
        """Completa el perfil académico del estudiante (primer inicio de sesión).

        Crea el alumno si no existe o actualiza los datos. Guarda curso, RUN,
        apoderado y genera automáticamente el código único de estudiante si
        aún no tiene uno.
        """
        codigo = Alumno.generar_codigo_estudiante()
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT id, codigo_estudiante FROM alumnos WHERE usuario_id = %s",
                        (usuario_id,))
            row = cur.fetchone()
            run_norm = normalizar_run(run)
            if row:
                codigo_final = row['codigo_estudiante'] or codigo
                cur.execute(
                    """UPDATE alumnos
                       SET curso_id=%s, run=%s, codigo_estudiante=%s,
                           apoderado_nombre=%s, apoderado_email=%s, apoderado_telefono=%s
                       WHERE id=%s""",
                    (curso_id, run_norm or None, codigo_final,
                     apoderado_nombre, apoderado_email, apoderado_telefono, row['id']))
                conn.commit()
                return row['id']
            cur.execute(
                """INSERT INTO alumnos
                   (usuario_id, curso_id, run, codigo_estudiante, fecha_ingreso, activo,
                    apoderado_nombre, apoderado_email, apoderado_telefono)
                   VALUES (%s, %s, %s, %s, CURDATE(), 1, %s, %s, %s)""",
                (usuario_id, curso_id, run_norm or None, codigo,
                 apoderado_nombre, apoderado_email, apoderado_telefono))
            conn.commit()
            return cur.lastrowid
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def buscar_por_usuario_id(usuario_id):
        """Busca alumno por usuario_id con JOIN a usuario y curso para datos completos."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT a.*, u.nombre AS usuario_nombre, u.apellido AS usuario_apellido,
                          u.email AS usuario_email, u.username AS usuario_username,
                          c.nombre AS curso_nombre, c.nivel AS curso_nivel
                   FROM alumnos a
                   JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   WHERE a.usuario_id = %s""", (usuario_id,))
            row = cur.fetchone()
            if not row:
                return None
            alumno = Alumno(**{k: row[k] for k in
                           ('id', 'usuario_id', 'curso_id', 'run',
                            'apellido_paterno', 'apellido_materno',
                            'codigo_estudiante', 'fecha_ingreso', 'activo',
                            'apoderado_nombre', 'apoderado_email',
                            'apoderado_telefono', 'foto_base64', 'created_at')})
            # Campos extra del JOIN
            alumno.usuario_nombre = row.get('usuario_nombre')
            alumno.usuario_apellido = row.get('usuario_apellido')
            alumno.usuario_email = row.get('usuario_email')
            alumno.usuario_username = row.get('usuario_username')
            alumno.curso_nombre = row.get('curso_nombre')
            alumno.curso_nivel = row.get('curso_nivel')
            return alumno
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def buscar_por_id(alumno_id):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT a.*, u.nombre AS usuario_nombre, u.apellido AS usuario_apellido,
                          u.email AS usuario_email, u.username AS usuario_username,
                          c.nombre AS curso_nombre, c.nivel AS curso_nivel
                   FROM alumnos a
                   JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   WHERE a.id = %s""", (alumno_id,))
            row = cur.fetchone()
            if not row:
                return None
            alumno = Alumno(**{k: row[k] for k in
                           ('id', 'usuario_id', 'curso_id', 'run',
                            'apellido_paterno', 'apellido_materno',
                            'codigo_estudiante', 'fecha_ingreso', 'activo',
                            'apoderado_nombre', 'apoderado_email',
                            'apoderado_telefono', 'foto_base64', 'created_at')})
            alumno.usuario_nombre = row.get('usuario_nombre')
            alumno.usuario_apellido = row.get('usuario_apellido')
            alumno.usuario_email = row.get('usuario_email')
            alumno.usuario_username = row.get('usuario_username')
            alumno.curso_nombre = row.get('curso_nombre')
            alumno.curso_nivel = row.get('curso_nivel')
            return alumno
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def buscar_por_usuario_qr(contenido_qr):
        """Busca un alumno a partir del UUID contenido en su código QR."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT a.*, u.nombre AS usuario_nombre, u.apellido AS usuario_apellido,
                          u.email AS usuario_email, u.username AS usuario_username,
                          c.nombre AS curso_nombre, c.nivel AS curso_nivel
                   FROM codigos_qr cq
                   JOIN alumnos a ON a.usuario_id = cq.usuario_id
                   JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   WHERE cq.contenido = %s""", (contenido_qr,))
            row = cur.fetchone()
            if not row:
                return None
            alumno = Alumno(**{k: row[k] for k in
                           ('id', 'usuario_id', 'curso_id', 'run',
                            'apellido_paterno', 'apellido_materno',
                            'codigo_estudiante', 'fecha_ingreso', 'activo',
                            'apoderado_nombre', 'apoderado_email',
                            'apoderado_telefono', 'foto_base64', 'created_at')})
            alumno.usuario_nombre = row.get('usuario_nombre')
            alumno.usuario_apellido = row.get('usuario_apellido')
            alumno.usuario_email = row.get('usuario_email')
            alumno.usuario_username = row.get('usuario_username')
            alumno.curso_nombre = row.get('curso_nombre')
            alumno.curso_nivel = row.get('curso_nivel')
            return alumno
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_todos():
        """Lista alumnos con datos del usuario (cuenta) y del curso."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT a.*, u.nombre AS usuario_nombre, u.apellido AS usuario_apellido,
                          u.email AS usuario_email, u.username AS usuario_username,
                          c.nombre AS curso_nombre, c.nivel AS curso_nivel
                   FROM alumnos a
                   JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   ORDER BY c.nombre, u.apellido, u.nombre""")
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def buscar_consulta(termino, limite=25):
        """Búsqueda de alumnos por nombre, RUN o código de estudiante.

        Usada por Inspectoría para verificar identidad/estado sin escanear un
        QR (p. ej. alumno sin carné). Devuelve datos del alumno, curso y foto.
        """
        like = f"%{termino.strip()}%"
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT a.id AS alumno_id, a.run, a.codigo_estudiante, a.activo,
                          a.foto_base64, a.apoderado_nombre, a.apoderado_telefono,
                          a.apoderado_email,
                          u.nombre AS alumno_nombre, u.apellido AS alumno_apellido,
                          u.username AS usuario_username,
                          c.nombre AS curso_nombre, c.nivel AS curso_nivel
                   FROM alumnos a
                   JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   WHERE u.nombre LIKE %s OR u.apellido LIKE %s
                      OR a.run LIKE %s OR a.codigo_estudiante LIKE %s
                   ORDER BY u.apellido, u.nombre LIMIT %s""",
                (like, like, like, like, limite))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_todos():
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM alumnos")
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def actualizar(alumno_id, curso_id, run, apellido_paterno, apellido_materno,
                   codigo_estudiante, fecha_ingreso, activo,
                   apoderado_nombre, apoderado_email,
                   apoderado_telefono, foto_base64):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """UPDATE alumnos
                   SET curso_id=%s, run=%s, apellido_paterno=%s, apellido_materno=%s,
                       codigo_estudiante=%s, fecha_ingreso=%s, activo=%s,
                       apoderado_nombre=%s, apoderado_email=%s,
                       apoderado_telefono=%s, foto_base64=%s
                   WHERE id=%s""",
                (curso_id or None, run or None, apellido_paterno, apellido_materno,
                 codigo_estudiante, fecha_ingreso, activo,
                 apoderado_nombre, apoderado_email,
                 apoderado_telefono, foto_base64, alumno_id))
            conn.commit()
            return cur.rowcount > 0
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def eliminar(alumno_id):
        """Elimina el registro académico. NO borra la cuenta de usuario."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM alumnos WHERE id = %s", (alumno_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# BLOQUE
# ---------------------------------------------------------------------------
class Bloque:
    def __init__(self, id, dia_semana, tipo, nombre, hora_inicio, hora_fin, orden, activo=1, created_at=None):
        self.id = id
        self.dia_semana = dia_semana
        self.tipo = tipo
        self.nombre = nombre
        # mysql-connector devuelve columnas TIME como timedelta; normalizar a time
        self.hora_inicio = _normalizar_hora(hora_inicio)
        self.hora_fin = _normalizar_hora(hora_fin)
        self.orden = orden
        self.activo = activo
        self.created_at = created_at

    @staticmethod
    def bloque_actual(dia, hora):
        """Devuelve el bloque que corresponde a la hora dada (o específico por día)."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT * FROM bloques
                   WHERE activo = 1
                     AND (dia_semana = %s OR dia_semana IS NULL)
                     AND %s >= hora_inicio AND %s < hora_fin
                   ORDER BY orden LIMIT 1""",
                (dia, hora, hora))
            row = cur.fetchone()
            return Bloque(**row) if row else None
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_dia(dia):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT * FROM bloques
                   WHERE dia_semana = %s
                   ORDER BY orden""", (dia,))
            return [Bloque(**r) for r in cur.fetchall()]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def predecesor(dia, bloque):
        """Bloque del mismo día inmediatamente anterior (por orden), o None."""
        if not bloque:
            return None
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT * FROM bloques
                   WHERE activo = 1 AND dia_semana = %s AND orden < %s
                   ORDER BY orden DESC LIMIT 1""",
                (dia, bloque.orden))
            row = cur.fetchone()
            return Bloque(**row) if row else None
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def crear(dia_semana, tipo, nombre, hora_inicio, hora_fin, orden):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO bloques (dia_semana, tipo, nombre, hora_inicio, hora_fin, orden)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (dia_semana, tipo, nombre, hora_inicio, hora_fin, orden))
            conn.commit()
            return cur.lastrowid
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def eliminar(bloque_id):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM bloques WHERE id = %s", (bloque_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def actualizar(bloque_id, dia_semana, tipo, nombre, hora_inicio, hora_fin, orden, activo=1):
        """Actualiza un bloque horario existente."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """UPDATE bloques
                   SET dia_semana=%s, tipo=%s, nombre=%s, hora_inicio=%s,
                       hora_fin=%s, orden=%s, activo=%s
                   WHERE id=%s""",
                (dia_semana, tipo, nombre, hora_inicio, hora_fin, orden, activo, bloque_id))
            conn.commit()
            return cur.rowcount > 0
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# ASISTENCIA
# ---------------------------------------------------------------------------
class Asistencia:
    def __init__(self, id, alumno_id, bloque_id, fecha, hora, estado,
                 curso_id=None, minutos_retraso=0, inspector_id=None,
                 fuga_notificada=0, justificacion=None, created_at=None):
        self.id = id
        self.alumno_id = alumno_id
        self.curso_id = curso_id
        self.bloque_id = bloque_id
        self.fecha = fecha
        self.hora = hora
        self.estado = estado
        self.minutos_retraso = minutos_retraso
        self.inspector_id = inspector_id
        self.fuga_notificada = fuga_notificada
        self.justificacion = justificacion
        self.created_at = created_at

    @staticmethod
    def obtener_admite_escaneo(alumno_id, bloque_id, fecha):
        """True si el alumno puede escanear el bloque.

        Solo bloquea el escaneo cuando ya existe un registro PRESENTE para ese
        bloque/fecha (doble escaneo). Si el registro es PENDIENTE, POSIBLE_FUGA
        o AUSENTE (marcados automáticamente por el scheduler), el escaneo queda
        habilitado y PROMUEVE ese registro a PRESENTE.
        """
        if bloque_id is None:
            return True
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT estado FROM asistencias WHERE alumno_id=%s AND bloque_id=%s AND fecha=%s",
                (alumno_id, bloque_id, fecha))
            row = cur.fetchone()
            if row is None:
                return True
            return row[0] != 'PRESENTE'
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def crear_presente(alumno_id, bloque_id, fecha, hora, inspector_id, minutos_retraso=0, curso_id=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO asistencias
                   (alumno_id, curso_id, bloque_id, fecha, hora, estado, minutos_retraso, inspector_id)
                   VALUES (%s,%s,%s,%s,%s,'PRESENTE',%s,%s)
                   ON DUPLICATE KEY UPDATE
                     estado = 'PRESENTE',
                     hora = VALUES(hora),
                     minutos_retraso = VALUES(minutos_retraso),
                     inspector_id = VALUES(inspector_id),
                     curso_id = VALUES(curso_id)""",
                (alumno_id, curso_id, bloque_id, fecha, hora, minutos_retraso, inspector_id))
            conn.commit()
            return cur.lastrowid
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def crear_estado(alumno_id, bloque_id, fecha, estado, inspector_id=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO asistencias (alumno_id, bloque_id, fecha, estado, inspector_id)
                   VALUES (%s,%s,%s,%s,%s)""",
                (alumno_id, bloque_id, fecha, estado, inspector_id))
            conn.commit()
            return cur.lastrowid
        except mysql.connector.Error as err:
            conn.rollback()
            raise err
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def actualizar_estado(asistencia_id, estado):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE asistencias SET estado=%s WHERE id=%s", (estado, asistencia_id))
            conn.commit()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def marcar_fuga_notificada(alumno_id, bloque_id, fecha):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "UPDATE asistencias SET fuga_notificada=1 WHERE alumno_id=%s AND bloque_id=%s AND fecha=%s",
                (alumno_id, bloque_id, fecha))
            conn.commit()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def obtener(asistencia_id):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT * FROM asistencias WHERE id=%s", (asistencia_id,))
            row = cur.fetchone()
            return Asistencia(**row) if row else None
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def corregir_estado(asistencia_id, nuevo_estado, inspector_id):
        """Corrección manual de un registro de asistencia (solo estados válidos).

        Al cambiar a un estado distinto de AUSENTE se limpia la justificación
        asociada (una ausencia justificada deja de serlo si se corrige).
        """
        if nuevo_estado not in ('PRESENTE', 'AUSENTE', 'PENDIENTE', 'POSIBLE_FUGA'):
            raise ValueError("Estado no válido")
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """UPDATE asistencias
                   SET estado=%s, inspector_id=%s,
                       justificacion = IF(%s = 'AUSENTE', justificacion, NULL)
                   WHERE id=%s""",
                (nuevo_estado, inspector_id, nuevo_estado, asistencia_id))
            conn.commit()
            return cur.rowcount > 0
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def justificar(asistencia_id, justificacion, inspector_id):
        """Marca una ausencia como justificada.

        Fija el estado en AUSENTE (las estadísticas siguen contándola como
        ausencia) y guarda el motivo en la columna ``justificacion``.
        """
        motivo = (justificacion or '').strip()
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """UPDATE asistencias
                   SET estado='AUSENTE', justificacion=%s, inspector_id=%s
                   WHERE id=%s""",
                (motivo or None, inspector_id, asistencia_id))
            conn.commit()
            return cur.rowcount > 0
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def eliminar_registro(asistencia_id):
        """Elimina manualmente un registro de asistencia (corrección de datos)."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM asistencias WHERE id=%s", (asistencia_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def conteo_por_estado(fecha, estado):
        """Cuenta asistencias de un estado en una fecha (por bloque de ingreso)."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT COUNT(DISTINCT alumno_id) FROM asistencias
                   WHERE fecha=%s AND estado=%s""", (fecha, estado))
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def total_pendientes_ingreso(fecha):
        """Alumnos con QR que aún no tienen registro para el bloque de ingreso del día."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT COUNT(*) FROM alumnos a
                   WHERE a.usuario_id IN (SELECT usuario_id FROM codigos_qr)
                     AND NOT EXISTS (SELECT 1 FROM asistencias asi
                                     JOIN bloques b ON b.id = asi.bloque_id
                                     WHERE asi.alumno_id = a.id
                                       AND asi.fecha = %s
                                       AND b.tipo = 'ingreso')""",
                (fecha,))
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def total_pendientes_bloque(fecha, bloque_id):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT COUNT(*) FROM alumnos a
                   WHERE a.usuario_id IN (SELECT usuario_id FROM codigos_qr)
                     AND NOT EXISTS (SELECT 1 FROM asistencias asi
                                     WHERE asi.alumno_id = a.id
                                       AND asi.fecha = %s
                                       AND asi.bloque_id = %s)""",
                (fecha, bloque_id))
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def resumen_dia(fecha):
        """Resumen diario: presentes, ausentes, retrasos, pendientes, fugas."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT estado, COUNT(DISTINCT alumno_id) AS total
                   FROM asistencias WHERE fecha = %s GROUP BY estado""", (fecha,))
            data = {r['estado']: r['total'] for r in cur.fetchall()}
            cur.execute(
                """SELECT COUNT(DISTINCT alumno_id) AS total
                   FROM asistencias WHERE fecha = %s AND estado = 'PRESENTE'
                     AND minutos_retraso > 0""", (fecha,))
            retrasos = cur.fetchone()['total']
            return {
                'PRESENTE': data.get('PRESENTE', 0),
                'AUSENTE': data.get('AUSENTE', 0),
                'PENDIENTE': data.get('PENDIENTE', 0),
                'POSIBLE_FUGA': data.get('POSIBLE_FUGA', 0),
                'RETRASOS': retrasos,
            }
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def detalle_estado_dia(fecha, estado, solo_retrasados=False):
        """Alumnos (distintos) con un estado en una fecha, para las tarjetas del dashboard.

        Devuelve una fila por alumno con su curso, RUN, última hora y retraso,
        ordenados por curso y apellido. Si ``solo_retrasados`` es True solo se
        incluyen PRESENTE con ``minutos_retraso > 0``.
        """
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cond = "asi.estado = %s"
            params = [estado]
            if solo_retrasados:
                cond += " AND asi.minutos_retraso > 0"
            cur.execute(
                f"""SELECT a.id AS alumno_id,
                           u.nombre AS alumno_nombre, u.apellido AS alumno_apellido,
                           a.run AS alumno_run, a.codigo_estudiante,
                           c.nombre AS curso_nombre, c.nivel AS curso_nivel,
                           MAX(asi.hora) AS hora_ultimo,
                           MAX(asi.minutos_retraso) AS minutos_retraso,
                           MAX(asi.created_at) AS marcado_en,
                           TIMESTAMPDIFF(MINUTE, MAX(asi.created_at), NOW())
                               AS minutos_transcurridos
                    FROM asistencias asi
                    JOIN alumnos a ON a.id = asi.alumno_id
                    JOIN usuarios u ON u.id = a.usuario_id
                    LEFT JOIN cursos c ON c.id = a.curso_id
                    WHERE asi.fecha = %s AND {cond}
                    GROUP BY a.id, u.nombre, u.apellido, a.run, a.codigo_estudiante,
                             c.nombre, c.nivel
                    ORDER BY c.nombre, u.apellido, u.nombre""",
                tuple([fecha] + params))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def fugas_en_vivo(fecha, umbral_minutos=15):
        """Posibles fugas internas según la regla en vivo + fugas del scheduler.

        La regla en vivo SOLO aplica durante un bloque de clase (tipo 'bloque'):
        un alumno es 'posible fuga interna' cuando registró entrada al colegio
        (bloque 'ingreso' con PRESENTE), aún NO tiene ningún registro en el
        bloque de clase actual y han transcurrido ``umbral_minutos`` o más desde
        el INICIO del bloque de clase. Durante recreos, ingreso o fuera de
        horario la regla no genera fugas (evita falsos positivos).

        Se complementa con las fugas ya marcadas por el scheduler (estado
        POSIBLE_FUGA), sin duplicarlas.
        """
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            bloque = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())
            filas = []
            if bloque and bloque.tipo == 'bloque':
                hora_inicio = bloque.hora_inicio.strftime('%H:%M:%S')
                cur.execute(
                    """SELECT a.id AS alumno_id,
                              u.nombre AS alumno_nombre, u.apellido AS alumno_apellido,
                              a.run AS alumno_run, a.codigo_estudiante,
                              c.nombre AS curso_nombre, c.nivel AS curso_nivel,
                              b.nombre AS bloque_nombre, b.tipo AS bloque_tipo,
                              ing.hora AS hora_ingreso,
                              TIMESTAMPDIFF(MINUTE,
                                  CAST(CONCAT(%s, ' ', %s) AS DATETIME),
                                  NOW()) AS minutos_transcurridos,
                              'REGLA_EN_VIVO' AS origen
                       FROM asistencias ing
                       JOIN bloques b ON b.id = ing.bloque_id AND b.tipo = 'ingreso'
                       JOIN alumnos a ON a.id = ing.alumno_id
                       JOIN usuarios u ON u.id = a.usuario_id
                       LEFT JOIN cursos c ON c.id = a.curso_id
                       WHERE ing.fecha = %s AND ing.estado = 'PRESENTE'
                         AND NOT EXISTS (
                             SELECT 1 FROM asistencias asi2
                             WHERE asi2.alumno_id = a.id AND asi2.fecha = %s
                               AND asi2.bloque_id = %s)
                         AND TIMESTAMPDIFF(MINUTE,
                             CAST(CONCAT(%s, ' ', %s) AS DATETIME),
                             NOW()) >= %s
                       ORDER BY c.nombre, u.apellido, u.nombre""",
                    (fecha, hora_inicio, fecha, fecha, bloque.id,
                     fecha, hora_inicio, umbral_minutos))
                filas.extend(cur.fetchall())
            cur.execute(
                """SELECT a.id AS alumno_id,
                          u.nombre AS alumno_nombre, u.apellido AS alumno_apellido,
                          a.run AS alumno_run, a.codigo_estudiante,
                          c.nombre AS curso_nombre, c.nivel AS curso_nivel,
                          b2.nombre AS bloque_nombre, b2.tipo AS bloque_tipo,
                          asi.hora AS hora_ingreso,
                          TIMESTAMPDIFF(MINUTE,
                              CAST(CONCAT(asi.fecha, ' ',
                                  COALESCE(TIME(asi.created_at), '00:00:00')) AS DATETIME),
                              NOW()) AS minutos_transcurridos,
                          'SISTEMA' AS origen
                   FROM asistencias asi
                   LEFT JOIN bloques b2 ON b2.id = asi.bloque_id
                   JOIN alumnos a ON a.id = asi.alumno_id
                   JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   WHERE asi.fecha = %s AND asi.estado = 'POSIBLE_FUGA'
                   ORDER BY curso_nombre, alumno_apellido, alumno_nombre""",
                (fecha,))
            filas.extend(cur.fetchall())
            return filas
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def conteo_escaneos_hoy(fecha):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM asistencias WHERE fecha=%s", (fecha,))
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def ultima_asistencia_x_fecha(alumno_id):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT fecha FROM asistencias
                   WHERE alumno_id=%s AND estado='PRESENTE'
                   ORDER BY fecha DESC LIMIT 1""", (alumno_id,))
            row = cur.fetchone()
            return row[0] if row else None
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_presentes_totales(alumno_id):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT COUNT(*) FROM asistencias
                   WHERE alumno_id=%s AND estado='PRESENTE'""", (alumno_id,))
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_total_alumno(alumno_id):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT COUNT(*) FROM asistencias WHERE alumno_id=%s""", (alumno_id,))
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def porcentaje_asistencia(alumno_id):
        total = Asistencia.contar_total_alumno(alumno_id)
        if total == 0:
            return None
        presentes = Asistencia.contar_presentes_totales(alumno_id)
        return round((presentes / total) * 100)

    @staticmethod
    def listar_historial(offset=0, limite=25, fecha=None, estado=None, alumno_id=None):
        """Historial completo de escaneos con datos de alumno, curso, bloque e inspector."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            sql = """
                SELECT asi.id, asi.fecha, asi.hora, asi.estado, asi.minutos_retraso,
                       asi.bloque_id, asi.inspector_id, asi.fuga_notificada,
                       asi.justificacion,
                       a.id AS alumno_id, al.nombre AS alumno_nombre, al.apellido AS alumno_apellido,
                       a.run AS alumno_run, c.nombre AS curso_nombre, c.nivel AS curso_nivel,
                       b.nombre AS bloque_nombre, b.tipo AS bloque_tipo,
                       i.nombre AS inspector_nombre, i.apellido AS inspector_apellido
                FROM asistencias asi
                JOIN alumnos a ON a.id = asi.alumno_id
                JOIN usuarios al ON al.id = a.usuario_id
                LEFT JOIN cursos c ON c.id = a.curso_id
                LEFT JOIN bloques b ON b.id = asi.bloque_id
                LEFT JOIN usuarios i ON i.id = asi.inspector_id
                WHERE 1=1
            """
            params = []
            if fecha:
                sql += " AND asi.fecha = %s"
                params.append(fecha)
            if estado:
                sql += " AND asi.estado = %s"
                params.append(estado)
            if alumno_id:
                sql += " AND asi.alumno_id = %s"
                params.append(alumno_id)
            sql += " ORDER BY asi.fecha DESC, asi.hora DESC LIMIT %s OFFSET %s"
            params.extend([limite, offset])
            cur.execute(sql, tuple(params))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_historial(fecha=None, estado=None, alumno_id=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            sql = "SELECT COUNT(*) FROM asistencias asi WHERE 1=1"
            params = []
            if fecha:
                sql += " AND asi.fecha = %s"
                params.append(fecha)
            if estado:
                sql += " AND asi.estado = %s"
                params.append(estado)
            if alumno_id:
                sql += " AND asi.alumno_id = %s"
                params.append(alumno_id)
            cur.execute(sql, tuple(params))
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def hoja_curso(fecha, curso_id):
        """Hoja del día por curso: una fila por alumno con su estado del ingreso.

        Para cada alumno del curso muestra el estado del bloque de ingreso
        (PRESENTE/AUSENTE/PENDIENTE/POSIBLE_FUGA o NULL si aún no se procesa),
        la hora de ingreso, los minutos de retraso y cuántos bloques de clase
        tiene marcados como PRESENTE ese día.
        """
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT a.id AS alumno_id,
                          u.nombre AS alumno_nombre, u.apellido AS alumno_apellido,
                          a.run AS alumno_run, a.codigo_estudiante,
                          a.apoderado_nombre, a.apoderado_telefono, a.apoderado_email,
                          MAX(CASE WHEN b.tipo = 'ingreso' THEN asi.estado END) AS estado_ingreso,
                          MAX(CASE WHEN b.tipo = 'ingreso'
                                   THEN TIME_FORMAT(asi.hora, '%H:%i') END) AS hora_ingreso,
                          MAX(CASE WHEN b.tipo = 'ingreso'
                                   THEN asi.minutos_retraso END) AS retraso_ingreso,
                          MAX(CASE WHEN b.tipo = 'ingreso'
                                   THEN CASE WHEN asi.justificacion IS NOT NULL AND
                                                  asi.justificacion <> '' THEN 1 ELSE 0 END
                              END) AS ingreso_justificado,
                          COALESCE(SUM(CASE WHEN asi.estado = 'PRESENTE' AND b.tipo = 'bloque'
                                            THEN 1 ELSE 0 END), 0) AS bloques_presentes
                   FROM alumnos a
                   JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN asistencias asi ON asi.alumno_id = a.id AND asi.fecha = %s
                   LEFT JOIN bloques b ON b.id = asi.bloque_id
                   WHERE a.curso_id = %s
                   GROUP BY a.id, u.nombre, u.apellido, a.run, a.codigo_estudiante,
                            a.apoderado_nombre, a.apoderado_telefono, a.apoderado_email
                   ORDER BY u.apellido, u.nombre""",
                (fecha, curso_id))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def sin_registro_bloque(fecha, bloque_id, solo_ingresados_hoy=True):
        """Alumnos sin asistencia en un bloque dado (para marcar PENDIENTE tras recreos)."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            if solo_ingresados_hoy:
                # Solo quienes SÍ ingresaron hoy (no contabilizar ausentes del ingreso)
                cur.execute(
                    """SELECT a.id
                       FROM alumnos a
                       WHERE a.usuario_id IN (SELECT usuario_id FROM codigos_qr)
                         AND EXISTS (SELECT 1 FROM asistencias ing
                                     JOIN bloques ib ON ib.id = ing.bloque_id
                                     WHERE ing.alumno_id = a.id AND ing.fecha = %s
                                       AND ib.tipo = 'ingreso' AND ing.estado = 'PRESENTE')
                         AND NOT EXISTS (SELECT 1 FROM asistencias asi
                                         WHERE asi.alumno_id = a.id
                                           AND asi.fecha = %s AND asi.bloque_id = %s)""",
                    (fecha, fecha, bloque_id))
            else:
                cur.execute(
                    """SELECT a.id FROM alumnos a
                       WHERE a.usuario_id IN (SELECT usuario_id FROM codigos_qr)
                         AND NOT EXISTS (SELECT 1 FROM asistencias asi
                                         WHERE asi.alumno_id = a.id
                                           AND asi.fecha = %s AND asi.bloque_id = %s)""",
                    (fecha, bloque_id))
            return [r[0] for r in cur.fetchall()]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def asistencias_para_marcar_ausentes(fecha, bloque_ingreso_id):
        """Alumnos con QR sin ingreso registrado en el bloque de ingreso."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT a.id
                   FROM alumnos a
                   WHERE a.usuario_id IN (SELECT usuario_id FROM codigos_qr)
                     AND NOT EXISTS (SELECT 1 FROM asistencias asi
                                     WHERE asi.alumno_id = a.id
                                       AND asi.fecha = %s AND asi.bloque_id = %s)""",
                (fecha, bloque_ingreso_id))
            return [r[0] for r in cur.fetchall()]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def pendientes_para_fuga(fecha, bloque_id, minutos_tolerancia):
        """Asistencias PENDIENTE de un bloque que ya excedieron la tolerancia -> fuga."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT id, alumno_id FROM asistencias
                   WHERE fecha=%s AND bloque_id=%s AND estado='PENDIENTE'
                     AND MINUTE(TIMEDIFF(NOW(), created_at)) >= %s""",
                (fecha, bloque_id, minutos_tolerancia))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def detalle_ultima_fuga(alumno_id, fecha, bloque_id):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT b.nombre AS bloque_nombre, now() AS ahora
                   FROM bloques b WHERE b.id = %s""", (bloque_id,))
            return cur.fetchone()
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# NOTIFICACIÓN
# ---------------------------------------------------------------------------
class Notificacion:
    @staticmethod
    def crear(alumno_id, tipo, mensaje):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "INSERT INTO notificaciones (alumno_id, tipo, mensaje, fecha_hora) VALUES (%s,%s,%s,NOW())",
                (alumno_id, tipo, mensaje))
            conn.commit()
            return cur.lastrowid
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_no_leidas(limite=20):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT n.*, a.usuario_id, u.nombre AS alumno_nombre,
                          u.apellido AS alumno_apellido, c.nombre AS curso_nombre
                   FROM notificaciones n
                   LEFT JOIN alumnos a ON a.id = n.alumno_id
                   LEFT JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   ORDER BY n.fecha_hora DESC LIMIT %s""", (limite,))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar(limite=50, offset=0):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT n.*, a.usuario_id, u.nombre AS alumno_nombre,
                          u.apellido AS alumno_apellido, c.nombre AS curso_nombre
                   FROM notificaciones n
                   LEFT JOIN alumnos a ON a.id = n.alumno_id
                   LEFT JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   ORDER BY n.fecha_hora DESC LIMIT %s OFFSET %s""",
                (limite, offset))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_no_leidas():
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM notificaciones WHERE leida = 0")
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def marcar_leida(notificacion_id):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE notificaciones SET leida=1 WHERE id=%s", (notificacion_id,))
            conn.commit()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def marcar_todas_leidas():
        """Marca como leídas todas las notificaciones pendientes. Devuelve el total."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE notificaciones SET leida=1 WHERE leida=0")
            conn.commit()
            return cur.rowcount
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_hoy(tipo=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            sql = "SELECT COUNT(*) FROM notificaciones WHERE DATE(fecha_hora) = CURDATE()"
            params = ()
            if tipo:
                sql += " AND tipo = %s"
                params = (tipo,)
            cur.execute(sql, params)
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# CORREO ENVIADO (historial)
# ---------------------------------------------------------------------------
class CorreoEnviado:
    @staticmethod
    def registrar(alumno_id, tipo, destinatario, asunto, estado='ENVIADO', error=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO correos_enviados
                   (alumno_id, tipo, destinatario, asunto, estado, error, fecha_hora)
                   VALUES (%s,%s,%s,%s,%s,%s,NOW())""",
                (alumno_id, tipo, destinatario, asunto, estado, error))
            conn.commit()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_hoy():
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM correos_enviados WHERE DATE(fecha_hora)=CURDATE()")
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_hoy(limite=200, offset=0):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT ce.*, a.usuario_id, u.nombre AS alumno_nombre,
                          u.apellido AS alumno_apellido, c.nombre AS curso_nombre
                   FROM correos_enviados ce
                   LEFT JOIN alumnos a ON a.id = ce.alumno_id
                   LEFT JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   WHERE DATE(ce.fecha_hora) = CURDATE()
                   ORDER BY ce.fecha_hora DESC LIMIT %s OFFSET %s""",
                (limite, offset))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar(limite=50, offset=0):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT ce.*, a.usuario_id, u.nombre AS alumno_nombre,
                          u.apellido AS alumno_apellido
                   FROM correos_enviados ce
                   LEFT JOIN alumnos a ON a.id = ce.alumno_id
                   LEFT JOIN usuarios u ON u.id = a.usuario_id
                   ORDER BY ce.fecha_hora DESC LIMIT %s OFFSET %s""",
                (limite, offset))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def obtener(correo_id):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT * FROM correos_enviados WHERE id = %s", (correo_id,))
            return cur.fetchone()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def actualizar_resultado(correo_id, estado, error=None, asunto=None):
        """Actualiza un registro de correo existente (reintento en el mismo id)."""
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """UPDATE correos_enviados
                   SET estado=%s, error=%s, asunto=COALESCE(%s, asunto), fecha_hora=NOW()
                   WHERE id=%s""",
                (estado, error, asunto, correo_id))
            conn.commit()
            return cur.rowcount > 0
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# ESCANEO (auditoría de intentos)
# ---------------------------------------------------------------------------
class Escaneo:
    @staticmethod
    def registrar(contenido_qr, resultado, alumno_id, inspector_id, bloque_id, fecha_hora=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO escaneos
                   (contenido_qr, resultado, alumno_id, inspector_id, bloque_id, fecha_hora)
                   VALUES (%s,%s,%s,%s,%s,COALESCE(%s, NOW()))""",
                (contenido_qr, resultado, alumno_id, inspector_id, bloque_id, fecha_hora))
            conn.commit()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_hoy():
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM escaneos WHERE DATE(fecha_hora)=CURDATE()")
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar_fallidos_hoy():
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT COUNT(*) FROM escaneos WHERE DATE(fecha_hora)=CURDATE() AND resultado<>'VALIDO'")
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar_hoy(limite=200, offset=0):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT es.*, a.usuario_id,
                          u.nombre AS alumno_nombre, u.apellido AS alumno_apellido,
                          c.nombre AS curso_nombre,
                          i.nombre AS inspector_nombre, i.apellido AS inspector_apellido,
                          b.nombre AS bloque_nombre, b.tipo AS bloque_tipo
                   FROM escaneos es
                   LEFT JOIN alumnos a ON a.id = es.alumno_id
                   LEFT JOIN usuarios u ON u.id = a.usuario_id
                   LEFT JOIN cursos c ON c.id = a.curso_id
                   LEFT JOIN usuarios i ON i.id = es.inspector_id
                   LEFT JOIN bloques b ON b.id = es.bloque_id
                   WHERE DATE(es.fecha_hora) = CURDATE()
                   ORDER BY es.fecha_hora DESC LIMIT %s OFFSET %s""",
                (limite, offset))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar(limite=50, offset=0, resultado=None, fecha=None):
        """Historial general de escaneos (todos los días) con filtros."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            sql = """SELECT es.*, a.usuario_id,
                            u.nombre AS alumno_nombre, u.apellido AS alumno_apellido,
                            c.nombre AS curso_nombre,
                            i.nombre AS inspector_nombre, i.apellido AS inspector_apellido,
                            b.nombre AS bloque_nombre, b.tipo AS bloque_tipo
                     FROM escaneos es
                     LEFT JOIN alumnos a ON a.id = es.alumno_id
                     LEFT JOIN usuarios u ON u.id = a.usuario_id
                     LEFT JOIN cursos c ON c.id = a.curso_id
                     LEFT JOIN usuarios i ON i.id = es.inspector_id
                     LEFT JOIN bloques b ON b.id = es.bloque_id
                     WHERE 1=1"""
            params = []
            if resultado:
                sql += " AND es.resultado = %s"
                params.append(resultado)
            if fecha:
                sql += " AND DATE(es.fecha_hora) = %s"
                params.append(fecha)
            sql += " ORDER BY es.fecha_hora DESC LIMIT %s OFFSET %s"
            params.extend([limite, offset])
            cur.execute(sql, tuple(params))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar(resultado=None, fecha=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            sql = "SELECT COUNT(*) FROM escaneos WHERE 1=1"
            params = []
            if resultado:
                sql += " AND resultado = %s"
                params.append(resultado)
            if fecha:
                sql += " AND DATE(fecha_hora) = %s"
                params.append(fecha)
            cur.execute(sql, tuple(params))
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# AUDITORÍA (acciones administrativas)
# ---------------------------------------------------------------------------
class Auditoria:
    @staticmethod
    def registrar(usuario_id, accion, detalle=None, ip=None):
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "INSERT INTO auditoria (usuario_id, accion, detalle, ip, fecha_hora) VALUES (%s,%s,%s,%s,NOW())",
                (usuario_id, accion, detalle, ip))
            conn.commit()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def listar(limite=50, offset=0):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT au.*, u.nombre AS usuario_nombre, u.apellido AS usuario_apellido
                   FROM auditoria au
                   LEFT JOIN usuarios u ON u.id = au.usuario_id
                   ORDER BY au.fecha_hora DESC LIMIT %s OFFSET %s""",
                (limite, offset))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def contar():
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM auditoria")
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()


# ---------------------------------------------------------------------------
# ESTADÍSTICAS PARA GRÁFICOS DEL DASHBOARD
# ---------------------------------------------------------------------------
class Estadistica:
    @staticmethod
    def asistencia_diaria(dias=7):
        """Asistencia diaria (presentes) de los últimos N días."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT fecha, COUNT(DISTINCT alumno_id) as presentes
                   FROM asistencias WHERE estado='PRESENTE'
                     AND fecha >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
                   GROUP BY fecha ORDER BY fecha""", (dias - 1,))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def asistencia_por_curso(fecha):
        """Presentes agrupados por curso en una fecha (bloque de ingreso)."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT c.nombre, c.nivel, COUNT(DISTINCT asi.alumno_id) as presentes
                   FROM asistencias asi
                   JOIN alumnos a ON a.id = asi.alumno_id
                   JOIN cursos c ON c.id = a.curso_id
                   JOIN bloques b ON b.id = asi.bloque_id
                   WHERE asi.estado = 'PRESENTE' AND asi.fecha = %s AND b.tipo = 'ingreso'
                   GROUP BY c.id, c.nombre, c.nivel ORDER BY c.nombre""", (fecha,))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def asistencia_semanal(week_offset=0):
        """Promedio de presentes por día de la semana pasada (para comparación)."""
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT DAYOFWEEK(fecha) as dow, COUNT(DISTINCT alumno_id) as presentes
                   FROM asistencias
                   WHERE estado='PRESENTE'
                     AND YEARWEEK(fecha,1) = YEARWEEK(DATE_SUB(CURDATE(), INTERVAL %s WEEK),1)
                   GROUP BY dow""", (week_offset,))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def asistencia_mensual(month_offset=0):
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """SELECT CAST(DATE_FORMAT(fecha,'%%d') AS UNSIGNED) as dia,
                          COUNT(DISTINCT alumno_id) as presentes
                   FROM asistencias
                   WHERE estado='PRESENTE'
                     AND YEAR(fecha) = YEAR(DATE_SUB(CURDATE(), INTERVAL %s MONTH))
                     AND MONTH(fecha) = MONTH(DATE_SUB(CURDATE(), INTERVAL %s MONTH))
                   GROUP BY dia""", (month_offset, month_offset))
            return cur.fetchall()
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def presentes_ahora():
        """Alumnos con escaneo PRESENTE en el bloque actual de hoy."""
        bloque = Bloque.bloque_actual(dia_semana_hoy(), hora_actual())
        if not bloque:
            return 0
        return Asistencia.conteo_por_estado(hoy(), 'PRESENTE')

    @staticmethod
    def alumnos_activos():
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT COUNT(*) FROM alumnos a WHERE a.usuario_id IN (SELECT usuario_id FROM codigos_qr)")
            return cur.fetchone()[0]
        finally:
            cur.close()
            conn.close()