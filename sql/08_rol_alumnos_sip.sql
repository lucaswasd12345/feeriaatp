-- ==========================================================================
-- SmartPass - Corregir rol de cuentas @alumnos.sip.cl
-- Todos los usuarios cuyo correo termina en @alumnos.sip.cl deben quedar
-- con rol 'usuario' (estudiante). Idempotente: se puede ejecutar varias veces.
-- ==========================================================================
USE auth_system;

UPDATE usuarios
SET rol = 'usuario'
WHERE email LIKE '%@alumnos.sip.cl';

-- Verificación
SELECT id, username, email, rol FROM usuarios
WHERE email LIKE '%@alumnos.sip.cl' ORDER BY id;