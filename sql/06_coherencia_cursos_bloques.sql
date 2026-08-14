-- ==========================================================================
-- SmartPass - Migración: Estructura coherente de cursos, alumnados y bloques
-- Ejecutar DESPUÉS de: sql/database.sql, sql/add_qr_table.sql,
--                      sql/attendance_schema.sql, sql/05_alumnos_extendido.sql
-- Idempotente: puede ejecutarse varias veces sin errores.
-- ==========================================================================
USE auth_system;

-- --------------------------------------------------------------------------
-- 1. CURSOS: estructura (id, nivel, paralelo, nombre_curso, activo)
--    Se conserva la columna `nombre` para compatibilidad con consultas
--    existentes (se mantiene idéntica a nombre_curso).
-- --------------------------------------------------------------------------
SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'cursos'
               AND COLUMN_NAME = 'paralelo');
SET @sql := IF(@col = 0,
    'ALTER TABLE cursos ADD COLUMN paralelo VARCHAR(10) NULL AFTER nivel',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'cursos'
               AND COLUMN_NAME = 'nombre_curso');
SET @sql := IF(@col = 0,
    'ALTER TABLE cursos ADD COLUMN nombre_curso VARCHAR(100) NULL AFTER paralelo',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- Cargar/actualizar los 18 cursos oficiales (INSERT IGNORE: idempotente,
-- no se borra nada para no romper la FK alumnos.curso_id -> cursos.id).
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
-- 2. ALUMNO -> CURSO OBLIGATORIO (FK no nula)
-- --------------------------------------------------------------------------
SET @fk := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
              AND CONSTRAINT_NAME = 'fk_alumnos_curso');
SET @sql := IF(@fk > 0, 'ALTER TABLE alumnos DROP FOREIGN KEY fk_alumnos_curso', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

ALTER TABLE alumnos MODIFY COLUMN curso_id INT NOT NULL;

SET @fk := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alumnos'
              AND CONSTRAINT_NAME = 'fk_alumnos_curso');
SET @sql := IF(@fk = 0,
    'ALTER TABLE alumnos ADD CONSTRAINT fk_alumnos_curso FOREIGN KEY (curso_id) REFERENCES cursos(id) ON DELETE RESTRICT',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 3. BLOQUES HORARIOS (tabla `bloques`, equivale a bloques_horarios)
--    Horario canónico (Lun-Vie, dia_semana 0-4): Ingreso 08:00-08:30,
--    Bloque 08:30-09:50, Recreo 09:50-10:10, Bloque 10:10-11:30, Recreo
--    11:30-11:50, Bloque 11:50-13:00, Salida 13:00-13:30. Idéntico a
--    attendance_seed.sql y setup_completo.sql.
-- La estructura permite agregar más bloques (se usa dia_semana + orden).
-- INSERT IGNORE: idempotente, no borra bloques existentes.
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

-- --------------------------------------------------------------------------
-- 4. ASISTENCIAS: agregar curso_id (historial registra el curso)
-- --------------------------------------------------------------------------
SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
               AND COLUMN_NAME = 'curso_id');
SET @sql := IF(@col = 0,
    'ALTER TABLE asistencias ADD COLUMN curso_id INT NULL AFTER alumno_id',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @fk := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
              AND CONSTRAINT_NAME = 'fk_asist_curso');
SET @sql := IF(@fk = 0,
    'ALTER TABLE asistencias ADD CONSTRAINT fk_asist_curso FOREIGN KEY (curso_id) REFERENCES cursos(id) ON DELETE RESTRICT',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
               AND INDEX_NAME = 'idx_asist_curso');
SET @sql := IF(@idx = 0,
    'CREATE INDEX idx_asist_curso ON asistencias(curso_id)',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
