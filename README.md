# SmartPass

Sistema de autenticación web con credenciales digitales mediante códigos QR y panel de administración.

## Contexto del proyecto

**SmartPass** es una aplicación web desarrollada con Flask que permite gestionar usuarios y asignarles una **credencial digital** en forma de código QR único. El sistema distingue dos roles:

- **Usuario**: se registra, inicia sesión, visualiza su código QR personal, descarga/regenera su credencial y cambia su contraseña.
- **Administrador**: gestiona todos los usuarios (buscar, paginar, ordenar, cambiar roles, eliminar), administra los códigos QR (ver, regenerar, eliminar) y consulta estadísticas generales desde un panel.

Cada usuario registrado obtiene automáticamente un código QR con contenido único (UUID) generado en base64 y almacenado en la base de datos.

## Tecnologías

### Backend
- **Python 3.x**
- **Flask 3.0.3** — Framework web (blueprints, sesiones, templates Jinja2)
- **mysql-connector-python 8.4.0** — Driver para MySQL
- **Werkzeug 3.1.8** — Hashing de contraseñas (`generate_password_hash` / `check_password_hash`)
- **python-dotenv** — Carga de variables de entorno desde `.env`

### Generación de QR
- **qrcode 8.2** — Generación de códigos QR
- **pillow 12.3.0** — Renderizado de imágenes QR

### Base de datos
- **MySQL** con `utf8mb4` — Almacenamiento de usuarios y códigos QR
- Pool de conexiones (5 conexiones persistentes)

### Frontend
- **HTML / CSS / JavaScript**
- **Jinja2** — Motor de plantillas
- **Bootstrap** (iconos) + **Font Awesome 6.4** — Iconografía
- **Google Fonts (Outfit)** — Tipografía

## Funcionalidades

### Autenticación
- Registro de usuarios con validación de campos, formato de email y contraseña (mínimo 8 caracteres).
- Inicio de sesión con **username o email**.
- Cierre de sesión.
- Sesiones persistentes (30 minutos).
- Cambio de contraseña (valida contraseña actual).

### Credencial digital (QR)
- Generación automática de un código QR único por usuario al registrarse.
- Visualización del QR en el dashboard personal.
- Regeneración del QR (usuario y administrador).
- Almacenamiento en base de datos como imagen en base64.

### Panel de usuario
- Dashboard con estadísticas (total de usuarios, total de QR).
- Visualización de la propia credencial QR.

### Panel de administración (`/admin`)
- Dashboard con métricas: total de usuarios, administradores y QR.
- Listado de usuarios con **búsqueda, ordenamiento y paginación**.
- Detalle de usuario con su QR.
- Cambio de rol (usuario ↔ administrador).
- Eliminación de usuarios (no permite eliminar la propia cuenta).
- Gestión de QR: listado con paginación, regeneración y eliminación.

### Seguridad
- Contraseñas con hash (Werkzeug scrypt).
- Decoradores `login_required` y `admin_required` para proteger rutas.
- Consultas parametrizadas (previene inyección SQL).
- Clave secreta de sesión configurable.

### Módulo "Control de Asistencia"
Módulo que evoluciona SmartPass hacia el control de asistencia escolar y la detección de fuga interna usando la credencial QR de cada alumno.

- **Vista de escaneo** (`/asistencia`): lector de QR por cámara en vivo para inspectoría, con estado del lector, hora/fecha y conteos de presentes, ausentes y pendientes.
- **Ficha emergente**: al leer un QR muestra (por ~5 segundos) foto, nombre completo, curso, RUN, hora, estado, asistencias acumuladas y porcentaje de asistencia. Verde si es correcto; amarilla con *"Asistencia ya registrada"* si el QR ya fue escaneado en el mismo bloque (no vuelve a registrar).
- **Control por bloques horarios**: calendario de bloques (Ingreso, bloques 1-3, Recreos, Salida) por día de la semana. Cada bloque exige un escaneo independiente y cada escaneo se almacena.
- **Restricción de ingreso (08:30)**: el scheduler marca `AUSENTE` a quien no ingresó, envía correo automático al apoderado y guarda el historial del correo.
- **Control post-recreo**: marca `PENDIENTE` a los presentes del ingreso que no escanean el nuevo bloque; pasada la tolerancia configurada, registra `POSIBLE FUGA INTERNA`.
- **Notificaciones automáticas**: al detectar fuga envía correo al apoderado y genera una notificación en vivo para Inspectoría (panel administrativo).
- **Historial**: escaneos con fecha, hora, curso, bloque, inspector, estado, minutos de retraso, incidentes y correos enviados; filtrable por fecha, estado, alumno **y curso**.
- **Dashboard administrativo** (`/admin/asistencia`): presentes, ausentes, pendientes, fugas, correos enviados hoy, escaneos y gráficos por curso, por nivel, y asistencia diaria/semanal/mensual (Chart.js).
- **Alumnos en riesgo de repitencia** (`/admin/asistencia/riesgo`): lista a los alumnos bajo un % de asistencia configurable (umbral por defecto 85%), con acceso directo al correo del apoderado y al historial de cada uno.
- **Mi Asistencia** (`/mi-asistencia`, vista del alumno): historial propio, resumen de asistencia y un gráfico de tendencia de los últimos 30 días de ingreso.
- **Configuración** (`/admin/asistencia/configuracion`): hora límite de ingreso, duración de bloques/recreos, tolerancia para ingresar a clases, umbral de riesgo de repitencia, activar/desactivar correos, parámetros SMTP y plantillas de correo.
- **Roles**: nuevo rol `inspector` (acceso al escáner). Se asigna desde la gestión de usuarios como admin.
- **Seguridad**: se impide el doble registro por bloque (`UNIQUE(alumno,bloque,fecha)` + validación), se validan QR inválidos/inexistentes y se registran todos los intentos (`escaneos`) y acciones administrativas (`auditoria`).
- **Escalabilidad**: el lector está desacoplado del dominio de asistencia, lo que permite añadir en el futuro NFC/RFID/reconocimiento facial/correos push sustituyendo la fuente del identificador.

## Estructura del proyecto

```
feriatp/
├── app.py                  # Punto de entrada (factory de la app Flask + filtros Jinja + scheduler)
├── config.py               # Configuración (secret key, MySQL, sesión)
├── database.py             # Pool de conexiones MySQL
├── requirements.txt        # Dependencias
├── auth/                   # Blueprint de autenticación
│   ├── routes.py           # Rutas: login, registro, dashboard, logout, cambio contraseña
│   ├── models.py           # Modelos Usuario y CodigoQR
│   └── qr_handler.py       # Generación de códigos QR en base64
├── admin/                  # Blueprint de administración
│   ├── routes.py           # Rutas: dashboard, gestión de usuarios y QR
│   └── attendance_routes.py# Rutas admin: dashboard, historial, notificaciones, alumnos, bloques, configuración
├── attendance/             # Blueprint del módulo Control de Asistencia
│   ├── routes.py           # Escáner, endpoint de scan, estado en vivo
│   ├── models.py           # Curso, Alumno, Bloque, Asistencia, Escaneo, Notificación, Correo, Auditoría, Config
│   ├── email_service.py    # Envío SMTP con plantillas
│   └── scheduler.py        # Procesos automáticos (corte 08:30 y post-recreo)
├── sql/
│   ├── database.sql        # Creación de base de datos y tabla usuarios
│   ├── add_qr_table.sql    # Tabla codigos_qr
│   ├── attendance_schema.sql  # Tablas del módulo + rol inspector + índices
│   └── attendance_seed.sql    # Datos semilla (cursos, bloques, configuración)
├── database/               # Migraciones SQL (rol, admin, índices)
├── templates/
│   ├── base.html, login.html, register.html, dashboard.html
│   ├── inspector/escaneo.html            # Vista del escáner
│   └── admin/ (base_admin, asistencia_dashboard, asistencia_historial,
│              asistencia_notificaciones, asistencia_alumnos,
│              asistencia_bloques, asistencia_configuracion)
├── static/
│   ├── css/ (style.css, attendance.css)
│   └── js/ (auth.js, attendance_scanner.js, attendance_dashboard.js)
├── index.html
├── style.css
└── .env                    # Variables de entorno (no se sube al repositorio)
```

## Instalación y puesta en marcha

### 1. Requisitos previos
- Python 3.10 o superior
- MySQL Server (5.7+ / 8.x)

### 2. Clonar el repositorio e instalar dependencias

```bash
git clone <url-del-repositorio>
cd feriatp
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS
pip install -r requirements.txt
```

### 3. Configurar variables de entorno

Crear un archivo `.env` en la raíz:

```
SECRET_KEY=tu_clave_secreta
MYSQL_HOST=localhost
MYSQL_USER=root
MYSQL_PASSWORD=tu_password
MYSQL_DB=auth_system
MYSQL_PORT=3307   # MySQL80 de este equipo escucha en el puerto 3307
```

### 4. Crear la base de datos

Ejecutar los scripts SQL en orden (desde MySQL CLI o cliente):

1. `sql/database.sql` — crea la base `auth_system` y la tabla `usuarios`.
2. `sql/add_qr_table.sql` — crea la tabla `codigos_qr`.
3. `database/01_agregar_columna_rol.sql` — agrega la columna `rol`.
4. `database/03_indices_y_mejoras.sql` — crea índices para búsquedas.
5. `database/04_insertar_admin.sql` — inserta un usuario administrador por defecto:
   - **Email:** `admin@smartpass.com`
   - **Username:** `admin`
   - **Contraseña:** `Admin123!` (cambiar tras el primer inicio de sesión)
6. `sql/attendance_schema.sql` — tablas del módulo de asistencia, amplía el rol a `inspector` e índices.
7. `sql/attendance_seed.sql` — datos semilla: cursos de ejemplo, bloques horarios (Lun-Vie) y configuración inicial.

> **Instalación nueva más simple:** `sql/setup_completo.sql` crea la base y todas las tablas
> (esquema ya optimizado) en una sola ejecución, como alternativa a los pasos 1-7.

> **Bases existentes:** aplica en orden `sql/10_correcciones.sql` (columna `usuarios.activo`,
> corrige el hash del admin por defecto y alinea los bloques horarios), `sql/11_justificacion_ausencias.sql`
> (columna `asistencias.justificacion`), `sql/12_optimizacion_bd.sql` (elimina la columna duplicada
> `cursos.nombre_curso`, corrige el tipo de `codigos_qr.contenido`, quita un índice redundante y
> agrega CHECK constraints de integridad) y `sql/13_alumnos_en_riesgo.sql` (siembra la configuración
> del umbral de riesgo de repitencia; no cambia el esquema). Todos son idempotentes.

### 6. Configurar el módulo de asistencia (pasos iniciales)

1. **Asignar rol inspector** a las cuentas de inspectoría (desde `/admin/usuarios`, cambiar rol a `inspector`). Al iniciar sesión, un inspector es redirigido automáticamente al escáner `/asistencia`.
2. **Vincular alumnos** en `/admin/asistencia/alumnos` (seleccionar una cuenta con QR existente, asignar curso y datos del apoderado). La fotografía se puede subir editando el alumno.
3. **Configurar SMTP** en `/admin/asistencia/configuracion` (host, puerto, usuario, contraseña y remitente) y activar las notificaciones; de lo contrario, los correos se registran como `ERROR` en el historial.
4. **Botón "Ejecutar ahora"** en el dashboard de asistencia: dispara manualmente el corte de ingreso, la marcación de pendientes y la detección de fugas (útil para probar sin esperar el scheduler).

> **Nota sobre el scheduler:** `attendance/scheduler.py` corre en un hilo daemon dentro del proceso de Flask y ejecuta el corte de las 08:30 y los controles post-recreo. En producción con varios workers se recomienda sustituirlo por APScheduler o una tarea cron.

### 7. Ejecutar la aplicación

```bash
python app.py
```

La aplicación estará disponible en `http://127.0.0.1:5000`.
