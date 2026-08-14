-- ==========================================================================
-- SmartPass - Extensión de tabla alumnos para ficha completa
-- Ejecutar DESPUÉS de: sql/attendance_schema.sql
-- Idempotente: puede ejecutarse varias veces sin errores.
-- ==========================================================================
USE auth_system;

-- --------------------------------------------------------------------------
-- 1. NUEVAS COLUMNAS EN ALUMNOS (se agregan solo si faltan)
-- --------------------------------------------------------------------------
SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
               AND COLUMN_NAME = 'apellido_paterno');
SET @sql := IF(@col = 0,
    'ALTER TABLE alumnos ADD COLUMN apellido_paterno VARCHAR(50) NULL AFTER run',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
               AND COLUMN_NAME = 'apellido_materno');
SET @sql := IF(@col = 0,
    'ALTER TABLE alumnos ADD COLUMN apellido_materno VARCHAR(50) NULL AFTER apellido_paterno',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
               AND COLUMN_NAME = 'codigo_estudiante');
SET @sql := IF(@col = 0,
    'ALTER TABLE alumnos ADD COLUMN codigo_estudiante VARCHAR(20) NULL AFTER apellido_materno',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
               AND COLUMN_NAME = 'fecha_ingreso');
SET @sql := IF(@col = 0,
    'ALTER TABLE alumnos ADD COLUMN fecha_ingreso DATE NULL AFTER codigo_estudiante',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
               AND COLUMN_NAME = 'activo');
SET @sql := IF(@col = 0,
    'ALTER TABLE alumnos ADD COLUMN activo TINYINT(1) NOT NULL DEFAULT 1 AFTER fecha_ingreso',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 2. Índice único para código de estudiante (solo si no existe)
-- --------------------------------------------------------------------------
SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
               AND INDEX_NAME = 'uq_alumnos_codigo_estudiante');
SET @sql := IF(@idx = 0,
    'ALTER TABLE alumnos ADD CONSTRAINT uq_alumnos_codigo_estudiante UNIQUE (codigo_estudiante)',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 3. Índice para consultas por estado activo (solo si no existe)
-- --------------------------------------------------------------------------
SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
               AND INDEX_NAME = 'idx_alumnos_activo');
SET @sql := IF(@idx = 0,
    'CREATE INDEX idx_alumnos_activo ON alumnos(activo)',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 4. ACTUALIZAR REGISTROS EXISTENTES: separar apellido en paterno/materno
--    (heurística simple: primera palabra = paterno, resto = materno)
-- --------------------------------------------------------------------------
UPDATE alumnos a
JOIN usuarios u ON u.id = a.usuario_id
SET a.apellido_paterno = TRIM(SUBSTRING_INDEX(u.apellido, ' ', 1)),
    a.apellido_materno = TRIM(
        CASE
            WHEN INSTR(u.apellido, ' ') > 0
            THEN SUBSTRING(u.apellido, INSTR(u.apellido, ' ') + 1)
            ELSE ''
        END
    ),
    a.codigo_estudiante = CONCAT('EST', LPAD(a.id, 6, '0')),
    a.fecha_ingreso = DATE(a.created_at)
WHERE a.apellido_paterno IS NULL;

-- --------------------------------------------------------------------------
-- 5. VERIFICACIÓN
-- --------------------------------------------------------------------------
SELECT
    a.id,
    u.nombre,
    u.apellido AS apellido_usuario,
    a.apellido_paterno,
    a.apellido_materno,
    a.codigo_estudiante,
    a.fecha_ingreso,
    a.activo
FROM alumnos a
JOIN usuarios u ON u.id = a.usuario_id;
