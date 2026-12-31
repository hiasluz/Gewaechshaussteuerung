<?php
/**
 * Befehle prüfen, annehmen und verfallen lassen.
 */

const COMMAND_MAX_AGE_MINUTES = 5;

function knownGates() {
    return ['GH1_VORNE', 'GH1_HINTEN', 'GH2_VORNE', 'GH2_HINTEN', 'GH3_VORNE', 'GH3_HINTEN'];
}

/** Liefert null bei unbekanntem Befehl, sonst ['gate' => Torname oder null]. */
function parseCommand($command, $parameters) {
    if (!is_string($command)) {
        return null;
    }
    if (in_array($command, ['OPEN_ALL', 'CLOSE_ALL', 'STOP', 'RESTART'], true)) {
        return ['gate' => null];
    }
    if ($command === 'SET_MODE') {
        $mode = is_array($parameters) ? ($parameters['mode'] ?? null) : null;
        return in_array($mode, ['AUTO', 'MANUAL'], true) ? ['gate' => null] : null;
    }
    if (preg_match('/^PARTIAL_(\d{1,3})$/D', $command, $m)) {
        return (int)$m[1] <= 100 ? ['gate' => null] : null;
    }
    $gates = implode('|', knownGates());
    if (preg_match("/^(?:OPEN|CLOSE)_($gates)$/D", $command, $m)) {
        return ['gate' => $m[1]];
    }
    if (preg_match("/^PARTIAL_($gates)_(\d{1,3})$/D", $command, $m)) {
        return (int)$m[2] <= 100 ? ['gate' => $m[1]] : null;
    }
    return null;
}

/** Alte Befehle dürfen nie nachträglich ausgeführt werden. */
function expireCommands() {
    $count = getDB()->exec(
        "UPDATE commands SET status = 'expired', error_message = 'Pi hat den Befehl nicht rechtzeitig abgeholt'
         WHERE status = 'pending' AND created_at < NOW() - INTERVAL " . COMMAND_MAX_AGE_MINUTES . ' MINUTE'
    );
    if ($count > 0) {
        logMessage('WARNING', "$count Befehl(e) abgelaufen, Pi nicht erreichbar");
    }
}

/**
 * POST /api/command - Neuen Befehl hinzufügen
 */
function addCommand() {
    $input = readJSON();
    $command = $input['command'] ?? null;
    $parameters = $input['parameters'] ?? null;

    $parsed = parseCommand($command, $parameters);
    if ($parsed === null) {
        sendJSON(['error' => 'Unbekannter oder ungültiger Befehl'], 400);
    }

    $db = getDB();
    $db->beginTransaction();
    if ($parsed['gate'] !== null) {
        // Handbefehl an ein Tor nimmt genau dieses Tor aus der Automatik.
        $db->prepare('
            INSERT INTO gate_auto_mode (motor_name, auto_enabled) VALUES (?, 0)
            ON DUPLICATE KEY UPDATE auto_enabled = 0
        ')->execute([$parsed['gate']]);
    }
    $db->prepare('INSERT INTO commands (command, parameters) VALUES (?, ?)')
       ->execute([$command, $parameters === null ? null : json_encode($parameters)]);
    $id = (int)$db->lastInsertId();
    $db->commit();

    logMessage('INFO', "Neuer Befehl: $command (ID: $id)");
    sendJSON(['success' => true, 'id' => $id]);
}
