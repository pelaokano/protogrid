let trendingChart = null;
let trendingInterval = null;
let updateInterval = null;

// Flags para controlar si la tabla ya fue construida
// false = necesita rebuild completo, true = solo actualizar celdas de valor
let txTableBuilt = false;
let rxTableBuilt = false;

// Cambiar pestañas
function switchTab(tabName) {
    document.querySelectorAll('.tab-item').forEach(item => {
        item.classList.remove('active');
    });
    document.querySelectorAll('.tab-content').forEach(content => {
        content.classList.remove('active');
    });

    event.target.classList.add('active');
    document.getElementById(tabName).classList.add('active');

    if (tabName === 'txSignals') {
        // Al cambiar de pestaña: rebuild para recoger señales añadidas/borradas
        // El input mostrará config.default (valor persistido), no current_value
        txTableBuilt = false;
        loadTXSignals();
    }
    if (tabName === 'rxSignals') {
        rxTableBuilt = false;
        loadRXSignals();
    }
    if (tabName === 'protocols') loadProtocols();
    if (tabName === 'trending') loadTrendingSignals();
}

// Cargar señales TX
// forceRebuild=true: reconstruir tabla completa (add/delete/tab switch)
// forceRebuild=false (default): solo actualizar celdas current_value
async function loadTXSignals(forceRebuild = false) {
    const signals = await pywebview.api.get_tx_signals();
    const tbody = document.getElementById('txSignalsTable');

    if (txTableBuilt && !forceRebuild) {
        // Partial update: solo actualizar current_value display
        // El campo Manual Control NO se toca
        signals.forEach(signal => {
            const valEl = document.getElementById(`cv_tx_${signal.id}`);
            if (valEl) {
                valEl.textContent = signal.current_value.toFixed(2);
            }
        });
        return;
    }

    // Rebuild completo
    const scrollTop = tbody.parentElement.scrollTop;
    tbody.innerHTML = '';
    txTableBuilt = true;

    signals.forEach(signal => {
        const row = tbody.insertRow();
        row.dataset.signalId = signal.id;

        const isManual = signal.signal_type === 'manual';

        // Usar config.default como valor inicial del input.
        // config.default es persistido por el backend en cada set_manual_value,
        // así que sobrevive reinicios y rebuilds de tabla sin perder lo que el
        // operador configuró.
        let inputDefault = signal.current_value;
        try {
            const cfg = JSON.parse(signal.config || '{}');
            if (typeof cfg.default === 'number') inputDefault = cfg.default;
        } catch (e) {}

        let manualControlHTML = '';
        if (isManual) {
            manualControlHTML = `
                <div style="display:flex;gap:5px;align-items:center;">
                    <input type="number" id="manual_tx_${signal.id}"
                        value="${inputDefault.toFixed(2)}"
                        step="0.1"
                        style="width:100px;padding:6px;border:1px solid #ced4da;border-radius:4px;">
                    <button class="btn btn-add" style="padding:6px 12px;font-size:12px;"
                        onclick="setManualValue(${signal.id})">Set</button>
                </div>
            `;
        } else {
            manualControlHTML = '<span style="color:#95a5a6;">Auto-generated</span>';
        }

        const protocolInfo = signal.protocol_name
            ? signal.protocol_name
            : '<span style="color:#e74c3c;">No protocol</span>';

        const addressInfo = signal.address
            ? `<code style="font-size:12px;">${signal.address}</code>`
            : '<span style="color:#95a5a6;">-</span>';

        row.innerHTML = `
            <td>${signal.name}</td>
            <td>${signal.signal_type}</td>
            <td>${signal.data_type}</td>
            <td><strong id="cv_tx_${signal.id}" style="color:#3498db;">${signal.current_value.toFixed(2)}</strong></td>
            <td>${manualControlHTML}</td>
            <td>${protocolInfo}</td>
            <td>${addressInfo}</td>
            <td><span class="badge ${signal.enabled ? 'badge-enabled' : 'badge-disabled'}">
                ${signal.enabled ? 'Enabled' : 'Disabled'}
            </span></td>
            <td>
                <div class="action-btns">
                    <button class="btn-icon btn-delete" onclick="deleteSignal(${signal.id})">🗑</button>
                </div>
            </td>
        `;
    });

    tbody.parentElement.scrollTop = scrollTop;
}

// Cargar señales RX
async function loadRXSignals(forceRebuild = false) {
    const signals = await pywebview.api.get_rx_signals();
    const tbody = document.getElementById('rxSignalsTable');

    if (rxTableBuilt && !forceRebuild) {
        // Partial update: solo current_value
        signals.forEach(signal => {
            const valEl = document.getElementById(`cv_rx_${signal.id}`);
            if (valEl) valEl.textContent = signal.current_value.toFixed(2);
        });
        return;
    }

    const scrollTop = tbody.parentElement.scrollTop;
    tbody.innerHTML = '';
    rxTableBuilt = true;

    if (signals.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:#7f8c8d;">No RX signals configured. Signals received from external clients will appear here.</td></tr>';
        return;
    }

    signals.forEach(signal => {
        const row = tbody.insertRow();

        const protocolInfo = signal.protocol_name
            ? signal.protocol_name
            : '<span style="color:#e74c3c;">No protocol</span>';

        const addressInfo = signal.address
            ? `<code style="font-size:12px;">${signal.address}</code>`
            : '<span style="color:#95a5a6;">-</span>';

        row.innerHTML = `
            <td>${signal.name}</td>
            <td>${signal.signal_type}</td>
            <td>${signal.data_type}</td>
            <td><strong id="cv_rx_${signal.id}" style="color:#e67e22;">${signal.current_value.toFixed(2)}</strong></td>
            <td>${protocolInfo}</td>
            <td>${addressInfo}</td>
            <td><span class="badge ${signal.enabled ? 'badge-enabled' : 'badge-disabled'}">
                ${signal.enabled ? 'Enabled' : 'Disabled'}
            </span></td>
            <td>
                <div class="action-btns">
                    <button class="btn-icon btn-delete" onclick="deleteSignal(${signal.id})">🗑</button>
                </div>
            </td>
        `;
    });

    tbody.parentElement.scrollTop = scrollTop;
}

// Cargar protocolos
async function loadProtocols() {
    const protocols = await pywebview.api.get_protocols();
    const tbody = document.getElementById('protocolsTable');
    tbody.innerHTML = '';

    protocols.forEach(proto => {
        const config = JSON.parse(proto.config);
        const directionBadge = proto.direction === 'TX'
            ? '<span class="badge badge-tx">TX ↗</span>'
            : '<span class="badge badge-rx">RX ↙</span>';

        const row = tbody.insertRow();
        row.innerHTML = `
            <td>${proto.name}</td>
            <td>${proto.protocol_type}</td>
            <td>${directionBadge}</td>
            <td>${config.host || 'N/A'}</td>
            <td>${config.port || 'N/A'}</td>
            <td><span class="badge ${proto.status === 'running' ? 'badge-running' : 'badge-stopped'}">
                ${proto.status}
            </span></td>
            <td>
                <div class="action-btns">
                    <button class="btn-icon btn-delete" onclick="deleteProtocol(${proto.id})">🗑</button>
                </div>
            </td>
        `;
    });
}

// Configurar valor manual
async function setManualValue(signalId) {
    const input = document.getElementById(`manual_tx_${signalId}`);

    if (!input) {
        showToast('Signal not found', 'error');
        return;
    }

    const value = parseFloat(input.value);

    if (isNaN(value)) {
        showToast('Invalid value', 'error');
        return;
    }

    const result = await pywebview.api.set_manual_value(signalId, value);

    if (result.success) {
        showToast(`Value set to ${value.toFixed(2)}`, 'success');
        // Solo actualizar la celda current_value, NO el input Manual Control.
        // El input ya tiene el valor que el operador escribió — no tiene sentido
        // sobreescribirlo. El próximo ciclo de polling actualizará cv_tx_${signalId}.
        const valEl = document.getElementById(`cv_tx_${signalId}`);
        if (valEl) valEl.textContent = value.toFixed(2);
    } else {
        showToast('Failed to set value', 'error');
    }
}

// Modal de señal
async function showAddSignalModal(direction) {
    document.getElementById('signalDirection').value = direction;
    document.getElementById('signalModalTitle').textContent =
        direction === 'TX' ? 'Add TX Signal' : 'Add RX Signal';
    document.getElementById('signalModal').classList.add('active');
    document.getElementById('signalForm').reset();

    const protocols = await pywebview.api.get_protocols_by_direction(direction);
    const selector = document.getElementById('signalProtocol');
    selector.innerHTML = '<option value="">-- Select Protocol --</option>';

    protocols.forEach(proto => {
        const option = document.createElement('option');
        option.value = proto.id;
        option.textContent = `${proto.name} (${proto.protocol_type})`;
        selector.appendChild(option);
    });

    if (direction === 'RX') {
        document.getElementById('signalType').value = 'manual';
        updateSignalConfigPlaceholder();
    }
}

function closeSignalModal() {
    document.getElementById('signalModal').classList.remove('active');
}

document.getElementById('signalForm').addEventListener('submit', async (e) => {
    e.preventDefault();

    const name = document.getElementById('signalName').value;
    const type = document.getElementById('signalType').value;
    const dataType = document.getElementById('signalDataType').value;
    const configText = document.getElementById('signalConfig').value;
    const direction = document.getElementById('signalDirection').value;
    const protocolId = parseInt(document.getElementById('signalProtocol').value);
    const address = document.getElementById('signalAddress').value;

    if (!protocolId) {
        showToast('Please select a protocol', 'error');
        return;
    }

    if (!address) {
        showToast('Please enter an address/topic', 'error');
        return;
    }

    let config;
    try {
        config = JSON.parse(configText);
    } catch (err) {
        showToast('Invalid JSON configuration', 'error');
        return;
    }

    await pywebview.api.add_signal(name, type, dataType, config, direction, protocolId, address);
    closeSignalModal();

    // Forzar rebuild para mostrar la nueva señal
    if (direction === 'TX') {
        txTableBuilt = false;
        loadTXSignals();
    } else {
        rxTableBuilt = false;
        loadRXSignals();
    }

    showToast(`${direction} signal added successfully`, 'success');
});

function updateSignalConfigPlaceholder() {
    const type = document.getElementById('signalType').value;
    const textarea = document.getElementById('signalConfig');

    const examples = {
        'constant': '{"value": 132.0}',
        'sinusoidal': '{"amplitude": 2.0, "offset": 132.0, "period": 30.0}',
        'ramp': '{"start": 0, "end": 500, "duration": 60, "repeat": true}',
        'toggle': '{"interval": 1.0}',
        'breaker': '{"transition_time": 0.2}',
        'noise': '{"amplitude": 1.0, "offset": 0}',
        'step': '{"step_time": 5.0, "low": 0, "high": 100}',
        'counter': '{"increment": 1, "interval": 1, "max_value": 100}',
        'manual': '{"default": 0, "min": 0, "max": 100}'
    };

    textarea.placeholder = examples[type];
    textarea.value = examples[type];
}

// Modal de protocolo
function showAddProtocolModal() {
    document.getElementById('protocolModal').classList.add('active');
    document.getElementById('protocolForm').reset();
    updateProtocolFields();
}

function closeProtocolModal() {
    document.getElementById('protocolModal').classList.remove('active');
}

function updateProtocolFields() {
    const type = document.getElementById('protocolType').value;
    const slaveIdGroup = document.getElementById('slaveIdGroup');
    const clientIdGroup = document.getElementById('clientIdGroup');
    const namespaceGroup = document.getElementById('namespaceGroup');
    const hostInput = document.getElementById('protocolHost');
    const portInput = document.getElementById('protocolPort');

    slaveIdGroup.style.display = 'none';
    clientIdGroup.style.display = 'none';
    namespaceGroup.style.display = 'none';

    if (type === 'modbus_tcp') {
        slaveIdGroup.style.display = 'block';
        hostInput.value = '0.0.0.0';
        portInput.value = '5020';
    } else if (type === 'mqtt') {
        clientIdGroup.style.display = 'block';
        hostInput.value = 'localhost';
        portInput.value = '1883';
    } else if (type === 'opcua') {
        namespaceGroup.style.display = 'block';
        hostInput.value = '0.0.0.0';
        portInput.value = '4840';
    }
}

document.getElementById('protocolForm').addEventListener('submit', async (e) => {
    e.preventDefault();

    const name = document.getElementById('protocolName').value;
    const type = document.getElementById('protocolType').value;
    const direction = document.getElementById('protocolDirection').value;
    const host = document.getElementById('protocolHost').value;
    const port = parseInt(document.getElementById('protocolPort').value);

    const config = { host, port };

    if (type === 'modbus_tcp') {
        config.slave_id = parseInt(document.getElementById('protocolSlaveId').value);
    } else if (type === 'mqtt') {
        config.client_id = document.getElementById('protocolClientId').value;
    } else if (type === 'opcua') {
        config.namespace = document.getElementById('protocolNamespace').value;
    }

    await pywebview.api.add_protocol(name, type, config, direction);
    closeProtocolModal();
    loadProtocols();
    showToast(`Protocol added: ${name} (${direction})`, 'success');
});

// Eliminar señal
async function deleteSignal(signalId) {
    if (!confirm('Delete this signal?')) return;

    await pywebview.api.delete_signal(signalId);

    // Forzar rebuild para reflejar la eliminación
    txTableBuilt = false;
    rxTableBuilt = false;
    loadTXSignals();
    loadRXSignals();
    showToast('Signal deleted', 'success');
}

// Eliminar protocolo
async function deleteProtocol(protocolId) {
    if (!confirm('Delete this protocol?')) return;

    await pywebview.api.delete_protocol(protocolId);
    loadProtocols();
    showToast('Protocol deleted', 'success');
}

// Iniciar protocolos
async function startProtocols() {
    await pywebview.api.start_protocols();
    document.getElementById('btnStart').style.display = 'none';
    document.getElementById('btnStop').style.display = 'block';
    document.getElementById('statusDot').classList.add('running');
    document.getElementById('statusText').textContent = 'Running';

    // Polling: solo actualiza celdas current_value, nunca el input Manual Control
    updateInterval = setInterval(async () => {
        loadTXSignals();   // partial update (txTableBuilt=true)
        loadRXSignals();   // partial update (rxTableBuilt=true)
    }, 1000);

    showToast('Protocols started', 'success');
}

// Detener protocolos
async function stopProtocols() {
    await pywebview.api.stop_protocols();
    document.getElementById('btnStart').style.display = 'block';
    document.getElementById('btnStop').style.display = 'none';
    document.getElementById('statusDot').classList.remove('running');
    document.getElementById('statusText').textContent = 'Stopped';

    if (updateInterval) {
        clearInterval(updateInterval);
    }

    showToast('Protocols stopped', 'success');
}

// Trending
// -----------------------------------------------------------------------
// Trending: estado global
// -----------------------------------------------------------------------
const TREND_COLORS = ['#3498db', '#e74c3c', '#2ecc71', '#f39c12', '#9b59b6', '#1abc9c', '#e67e22', '#1abc9c'];
let trendSignalQueue = [];   // [{id, name, key}]  clave key = "TX:id" o "RX:id"
let allSignalMeta   = {};    // id -> {name, data_type, dir}

function getColorForSignal(idx) {
    return TREND_COLORS[idx % TREND_COLORS.length];
}

async function loadTrendingSignals() {
    const [txSignals, rxSignals] = await Promise.all([
        pywebview.api.get_tx_signals(),
        pywebview.api.get_rx_signals()
    ]);

    allSignalMeta = {};
    const selector = document.getElementById('trendingSignalSelector');
    selector.innerHTML = '';

    if (txSignals.length > 0) {
        const g = document.createElement('optgroup');
        g.label = 'TX Signals';
        txSignals.forEach(s => {
            allSignalMeta[s.id] = { name: s.name, data_type: s.data_type, dir: 'TX' };
            const o = document.createElement('option');
            o.value = `TX:${s.id}`;
            o.textContent = `${s.name} (${s.data_type})`;
            g.appendChild(o);
        });
        selector.appendChild(g);
    }

    if (rxSignals.length > 0) {
        const g = document.createElement('optgroup');
        g.label = 'RX Signals';
        rxSignals.forEach(s => {
            allSignalMeta[s.id] = { name: s.name, data_type: s.data_type, dir: 'RX' };
            const o = document.createElement('option');
            o.value = `RX:${s.id}`;
            o.textContent = `${s.name} (${s.data_type})`;
            g.appendChild(o);
        });
        selector.appendChild(g);
    }
}

function addSignalToPlot() {
    const selector = document.getElementById('trendingSignalSelector');
    const val = selector.value;
    if (!val) return;

    if (trendSignalQueue.find(e => e.key === val)) {
        showToast('Signal already added', 'error');
        return;
    }

    const [dir, idStr] = val.split(':');
    const id = parseInt(idStr);
    const meta = allSignalMeta[id];
    if (!meta) return;

    trendSignalQueue.push({ id, name: meta.name, key: val });
    renderSignalQueue();
}

function removeSignalFromPlot(key) {
    trendSignalQueue = trendSignalQueue.filter(e => e.key !== key);
    renderSignalQueue();
}

function renderSignalQueue() {
    const container = document.getElementById('signalQueue');
    if (trendSignalQueue.length === 0) {
        container.innerHTML = '<span style="color:#adb5bd;font-size:12px;align-self:center;">No signals added</span>';
        return;
    }
    container.innerHTML = trendSignalQueue.map((e, i) => `
        <span class="signal-tag" style="background:${getColorForSignal(i)};">
            ${e.name}
            <button class="signal-tag-remove" onclick="removeSignalFromPlot('${e.key}')" title="Remove">x</button>
        </span>
    `).join('');
}

function _setTrendingState(running) {
    const btnAdd   = document.getElementById('btnAddSignal');
    const btnRun   = document.getElementById('btnRunTrending');
    const btnStop  = document.getElementById('btnStopTrending');
    const btnClear = document.getElementById('btnClearTrending');

    if (running) {
        // Add: gris bloqueado
        btnAdd.disabled = true;
        btnAdd.classList.remove('btn-add');
        btnAdd.classList.add('btn-disabled');
        // Run: gris bloqueado
        btnRun.disabled = true;
        btnRun.classList.remove('btn-add');
        btnRun.classList.add('btn-disabled');
        // Stop: azul activo
        btnStop.disabled = false;
        btnStop.classList.remove('btn-disabled');
        btnStop.classList.add('btn-add');
        // Clear: gris bloqueado
        btnClear.disabled = true;
        btnClear.classList.remove('btn-add');
        btnClear.classList.add('btn-disabled');
    } else {
        // Add: azul activo
        btnAdd.disabled = false;
        btnAdd.classList.remove('btn-disabled');
        btnAdd.classList.add('btn-add');
        // Run: azul activo
        btnRun.disabled = false;
        btnRun.classList.remove('btn-disabled');
        btnRun.classList.add('btn-add');
        // Stop: gris bloqueado
        btnStop.disabled = true;
        btnStop.classList.remove('btn-add');
        btnStop.classList.add('btn-disabled');
        // Clear: azul activo (solo disponible detenido)
        btnClear.disabled = false;
        btnClear.classList.remove('btn-disabled');
        btnClear.classList.add('btn-add');
    }
}

async function startTrending() {
    if (trendSignalQueue.length === 0) {
        showToast('Add at least one signal before running', 'error');
        return;
    }

    _setTrendingState(true);

    // destroy existing chart so series get rebuilt clean
    if (trendingChart) {
        trendingChart.destroy();
        trendingChart = null;
    }

    const signalIds = trendSignalQueue.map(e => e.id);
    const timespan  = parseInt(document.getElementById('trendingTimespan').value);

    await updateTrendingChart(signalIds, timespan);

    trendingInterval = setInterval(() => {
        updateTrendingChart(signalIds, timespan);
    }, 1000);

    showToast('Trending started', 'success');
}

function stopTrending() {
    if (trendingInterval) {
        clearInterval(trendingInterval);
        trendingInterval = null;
    }

    _setTrendingState(false);
    showToast('Trending stopped', 'success');
}

function clearTrending() {
    // destroy chart and reset to initial state
    if (trendingChart) {
        trendingChart.destroy();
        trendingChart = null;
    }

    trendSignalQueue = [];
    renderSignalQueue();

    document.getElementById('statsPanel').innerHTML = '';
    document.getElementById('trendingChart').innerHTML = '';

    // Clear button goes back to disabled (initial state: no data, no signals)
    const btnClear = document.getElementById('btnClearTrending');
    btnClear.disabled = true;
    btnClear.classList.remove('btn-add');
    btnClear.classList.add('btn-disabled');

    showToast('Chart cleared', 'success');
}

async function updateTrendingChart(signalIds, timespan) {
    const data = await pywebview.api.get_trending_data(signalIds, timespan);
    if (!data || data.length === 0) return;

    // Group by signal_id
    const bySignal = {};
    data.forEach(pt => {
        if (!bySignal[pt.signal_id]) bySignal[pt.signal_id] = {};
        // timestamp in ms -> s; use as key for alignment
        bySignal[pt.signal_id][pt.timestamp] = pt.value;
    });

    // Build unified sorted timestamp axis (seconds)
    const allTs = [...new Set(data.map(pt => pt.timestamp))].sort((a, b) => a - b);
    const tsAxis = allTs.map(t => t / 1000);

    // Build series config and aligned value arrays
    const series    = [{ label: 'Time' }];
    const chartData = [tsAxis];

    trendSignalQueue.forEach((entry, i) => {
        const tsMap = bySignal[entry.id] || {};
        series.push({
            label: entry.name,
            stroke: getColorForSignal(i),
            width: 2,
            spanGaps: false
        });
        chartData.push(allTs.map(t => tsMap[t] !== undefined ? tsMap[t] : null));
    });

    if (!trendingChart) {
        const opts = {
            width:  document.getElementById('trendingChart').offsetWidth,
            height: 400,
            series,
            axes: [{}, { label: 'Value' }]
        };
        trendingChart = new uPlot(opts, chartData, document.getElementById('trendingChart'));
    } else {
        trendingChart.setData(chartData);
    }

    await updateStatistics(signalIds, timespan);
}

async function updateStatistics(signalIds, timespan) {
    const statsPanel = document.getElementById('statsPanel');
    statsPanel.innerHTML = '';

    for (const signalId of signalIds) {
        const stats  = await pywebview.api.get_statistics(signalId, timespan);
        const meta   = allSignalMeta[signalId];
        const name   = meta ? meta.name : String(signalId);
        const qEntry = trendSignalQueue.find(e => e.id === signalId);
        const color  = qEntry ? getColorForSignal(trendSignalQueue.indexOf(qEntry)) : '#3498db';

        statsPanel.innerHTML += `
            <div class="stat-card" style="border-left-color:${color};">
                <div style="font-weight:600;margin-bottom:10px;">${name}</div>
                <div class="stat-label">Count</div>
                <div class="stat-value" style="font-size:18px;">${stats.count}</div>
                <div class="stat-label" style="margin-top:10px;">Min / Max / Avg</div>
                <div style="font-size:14px;color:#2c3e50;">
                    ${stats.min.toFixed(3)} / ${stats.max.toFixed(3)} / ${stats.avg.toFixed(3)}
                </div>
            </div>
        `;
    }
}

async function exportTrendingCSV() {
    const selector = document.getElementById('trendingSignalSelector');
    const selectedOptions = Array.from(selector.selectedOptions);

    if (selectedOptions.length === 0) {
        showToast('Please select signals first', 'error');
        return;
    }

    const signalIds = selectedOptions.map(opt => {
        const parts = opt.value.split(':');
        return parseInt(parts[1]);
    });

    const timespan = parseInt(document.getElementById('trendingTimespan').value);

    const result = await pywebview.api.export_trending_csv(signalIds, timespan);

    if (result.success) {
        showToast(`Exported to ${result.filename}`, 'success');
    } else {
        showToast('Export failed', 'error');
    }
}

// Toast notification
function showToast(message, type) {
    const toast = document.createElement('div');
    toast.style.cssText = `
        position: fixed;
        top: 20px;
        right: 20px;
        padding: 15px 25px;
        background: ${type === 'success' ? '#2ecc71' : '#e74c3c'};
        color: white;
        border-radius: 5px;
        box-shadow: 0 2px 10px rgba(0,0,0,0.2);
        z-index: 10000;
        animation: slideIn 0.3s;
    `;
    toast.textContent = message;
    document.body.appendChild(toast);

    setTimeout(() => {
        toast.style.animation = 'slideOut 0.3s';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

// Inicialización
window.addEventListener('pywebviewready', () => {
    loadTXSignals();
    loadProtocols();
});
