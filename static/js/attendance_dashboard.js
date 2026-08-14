/**
 * SmartPass - Dashboard de Asistencia
 * Gráficos (Chart.js) + refresco en vivo + tarjetas interactivas con modales.
 *
 * Cada tarjeta de métricas abre un modal con el detalle del día (alumnos,
 * curso, hora, retraso, estado). Los contadores se recalculan en cada
 * refresco desde el backend (nunca se hardcodean) y la tarjeta de
 * "Posibles fugas internas" se auto-actualiza con la regla de 15 minutos.
 */
(function () {
    'use strict';

    var INTERVALO = 10000;
    var FUGA_INTERVALO = 5000;
    var URL_DETALLE = '/admin/asistencia/datos-detalle';

    var detalle = null;
    var modalAbierto = false;
    var modalTipo = null;
    var fugaTimer = null;

    function $(id) { return document.getElementById(id); }

    function esc(v) {
        return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    function setHTML(id, html) { var el = $(id); if (el) el.innerHTML = html; }
    function setText(id, txt) { var el = $(id); if (el) el.textContent = txt; }

    var CARD_CFG = {
        presentes: { titulo: 'Alumnos presentes', subtitulo: 'Registraron su ingreso al colegio hoy', icono: 'fa-user-check', color: '#22c55e' },
        ausentes:  { titulo: 'Ausentes',           subtitulo: 'Sin registro de ingreso en el día',     icono: 'fa-user-xmark', color: '#ef4444' },
        retrasos:  { titulo: 'Retrasos',           subtitulo: 'Ingresaron después de la hora de inicio', icono: 'fa-user-clock', color: '#eab308' },
        pendientes:{ titulo: 'Pendientes',         subtitulo: 'Ingresaron al colegio pero no a la sala', icono: 'fa-hourglass-half', color: '#f59e0b' },
        fugas:     { titulo: 'Posibles fugas internas', subtitulo: 'Regla: ingreso al colegio sin ingreso a sala ≥ 15 min', icono: 'fa-person-walking', color: '#f97316' },
        correos:   { titulo: 'Correos enviados hoy', subtitulo: 'Notificaciones a apoderados',          icono: 'fa-envelope', color: '#8b5cf6' },
        escaneos:  { titulo: 'Escaneos realizados', subtitulo: 'Registro de lecturas QR del día',       icono: 'fa-camera', color: '#0ea5e9' },
    };

    function nombreAlumno(r) {
        var n = esc(r.alumno_nombre || '') + ' ' + esc(r.alumno_apellido || '');
        return n.trim() || 'Alumno no registrado';
    }

    function alumnoCelda(r) {
        return '<strong>' + nombreAlumno(r) + '</strong><br>' +
               '<span class="text-muted small">' + esc(r.run || '\u2014') + ' \u00b7 ' + esc(r.codigo || '\u2014') + '</span>';
    }

    function cursoCelda(r) {
        return esc(r.curso || '\u2014') + (r.nivel ? ' <small class="text-muted">' + esc(r.nivel) + '</small>' : '');
    }

    function badge(html, cls) { return '<span class="badge ' + cls + '">' + html + '</span>'; }

    function _tipoBadge(opciones, tipo) {
        var m = opciones[tipo] || [ 'attd-badge-warning', esc(tipo || '\u2014') ];
        return badge(esc(m[1]), m[0]);
    }

    function estadoBadge(estado) {
        return _tipoBadge({
            'PRESENTE': ['attd-badge-success', 'PRESENTE'],
            'AUSENTE': ['attd-badge-danger', 'AUSENTE'],
            'PENDIENTE': ['attd-badge-warning', 'PENDIENTE'],
            'POSIBLE_FUGA': ['attd-badge-orange', 'POSIBLE FUGA'],
        }, estado);
    }

    function resultadoBadge(res) {
        return _tipoBadge({
            'VALIDO': ['attd-badge-success', 'V\u00c1LIDO'],
            'DUPLICADO': ['attd-badge-warning', 'DUPLICADO'],
            'INEXISTENTE': ['attd-badge-danger', 'INEXISTENTE'],
            'INVALIDO': ['attd-badge-danger', 'INV\u00c1LIDO'],
        }, res);
    }

    function estadoCorreoBadge(estado) {
        return estado === 'ENVIADO' ? badge('ENVIADO', 'bg-success') : badge('ERROR', 'bg-danger');
    }

    // ------------------------------------------------------------------
    // Definición de tablas del modal por tipo de tarjeta
    // ------------------------------------------------------------------
    function definirFilas(tipo, rows) {
        var filas = rows.map(function (r) {
            var f = {
                alumno_id: r.alumno_id,
                nombre: nombreAlumno(r),
                run: esc(r.run || '\u2014'),
                curso: cursoCelda(r),
                hora: esc(r.hora || '\u2014'),
                retraso: parseInt(r.minutos_retraso || 0, 10),
                minutos: r.minutos_transcurridos == null ? null : parseInt(r.minutos_transcurridos, 10),
                origen: r.origen,
                bloque: esc(r.bloque || '\u2014'),
                marcado: esc(r.marcado_en || '\u2014'),
            };
            for (var k in r) {
                if (!r.hasOwnProperty(k)) continue;
                if (['alumno_id', 'run', 'codigo',
                     'curso', 'nivel', 'hora', 'bloque', 'marcado_en', 'origen',
                     'minutos_retraso', 'minutos_transcurridos'].indexOf(k) !== -1) continue;
                f[k] = r[k];
            }
            return f;
        });

        var cfg = {
            presentes: {
                head: '<tr><th>Alumno</th><th>Curso</th><th>Hora</th><th>Retraso</th></tr>',
                body: function (f) {
                    return '<tr>' +
                        '<td>' + alumnoCelda(f) + '</td>' +
                        '<td>' + f.curso + '</td>' +
                        '<td>' + f.hora + '</td>' +
                        '<td>' + (f.retraso > 0 ? f.retraso + ' min' : '<span class="text-success">a tiempo</span>') + '</td>' +
                        '</tr>';
                },
            },
            ausentes: {
                head: '<tr><th>Alumno</th><th>Curso</th></tr>',
                body: function (f) {
                    return '<tr>' +
                        '<td>' + alumnoCelda(f) + '</td>' +
                        '<td>' + f.curso + '</td>' +
                        '</tr>';
                },
            },
            retrasos: {
                head: '<tr><th>Alumno</th><th>Curso</th><th>Hora</th><th>Retraso</th></tr>',
                body: function (f) {
                    return '<tr>' +
                        '<td>' + alumnoCelda(f) + '</td>' +
                        '<td>' + f.curso + '</td>' +
                        '<td>' + f.hora + '</td>' +
                        '<td><strong>' + f.retraso + ' min</strong></td>' +
                        '</tr>';
                },
            },
            pendientes: {
                head: '<tr><th>Alumno</th><th>Curso</th><th>Marcado</th><th>Tiempo</th></tr>',
                body: function (f) {
                    return '<tr>' +
                        '<td>' + alumnoCelda(f) + '</td>' +
                        '<td>' + f.curso + '</td>' +
                        '<td>' + (f.marcado !== '\u2014' ? f.marcado : f.hora) + '</td>' +
                        '<td>' + (f.minutos != null ? f.minutos + ' min' : '\u2014') + '</td>' +
                        '</tr>';
                },
            },
            fugas: {
                head: '<tr><th>Alumno</th><th>Curso</th><th>Ingreso</th><th>Min. sin sala</th><th>Origen</th></tr>',
                body: function (f) {
                    var esFuga = f.origen === 'REGLA_EN_VIVO' ||
                        (f.minutos != null && detalle && f.minutos >= detalle.umbral_fuga);
                    var minutos = esFuga
                        ? badge((f.minutos != null ? f.minutos : 0) + ' min', 'attd-badge-danger')
                        : (f.minutos != null ? f.minutos + ' min' : '\u2014');
                    var origen = f.origen === 'REGLA_EN_VIVO'
                        ? badge('Regla 15 min', 'attd-badge-danger')
                        : badge('Marcada por sistema', 'attd-badge-orange');
                    return '<tr class="' + (esFuga ? 'attd-modal-fuga' : '') + '">' +
                        '<td>' + alumnoCelda(f) + '</td>' +
                        '<td>' + f.curso + '</td>' +
                        '<td>' + (f.hora !== '\u2014' ? f.hora : f.marcado) + '</td>' +
                        '<td>' + minutos + '</td>' +
                        '<td>' + origen + '</td>' +
                        '</tr>';
                },
            },
            correos: {
                head: '<tr><th>Alumno</th><th>Tipo</th><th>Destinatario</th><th>Estado</th><th>Fecha</th></tr>',
                body: function (f) {
                    return '<tr>' +
                        '<td><strong>' + nombreAlumno(f) + '</strong>' +
                        (f.curso ? '<br><span class="text-muted small">' + f.curso + '</span>' : '') + '</td>' +
                        '<td><span class="badge attd-badge-warning">' + esc(f.tipo) + '</span></td>' +
                        '<td class="text-muted">' + esc(f.destinatario || '\u2014') + '</td>' +
                        '<td>' + estadoCorreoBadge(f.estado) + '</td>' +
                        '<td>' + esc(f.fecha_hora || '\u2014') + '</td>' +
                        '</tr>';
                },
            },
            escaneos: {
                head: '<tr><th>Alumno</th><th>Resultado</th><th>Bloque</th><th>Hora</th></tr>',
                body: function (f) {
                    return '<tr>' +
                        '<td><strong>' + nombreAlumno(f) + '</strong></td>' +
                        '<td>' + resultadoBadge(f.resultado) + '</td>' +
                        '<td>' + f.bloque + '</td>' +
                        '<td>' + esc(f.fecha_hora || '\u2014') + '</td>' +
                        '</tr>';
                },
            },
        };

        return {
            head: cfg[tipo].head,
            body: filas.map(cfg[tipo].body).join(''),
            total: filas.length,
        };
    }

    // ------------------------------------------------------------------
    // Contadores dinámicos (recalculados desde el backend en cada refresco)
    // ------------------------------------------------------------------
    function actualizarContadores() {
        if (!detalle || !detalle.detalles) return;
        var d = detalle.detalles;
        var mapeo = {
            's-presentes': (d.presentes || []).length,
            's-ausentes': (d.ausentes || []).length,
            's-retrasos': (d.retrasos || []).length,
            's-pendientes': (d.pendientes || []).length,
            's-fugas': (d.fugas || []).length,
            's-correos': (d.correos || []).length,
            's-escaneos': (d.escaneos || []).length,
        };
        for (var id in mapeo) { if (mapeo.hasOwnProperty(id)) setText(id, mapeo[id]); }
    }

    function llenarSelectorCurso() {
        var sel = $('attd-modal-curso');
        if (!sel || !detalle || !detalle.detalles) return;
        if (sel.options.length > 1) { return; }
        // Se construye desde los cursos REALES presentes en los datos del día,
        // así el filtro siempre coincide con el valor mostrado en cada fila
        // (no depende del nombre corto/largo de la tabla `cursos`).
        var vistos = {};
        Object.keys(detalle.detalles).forEach(function (clave) {
            (detalle.detalles[clave] || []).forEach(function (r) {
                var nombre = r.curso;
                if (nombre && !vistos[nombre]) vistos[nombre] = true;
            });
        });
        Object.keys(vistos).sort().forEach(function (nombre) {
            var op = document.createElement('option');
            op.value = nombre;
            op.textContent = nombre;
            sel.appendChild(op);
        });
    }

    // ------------------------------------------------------------------
    // Modal
    // ------------------------------------------------------------------
    function abrirModal(tipo) {
        var cfg = CARD_CFG[tipo];
        if (!cfg) return;
        // Si ya había un polling de "fugas" corriendo (modal reabierto con otro
        // tipo sin pasar por cerrarModal), se limpia siempre aquí para no dejar
        // un setInterval huérfano corriendo en segundo plano.
        if (fugaTimer) { clearInterval(fugaTimer); fugaTimer = null; }
        modalTipo = tipo;
        modalAbierto = true;

        $('attd-modal-titulo').textContent = cfg.titulo;
        $('attd-modal-subtitulo').textContent = cfg.subtitulo;
        $('attd-modal-icono').setAttribute('style', 'background:' + cfg.color + '1a;color:' + cfg.color);
        $('attd-modal-icono').innerHTML = '<i class="fa-solid ' + cfg.icono + '"></i>';

        $('attd-modal-buscar').value = '';
        $('attd-modal-curso').value = '';
        llenarSelectorCurso();
        renderModal();

        $('attd-modal-detalle').classList.add('attd-modal-open');
        $('attd-modal-detalle').setAttribute('aria-hidden', 'false');
        document.body.style.overflow = 'hidden';

        if (tipo === 'fugas') {
            if (fugaTimer) clearInterval(fugaTimer);
            fugaTimer = setInterval(function () {
                cargarDetalle(true);
            }, FUGA_INTERVALO);
        }
    }

    function cerrarModal() {
        modalAbierto = false;
        modalTipo = null;
        if (fugaTimer) { clearInterval(fugaTimer); fugaTimer = null; }
        $('attd-modal-detalle').classList.remove('attd-modal-open');
        $('attd-modal-detalle').setAttribute('aria-hidden', 'true');
        document.body.style.overflow = '';
    }

    function filtrarFilas(lista) {
        var texto = ($('attd-modal-buscar').value || '').toLowerCase().trim();
        var curso = $('attd-modal-curso').value;
        return (lista || []).filter(function (r) {
            var hayco = String(r.curso || '').toLowerCase();
            if (curso && hayco !== curso.toLowerCase()) return false;
            if (!texto) return true;
            var hay = [r.alumno_nombre, r.alumno_apellido, r.run, r.codigo, r.curso,
                       r.destinatario, r.tipo, r.bloque, r.fecha_hora]
                .join(' ').toLowerCase();
            return hay.indexOf(texto) !== -1;
        });
    }

    function renderModal() {
        if (!detalle || !detalle.detalles || !modalTipo) return;
        var datos = detalle.detalles[modalTipo] || [];
        var filasFiltradas = filtrarFilas(datos);
        var res = definirFilas(modalTipo, filasFiltradas);

        setHTML('attd-modal-thead', res.head);
        setHTML('attd-modal-tbody', res.body);

        $('attd-modal-contador').textContent = filasFiltradas.length + ' de ' + datos.length;

        var vacio = $('attd-modal-vacio');
        if (vacio) vacio.hidden = filasFiltradas.length > 0;
    }

    // ------------------------------------------------------------------
    // Carga de datos
    // ------------------------------------------------------------------
    async function cargarDetalle(forceRender) {
        try {
            var res = await fetch(URL_DETALLE);
            if (!res.ok) return;
            detalle = await res.json();
            actualizarContadores();
            llenarSelectorCurso();
            if (forceRender && modalAbierto) renderModal();
        } catch (e) {
            console.warn('No se pudo cargar el detalle del dashboard:', e);
        }
    }

    function renderGraficos() {
        if (typeof Chart === 'undefined') return;

        var diaria = GRAFICOS.diaria || [];
        new Chart($('chartDiaria'), {
            type: 'line',
            data: {
                labels: diaria.map(function (d) { return d.fecha; }),
                datasets: [{
                    label: 'Presentes',
                    data: diaria.map(function (d) { return d.presentes; }),
                    borderColor: '#6366f1',
                    backgroundColor: 'rgba(99,102,241,0.15)',
                    fill: true,
                    tension: 0.35,
                }],
            },
            options: {
                responsive: true,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
            },
        });

        var cursos = GRAFICOS.por_curso || [];
        new Chart($('chartCurso'), {
            type: 'bar',
            data: {
                labels: cursos.map(function (c) { return c.nombre; }),
                datasets: [{
                    label: 'Presentes',
                    data: cursos.map(function (c) { return c.presentes; }),
                    backgroundColor: '#22c55e',
                    borderRadius: 6,
                }],
            },
            options: {
                responsive: true,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
            },
        });

        var semanal = GRAFICOS.semanal || [];
        new Chart($('chartSemanal'), {
            type: 'bar',
            data: {
                labels: semanal.map(function (s) { return s.dow; }),
                datasets: [{
                    label: 'Presentes',
                    data: semanal.map(function (s) { return s.presentes; }),
                    backgroundColor: '#0ea5e9',
                    borderRadius: 6,
                }],
            },
            options: {
                responsive: true,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
            },
        });

        var mensual = GRAFICOS.mensual || [];
        new Chart($('chartMensual'), {
            type: 'bar',
            data: {
                labels: mensual.map(function (m) { return m.dia; }),
                datasets: [{
                    label: 'Presentes',
                    data: mensual.map(function (m) { return m.presentes; }),
                    backgroundColor: '#8b5cf6',
                    borderRadius: 6,
                }],
            },
            options: {
                responsive: true,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
            },
        });
    }

    async function refrescarDatos() {
        try {
            var res = await fetch('/admin/asistencia/datos');
            var data = await res.json();
            setText('badge-no-leidas', data.notificaciones_no_leidas || 0);

            if (data.notificaciones && $('cont-notificaciones')) {
                var cont = $('cont-notificaciones');
                var tpl = data.notificaciones.map(function (n) {
                    // El backend envía fecha_hora como "DD/MM HH:MM" (ver
                    // _fecha_hora_corta). Se extrae solo la hora para la lista.
                    var hora = '';
                    if (n.fecha_hora) {
                        var partes = String(n.fecha_hora).split(' ');
                        hora = partes.length > 1 ? partes[1].slice(0, 5) : String(n.fecha_hora).slice(0, 5);
                    }
                    return '<div class="attd-notif ' + (n.leida ? '' : 'attd-notif-unread') + '">' +
                        '<div class="attd-notif-icon bg-danger"><i class="fa-solid fa-triangle-exclamation"></i></div>' +
                        '<div class="attd-notif-body">' +
                        '<strong>' + esc(n.alumno_nombre || 'Alumno') + ' ' + esc(n.alumno_apellido || '') + '</strong>' +
                        '<span class="text-muted">' + esc(n.curso_nombre || '') + '</span>' +
                        '<p class="mb-0 small text-muted">' + esc(n.mensaje || '') + '</p>' +
                        '</div>' +
                        '<div class="attd-notif-time">' + esc(hora || '') + '</div>' +
                        '</div>';
                }).join('');
                cont.innerHTML = tpl || '<p class="text-center text-muted py-3 mb-0">Sin notificaciones activas.</p>';
            }
        } catch (e) {
            console.warn('No se pudo refrescar el dashboard:', e);
        }
    }

    // ------------------------------------------------------------------
    // Eventos
    // ------------------------------------------------------------------
    function initEventos() {
        document.querySelectorAll('.attd-stat-clickable').forEach(function (card) {
            var tipo = card.getAttribute('data-modal');
            if (!tipo) return;
            card.addEventListener('click', function (e) {
                e.stopPropagation();
                abrirModal(tipo);
            });
            card.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); abrirModal(tipo); }
            });
        });

        $('attd-modal-cerrar').addEventListener('click', cerrarModal);

        $('attd-modal-detalle').addEventListener('click', function (e) {
            if (e.target === this) cerrarModal();
        });

        $('attd-modal-buscar').addEventListener('input', renderModal);
        $('attd-modal-curso').addEventListener('change', renderModal);

        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && modalAbierto) cerrarModal();
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        renderGraficos();
        initEventos();
        cargarDetalle(false);
        refrescarDatos();
        setInterval(refrescarDatos, INTERVALO);
        setInterval(function () { cargarDetalle(false); }, INTERVALO);
    });
})();