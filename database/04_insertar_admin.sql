USE auth_system;

-- Insertar un usuario administrador
-- Contraseña por defecto: Admin123!
-- Después del primer inicio de sesión, cambia la contraseña.
INSERT INTO usuarios (nombre, apellido, email, username, password_hash, rol)
VALUES ('Admin', 'Sistema', 'admin@smartpass.com', 'admin',
        'scrypt:32768:8:1$ric3RZjqlztlicS8$72d99b36cbdb4af72c430bc56e3ffdd77b5d87cdc6d3771e5d45b385e70df9b3f07f5d47166434585cdf12b671265d537fa61da739d732c3c1799faac16470c5',
        'administrador')
ON DUPLICATE KEY UPDATE
    password_hash = 'scrypt:32768:8:1$ric3RZjqlztlicS8$72d99b36cbdb4af72c430bc56e3ffdd77b5d87cdc6d3771e5d45b385e70df9b3f07f5d47166434585cdf12b671265d537fa61da739d732c3c1799faac16470c5',
    rol = 'administrador';

-- Verificar
SELECT id, nombre, apellido, email, username, rol FROM usuarios WHERE email = 'admin@smartpass.com';
