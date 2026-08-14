-- ==========================================================================
-- SmartPass - Script funcional de la tabla CURSOS
-- Crea la tabla `cursos` (con todas sus columnas) y carga los 18 cursos
-- oficiales. Es idempotente: se puede ejecutar varias veces sin errores.
-- ==========================================================================
USE auth_system;

-- --------------------------------------------------------------------------
-- 1. Crear la tabla si no existe (con todas las columnas del proyecto)
--    - id           : PK autogenerada
--    - nombre       : nombre corto del curso (p. ej. '3° Medio B'). Se
--                    mantiene como sinónimo de nombre_curso por
--                    compatibilidad con consultas existentes.
--    - nivel        : nivel del curso (p. ej. '7° Básico', '1° Medio')
--    - paralelo     : letra del paralelo (A, B, C...)
--    - nombre_curso : nombre presentable completo del curso
--    - activo       : 1 = visible/usado, 0 = inactivo
--    - created_at   : fecha de creación
-- --------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cursos (
    id INT NOT NULL AUTO_INCREMENT,
    nombre VARCHAR(100) COLLATE utf8mb4_unicode_ci NOT NULL,
    nivel VARCHAR(50) COLLATE utf8mb4_unicode_ci NOT NULL,
    paralelo VARCHAR(10) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
    nombre_curso VARCHAR(100) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
    activo TINYINT(1) NOT NULL DEFAULT '1',
    created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_cursos_nombre (nombre),
    KEY idx_cursos_nivel (nivel)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- --------------------------------------------------------------------------
-- 2. Compatibilidad: si la tabla ya existía sin las columnas nuevas,
--    se agregan (solo si faltan).
-- --------------------------------------------------------------------------
SET @col_paralelo := (SELECT COUNT(*) FROM information_schema.COLUMNS
                      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'cursos'
                        AND COLUMN_NAME = 'paralelo');
SET @sql_paralelo := IF(@col_paralelo = 0,
    'ALTER TABLE cursos ADD COLUMN paralelo VARCHAR(10) NULL AFTER nivel',
    'DO 1');
PREPARE stmt FROM @sql_paralelo; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col_nombre_curso := (SELECT COUNT(*) FROM information_schema.COLUMNS
                          WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'cursos'
                            AND COLUMN_NAME = 'nombre_curso');
SET @sql_nombre_curso := IF(@col_nombre_curso = 0,
    'ALTER TABLE cursos ADD COLUMN nombre_curso VARCHAR(100) NULL AFTER paralelo',
    'DO 1');
PREPARE stmt FROM @sql_nombre_curso; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 3. Cargar los 18 cursos oficiales (ignora duplicados por UNIQUE `nombre`)
-- --------------------------------------------------------------------------
INSERT IGNORE INTO cursos (nombre, nivel, paralelo, nombre_curso, activo) VALUES
    ('7° Básico A',  '7° Básico',  'A', '7° Básico A',  1),
    ('7° Básico B',  '7° Básico',  'B', '7° Básico B',  1),
    ('7° Básico C',  '7° Básico',  'C', '7° Básico C',  1),
    ('8° Básico A',  '8° Básico',  'A', '8° Básico A',  1),
    ('8° Básico B',  '8° Básico',  'B', '8° Básico B',  1),
    ('8° Básico C',  '8° Básico',  'C', '8° Básico C',  1),
    ('1° Medio A',   '1° Medio',   'A', '1° Medio A',   1),
    ('1° Medio B',   '1° Medio',   'B', '1° Medio B',   1),
    ('1° Medio C',   '1° Medio',   'C', '1° Medio C',   1),
    ('2° Medio A',   '2° Medio',   'A', '2° Medio A',   1),
    ('2° Medio B',   '2° Medio',   'B', '2° Medio B',   1),
    ('2° Medio C',   '2° Medio',   'C', '2° Medio C',   1),
    ('3° Medio A',   '3° Medio',   'A', '3° Medio A',   1),
    ('3° Medio B',   '3° Medio',   'B', '3° Medio B',   1),
    ('3° Medio C',   '3° Medio',   'C', '3° Medio C',   1),
    ('4° Medio A',   '4° Medio',   'A', '4° Medio A',   1),
    ('4° Medio B',   '4° Medio',   'B', '4° Medio B',   1),
    ('4° Medio C',   '4° Medio',   'C', '4° Medio C',   1);

-- --------------------------------------------------------------------------
-- 4. Verificación: cantidad de cursos cargados
-- --------------------------------------------------------------------------
SELECT id, nivel, paralelo, nombre_curso, activo FROM cursos ORDER BY nivel, paralelo;
