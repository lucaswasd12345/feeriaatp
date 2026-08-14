-- ==========================================================================
-- SmartPass - SCRIPT COMPLETO DE INSTALACIÓN (una sola ejecución)
-- ==========================================================================
-- Crea la base de datos auth_system, TODAS las tablas que el código Python
-- utiliza (auth/models.py, attendance/models.py, scheduler.py, email_service.py)
-- con TODAS sus columnas, índices y datos semilla (admin, cursos, bloques,
-- configuración).
--
-- Fuente de las tablas/columnas: rastreo de los .py del proyecto. Esquema
-- optimizado (ver sql/12_optimizacion_bd.sql para el detalle y el porqué de
-- cada cambio frente a versiones anteriores: sin cursos.nombre_curso
-- duplicada, codigos_qr.contenido VARCHAR+UNIQUE, sin índice redundante en
-- asistencias, con CHECK constraints de integridad).
-- Diseñado para INSTALACIÓN NUEVA (base vacía o inexistente). Si la base ya
-- existe con las mismas tablas, los CREATE TABLE/INSERT se omiten sin error;
-- los CREATE INDEX sí fallarían por nombre duplicado (para una base
-- existente, aplicar en orden los scripts de sql/ y database/, terminando
-- con sql/12_optimizacion_bd.sql).
--
-- Requisito: usuario MySQL con permisos de CREATE DATABASE.
-- Ejecutar:  mysql -u root -p < sql/setup_completo.sql
-- ==========================================================================

-- --------------------------------------------------------------------------
-- 0. BASE DE DATOS
-- --------------------------------------------------------------------------
CREATE DATABASE IF NOT EXISTS auth_system
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE auth_system;

-- ==========================================================================
-- 1. TABLA usuarios
-- Usada por: auth/models.py (Usuario) y todos los módulos (FK).
-- Columnas: id, nombre, apellido, email, username, password_hash, rol, activo, created_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS usuarios (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(50) NOT NULL,
    apellido VARCHAR(50) NOT NULL,
    email VARCHAR(100) NOT NULL,
    username VARCHAR(50) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    rol ENUM('administrador', 'usuario', 'inspector') NOT NULL DEFAULT 'usuario',
    activo TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_email UNIQUE (email),
    CONSTRAINT uq_username UNIQUE (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_usuarios_rol ON usuarios(rol);
CREATE INDEX idx_usuarios_nombre_apellido ON usuarios(nombre, apellido);

-- ==========================================================================
-- 2. TABLA codigos_qr
-- Usada por: auth/models.py (CodigoQR), attendance/routes.py (buscar_por_contenido).
-- Columnas: id, usuario_id, nombre, contenido, imagen_base64, created_at
-- contenido es VARCHAR(255) UNIQUE (siempre un UUID de 36 caracteres):
-- CodigoQR.buscar_por_contenido() ya asume que es único (usa LIMIT 1); antes
-- solo tenía un índice de prefijo no-único sobre un TEXT.
-- ==========================================================================
CREATE TABLE IF NOT EXISTS codigos_qr (
    id INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id INT NOT NULL,
    nombre VARCHAR(100) NOT NULL,
    contenido VARCHAR(255) NOT NULL,
    imagen_base64 LONGTEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_codigos_qr_usuario UNIQUE (usuario_id),
    CONSTRAINT uq_codigos_qr_contenido UNIQUE (contenido),
    CONSTRAINT fk_codigos_qr_usuario FOREIGN KEY (usuario_id)
        REFERENCES usuarios(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ==========================================================================
-- 3. TABLA cursos
-- Usada por: attendance/models.py (Curso).
-- Columnas: id, nombre, nivel, paralelo, activo, created_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS cursos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    nivel VARCHAR(50) NOT NULL,
    paralelo VARCHAR(10) NULL,
    activo TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_cursos_nombre UNIQUE (nombre)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_cursos_nivel ON cursos(nivel);

-- ==========================================================================
-- 4. TABLA alumnos
-- Usada por: attendance/models.py (Alumno).
-- Columnas: id, usuario_id, curso_id, run, apellido_paterno, apellido_materno,
--           codigo_estudiante, fecha_ingreso, activo, apoderado_nombre,
--           apoderado_email, apoderado_telefono, foto_base64, created_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS alumnos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id INT NOT NULL,
    curso_id INT NOT NULL,
    run VARCHAR(20) NULL,
    apellido_paterno VARCHAR(50) NULL,
    apellido_materno VARCHAR(50) NULL,
    codigo_estudiante VARCHAR(20) NULL,
    fecha_ingreso DATE NULL,
    activo TINYINT(1) NOT NULL DEFAULT 1,
    apoderado_nombre VARCHAR(100) NULL,
    apoderado_email VARCHAR(100) NULL,
    apoderado_telefono VARCHAR(30) NULL,
    foto_base64 LONGTEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_alumnos_usuario UNIQUE (usuario_id),
    CONSTRAINT uq_alumnos_run UNIQUE (run),
    CONSTRAINT uq_alumnos_codigo_estudiante UNIQUE (codigo_estudiante),
    CONSTRAINT fk_alumnos_usuario FOREIGN KEY (usuario_id)
        REFERENCES usuarios(id) ON DELETE CASCADE,
    CONSTRAINT fk_alumnos_curso FOREIGN KEY (curso_id)
        REFERENCES cursos(id) ON DELETE RESTRICT,
    CONSTRAINT chk_alumno_run CHECK (run IS NULL OR run <> '')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_alumnos_curso ON alumnos(curso_id);
CREATE INDEX idx_alumnos_activo ON alumnos(activo);

-- ==========================================================================
-- 5. TABLA bloques
-- Usada por: attendance/models.py (Bloque), scheduler.py.
-- dia_semana: 0=lunes ... 6=domingo (NULL = todos los días).
-- tipo: 'ingreso' | 'bloque' | 'recreo' | 'salida'.
-- Columnas: id, dia_semana, tipo, nombre, hora_inicio, hora_fin, orden, activo, created_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS bloques (
    id INT AUTO_INCREMENT PRIMARY KEY,
    dia_semana TINYINT NULL,
    tipo ENUM('ingreso', 'bloque', 'recreo', 'salida') NOT NULL DEFAULT 'bloque',
    nombre VARCHAR(100) NOT NULL,
    hora_inicio TIME NOT NULL,
    hora_fin TIME NOT NULL,
    orden SMALLINT NOT NULL DEFAULT 0,
    activo TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_bloques_dia_tipo_orden UNIQUE (dia_semana, tipo, orden),
    CONSTRAINT chk_bloque_dia_semana CHECK (dia_semana IS NULL OR dia_semana BETWEEN 0 AND 6),
    CONSTRAINT chk_bloque_horas CHECK (hora_fin > hora_inicio)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_bloques_dia ON bloques(dia_semana, orden);

-- ==========================================================================
-- 6. TABLA asistencias
-- Usada por: attendance/models.py (Asistencia), scheduler.py.
-- estado: PRESENTE | AUSENTE | PENDIENTE | POSIBLE_FUGA.
-- UNIQUE(alumno_id, bloque_id, fecha) -> impide doble escaneo por bloque/día.
-- Columnas: id, alumno_id, curso_id, bloque_id, fecha, hora, estado,
--           minutos_retraso, inspector_id, fuga_notificada, justificacion,
--           created_at
-- curso_id es una denormalización intencional (no un duplicado a limpiar):
-- conserva el curso del alumno AL MOMENTO del registro, aunque después
-- cambie de curso (ver sql/06_coherencia_cursos_bloques.sql).
-- No hay índice separado sobre alumno_id: uq_asistencia_alumno_bloque
-- (alumno_id, bloque_id, fecha) ya cubre búsquedas por alumno_id solo
-- (prefijo izquierdo del índice compuesto).
-- ==========================================================================
CREATE TABLE IF NOT EXISTS asistencias (
    id INT AUTO_INCREMENT PRIMARY KEY,
    alumno_id INT NOT NULL,
    curso_id INT NULL,
    bloque_id INT NULL,
    fecha DATE NOT NULL,
    hora TIME NULL,
    estado ENUM('PRESENTE', 'AUSENTE', 'PENDIENTE', 'POSIBLE_FUGA')
        NOT NULL DEFAULT 'PENDIENTE',
    minutos_retraso INT NULL DEFAULT 0,
    inspector_id INT NULL,
    fuga_notificada TINYINT(1) NOT NULL DEFAULT 0,
    justificacion TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_asistencia_alumno_bloque UNIQUE (alumno_id, bloque_id, fecha),
    CONSTRAINT fk_asist_alumno FOREIGN KEY (alumno_id)
        REFERENCES alumnos(id) ON DELETE CASCADE,
    CONSTRAINT fk_asist_curso FOREIGN KEY (curso_id)
        REFERENCES cursos(id) ON DELETE RESTRICT,
    CONSTRAINT fk_asist_bloque FOREIGN KEY (bloque_id)
        REFERENCES bloques(id) ON DELETE SET NULL,
    CONSTRAINT fk_asist_inspector FOREIGN KEY (inspector_id)
        REFERENCES usuarios(id) ON DELETE SET NULL,
    CONSTRAINT chk_asist_retraso CHECK (minutos_retraso IS NULL OR minutos_retraso >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_asist_fecha ON asistencias(fecha);
CREATE INDEX idx_asist_estado_fecha ON asistencias(estado, fecha);
CREATE INDEX idx_asist_curso ON asistencias(curso_id);

-- ==========================================================================
-- 7. TABLA escaneos (auditoría de TODOS los intentos de lectura de QR)
-- Usada por: attendance/models.py (Escaneo), attendance/routes.py.
-- resultado: VALIDO | DUPLICADO | INEXISTENTE | INVALIDO.
-- Columnas: id, contenido_qr, resultado, alumno_id, inspector_id,
--           bloque_id, fecha_hora, created_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS escaneos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    contenido_qr VARCHAR(255) NULL,
    resultado ENUM('VALIDO', 'DUPLICADO', 'INEXISTENTE', 'INVALIDO')
        NOT NULL DEFAULT 'INVALIDO',
    alumno_id INT NULL,
    inspector_id INT NULL,
    bloque_id INT NULL,
    fecha_hora DATETIME NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_escaneo_alumno FOREIGN KEY (alumno_id)
        REFERENCES alumnos(id) ON DELETE SET NULL,
    CONSTRAINT fk_escaneo_inspector FOREIGN KEY (inspector_id)
        REFERENCES usuarios(id) ON DELETE SET NULL,
    CONSTRAINT fk_escaneo_bloque FOREIGN KEY (bloque_id)
        REFERENCES bloques(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_escaneos_fecha ON escaneos(fecha_hora);
CREATE INDEX idx_escaneos_resultado ON escaneos(resultado);

-- ==========================================================================
-- 8. TABLA notificaciones (alertas en vivo para Inspectoría)
-- Usada por: attendance/models.py (Notificacion), scheduler.py.
-- Columnas: id, alumno_id, tipo, mensaje, leida, fecha_hora, created_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS notificaciones (
    id INT AUTO_INCREMENT PRIMARY KEY,
    alumno_id INT NULL,
    tipo VARCHAR(50) NOT NULL DEFAULT 'POSIBLE_FUGA_INTERNA',
    mensaje TEXT NOT NULL,
    leida TINYINT(1) NOT NULL DEFAULT 0,
    fecha_hora DATETIME NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_notif_alumno FOREIGN KEY (alumno_id)
        REFERENCES alumnos(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_notif_leida ON notificaciones(leida, fecha_hora);

-- ==========================================================================
-- 9. TABLA correos_enviados (historial de notificaciones por correo)
-- Usada por: attendance/models.py (CorreoEnviado), email_service.py.
-- tipo: AUSENCIA | POSIBLE_FUGA.  estado: ENVIADO | ERROR.
-- Columnas: id, alumno_id, tipo, destinatario, asunto, estado, error,
--           fecha_hora, created_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS correos_enviados (
    id INT AUTO_INCREMENT PRIMARY KEY,
    alumno_id INT NULL,
    tipo ENUM('AUSENCIA', 'POSIBLE_FUGA') NOT NULL,
    destinatario VARCHAR(150) NOT NULL,
    asunto VARCHAR(200) NULL,
    estado ENUM('ENVIADO', 'ERROR') NOT NULL DEFAULT 'ENVIADO',
    error TEXT NULL,
    fecha_hora DATETIME NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_correo_alumno FOREIGN KEY (alumno_id)
        REFERENCES alumnos(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_correos_fecha ON correos_enviados(fecha_hora);
CREATE INDEX idx_correos_alumno ON correos_enviados(alumno_id);

-- ==========================================================================
-- 10. TABLA auditoria (acciones administrativas)
-- Usada por: attendance/models.py (Auditoria), admin/attendance_routes.py.
-- Columnas: id, usuario_id, accion, detalle, ip, fecha_hora, created_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS auditoria (
    id INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id INT NULL,
    accion VARCHAR(100) NOT NULL,
    detalle TEXT NULL,
    ip VARCHAR(45) NULL,
    fecha_hora DATETIME NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_audit_usuario FOREIGN KEY (usuario_id)
        REFERENCES usuarios(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_audit_fecha ON auditoria(fecha_hora);
CREATE INDEX idx_audit_usuario ON auditoria(usuario_id);

-- ==========================================================================
-- 11. TABLA configuracion (clave/valor: SMTP, límites, plantillas)
-- Usada por: attendance/models.py (Configuracion), email_service.py.
-- Columnas: clave, valor, descripcion, updated_at
-- ==========================================================================
CREATE TABLE IF NOT EXISTS configuracion (
    clave VARCHAR(100) PRIMARY KEY,
    valor TEXT NULL,
    descripcion VARCHAR(255) NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ==========================================================================
-- 12. DATOS SEMILLA
-- ==========================================================================

-- 12.1 Usuario administrador por defecto (evita duplicados).
--      Email: admin@smartpass.com | Username: admin | Contraseña: Admin123!
INSERT INTO usuarios (nombre, apellido, email, username, password_hash, rol)
VALUES ('Admin', 'Sistema', 'admin@smartpass.com', 'admin',
        'scrypt:32768:8:1$ric3RZjqlztlicS8$72d99b36cbdb4af72c430bc56e3ffdd77b5d87cdc6d3771e5d45b385e70df9b3f07f5d47166434585cdf12b671265d537fa61da739d732c3c1799faac16470c5',
        'administrador')
ON DUPLICATE KEY UPDATE
    password_hash = 'scrypt:32768:8:1$ric3RZjqlztlicS8$72d99b36cbdb4af72c430bc56e3ffdd77b5d87cdc6d3771e5d45b385e70df9b3f07f5d47166434585cdf12b671265d537fa61da739d732c3c1799faac16470c5',
    rol = 'administrador';

-- 12.2 Los 18 cursos oficiales del colegio (7° Básico a 4° Medio, paralelos A/B/C).
INSERT IGNORE INTO cursos (nombre, nivel, paralelo, activo) VALUES
    ('7° Básico A',  '7° Básico',  'A', 1),
    ('7° Básico B',  '7° Básico',  'B', 1),
    ('7° Básico C',  '7° Básico',  'C', 1),
    ('8° Básico A',  '8° Básico',  'A', 1),
    ('8° Básico B',  '8° Básico',  'B', 1),
    ('8° Básico C',  '8° Básico',  'C', 1),
    ('1° Medio A',   '1° Medio',   'A', 1),
    ('1° Medio B',   '1° Medio',   'B', 1),
    ('1° Medio C',   '1° Medio',   'C', 1),
    ('2° Medio A',   '2° Medio',   'A', 1),
    ('2° Medio B',   '2° Medio',   'B', 1),
    ('2° Medio C',   '2° Medio',   'C', 1),
    ('3° Medio A',   '3° Medio',   'A', 1),
    ('3° Medio B',   '3° Medio',   'B', 1),
    ('3° Medio C',   '3° Medio',   'C', 1),
    ('4° Medio A',   '4° Medio',   'A', 1),
    ('4° Medio B',   '4° Medio',   'B', 1),
    ('4° Medio C',   '4° Medio',   'C', 1);

-- 12.3 Bloques horarios de la jornada (lunes a viernes, dia_semana 0-4).
--      Jornada: Ingreso 08:00-08:30, Bloque 08:30-09:50, Recreo, Bloque,
--      Recreo, Bloque 11:50-13:00, Salida. Mismo horario que attendance_seed.sql.
INSERT IGNORE INTO bloques (dia_semana, tipo, nombre, hora_inicio, hora_fin, orden) VALUES
    (0, 'ingreso', 'Ingreso',        '08:00:00', '08:30:00', 1),
    (0, 'bloque',  'Primer bloque',  '08:30:00', '09:50:00', 2),
    (0, 'recreo',  'Recreo',         '09:50:00', '10:10:00', 3),
    (0, 'bloque',  'Segundo bloque', '10:10:00', '11:30:00', 4),
    (0, 'recreo',  'Recreo',         '11:30:00', '11:50:00', 5),
    (0, 'bloque',  'Tercer bloque',  '11:50:00', '13:00:00', 6),
    (0, 'salida',  'Salida',         '13:00:00', '13:30:00', 7),
    (1, 'ingreso', 'Ingreso',        '08:00:00', '08:30:00', 1),
    (1, 'bloque',  'Primer bloque',  '08:30:00', '09:50:00', 2),
    (1, 'recreo',  'Recreo',         '09:50:00', '10:10:00', 3),
    (1, 'bloque',  'Segundo bloque', '10:10:00', '11:30:00', 4),
    (1, 'recreo',  'Recreo',         '11:30:00', '11:50:00', 5),
    (1, 'bloque',  'Tercer bloque',  '11:50:00', '13:00:00', 6),
    (1, 'salida',  'Salida',         '13:00:00', '13:30:00', 7),
    (2, 'ingreso', 'Ingreso',        '08:00:00', '08:30:00', 1),
    (2, 'bloque',  'Primer bloque',  '08:30:00', '09:50:00', 2),
    (2, 'recreo',  'Recreo',         '09:50:00', '10:10:00', 3),
    (2, 'bloque',  'Segundo bloque', '10:10:00', '11:30:00', 4),
    (2, 'recreo',  'Recreo',         '11:30:00', '11:50:00', 5),
    (2, 'bloque',  'Tercer bloque',  '11:50:00', '13:00:00', 6),
    (2, 'salida',  'Salida',         '13:00:00', '13:30:00', 7),
    (3, 'ingreso', 'Ingreso',        '08:00:00', '08:30:00', 1),
    (3, 'bloque',  'Primer bloque',  '08:30:00', '09:50:00', 2),
    (3, 'recreo',  'Recreo',         '09:50:00', '10:10:00', 3),
    (3, 'bloque',  'Segundo bloque', '10:10:00', '11:30:00', 4),
    (3, 'recreo',  'Recreo',         '11:30:00', '11:50:00', 5),
    (3, 'bloque',  'Tercer bloque',  '11:50:00', '13:00:00', 6),
    (3, 'salida',  'Salida',         '13:00:00', '13:30:00', 7),
    (4, 'ingreso', 'Ingreso',        '08:00:00', '08:30:00', 1),
    (4, 'bloque',  'Primer bloque',  '08:30:00', '09:50:00', 2),
    (4, 'recreo',  'Recreo',         '09:50:00', '10:10:00', 3),
    (4, 'bloque',  'Segundo bloque', '10:10:00', '11:30:00', 4),
    (4, 'recreo',  'Recreo',         '11:30:00', '11:50:00', 5),
    (4, 'bloque',  'Tercer bloque',  '11:50:00', '13:00:00', 6),
    (4, 'salida',  'Salida',         '13:00:00', '13:30:00', 7);

-- 12.4 Configuración inicial del módulo de asistencia.
INSERT IGNORE INTO configuracion (clave, valor, descripcion) VALUES
    ('hora_limite_ingreso', '08:30', 'Hora límite para registrar ingreso (formato HH:MM)'),
    ('duracion_bloque', '90', 'Duración de cada bloque en minutos'),
    ('duracion_recreo', '20', 'Duración de los recreos en minutos'),
    ('tiempo_maximo_ingreso_clases', '10', 'Minutos de tolerancia tras el recreo antes de PENDIENTE'),
    ('minutos_umbral_fuga_interna', '15', 'Umbral en minutos para considerar posible fuga interna'),
    ('umbral_riesgo_asistencia', '85', '% de asistencia mínimo, bajo el cual un alumno aparece en Riesgo de repitencia'),
    ('notificaciones_activas', '1', 'Activar (1) o desactivar (0) el envío de correos'),
    ('smtp_host', '', 'Servidor SMTP'),
    ('smtp_port', '587', 'Puerto SMTP'),
    ('smtp_user', '', 'Usuario SMTP'),
    ('smtp_password', '', 'Contraseña SMTP'),
    ('smtp_from', 'no-reply@smartpass.cl', 'Remitente de correos'),
    ('plantilla_correo_ausencia', 'Estimado/a {apoderado}, informamos que el estudiante {alumno} del curso {curso} aún no registra ingreso al establecimiento. Por favor confirme si existe alguna situación que justifique su ausencia.', 'Plantilla correo de ausencia'),
    ('plantilla_correo_fuga', 'Estimado/a {apoderado}, informamos que el estudiante {alumno} del curso {curso} no ingresó a la sala después del recreo ({bloque}, {hora}). Solicitamos verificar la situación.', 'Plantilla correo por posible fuga interna');

-- ==========================================================================
-- 13. VERIFICACIÓN FINAL
-- ==========================================================================
SELECT 'usuarios' AS tabla, COUNT(*) AS registros FROM usuarios
UNION ALL SELECT 'codigos_qr', COUNT(*) FROM codigos_qr
UNION ALL SELECT 'cursos', COUNT(*) FROM cursos
UNION ALL SELECT 'alumnos', COUNT(*) FROM alumnos
UNION ALL SELECT 'bloques', COUNT(*) FROM bloques
UNION ALL SELECT 'asistencias', COUNT(*) FROM asistencias
UNION ALL SELECT 'escaneos', COUNT(*) FROM escaneos
UNION ALL SELECT 'notificaciones', COUNT(*) FROM notificaciones
UNION ALL SELECT 'correos_enviados', COUNT(*) FROM correos_enviados
UNION ALL SELECT 'auditoria', COUNT(*) FROM auditoria
UNION ALL SELECT 'configuracion', COUNT(*) FROM configuracion;