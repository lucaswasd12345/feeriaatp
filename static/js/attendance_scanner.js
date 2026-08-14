/**
 * SmartPass - Control de Asistencia
 * Lector de credenciales QR con cámara en vivo + ficha emergente del alumno.
 *
 * Motor de lectura: @zxing/browser (ZXing JS, mantenido).
 * Compatible con DroidCam (USB/WiFi/OBS), webcams tradicionales y cámaras
 * integradas. Selecciona DroidCam automáticamente, recuerda la última cámara
 * elegida y permite cambiar de cámara sin recargar la página.
 */
(function () {
    'use strict';

    const CAMPO_BLOQUEADO_MS = 1500;   // debounce global entre envíos
    const COOLDOWN_QR_MS = 5000;       // ignora relecturas del mismo QR en 5s
    const FICHA_VISIBLE_MS = 5000;     // la ficha desaparece sola tras 5s
    const INTERVALO_ESTADO_MS = 5000;  // refresh del estado en vivo
    const LS_CAMARA = 'smartpass_camara_id';
    const PATRON_DROIDCAM = /droid\s*cam|droidcam\s*source|droidcam\s*obs|droidcam\s*virtual/i;

    const ESTADO_QR = {
        ESPERANDO: 'Esperando QR',
        ESCANEANDO: 'Iniciando escáner...',
        DETECTADO: 'QR detectado',
        ERROR: 'Error',
    };

    let codeReader = null;
    let controles = null;
    let escaneando = false;
    let iniciando = false;
    let campoBloqueado = false;
    let ultimoQr = null;          // { texto, cuando } para evitar duplicados
    let ocultarTimeout = null;
    let fpsCuenta = 0;
    let fpsIntervalo = null;
    let vigilarTimer = null;
    let senalPerdidaNotificada = false;
    let camarasActuales = [];     // caché para nombres descriptivos
    let detenerLector = null;     // detiene el flujo de video del lector activo

    const $ = (id) => document.getElementById(id);

    // ---------------------------------------------------------------------
    // Reloj y estado en vivo
    // ---------------------------------------------------------------------
    function actualizarReloj() {
        const ahora = new Date();
        const hh = String(ahora.getHours()).padStart(2, '0');
        const mm = String(ahora.getMinutes()).padStart(2, '0');
        const ss = String(ahora.getSeconds()).padStart(2, '0');
        $('attd-hora').textContent = `${hh}:${mm}:${ss}`;
    }

    async function refrescarEstado() {
        try {
            const res = await fetch('/asistencia/estado');
            const data = await res.json();
            $('cont-presentes').textContent = data.presentes;
            $('cont-ausentes').textContent = data.ausentes;
            $('cont-pendientes').textContent = (data.conteos && data.conteos.PENDIENTE) || 0;
            $('cont-fugas').textContent = (data.conteos && data.conteos.POSIBLE_FUGA) || 0;
            $('cont-pend-ingreso').textContent = data.pendientes;

            const bloqueEl = $('attd-bloque-actual');
            if (data.bloque && data.bloque.nombre) {
                bloqueEl.innerHTML = `<i class="fa-solid fa-layer-group"></i> ${data.bloque.nombre}`;
            } else {
                bloqueEl.innerHTML = '<i class="fa-solid fa-pause"></i> Sin bloque activo';
            }
        } catch (e) {
            console.warn('No se pudo refrescar el estado:', e);
        }
    }

    // ---------------------------------------------------------------------
    // Envío del QR al backend
    // ---------------------------------------------------------------------
    async function procesarQr(contenido) {
        if (!contenido || campoBloqueado) return;
        campoBloqueado = true;

        try {
            const meta = document.querySelector('meta[name="csrf-token"]');
            const res = await fetch('/asistencia/scan', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRF-Token': meta ? meta.content : '',
                },
                body: JSON.stringify({ contenido: contenido }),
            });
            const data = await res.json();
            mostrarFicha(data);

            if (data.tipo === 'PRESENTE') {
                agregarUltimo(data.alumno);
                refrescarEstado();
            }
        } catch (e) {
            mostrarFicha({ ok: false, tipo: 'ERROR', mensaje: 'Error de conexión con el servidor.' });
        } finally {
            setTimeout(() => { campoBloqueado = false; }, CAMPO_BLOQUEADO_MS);
        }
    }

    // ---------------------------------------------------------------------
    // Ficha emergente
    // ---------------------------------------------------------------------
    function mostrarFicha(data) {
        const overlay = $('attd-overlay');
        const popup = $('attd-popup');

        popup.className = 'attd-popup';

        let color = 'green';
        let badgeTxt = 'PRESENTE';
        let icono = 'fa-circle-check';
        let msg = data.mensaje || '';

        if (!data.ok) {
            switch (data.tipo) {
                case 'SIN_ALUMNO':
                case 'SIN_CURSO':
                    color = 'amber';
                    badgeTxt = 'SIN CURSO ASIGNADO';
                    icono = 'fa-user-plus';
                    break;
                case 'DUPLICADO':
                    color = 'amber';
                    badgeTxt = 'YA REGISTRADO';
                    icono = 'fa-circle-info';
                    break;
                case 'FUERA_DE_HORARIO':
                    color = 'amber';
                    badgeTxt = 'FUERA DE HORARIO';
                    icono = 'fa-clock';
                    break;
                case 'INEXISTENTE':
                    color = 'red';
                    badgeTxt = 'QR NO REGISTRADO';
                    icono = 'fa-circle-xmark';
                    break;
                case 'VACIO':
                case 'INVALIDO':
                case 'ERROR':
                default:
                    color = 'red';
                    badgeTxt = 'QR NO VÁLIDO';
                    icono = 'fa-circle-xmark';
            }
        }

        popup.classList.add(`attd-popup-${color}`);

        // Datos del alumno (el backend envía mensajes específicos para cada
        // dato ausente; nunca se muestran null ni "—" genéricos)
        const a = data.alumno || {};
        $('pop-badge').innerHTML = `<i class="fa-solid ${icono}"></i> ${badgeTxt}`;
        $('pop-nombre').textContent = a.nombre || 'Nombre no registrado';
        $('pop-curso').textContent = a.curso || 'Sin curso asignado';
        $('pop-codigo').textContent = a.codigo_estudiante || 'Sin código';
        $('pop-run').textContent = a.run || 'RUN no registrado';
        $('pop-email').textContent = a.email || 'Correo no registrado';
        $('pop-fecha-ingreso').textContent = a.fecha_ingreso || 'Sin fecha';
        $('pop-hora').textContent = a.hora || new Date().toLocaleTimeString('es-CL');
        $('pop-fecha').textContent = a.fecha || new Date().toLocaleDateString('es-CL');
        $('pop-bloque').textContent = a.bloque || 'Sin bloque activo';
        $('pop-uuid').textContent = a.uuid || '';
        $('pop-asistencias').textContent = a.asistencias ?? 0;
        $('pop-porcentaje').textContent = a.porcentaje != null ? a.porcentaje : 'Sin datos de asistencia';
        $('pop-ultima').textContent = a.ultima_asistencia || 'Sin ingresos registrados';

        // Apoderado
        const ap = a.apoderado || {};
        $('pop-ap-nombre').textContent = ap.nombre || 'No registrado';
        $('pop-ap-email').textContent = ap.email || 'No registrado';
        $('pop-ap-telefono').textContent = ap.telefono || 'No registrado';

        $('pop-msg').textContent = msg;

        // Fotografía
        const foto = $('pop-foto');
        const fallback = $('pop-avatar-fallback');
        const notaFoto = $('pop-foto-note');
        if (a.foto) {
            foto.src = `data:image/png;base64,${a.foto}`;
            foto.classList.remove('d-none');
            fallback.classList.add('d-none');
            notaFoto.textContent = '';
        } else {
            foto.classList.add('d-none');
            foto.removeAttribute('src');
            fallback.classList.remove('d-none');
            notaFoto.textContent = 'Sin fotografía registrada';
        }

        // Pie
        let pie = `Bloque: ${a.bloque || 'Sin bloque activo'} · ${badgeTxt}`;
        if (a.minutos_retraso > 0) pie += ` · Retraso: ${a.minutos_retraso} min`;
        $('pop-footer').textContent = pie;

        overlay.classList.remove('d-none');
        clearTimeout(ocultarTimeout);
        ocultarTimeout = setTimeout(() => overlay.classList.add('d-none'), FICHA_VISIBLE_MS);
    }

    $('attd-close').addEventListener('click', () => $('attd-overlay').classList.add('d-none'));
    $('attd-overlay').addEventListener('click', (e) => {
        if (e.target === $('attd-overlay')) $('attd-overlay').classList.add('d-none');
    });

    // ---------------------------------------------------------------------
    // Últimos escaneos
    // ---------------------------------------------------------------------
    function agregarUltimo(alumno) {
        const lista = $('lista-ultimos');
        const vacio = lista.querySelector('.attd-vacio');
        if (vacio) vacio.remove();

        // Construido con DOM (no innerHTML): alumno.nombre/curso son datos que
        // el propio estudiante escribe libremente al registrarse, así que no
        // son de confianza — insertarlos vía innerHTML permitiría HTML/JS
        // arbitrario en la sesión del inspector.
        const li = document.createElement('li');
        li.className = 'list-group-item d-flex justify-content-between align-items-center';

        const izquierda = document.createElement('span');
        const icono = document.createElement('i');
        icono.className = 'fa-solid fa-circle-check text-success me-1';
        const nombre = document.createElement('strong');
        nombre.textContent = alumno.nombre;
        const curso = document.createElement('small');
        curso.className = 'text-muted d-block';
        curso.textContent = alumno.curso || '';
        izquierda.append(icono, nombre, curso);

        const hora = document.createElement('small');
        hora.className = 'text-muted';
        hora.textContent = alumno.hora;

        li.append(izquierda, hora);
        lista.prepend(li);

        while (lista.children.length > 8) lista.removeChild(lista.lastChild);
    }

    // ---------------------------------------------------------------------
    // Scanner basado en @zxing/browser
    // ---------------------------------------------------------------------
    // Detecta el QR con la API nativa BarcodeDetector (Chromium/Edge), que es
    // mucho más rápida y tolerante a distancia, ángulo y calidad de imagen.
    // Si no está disponible, se usa ZXing como respaldo.
    function tieneBarcodeDetector() {
        return typeof BarcodeDetector !== 'undefined' && !!navigator.mediaDevices;
    }

    function soporteDisponible() {
        return !!(navigator.mediaDevices
            && navigator.mediaDevices.getUserMedia
            && navigator.mediaDevices.enumerateDevices
            && window.isSecureContext !== false
            && (window.ZXingBrowser || tieneBarcodeDetector()));
    }

    function manejarLectura(texto) {
        if (!texto) return;
        const ahora = Date.now();
        if (ultimoQr && ultimoQr.texto === texto && ahora - ultimoQr.cuando < COOLDOWN_QR_MS) {
            return; // misma credencial recién leída: ignorar sin detener el lector
        }
        ultimoQr = { texto: texto, cuando: ahora };
        setEstado(ESTADO_QR.DETECTADO, 'info');
        procesarQr(texto);
    }

    function esDroidcam(nombre) {
        return PATRON_DROIDCAM.test(nombre || '');
    }

    function mensajeError(err) {
        if (!err) return 'Ocurrió un error desconocido al acceder a la cámara.';
        const nombre = (err.name || '').toLowerCase();
        if (nombre === 'notallowederror' || nombre === 'permissiondeniederror') {
            return 'Permiso de cámara denegado. Habilítalo en el navegador y usa "Reintentar".';
        }
        if (nombre === 'notfounderror' || nombre === 'devicesnotfounderror') {
            return 'No se encontró la cámara seleccionada. Asegúrate de que DroidCam esté abierta y conectada (USB/WiFi/OBS), o usa "Actualizar cámaras".';
        }
        if (nombre === 'notreadableerror' || nombre === 'trackstarterror') {
            return 'La cámara está siendo usada por otra aplicación. Ciérrala e intenta de nuevo.';
        }
        if (nombre === 'overconstrainederror') {
            return 'La cámara no soporta la configuración solicitada. Intenta con otra cámara.';
        }
        if (nombre === 'aborterror') {
            return 'No se pudo iniciar la cámara. Reintenta sin recargar la página.';
        }
        if (nombre === 'securityerror') {
            return 'El navegador bloqueó el acceso a la cámara (contexto no seguro). Accede por HTTPS o localhost.';
        }
        if (nombre === 'typeerror') {
            return 'El navegador no soporta esta configuración de cámara. Prueba actualizarlo.';
        }
        if (nombre === 'errornotfoundexception' || (err.message && /notfound/i.test(err.message))) {
            return 'No se detectó ningún QR en el video. Ajusta la distancia y la iluminación.';
        }
        return `Error de lectura: ${err.message || err.name || 'desconocido'}.`;
    }

    function setEstado(texto, clase) {
        const el = $('estado-lector');
        if (!el) return;
        const iconos = {
            success: 'fa-circle text-success',
            info: 'fa-circle-info text-primary',
            danger: 'fa-circle-xmark text-danger',
            warning: 'fa-triangle-exclamation text-warning',
        };
        el.innerHTML = `<i class="fa-solid ${iconos[clase] || iconos.info} me-1"></i> ${texto}`;
    }

    function mostrarError(mensaje) {
        const caja = $('attd-error');
        if (!caja) return;
        if (!mensaje) {
            caja.classList.add('d-none');
            return;
        }
        $('attd-error-msg').textContent = mensaje;
        caja.classList.remove('d-none');
    }

    function setConexion(conectada) {
        const el = $('ind-conexion');
        if (!el) return;
        el.classList.toggle('attd-badge-on', !!conectada);
        el.classList.toggle('attd-badge-off', !conectada);
        $('ind-conexion-texto').textContent = conectada ? 'Conectada' : 'Sin señal';
    }

    function setCamaraActiva(nombre) {
        const el = $('ind-camara');
        $('ind-camara-nombre').textContent = nombre || '—';
        el.classList.toggle('attd-badge-cam-off', !nombre);
    }

    // Muestra/oculta los elementos del área de video según si el escáner está
    // activo (marco de escaneo + hint + resplandor) o apagado (placeholder).
    function setScanningVisual(activo) {
        const ph = $('video-placeholder');
        const sf = document.querySelector('.attd-scan-frame');
        const hint = document.querySelector('.stt-video-hint');
        const wrap = document.querySelector('.stt-video-wrap');
        if (ph) ph.classList.toggle('d-none', activo);
        if (sf) sf.classList.toggle('d-none', !activo);
        if (hint) hint.classList.toggle('d-none', !activo);
        if (wrap) wrap.classList.toggle('stt-video-wrap-activo', activo);
    }

    async function pedirPermiso() {
        const stream = await navigator.mediaDevices.getUserMedia({
            audio: false,
            video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        });
        stream.getTracks().forEach((t) => t.stop());
    }

    async function listarCamaras() {
        // Enumeración nativa: no depende de la versión de ZXing (en 0.1.5
        // listVideoInputDevices no es método de instancia y rompía la carga).
        const disp = await navigator.mediaDevices.enumerateDevices();
        return disp.filter((d) => d.kind === 'videoinput');
    }

    function nombreCamara(deviceId) {
        const d = camarasActuales.find((c) => c.deviceId === deviceId);
        return d ? (d.label || 'Cámara') : 'Cámara';
    }

    function elegirCamara(dispositivos) {
        // 1) última cámara recordada si sigue disponible
        const guardada = localStorage.getItem(LS_CAMARA);
        if (guardada && dispositivos.some((d) => d.deviceId === guardada)) return guardada;
        // 2) DroidCam (USB / WiFi / OBS / Virtual)
        const dc = dispositivos.find((d) => esDroidcam(d.label));
        if (dc) return dc.deviceId;
        // 3) primera disponible
        return dispositivos.length ? dispositivos[0].deviceId : null;
    }

    function poblarSelector(dispositivos) {
        const sel = $('sel-camara');
        sel.innerHTML = '';
        if (!dispositivos.length) {
            sel.innerHTML = '<option value="">No se encontraron cámaras</option>';
            return;
        }
        dispositivos.forEach((d, idx) => {
            const opt = document.createElement('option');
            opt.value = d.deviceId;
            const nombre = d.label || `Cámara ${idx + 1}`;
            opt.textContent = esDroidcam(nombre) ? `${nombre} (DroidCam)` : nombre;
            sel.appendChild(opt);
        });
    }

    function construirConstraints(deviceId) {
        return {
            audio: false,
            video: {
                deviceId: deviceId ? { exact: deviceId } : undefined,
                // 720p como ideal: buena relación entre nitidez del QR y
                // velocidad de decodificación. La detección barre todo el
                // cuadro, por lo que la posición del código no importa.
                width: { ideal: 1280, min: 480 },
                height: { ideal: 720, min: 360 },
                frameRate: { ideal: 30, min: 15 },
                // Autofocus continuo cuando el navegador/cámara lo soporte;
                // las restricciones no soportadas en "advanced" se ignoran.
                advanced: [{ focusMode: 'continuous' }],
            },
        };
    }

    async function iniciarEscaneo(deviceId) {
        if (iniciando) return;
        if (escaneando) await detenerEscaneo();
        if (!soporteDisponible()) {
            setEstado(ESTADO_QR.ERROR, 'danger');
            mostrarError('Este navegador no es compatible con el acceso a cámara, o la página no está en un contexto seguro (HTTPS/localhost). Usa Chrome, Edge o Firefox actualizados.');
            return;
        }
        iniciando = true;
        setEstado(ESTADO_QR.ESCANEANDO, 'info');
        mostrarError(null);
        senalPerdidaNotificada = false;

        try {
            if (tieneBarcodeDetector()) {
                await iniciarNativo(deviceId);
            } else {
                await iniciarZXing(deviceId);
            }

            escaneando = true;
            if (deviceId) localStorage.setItem(LS_CAMARA, deviceId);

            setScanningVisual(true);
            setCamaraActiva(nombreCamara(deviceId));
            setConexion(true);
            setEstado(ESTADO_QR.ESPERANDO, 'success');
            iniciarFpsContador();
            vigilarStream($('qr-video'));

            $('btn-iniciar').disabled = true;
            $('btn-detener').disabled = false;
        } catch (err) {
            console.warn('Error iniciando escáner:', err);
            escaneando = false;
            setConexion(false);
            setEstado(ESTADO_QR.ERROR, 'danger');
            mostrarError(mensajeError(err));
            $('btn-iniciar').disabled = false;
            $('btn-detener').disabled = true;
        } finally {
            iniciando = false;
        }
    }

    async function iniciarNativo(deviceId) {
        // BarcodeDetector (Chrome/Edge). Se usa un snapshot en canvas: la
        // entrada más compatible para detect(), sin depender de VideoFrame.
        // Se barre el cuadro completo, por lo que el QR se detecta aunque
        // esté descentrado, lejos o inclinado.
        const stream = await navigator.mediaDevices.getUserMedia(construirConstraints(deviceId));
        const video = $('qr-video');
        video.srcObject = stream;
        video.muted = true;
        video.playsInline = true;
        await video.play();

        const detector = new BarcodeDetector({ formats: ['qr_code'] });
        const canvas = document.createElement('canvas');
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        let activo = true;
        detenerLector = () => {
            activo = false;
            stream.getTracks().forEach((t) => t.stop());
            video.srcObject = null;
        };
        console.info('[SmartPass] Lector QR: BarcodeDetector nativo activo.');

        (async function bucleNativo() {
            while (activo) {
                try {
                    if (video.readyState >= 2 && video.videoWidth > 0) {
                        canvas.width = video.videoWidth;
                        canvas.height = video.videoHeight;
                        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
                        fpsCuenta++;
                        const codes = await detector.detect(canvas);
                        if (codes && codes.length) {
                            manejarLectura(codes[0].rawValue);
                        }
                    }
                } catch (e) {
                    // Un cuadro aún no listo no debe cortar la lectura.
                }
                await new Promise((r) => setTimeout(r, 30)); // ~33 lecturas/seg
            }
        })();
    }

    async function iniciarZXing(deviceId) {
        // Respaldo para navegadores sin BarcodeDetector (p. ej. Firefox).
        // Truco de velocidad: la cámara entrega 720p (muy nítida), pero el
        // video se copia a un canvas pequeño (~480px) antes de decodificar.
        // ZXing procesa ~3-4x menos píxeles, así la lectura es casi inmediata
        // y sigue barriendo todo el cuadro (la posición del QR no importa).
        const stream = await navigator.mediaDevices.getUserMedia(construirConstraints(deviceId));
        const video = $('qr-video');
        // Con el loop de canvas el play lo controla el propio script (y el
        // atributo autoplay se retira para que ZXing no lo reintente).
        video.removeAttribute('autoplay');
        video.srcObject = stream;
        video.muted = true;
        video.playsInline = true;
        await video.play().catch((e) => console.warn('No se pudo reproducir el video:', e));

        const canvas = document.createElement('canvas');
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        let redrawTimer = null;
        detenerLector = () => {
            stream.getTracks().forEach((t) => t.stop());
            video.srcObject = null;
            if (redrawTimer) { clearInterval(redrawTimer); redrawTimer = null; }
        };

        codeReader = new ZXingBrowser.BrowserQRCodeReader();
        codeReader.timeBetweenDecodingAttempts = 33;

        if (typeof codeReader.decodeFromCanvas === 'function') {
            // decodeFromCanvas es una decodificación puntual del canvas: el
            // bucle la invoca por cuadro (marco reducido ~480px) para obtener
            // una lectura rápida sin procesar los 720p completos.
            redrawTimer = setInterval(() => {
                if (video.readyState >= 2 && video.videoWidth > 0) {
                    const w = 480;
                    const h = Math.max(120, Math.round((w * video.videoHeight) / video.videoWidth));
                    if (canvas.width !== w || canvas.height !== h) {
                        canvas.width = w;
                        canvas.height = h;
                    }
                    ctx.drawImage(video, 0, 0, w, h);
                    fpsCuenta++;
                    try {
                        const resultado = codeReader.decodeFromCanvas(canvas);
                        if (resultado && resultado.getText) {
                            manejarLectura(resultado.getText().trim());
                        }
                    } catch (err) {
                        // Cuadro sin QR: se ignora y se intenta el siguiente.
                    }
                }
            }, 50);
        } else if (typeof codeReader.decodeFromVideoElement === 'function') {
            controles = await codeReader.decodeFromVideoElement(video, onFrame);
        } else {
            throw new Error('La librería ZXing cargada no es compatible con este navegador.');
        }
        console.info('[SmartPass] Lector QR: ZXing activo (respaldo).');
    }

    function onFrame(resultado, error) {
        fpsCuenta++;
        if (error) return; // ZXing invoca el callback con un error sin QR en el cuadro
        if (!resultado || !resultado.getText) return;
        manejarLectura(resultado.getText().trim());
    }

    async function detenerEscaneo() {
        if (detenerLector) {
            try { detenerLector(); } catch (e) { console.warn('Error deteniendo lector:', e); }
            detenerLector = null;
        }
        if (controles && controles.stop) {
            try { controles.stop(); } catch (e) { console.warn('Error deteniendo escáner:', e); }
        }
        controles = null;
        const video = $('qr-video');
        if (video.srcObject) {
            video.srcObject.getTracks().forEach((t) => t.stop());
            video.srcObject = null;
        }
        escaneando = false;
        setScanningVisual(false);
        detenerFpsContador();
        detenerVigilancia();
        setConexion(false);
        setCamaraActiva(null);
        $('ind-fps-valor').textContent = '0';
        $('btn-iniciar').disabled = false;
        $('btn-detener').disabled = true;
    }

    // ---------------------------------------------------------------------
    // Indicador de FPS (intentos de decodificación por segundo)
    // ---------------------------------------------------------------------
    function iniciarFpsContador() {
        detenerFpsContador();
        fpsCuenta = 0;
        fpsIntervalo = setInterval(() => {
            $('ind-fps-valor').textContent = String(fpsCuenta);
            fpsCuenta = 0;
        }, 1000);
    }

    function detenerFpsContador() {
        if (fpsIntervalo) { clearInterval(fpsIntervalo); fpsIntervalo = null; }
    }

    // ---------------------------------------------------------------------
    // Vigilancia de la señal (detecta DroidCam desconectada / señal perdida)
    // ---------------------------------------------------------------------
    function vigilarStream(video) {
        detenerVigilancia();
        vigilarTimer = setInterval(() => {
            if (!escaneando) return;
            const stream = video.srcObject;
            const tracks = stream ? stream.getVideoTracks() : [];
            const vivo = tracks.some((t) => t.readyState === 'live');
            setConexion(vivo);
            if (!vivo && !senalPerdidaNotificada) {
                senalPerdidaNotificada = true;
                setEstado(ESTADO_QR.ERROR, 'danger');
                mostrarError('Se perdió la señal de la cámara. Verifica que DroidCam esté abierta y conectada, luego usa "Reintentar".');
            }
        }, 2000);
    }

    function detenerVigilancia() {
        if (vigilarTimer) { clearInterval(vigilarTimer); vigilarTimer = null; }
    }

    // ---------------------------------------------------------------------
    // Botones e inicialización
    // ---------------------------------------------------------------------
    function camaraSeleccionada() {
        const val = $('sel-camara').value;
        return val || (camarasActuales.length ? camarasActuales[0].deviceId : null);
    }

    async function actualizarCamaras() {
        if (!soporteDisponible()) {
            setEstado(ESTADO_QR.ERROR, 'danger');
            mostrarError('Navegador no compatible con acceso a cámara.');
            return;
        }
        mostrarError(null);
        try {
            camarasActuales = await listarCamaras();
            poblarSelector(camarasActuales);
            const elegida = elegirCamara(camarasActuales);
            if (elegida) {
                $('sel-camara').value = elegida;
                $('btn-iniciar').disabled = false;
            } else {
                $('btn-iniciar').disabled = true;
            }
        } catch (err) {
            setEstado(ESTADO_QR.ERROR, 'danger');
            mostrarError(mensajeError(err));
        }
    }

    $('btn-refresh-camaras').addEventListener('click', () => { actualizarCamaras(); });
    $('btn-iniciar').addEventListener('click', () => { iniciarEscaneo(camaraSeleccionada()); });
    $('btn-detener').addEventListener('click', () => {
        detenerEscaneo();
        setEstado('Escáner detenido', 'info');
    });
    $('btn-reintentar').addEventListener('click', () => { iniciarEscaneo(camaraSeleccionada()); });

    // Ingreso manual: respaldo cuando la cámara no está disponible o el QR
    // de la credencial está dañado. Reutiliza el mismo flujo de procesamiento.
    function registrarManual() {
        const input = $('manual-qr');
        if (!input) return;
        const texto = (input.value || '').trim();
        if (!texto) {
            input.classList.add('is-invalid');
            input.focus();
            return;
        }
        input.classList.remove('is-invalid');
        manejarLectura(texto);
        input.value = '';
        input.focus();
    }
    if ($('btn-manual')) $('btn-manual').addEventListener('click', registrarManual);
    if ($('manual-qr')) {
        $('manual-qr').addEventListener('keydown', (e) => {
            if (e.key === 'Enter') { e.preventDefault(); registrarManual(); }
        });
        $('manual-qr').addEventListener('input', () => $('manual-qr').classList.remove('is-invalid'));
    }

    $('sel-camara').addEventListener('change', () => {
        const id = $('sel-camara').value;
        if (!id) return;
        localStorage.setItem(LS_CAMARA, id);
        if (escaneando) iniciarEscaneo(id); // cambia de cámara sin recargar
        else setCamaraActiva(nombreCamara(id));
    });

    window.addEventListener('beforeunload', () => {
        if (detenerLector) { try { detenerLector(); } catch (e) { /* noop */ } }
        if (controles && controles.stop) { try { controles.stop(); } catch (e) { /* noop */ } }
        const video = $('qr-video');
        if (video.srcObject) {
            video.srcObject.getTracks().forEach((t) => t.stop());
        }
    });

    async function inicializar() {
        actualizarReloj();
        setInterval(actualizarReloj, 1000);
        refrescarEstado();
        setInterval(refrescarEstado, INTERVALO_ESTADO_MS);

        if (!window.ZXingBrowser && !tieneBarcodeDetector()) {
            setEstado(ESTADO_QR.ERROR, 'danger');
            mostrarError('No se pudo cargar la librería de escaneo. Verifica tu conexión a internet y recarga la página.');
            $('btn-iniciar').disabled = false;
            return;
        }
        if (!soporteDisponible()) {
            setEstado(ESTADO_QR.ERROR, 'danger');
            mostrarError('Este navegador no es compatible con el acceso a cámara, o la página no está en un contexto seguro (HTTPS/localhost). Usa Chrome, Edge o Firefox actualizados.');
            $('btn-iniciar').disabled = false;
            return;
        }

        setEstado(ESTADO_QR.ESCANEANDO, 'info');
        try {
            await pedirPermiso(); // dispara el diálogo de permisos y llena los labels de las cámaras
        } catch (err) {
            const nombre = (err && err.name) || '';
            if (nombre === 'NotAllowedError' || nombre === 'PermissionDeniedError') {
                setEstado(ESTADO_QR.ERROR, 'danger');
                mostrarError('Permiso de cámara denegado. Habilítalo en el navegador y usa "Reintentar", o el campo manual.');
                $('btn-iniciar').disabled = false;
                return;
            }
            // Otros errores: se sigue adelante para enumerar cámaras.
        }

        try {
            camarasActuales = await listarCamaras();
            poblarSelector(camarasActuales);
            const elegida = elegirCamara(camarasActuales);
            if (elegida) {
                $('sel-camara').value = elegida;
                $('btn-iniciar').disabled = false;
                await iniciarEscaneo(elegida); // arranque automático
            } else {
                setEstado(ESTADO_QR.ERROR, 'danger');
                mostrarError('No se encontró ninguna cámara. Conecta una cámara web o abre DroidCam, luego usa "Actualizar cámaras".');
                $('btn-iniciar').disabled = true;
            }
        } catch (err) {
            console.warn('Error enumerando cámaras:', err);
            setEstado(ESTADO_QR.ERROR, 'danger');
            mostrarError(mensajeError(err));
            $('btn-iniciar').disabled = false;
        }
    }

    document.addEventListener('DOMContentLoaded', () => { inicializar(); });
})();
