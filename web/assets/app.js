/**
 * Gewächshaus Web-Interface - Enhanced JavaScript
 */

const API_BASE = '/api';
let updateInterval = null;
let feedbackTimeout = null;
let isModeToggleLocked = false; // Sperre für den Modus-Schalter
let isAppVisible = false;       // erst nach der Anmeldung Daten laden
const pendingCommands = new Map(); // Befehls-ID -> Anzeigename, bis der Pi antwortet
const PI_OFFLINE_AFTER = 180;   // Sekunden ohne Kontakt bis zur Warnung

// ===== INIT =====

document.addEventListener('DOMContentLoaded', () => {
    checkAuth();
    setupEventListeners();
});

function setupEventListeners() {
    // Login Form
    document.getElementById('login-form')?.addEventListener('submit', handleLogin);
    
    // Logout Button
    document.getElementById('logout-btn')?.addEventListener('click', handleLogout);
}

// ===== FEEDBACK SYSTEM =====

function showFeedback(message, type = 'info', duration = 5000) {
    const feedbackDiv = document.getElementById('feedback');
    
    // Clear existing timeout
    if (feedbackTimeout) {
        clearTimeout(feedbackTimeout);
    }
    
    // Set message and type
    feedbackDiv.textContent = message;
    feedbackDiv.className = `feedback-bar ${type} show`;
    
    // Auto-hide after duration
    feedbackTimeout = setTimeout(() => {
        feedbackDiv.classList.remove('show');
    }, duration);
}

// ===== AUTHENTICATION =====

async function checkAuth() {
    try {
        const response = await fetch(`${API_BASE}/auth-check`);
        
        // Check if response is ok
        if (!response.ok) {
            console.error('Auth check failed with status:', response.status);
            showLogin();
            return;
        }
        
        // Check if response has content
        const text = await response.text();
        if (!text) {
            console.error('Auth check returned empty response');
            showLogin();
            return;
        }
        
        const data = JSON.parse(text);
        
        if (data.logged_in) {
            showApp();
        } else {
            showLogin();
        }
    } catch (error) {
        console.error('Auth check failed:', error);
        showLogin();
    }
}

async function handleLogin(e) {
    e.preventDefault();
    
    const password = document.getElementById('password').value;
    const errorDiv = document.getElementById('login-error');
    
    try {
        const response = await fetch(`${API_BASE}/login`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ password })
        });
        
        // Check if response has content
        const text = await response.text();
        if (!text) {
            errorDiv.textContent = 'Server gab keine Antwort';
            return;
        }
        
        const data = JSON.parse(text);
        
        if (data.success) {
            showApp();
        } else {
            errorDiv.textContent = data.error || 'Anmeldung fehlgeschlagen';
            document.getElementById('password').value = '';
        }
    } catch (error) {
        errorDiv.textContent = 'Verbindungsfehler';
        console.error('Login error:', error);
    }
}

async function handleLogout() {
    try {
        await fetch(`${API_BASE}/logout`, { method: 'POST' });
        showLogin();
    } catch (error) {
        console.error('Logout error:', error);
    }
}

function showLogin() {
    isAppVisible = false;
    document.getElementById('login-screen').style.display = 'flex';
    document.getElementById('app').style.display = 'none';
    
    if (updateInterval) {
        clearInterval(updateInterval);
        updateInterval = null;
    }
}

function showApp() {
    isAppVisible = true;
    document.getElementById('login-error').textContent = '';
    document.getElementById('password').value = '';
    document.getElementById('login-screen').style.display = 'none';
    document.getElementById('app').style.display = 'block';
    
    // Initial load
    updateStatus();
    loadGpioSwitches();
    loadVentilationConfig();
    
    // Auto-refresh alle 3 Sekunden
    if (!updateInterval) {
        updateInterval = setInterval(updateStatus, 3000);
    }
}

// ===== STATUS UPDATE =====

async function updateStatus() {
    try {
        const response = await fetch(`${API_BASE}/status`);
        if (response.status === 401) {
            showLogin();
            return;
        }
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        const data = await response.json();
        
        // Temperaturen
        document.getElementById('temp-in').textContent = 
            data.temp_indoor !== null ? `${data.temp_indoor}°C` : '---';
        document.getElementById('temp-out').textContent = 
            data.temp_outdoor !== null ? `${data.temp_outdoor}°C` : '---';
        
        // Modus
        const modeBadge = document.getElementById('mode');
        modeBadge.textContent = data.mode || 'MANUAL';
        modeBadge.className = `mode-badge ${data.mode || 'MANUAL'}`;
        
        // Zieltemperatur (read-only, wird unter „Erweiterte Einstellungen" geändert)
        const targetTempEl = document.getElementById('target-temp-value');
        if (targetTempEl) {
            targetTempEl.textContent = data.target_temp != null ? data.target_temp.toFixed(1) : '---';
        }
        
        // Globalen Modus-Schalter (Checkbox) aktualisieren
        const modeCheckbox = document.getElementById('global-mode-checkbox');
        if (modeCheckbox) {
            // Überspringe die Aktualisierung, wenn der Schalter gerade erst geklickt wurde
            if (!isModeToggleLocked) {
                // Setze den Haken, wenn der Modus 'AUTO' ist
                modeCheckbox.checked = (data.mode === 'AUTO');
            }
        }

        // Status
        document.getElementById('status').textContent = describeActivity(data);
        document.getElementById('last-action').textContent = data.last_action || '---';
        
        showAlerts(data);
        reportCommandResults(data.recent_commands || []);
        applyGateToggles(data.gate_auto_mode || {}, data.gate_enabled || {});
        
        // Gate Positions aktualisieren
        if (data.gate_positions) {
            for (const [motor, position] of Object.entries(data.gate_positions)) {
                const fillEl = document.getElementById(`pos-${motor}`);
                const textEl = document.getElementById(`pos-text-${motor}`);
                if (fillEl) fillEl.style.width = `${position}%`;
                if (textEl) textEl.textContent = describePosition(motor, position, data);
            }
        }
        
        // Letzter Kontakt des Pi (nicht die Uhrzeit des Browsers)
        document.getElementById('last-update').textContent = formatAge(data.pi_age_seconds);
        
    } catch (error) {
        console.error('Status update failed:', error);
        document.getElementById('status').textContent = 'Verbindungsfehler';
        renderAlerts(['Keine Verbindung zum Server. Die Anzeige ist veraltet.']);
    }
}

// ===== ANZEIGE VON ZUSTAND UND WARNUNGEN =====

function formatAge(seconds) {
    if (seconds === null || seconds === undefined) return 'noch nie';
    if (seconds < 60) return `vor ${seconds} s`;
    if (seconds < 3600) return `vor ${Math.round(seconds / 60)} Minuten`;
    if (seconds < 86400) return `vor ${Math.round(seconds / 3600)} Stunden`;
    return `vor ${Math.round(seconds / 86400)} Tagen`;
}

function isPiOffline(data) {
    return data.pi_age_seconds === null || data.pi_age_seconds > PI_OFFLINE_AFTER;
}

function describeActivity(data) {
    if (isPiOffline(data)) return 'Pi nicht erreichbar';
    const moving = Object.keys(data.gate_moving || {}).length;
    const parts = [];
    if (Number(data.ventilating)) parts.push('Lüftung aktiv');
    if (moving) parts.push(moving === 1 ? '1 Tor fährt' : `${moving} Tore fahren`);
    return parts.join(', ') || 'Bereit';
}

function describePosition(motor, position, data) {
    const moving = (data.gate_moving || {})[motor];
    const arrow = moving === 'OPEN' ? ' ▲ öffnet' : moving === 'CLOSE' ? ' ▼ schließt' : '';
    const unknown = (data.gate_unknown || []).includes(motor);
    return (unknown ? 'Position unbekannt' : `${position}%`) + arrow;
}

function showAlerts(data) {
    const alerts = [];
    if (isPiOffline(data)) {
        alerts.push(`Pi nicht erreichbar, letzter Kontakt ${formatAge(data.pi_age_seconds)}. ` +
            'Befehle kommen nicht an, die Anzeige ist veraltet.');
    } else {
        alerts.push(...(data.alerts || []));
    }
    renderAlerts(alerts);
}

function renderAlerts(alerts) {
    const box = document.getElementById('alerts');
    box.replaceChildren(...alerts.map(text => {
        const line = document.createElement('div');
        line.textContent = `⚠️ ${text}`;
        return line;
    }));
    box.style.display = alerts.length ? 'block' : 'none';
}

function reportCommandResults(commands) {
    for (const { id, status, error_message } of commands) {
        const name = pendingCommands.get(id);
        if (!name || status === 'pending' || status === 'executing') continue;
        pendingCommands.delete(id);
        if (status === 'completed') {
            showFeedback(`✓ ${name}: vom Pi übernommen`, 'success');
        } else if (status === 'expired') {
            showFeedback(`❌ ${name}: abgelaufen, der Pi war nicht erreichbar`, 'error', 15000);
        } else {
            showFeedback(`❌ ${name}: ${error_message || 'fehlgeschlagen'}`, 'error', 15000);
        }
    }
}

// ===== COMMANDS =====

async function sendCommand(command, parameters = null) {
    // Bestätigung für kritische Befehle
    if (command === 'OPEN_ALL' || command === 'CLOSE_ALL') {
        const action = command === 'OPEN_ALL' ? 'ÖFFNEN' : 'SCHLIESSEN';
        if (!confirm(`Wirklich ALLE Tore ${action}?`)) {
            return;
        }
    }

    // Der Pi schaltet bei Befehlen für alle Tore selbst auf MANUELL,
    // der Server bei Einzelbefehlen den Auto-Schalter des Tors aus.

    // Sofortiges Feedback
    showFeedback('⏳ Befehl wird gesendet...', 'info', 2000);
    
    try {
        const response = await fetch(`${API_BASE}/command`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ command, parameters })
        });
        
        const data = await response.json();
        
        if (data.error) {
            showFeedback('❌ Fehler: ' + data.error, 'error');
        } else {
            // Erfolg-Feedback
            const commandName = getCommandDisplayName(command);
            pendingCommands.set(data.id, commandName);
            showFeedback(`⏳ ${commandName}: gesendet, warte auf den Pi...`, 'info', 15000);
            
            // Sofort Status aktualisieren
            updateStatus();
        }
    } catch (error) {
        console.error('Command error:', error);
        showFeedback('❌ Verbindungsfehler beim Senden des Befehls', 'error');
    }
}

// Anzeigename des Tors, wie er auf der Karte steht
function getGateName(motor) {
    const card = document.getElementById(`enabled-${motor}`)?.closest('.motor-card');
    return card?.querySelector('h3')?.textContent || motor.replace('_', ' ');
}

function getCommandDisplayName(command) {
    const names = {
        'OPEN_ALL': 'Alle Tore ÖFFNEN',
        'CLOSE_ALL': 'Alle Tore SCHLIESSEN',
        'STOP': 'STOPP',
        'SET_MODE': 'Modus ändern',
        'PARTIAL_20': 'Teilöffnung 20%',
        'PARTIAL_40': 'Teilöffnung 40%',
        'PARTIAL_60': 'Teilöffnung 60%',
        'PARTIAL_80': 'Teilöffnung 80%',
        'PARTIAL_100': 'Teilöffnung 100%'
    };
    
    // Einzelmotoren
    if (command.startsWith('OPEN_GH')) {
        const motor = getGateName(command.replace('OPEN_', ''));
        return `${motor} ÖFFNEN`;
    }
    if (command.startsWith('CLOSE_GH')) {
        const motor = getGateName(command.replace('CLOSE_', ''));
        return `${motor} SCHLIESSEN`;
    }
    if (command.startsWith('PARTIAL_GH')) {
        const parts = command.split('_');
        const motor = getGateName(`${parts[1]}_${parts[2]}`);
        const percentage = parts[3];
        return `${motor} auf ${percentage}%`;
    }
    
    return names[command] || command;
}

// ===== NEUE FUNKTION FÜR DEN MODUS-SCHALTER =====

function handleModeToggle(checkbox) {
    // Prüfe den neuen Zustand des Schalters
    const isChecked = checkbox.checked;
    const newMode = isChecked ? 'AUTO' : 'MANUAL';

    // Sende nur den Modus; die Zieltemperatur wird ausschließlich über
    // „Erweiterte Einstellungen" (/api/settings) konfiguriert.
    const parameters = { mode: newMode };

    // Sende den spezifischen SET_MODE Befehl
    sendCommand('SET_MODE', parameters);

    // --- OPTIMISTISCHE UI-SPERRE ---
    // Verhindere kurz, dass `updateStatus` den Schalter zurücksetzt.
    // Das gibt dem Pi genug Zeit, den Befehl auszuführen und den Status zu melden.
    isModeToggleLocked = true;
    setTimeout(() => {
        isModeToggleLocked = false;
        console.log("Mode toggle lock released.");
    }, 15000);
}


// ===== GLOBAL FUNCTIONS (für onclick) =====

window.sendCommand = sendCommand;
window.handleModeToggle = handleModeToggle; // Mache die neue Funktion global verfügbar
