-- ==========================================================================
-- SmartPass - 13: Alumnos en riesgo de repitencia por inasistencia
-- ==========================================================================
-- No requiere cambios de esquema: la funcionalidad reutiliza por completo
-- las tablas/columnas existentes (asistencias, alumnos, cursos, usuarios) y
-- la tabla `configuracion` (clave/valor) que ya existe para este tipo de
-- parámetros (mismo patrón que minutos_umbral_fuga_interna).
--
-- Este script solo siembra la nueva clave de configuración
-- `umbral_riesgo_asistencia` (% de asistencia bajo el cual un alumno
-- aparece en /admin/asistencia/riesgo). Idempotente: ON DUPLICATE KEY no
-- pisa un valor que el admin ya haya guardado.
-- Ejecutar:  mysql -u root -p auth_system < sql/13_alumnos_en_riesgo.sql
-- ==========================================================================

USE auth_system;

INSERT INTO configuracion (clave, valor, descripcion)
VALUES ('umbral_riesgo_asistencia', '85',
        '% de asistencia mínimo, bajo el cual un alumno aparece en Riesgo de repitencia')
ON DUPLICATE KEY UPDATE valor = valor;

SELECT clave, valor, descripcion FROM configuracion WHERE clave = 'umbral_riesgo_asistencia';
