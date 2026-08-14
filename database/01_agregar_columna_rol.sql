USE auth_system;

ALTER TABLE usuarios
ADD COLUMN rol ENUM('administrador', 'usuario') NOT NULL DEFAULT 'usuario'
AFTER password_hash;
