-- ==========================================================================
-- SmartPass - 11_justificacion_ausencias.sql
-- Justificación de ausencias en el historial de asistencia.
--
-- Agrega la columna `justificacion` a la tabla `asistencias` (TEXT NULL):
--   - NULL              -> ausencia NO justificada
--   - texto no vacío    -> ausencia justificada con el motivo indicado
--
-- El estado se mantiene AUSENTE (no se altera el ENUM ni las estadísticas);
-- la justificación es un dato adicional del registro.
--
-- IDEMPOTENTE y SEGURO: puede ejecutarse varias veces sin errores ni
-- pérdida de datos. No toca otras tablas ni columnas.
-- Requisito: MySQL 8.0+ (usa PREPARE/EXECUTE para condicionar el ALTER).
-- ==========================================================================
USE auth_system;

SET @col := (SELECT COUNT(*) FROM information_schema.COLUMNS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
               AND COLUMN_NAME = 'justificacion');

SET @sql := IF(@col = 0,
    'ALTER TABLE asistencias ADD COLUMN justificacion TEXT NULL AFTER fuga_notificada',
    'SELECT ''asistencias.justificacion ya existe; no se modifica nada'' AS msg');

PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- Verificación
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
  AND COLUMN_NAME = 'justificacion';
