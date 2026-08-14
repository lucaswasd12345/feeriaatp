USE auth_system;

-- Convertir un usuario existente en administrador mediante su email
-- Reemplaza 'admin@ejemplo.com' con el email real del usuario que será admin
UPDATE usuarios
SET rol = 'administrador'
WHERE email = 'admin@ejemplo.com';

-- Convertir un usuario existente en administrador mediante su username
-- Reemplaza 'admin' con el username real
UPDATE usuarios
SET rol = 'administrador'
WHERE username = 'admin';

-- Verificar los cambios
SELECT id, nombre, apellido, email, username, rol FROM usuarios ORDER BY id;
