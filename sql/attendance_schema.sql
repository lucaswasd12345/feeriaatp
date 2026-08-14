-- ==========================================================================
-- SmartPass - Módulo "Control de Asistencia"
-- Esquema completo (tablas, rol inspector, índices, restricciones)
-- Ejecutar DESPUÉS de: sql/database.sql, sql/add_qr_table.sql,
--                      database/01_agregar_columna_rol.sql
-- ==========================================================================
USE auth_system;

-- --------------------------------------------------------------------------
-- AMPLIAR la columna rol de usuarios para incluir el rol 'inspector'
-- --------------------------------------------------------------------------
ALTER TABLE usuarios
    MODIFY COLUMN rol ENUM('administrador', 'usuario', 'inspector')
    NOT NULL DEFAULT 'usuario';

-- Columna activo (soft delete): requerida por auth/models.py (eliminar/reactivar).
SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'usuarios'
               AND COLUMN_NAME = 'activo');
SET @sql := IF(@col = 0,
    'ALTER TABLE usuarios ADD COLUMN activo TINYINT(1) NOT NULL DEFAULT 1 AFTER rol',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- CURSOS: catálogo de cursos / niveles
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cursos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    nivel VARCHAR(50) NOT NULL,
    activo TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_cursos_nombre UNIQUE (nombre)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'cursos'
               AND INDEX_NAME = 'idx_cursos_nivel');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_cursos_nivel ON cursos(nivel)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- ALUMNOS: identidad académica vinculada a la cuenta (usuario) que posee el QR
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alumnos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id INT NOT NULL,
    curso_id INT NULL,
    run VARCHAR(20) NULL,
    apoderado_nombre VARCHAR(100) NULL,
    apoderado_email VARCHAR(100) NULL,
    apoderado_telefono VARCHAR(30) NULL,
    foto_base64 LONGTEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_alumnos_usuario UNIQUE (usuario_id),
    CONSTRAINT uq_alumnos_run UNIQUE (run),
    CONSTRAINT fk_alumnos_usuario FOREIGN KEY (usuario_id)
        REFERENCES usuarios(id) ON DELETE CASCADE,
    CONSTRAINT fk_alumnos_curso FOREIGN KEY (curso_id)
        REFERENCES cursos(id) ON DELETE SET NULL,
    CONSTRAINT chk_alumno_run CHECK (run IS NULL OR run <> '')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
               AND INDEX_NAME = 'idx_alumnos_curso');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_alumnos_curso ON alumnos(curso_id)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- BLOQUES: calendario horario por día de la semana (0 = lunes ... 6 = domingo)
--          NULL en dia_semana = aplica a todos los días
--          tipo: 'ingreso' | 'bloque' | 'recreo' | 'salida'
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bloques (
    id INT AUTO_INCREMENT PRIMARY KEY,
    dia_semana TINYINT NULL,
    tipo ENUM('ingreso','bloque','recreo','salida') NOT NULL DEFAULT 'bloque',
    nombre VARCHAR(100) NOT NULL,
    hora_inicio TIME NOT NULL,
    hora_fin TIME NOT NULL,
    orden SMALLINT NOT NULL DEFAULT 0,
    activo TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_bloques_dia_tipo_orden UNIQUE (dia_semana, tipo, orden)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bloques'
               AND INDEX_NAME = 'idx_bloques_dia');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_bloques_dia ON bloques(dia_semana, orden)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- ASISTENCIAS: registro por alumno - bloque - fecha (core del módulo)
-- estado: PRESENTE | AUSENTE | PENDIENTE | POSIBLE_FUGA
-- Restricción UNIQUE (alumno, bloque, fecha) -> impide doble escaneo por bloque
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS asistencias (
    id INT AUTO_INCREMENT PRIMARY KEY,
    alumno_id INT NOT NULL,
    bloque_id INT NULL,
    fecha DATE NOT NULL,
    hora TIME NULL,
    estado ENUM('PRESENTE','AUSENTE','PENDIENTE','POSIBLE_FUGA') NOT NULL DEFAULT 'PENDIENTE',
    minutos_retraso INT NULL DEFAULT 0,
    inspector_id INT NULL,
    fuga_notificada TINYINT(1) NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_asistencia_alumno_bloque UNIQUE (alumno_id, bloque_id, fecha),
    CONSTRAINT fk_asist_alumno FOREIGN KEY (alumno_id)
        REFERENCES alumnos(id) ON DELETE CASCADE,
    CONSTRAINT fk_asist_bloque FOREIGN KEY (bloque_id)
        REFERENCES bloques(id) ON DELETE SET NULL,
    CONSTRAINT fk_asist_inspector FOREIGN KEY (inspector_id)
        REFERENCES usuarios(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
               AND INDEX_NAME = 'idx_asist_fecha');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_asist_fecha ON asistencias(fecha)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
               AND INDEX_NAME = 'idx_asist_estado_fecha');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_asist_estado_fecha ON asistencias(estado, fecha)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
               AND INDEX_NAME = 'idx_asist_alumno');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_asist_alumno ON asistencias(alumno_id)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- ESCANEOS: auditoría de TODOS los intentos de escaneo (válidos e inválidos)
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS escaneos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    contenido_qr VARCHAR(255) NULL,
    resultado ENUM('VALIDO','DUPLICADO','INEXISTENTE','INVALIDO') NOT NULL DEFAULT 'INVALIDO',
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

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'escaneos'
               AND INDEX_NAME = 'idx_escaneos_fecha');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_escaneos_fecha ON escaneos(fecha_hora)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'escaneos'
               AND INDEX_NAME = 'idx_escaneos_resultado');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_escaneos_resultado ON escaneos(resultado)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- NOTIFICACIONES: alertas inmediatas para Inspectoría
-- --------------------------------------------------------------------------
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

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'notificaciones'
               AND INDEX_NAME = 'idx_notif_leida');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_notif_leida ON notificaciones(leida, fecha_hora)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- CORREOS_ENVIADOS: historial de notificaciones por correo a apoderados
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS correos_enviados (
    id INT AUTO_INCREMENT PRIMARY KEY,
    alumno_id INT NULL,
    tipo ENUM('AUSENCIA','POSIBLE_FUGA') NOT NULL,
    destinatario VARCHAR(150) NOT NULL,
    asunto VARCHAR(200) NULL,
    estado ENUM('ENVIADO','ERROR') NOT NULL DEFAULT 'ENVIADO',
    error TEXT NULL,
    fecha_hora DATETIME NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_correo_alumno FOREIGN KEY (alumno_id)
        REFERENCES alumnos(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'correos_enviados'
               AND INDEX_NAME = 'idx_correos_fecha');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_correos_fecha ON correos_enviados(fecha_hora)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'correos_enviados'
               AND INDEX_NAME = 'idx_correos_alumno');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_correos_alumno ON correos_enviados(alumno_id)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- AUDITORIA: registra acciones administrativas
-- --------------------------------------------------------------------------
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

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'auditoria'
               AND INDEX_NAME = 'idx_audit_fecha');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_audit_fecha ON auditoria(fecha_hora)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'auditoria'
               AND INDEX_NAME = 'idx_audit_usuario');
SET @sql := IF(@idx = 0, 'CREATE INDEX idx_audit_usuario ON auditoria(usuario_id)', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- CONFIGURACION: ajustes del sistema (SMTP, límites, plantillas)
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS configuracion (
    clave VARCHAR(100) PRIMARY KEY,
    valor TEXT NULL,
    descripcion VARCHAR(255) NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;