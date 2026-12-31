// ===== SETTINGS PANEL FUNCTIONS =====

function toggleSettings() {
    const panel = document.getElementById('settings-panel');
    const icon = document.getElementById('collapse-icon');
    if (panel.style.display === 'none') {
        panel.style.display = 'block';
        icon.classList.add('open');
        loadSettings();
    } else {
        panel.style.display = 'none';
        icon.classList.remove('open');
    }
}

function loadSettings() {
    fetch(`${API_BASE}/settings`)
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                console.error('API Fehler:', data.error);
                showFeedback('❌ Fehler beim Laden: ' + data.error, 'error');
                return;
            }
            
            if (!data.temperature || !data.motor || !data.polling) {
                console.error('Invalide Datenstruktur vom Server:', data);
                showFeedback('❌ Server liefert ungültige Einstellungs-Daten!', 'error');
                return;
            }

            // Temperatur
            document.getElementById('set-target-temp').value = data.temperature.DEFAULT_TARGET_TEMP.value;
            document.getElementById('set-hysteresis').value = data.temperature.TEMP_HYSTERESIS.value;
            document.getElementById('set-control-interval').value = data.temperature.CONTROL_INTERVAL.value;
            
            // Motor
            document.getElementById('set-motor-open').value = data.motor.MOTOR_RUNTIME_OPEN.value;
            document.getElementById('set-motor-close').value = data.motor.MOTOR_RUNTIME_CLOSE.value;
            document.getElementById('set-motor-overrun').value = data.motor.MOTOR_OVERRUN.value;
            
            // Polling
            document.getElementById('set-interval-fast').value = data.polling.INTERVAL_FAST.value;
            document.getElementById('set-interval-normal').value = data.polling.INTERVAL_NORMAL.value;
            
            // Bewässerung
            document.getElementById('set-water-offline').value = data.network.WATER_OFFLINE_MINUTES.value;
            
            // Standort (read-only)
            document.getElementById('set-location-lat').value = data.location.LOCATION_LAT.value;
            document.getElementById('set-location-lon').value = data.location.LOCATION_LON.value;
        })
        .catch(err => {
            console.error('Fehler beim Laden der Einstellungen:', err);
            showFeedback('❌ Fehler beim Laden der Einstellungen!', 'error');
        });
}

function saveSettings() {
    if (!confirm('Einstellungen speichern?\nDer Pi übernimmt sie nach wenigen Sekunden.')) return;
    
    const settings = {
        DEFAULT_TARGET_TEMP: parseFloat(document.getElementById('set-target-temp').value),
        TEMP_HYSTERESIS: parseFloat(document.getElementById('set-hysteresis').value),
        CONTROL_INTERVAL: parseInt(document.getElementById('set-control-interval').value),
        MOTOR_RUNTIME_OPEN: parseInt(document.getElementById('set-motor-open').value),
        MOTOR_RUNTIME_CLOSE: parseInt(document.getElementById('set-motor-close').value),
        MOTOR_OVERRUN: parseInt(document.getElementById('set-motor-overrun').value),
        INTERVAL_FAST: parseInt(document.getElementById('set-interval-fast').value),
        INTERVAL_NORMAL: parseInt(document.getElementById('set-interval-normal').value),
        WATER_OFFLINE_MINUTES: parseInt(document.getElementById('set-water-offline').value)
    };
    
    fetch(`${API_BASE}/settings`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(settings)
    })
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                showFeedback('✅ Einstellungen gespeichert. Der Pi übernimmt sie beim nächsten Kontakt.', 'success', 8000);
                toggleSettings();
            } else {
                showFeedback('❌ Fehler: ' + (data.error || 'Unbekannter Fehler'), 'error');
            }
        })
        .catch(err => {
            console.error('Fehler beim Speichern:', err);
            showFeedback('❌ Fehler beim Speichern der Einstellungen!', 'error');
        });
}

function cancelSettings() {
    if (confirm('Änderungen verwerfen?')) {
    toggleSettings();
}
}
