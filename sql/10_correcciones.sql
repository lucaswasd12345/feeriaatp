-- ==========================================================================
-- 10_correcciones.sql
-- Correcciones aplicables a bases existentes (idempotentes, seguras de re-ejecutar).
-- Requiere MySQL 8.0+.
-- ==========================================================================

-- --------------------------------------------------------------------------
-- 1. Columna usuarios.activo (soft delete)
--    Requerida por auth/models.py, auth/routes.py y attendance/routes.py.
-- --------------------------------------------------------------------------
SET @col_exists := (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'usuarios'
      AND COLUMN_NAME = 'activo'
);
SET @sql := IF(@col_exists = 0,
    'ALTER TABLE usuarios ADD COLUMN activo TINYINT(1) NOT NULL DEFAULT 1 AFTER rol',
    'SELECT ''usuarios.activo ya existe'' AS msg');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 2. Corregir el hash del administrador por defecto (password: Admin123!)
-- --------------------------------------------------------------------------
UPDATE usuarios
   SET password_hash = 'scrypt:32768:8:1$ric3RZjqlztlicS8$72d99b36cbdb4af72c430bc56e3ffdd77b5d87cdc6d3771e5d45b385e70df9b3f07f5d47166434585cdf12b671265d537fa61da739d732c3c1799faac16470c5'
 WHERE username = 'admin'
   AND rol = 'administrador';

-- --------------------------------------------------------------------------
-- 3. UNIQUE (dia_semana, tipo, orden) en bloques + horario canónico (Lun-Vie)
--    ADVERTENCIA: reemplaza los bloques existentes. Solo es seguro mientras
--    la tabla asistencias esté vacía (no rompe referencias).
-- --------------------------------------------------------------------------
-- 3.1 Eliminar duplicados previos que impedirían crear el índice único.
DELETE b1 FROM bloques b1
JOIN bloques b2
  ON b1.dia_semana = b2.dia_semana
 AND b1.tipo = b2.tipo
 AND b1.orden = b2.orden
 AND b1.id > b2.id;

-- 3.2 Crear el índice único solo si no existe.
SET @idx_exists := (
    SELECT COUNT(*) FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'bloques'
      AND INDEX_NAME = 'uq_bloques_dia_tipo_orden'
);
SET @sql := IF(@idx_exists = 0,
    'ALTER TABLE bloques ADD CONSTRAINT uq_bloques_dia_tipo_orden UNIQUE (dia_semana, tipo, orden)',
    'SELECT ''uq_bloques_dia_tipo_orden ya existe'' AS msg');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- 3.3 Cargar el horario canónico (idéntico a attendance_seed.sql / setup_completo.sql).
DELETE FROM bloques;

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