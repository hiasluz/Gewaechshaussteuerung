/**
 * Gate Auto-Mode Toggle Functions
 * 
 * Diese Funktionen ermöglichen das individuelle Ein-/Ausschalten
 * des Auto-Modus für jedes Tor.
 * version 1.0
 */

/**
 * Toggle Auto-Mode für ein spezifisches Tor
 */
async function toggleGateAuto(motorName, enabled) {
    try {
        const response = await fetch(`${API_BASE}/gate-auto-mode`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                motor_name: motorName,
                auto_enabled: enabled
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            showFeedback(
                `✓ Auto-Modus für ${getGateName(motorName)} ${enabled ? 'aktiviert' : 'deaktiviert'}`,
                'success'
            );
        } else {
            showFeedback('❌ Fehler beim Ändern des Auto-Modus', 'error');
            // Checkbox zurücksetzen
            document.getElementById(`auto-${motorName}`).checked = !enabled;
        }
    } catch (error) {
        console.error('Toggle gate auto error:', error);
        showFeedback('❌ Verbindungsfehler', 'error');
        // Checkbox zurücksetzen
        document.getElementById(`auto-${motorName}`).checked = !enabled;
    }
}

/**
 * Toggle Enabled-Status (Wintermodus) für ein spezifisches Tor
 * Vor dem Umschalten wird eine Bestätigung eingeholt, um versehentliche
 * Änderungen zu verhindern.
 */
async function toggleGateEnabled(motorName, enabled) {
    const displayName = getGateName(motorName);
    const message = enabled
        ? `Tor "${displayName}" wirklich AKTIVIEREN und wieder in die Steuerlogik aufnehmen?`
        : `Tor "${displayName}" wirklich DEAKTIVIEREN (Wintermodus)?\nEs wird dann nicht mehr automatisch oder manuell bewegt.`;

    if (!confirm(message)) {
        // Abbruch: Checkbox sofort auf alten Wert zurücksetzen
        const checkbox = document.getElementById(`enabled-${motorName}`);
        if (checkbox) checkbox.checked = !enabled;
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/gate-enabled`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                motor_name: motorName,
                enabled: enabled
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            setGateDisabledUI(motorName, !enabled);
            
            showFeedback(
                `✓ ${getGateName(motorName)} ist jetzt ${enabled ? 'AKTIVIERT' : 'DEAKTIVIERT'}`,
                enabled ? 'success' : 'info'
            );
        } else {
            showFeedback('❌ Fehler beim Ändern des Tor-Status', 'error');
            document.getElementById(`enabled-${motorName}`).checked = !enabled;
        }
    } catch (error) {
        console.error('Toggle gate enabled error:', error);
        showFeedback('❌ Verbindungsfehler', 'error');
        document.getElementById(`enabled-${motorName}`).checked = !enabled;
    }
}

/**
 * UI-Zustand für deaktiviertes Tor setzen
 */
function setGateDisabledUI(motorName, isDisabled) {
    const cardEl = document.getElementById(`enabled-${motorName}`);
    if (!cardEl) return;
    
    const card = cardEl.closest('.motor-card');
    if (!card) return;

    if (isDisabled) {
        card.classList.add('gate-disabled');
    } else {
        card.classList.remove('gate-disabled');
    }

    // Buttons und andere Toggles in der Karte deaktivieren
    const controls = card.querySelectorAll('button, input:not([id^="enabled-"])');
    controls.forEach(c => {
        c.disabled = isDisabled;
    });
}

/**
 * Schalter an den Stand vom Server angleichen (kommt mit jedem Status)
 */
function applyGateToggles(autoModes, enabledGates) {
    for (const [motorName, autoEnabled] of Object.entries(autoModes)) {
        const checkbox = document.getElementById(`auto-${motorName}`);
        if (checkbox) checkbox.checked = autoEnabled;
    }
    for (const [motorName, enabled] of Object.entries(enabledGates)) {
        const checkbox = document.getElementById(`enabled-${motorName}`);
        if (checkbox) {
            checkbox.checked = enabled;
            setGateDisabledUI(motorName, !enabled);
        }
    }
}

// Exportiere Funktionen für globalen Zugriff
window.toggleGateAuto = toggleGateAuto;
window.toggleGateEnabled = toggleGateEnabled;
window.applyGateToggles = applyGateToggles;
