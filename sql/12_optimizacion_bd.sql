-- ==========================================================================
-- SmartPass - 12: Optimización de base de datos
-- ==========================================================================
-- Script idempotente (se puede ejecutar varias veces sin error, igual que
-- el resto de sql/ y database/). Basado en una auditoría del esquema real
-- (SHOW CREATE TABLE) contra el uso efectivo en el código Python. Aplica:
--
--   1. Elimina cursos.nombre_curso: columna 100% duplicada de cursos.nombre
--      (el código siempre escribe el mismo valor en ambas; verificado en
--      los datos reales: 0 filas con valores distintos). Antes de borrarla
--      se preserva cualquier valor divergente por seguridad.
--   2. codigos_qr.contenido: TEXT -> VARCHAR(255) + UNIQUE real. El
--      contenido siempre es un UUID (36 caracteres); TEXT solo permitía un
--      índice de PREFIJO (100 caracteres) no-único, cuando el código ya
--      asume que el contenido es único (CodigoQR.buscar_por_contenido usa
--      LIMIT 1). VARCHAR(255) permite un UNIQUE real y un índice completo
--      en vez de un prefijo.
--   3. Elimina asistencias.idx_asist_alumno: índice 100% redundante, ya
--      cubierto por el prefijo izquierdo de uq_asistencia_alumno_bloque
--      (alumno_id, bloque_id, fecha) - cualquier búsqueda por alumno_id
--      solo ya puede usar ese índice compuesto. Elimina overhead de
--      escritura y espacio sin ninguna pérdida de rendimiento en lecturas.
--   4. Agrega CHECK constraints de defensa en profundidad (dia_semana,
--      coherencia de horas, minutos_retraso no negativo). Ya se validan en
--      Python; esto es una segunda barrera a nivel de BD. Verificado: todos
--      los datos existentes ya cumplen estas condiciones.
--
-- NO incluye (evaluado y descartado a propósito):
--   - asistencias.curso_id: parece redundante con alumnos.curso_id, pero es
--     una denormalización intencional (ver sql/06_coherencia_cursos_bloques.sql,
--     sección 4: "el historial registra el curso [de ese momento]"), pensada
--     para conservar el curso en el que estaba el alumno AL MOMENTO del
--     registro aunque después cambie de curso. Borrarla perdería esa
--     capacidad de reporte histórico a futuro.
--
-- Requiere MySQL 8.0.16+ / MariaDB 10.2+ (soporte de CHECK constraints;
-- el resto de scripts del proyecto ya asumen esta versión mínima).
-- Ejecutar:  mysql -u root -p auth_system < sql/12_optimizacion_bd.sql
-- ==========================================================================

USE auth_system;

-- --------------------------------------------------------------------------
-- 1. cursos: eliminar columna duplicada nombre_curso
-- --------------------------------------------------------------------------
SET @col_existe := (SELECT COUNT(*) FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'cursos'
                       AND COLUMN_NAME = 'nombre_curso');

-- Salvaguarda: si alguna fila tuviera nombre_curso distinto de nombre (no
-- debería ocurrir nunca con el código actual), se copia a nombre antes de
-- perder la columna, para no perder información silenciosamente.
SET @sql := IF(@col_existe > 0,
    'UPDATE cursos SET nombre = nombre_curso
     WHERE nombre_curso IS NOT NULL AND nombre_curso <> nombre AND nombre_curso <> ''''',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @sql := IF(@col_existe > 0, 'ALTER TABLE cursos DROP COLUMN nombre_curso', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 2. codigos_qr.contenido: TEXT -> VARCHAR(255) + UNIQUE real
-- --------------------------------------------------------------------------
-- Si algún valor existente superara 255 caracteres este ALTER fallaría sin
-- aplicar nada (MySQL valida antes de truncar); con contenido siempre UUID
-- (36 caracteres) no debería ocurrir.
ALTER TABLE codigos_qr MODIFY COLUMN contenido VARCHAR(255) NOT NULL;

SET @idx_prefijo := (SELECT COUNT(*) FROM information_schema.STATISTICS
                      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'codigos_qr'
                        AND INDEX_NAME = 'idx_codigos_qr_contenido');
SET @sql := IF(@idx_prefijo > 0, 'ALTER TABLE codigos_qr DROP INDEX idx_codigos_qr_contenido', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @idx_unique := (SELECT COUNT(*) FROM information_schema.STATISTICS
                     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'codigos_qr'
                       AND INDEX_NAME = 'uq_codigos_qr_contenido');
SET @sql := IF(@idx_unique = 0,
    'ALTER TABLE codigos_qr ADD CONSTRAINT uq_codigos_qr_contenido UNIQUE (contenido)',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 3. asistencias: eliminar índice redundante idx_asist_alumno
-- --------------------------------------------------------------------------
SET @idx := (SELECT COUNT(*) FROM information_schema.STATISTICS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
               AND INDEX_NAME = 'idx_asist_alumno');
SET @sql := IF(@idx > 0, 'ALTER TABLE asistencias DROP INDEX idx_asist_alumno', 'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 4. Integridad: CHECK constraints de defensa en profundidad
-- --------------------------------------------------------------------------
SET @chk := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bloques'
               AND CONSTRAINT_NAME = 'chk_bloque_dia_semana');
SET @sql := IF(@chk = 0,
    'ALTER TABLE bloques ADD CONSTRAINT chk_bloque_dia_semana CHECK (dia_semana IS NULL OR dia_semana BETWEEN 0 AND 6)',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @chk := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bloques'
               AND CONSTRAINT_NAME = 'chk_bloque_horas');
SET @sql := IF(@chk = 0,
    'ALTER TABLE bloques ADD CONSTRAINT chk_bloque_horas CHECK (hora_fin > hora_inicio)',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @chk := (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
             WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'asistencias'
               AND CONSTRAINT_NAME = 'chk_asist_retraso');
SET @sql := IF(@chk = 0,
    'ALTER TABLE asistencias ADD CONSTRAINT chk_asist_retraso CHECK (minutos_retraso IS NULL OR minutos_retraso >= 0)',
    'DO 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- --------------------------------------------------------------------------
-- 5. Verificación final (todas las filas deben mostrar el resultado esperado)
-- --------------------------------------------------------------------------
SELECT 'cursos.nombre_curso eliminada (0 = OK)' AS verificacion,
       (SELECT COUNT(*) FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='cursos'
          AND COLUMN_NAME='nombre_curso') AS resultado
UNION ALL
SELECT 'codigos_qr.contenido es UNIQUE (1 = OK)',
       (SELECT COUNT(*) FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='codigos_qr'
          AND INDEX_NAME='uq_codigos_qr_contenido')
UNION ALL
SELECT 'idx_asist_alumno eliminado (0 = OK)',
       (SELECT COUNT(*) FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='asistencias'
          AND INDEX_NAME='idx_asist_alumno')
UNION ALL
SELECT 'CHECK constraints nuevas (3 = OK)',
       (SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
        WHERE TABLE_SCHEMA=DATABASE()
          AND CONSTRAINT_NAME IN ('chk_bloque_dia_semana','chk_bloque_horas','chk_asist_retraso'));
