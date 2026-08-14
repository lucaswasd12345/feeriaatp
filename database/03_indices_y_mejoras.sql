USE auth_system;

-- Procedimiento para eliminar un índice solo si existe (compatible MySQL 5.7+)
DELIMITER $$
DROP PROCEDURE IF EXISTS sp_drop_index_if_exists$$
CREATE PROCEDURE sp_drop_index_if_exists(p_table VARCHAR(64), p_index VARCHAR(64))
BEGIN
    SET @index_exists = 0;
    SELECT COUNT(*) INTO @index_exists
    FROM information_schema.statistics
    WHERE table_schema = DATABASE() AND table_name = p_table AND index_name = p_index;
    IF @index_exists > 0 THEN
        SET @s = CONCAT('DROP INDEX ', p_index, ' ON ', p_table);
        PREPARE stmt FROM @s;
        EXECUTE stmt;
        DEALLOCATE PREPARE stmt;
    END IF;
END$$
DELIMITER ;

CALL sp_drop_index_if_exists('usuarios', 'idx_usuarios_rol');
CALL sp_drop_index_if_exists('usuarios', 'idx_usuarios_nombre_apellido');
CALL sp_drop_index_if_exists('codigos_qr', 'idx_codigos_qr_contenido');

DROP PROCEDURE IF EXISTS sp_drop_index_if_exists;

-- Índice para búsquedas rápidas por rol
CREATE INDEX idx_usuarios_rol ON usuarios(rol);

-- Índice compuesto para búsquedas administrativas (nombre y apellido)
CREATE INDEX idx_usuarios_nombre_apellido ON usuarios(nombre, apellido);

-- Índice en la tabla codigos_qr para búsquedas eficientes por contenido (UUID)
-- Se usa prefix de 100 chars porque contenido es de tipo TEXT
CREATE INDEX idx_codigos_qr_contenido ON codigos_qr(contenido(100));

-- Verificar los índices creados
SHOW INDEX FROM usuarios;
SHOW INDEX FROM codigos_qr;
