-- ==========================================================================
-- SmartPass - Módulo "Control de Asistencia"
-- Datos semilla: cursos de ejemplo, bloques horarios y configuración inicial
-- ==========================================================================
USE auth_system;

-- --------------------------------------------------------------------------
-- CURSOS DE EJEMPLO (nivel = ciclo)
-- --------------------------------------------------------------------------
INSERT INTO cursos (nombre, nivel) VALUES
    ('1° A', 'Básica'),
    ('1° B', 'Básica'),
    ('2° A', 'Básica'),
    ('3° A', 'Media') ON DUPLICATE KEY UPDATE nombre = nombre;

-- --------------------------------------------------------------------------
-- BLOQUES HORARIOS por día de la semana (0 = lunes ... 4 = viernes)
-- Ejemplo de jornada: Ingreso, Bloque 1, Recreo, Bloque 2, Recreo, Bloque 3, Salida
-- Idempotente: INSERT IGNORE gracias a la UNIQUE (dia_semana, tipo, orden)
-- definida en attendance_schema.sql.
-- --------------------------------------------------------------------------
INSERT IGNORE INTO bloques (dia_semana, tipo, nombre, hora_inicio, hora_fin, orden) VALUES
    (0, 'ingreso', 'Ingreso',            '08:00:00', '08:30:00', 1),
    (0, 'bloque',  'Primer bloque',      '08:30:00', '09:50:00', 2),
    (0, 'recreo',  'Recreo',             '09:50:00', '10:10:00', 3),
    (0, 'bloque',  'Segundo bloque',     '10:10:00', '11:30:00', 4),
    (0, 'recreo',  'Recreo',             '11:30:00', '11:50:00', 5),
    (0, 'bloque',  'Tercer bloque',      '11:50:00', '13:00:00', 6),
    (0, 'salida',  'Salida',             '13:00:00', '13:30:00', 7),

    (1, 'ingreso', 'Ingreso',            '08:00:00', '08:30:00', 1),
    (1, 'bloque',  'Primer bloque',      '08:30:00', '09:50:00', 2),
    (1, 'recreo',  'Recreo',             '09:50:00', '10:10:00', 3),
    (1, 'bloque',  'Segundo bloque',     '10:10:00', '11:30:00', 4),
    (1, 'recreo',  'Recreo',             '11:30:00', '11:50:00', 5),
    (1, 'bloque',  'Tercer bloque',      '11:50:00', '13:00:00', 6),
    (1, 'salida',  'Salida',             '13:00:00', '13:30:00', 7),

    (2, 'ingreso', 'Ingreso',            '08:00:00', '08:30:00', 1),
    (2, 'bloque',  'Primer bloque',      '08:30:00', '09:50:00', 2),
    (2, 'recreo',  'Recreo',             '09:50:00', '10:10:00', 3),
    (2, 'bloque',  'Segundo bloque',     '10:10:00', '11:30:00', 4),
    (2, 'recreo',  'Recreo',             '11:30:00', '11:50:00', 5),
    (2, 'bloque',  'Tercer bloque',      '11:50:00', '13:00:00', 6),
    (2, 'salida',  'Salida',             '13:00:00', '13:30:00', 7),

    (3, 'ingreso', 'Ingreso',            '08:00:00', '08:30:00', 1),
    (3, 'bloque',  'Primer bloque',      '08:30:00', '09:50:00', 2),
    (3, 'recreo',  'Recreo',             '09:50:00', '10:10:00', 3),
    (3, 'bloque',  'Segundo bloque',     '10:10:00', '11:30:00', 4),
    (3, 'recreo',  'Recreo',             '11:30:00', '11:50:00', 5),
    (3, 'bloque',  'Tercer bloque',      '11:50:00', '13:00:00', 6),
    (3, 'salida',  'Salida',             '13:00:00', '13:30:00', 7),

    (4, 'ingreso', 'Ingreso',            '08:00:00', '08:30:00', 1),
    (4, 'bloque',  'Primer bloque',      '08:30:00', '09:50:00', 2),
    (4, 'recreo',  'Recreo',             '09:50:00', '10:10:00', 3),
    (4, 'bloque',  'Segundo bloque',     '10:10:00', '11:30:00', 4),
    (4, 'recreo',  'Recreo',             '11:30:00', '11:50:00', 5),
    (4, 'bloque',  'Tercer bloque',      '11:50:00', '13:00:00', 6),
    (4, 'salida',  'Salida',             '13:00:00', '13:30:00', 7);

-- --------------------------------------------------------------------------
-- CONFIGURACIÓN INICIAL
-- item(min), duracion_bloque(min), duracion_recreo(min),
-- tiempo_maximo_ingreso_clases(min) = tolerancia tras el recreo antes de PENDIENTE
-- --------------------------------------------------------------------------
INSERT INTO configuracion (clave, valor, descripcion) VALUES
    ('hora_limite_ingreso', '08:30', 'Hora límite para registrar ingreso (formato HH:MM)'),
    ('duracion_bloque', '90', 'Duración de cada bloque en minutos'),
    ('duracion_recreo', '20', 'Duración de los recreos en minutos'),
    ('tiempo_maximo_ingreso_clases', '10', 'Minutos de tolerancia tras el recreo antes de PENDIENTE'),
    ('notificaciones_activas', '1', 'Activar (1) o desactivar (0) el envío de correos'),
    ('smtp_host', '', 'Servidor SMTP'),
    ('smtp_port', '587', 'Puerto SMTP'),
    ('smtp_user', '', 'Usuario SMTP'),
    ('smtp_password', '', 'Contraseña SMTP'),
    ('smtp_from', 'no-reply@smartpass.cl', 'Remitente de correos'),
    ('plantilla_correo_ausencia', 'Estimado/a {apoderado}, informamos que el estudiante {alumno} del curso {curso} aún no registra ingreso al establecimiento. Por favor confirme si existe alguna situación que justifique su ausencia.', 'Plantilla correo de ausencia'),
    ('plantilla_correo_fuga', 'Estimado/a {apoderado}, informamos que el estudiante {alumno} del curso {curso} no ingresó a la sala después del recreo ({bloque}, {hora}). Solicitamos verificar la situación.', 'Plantilla correo por posible fuga interna')
    ON DUPLICATE KEY UPDATE valor = valor;