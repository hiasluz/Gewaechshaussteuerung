<?php
/**
 * POST /api/sync - einziger Austausch zwischen Pi und Server.
 *
 * Der Pi schickt Status und Quittungen und bekommt offene Befehle und alle
 * Einstellungen. Befehle bleiben offen, bis der Pi sie quittiert.
 */
function handleSync() {
    $input = readJSON();
    $db = getDB();

    $db->beginTransaction();
    $acked = saveAcks($db, $input['acks'] ?? []);
    $switchedOff = saveSwitchesOff($db, $input['switches_off'] ?? []);
    savePiStatus($db, $input);
    $db->commit();

    expireCommands();
    if (random_int(1, 2000) === 1) {
        pruneOldRows($db);
    }

    // Reihenfolge wichtig: erst Befehle, dann Einstellungen lesen. Ein Befehl
    // darf nie mit einem älteren Tor-Auto-Stand zusammen ankommen.
    $commands = [];
    foreach ($db->query("SELECT id, command, parameters FROM commands WHERE status = 'pending' ORDER BY id") as $row) {
        $commands[] = [
            'id' => (int)$row['id'],
            'command' => $row['command'],
            'parameters' => $row['parameters'] === null ? null : json_decode($row['parameters'], true),
        ];
    }

    sendJSON([
        'server_time' => time(),
        'commands' => $commands,
        'acked' => $acked,
        'switches_off_ack' => $switchedOff,
        'config' => piConfig($db),
    ]);
}

function saveAcks($db, $acks) {
    $ids = [];
    $stmt = $db->prepare("
        UPDATE commands SET status = ?, error_message = ?, executed_at = CURRENT_TIMESTAMP
        WHERE id = ? AND status <> 'completed'
    ");
    foreach (is_array($acks) ? $acks : [] as $ack) {
        $id = (int)($ack['id'] ?? 0);
        $failed = ($ack['status'] ?? '') === 'failed';
        $stmt->execute([$failed ? 'failed' : 'completed', $failed ? ($ack['error'] ?? null) : null, $id]);
        if ($failed && $stmt->rowCount() > 0) {
            logMessage('ERROR', "Befehl fehlgeschlagen: ID $id - " . ($ack['error'] ?? ''));
        }
        $ids[] = $id;
    }
    return $ids;
}

/** Der Pi hat Wasser wegen fehlender Verbindung abgeschaltet. state = 1 heißt AUS. */
function saveSwitchesOff($db, $names) {
    $done = [];
    $stmt = $db->prepare('UPDATE gpio_switches SET state = 1 WHERE name = ?');
    foreach (is_array($names) ? $names : [] as $name) {
        $stmt->execute([(string)$name]);
        logMessage('WARNING', "$name wurde vom Pi abgeschaltet (kein Serverkontakt)");
        $done[] = $name;
    }
    return $done;
}

function savePiStatus($db, $input) {
    $action = isset($input['last_action']) ? mb_substr((string)$input['last_action'], 0, 255) : null;
    $old = $db->query('SELECT id, last_action FROM status ORDER BY id DESC LIMIT 1')->fetch();
    if ($action !== null && $action !== ($old['last_action'] ?? null)) {
        logMessage('INFO', $action);
    }

    $db->prepare('
        INSERT INTO status (id, temp_indoor, temp_outdoor, mode, last_action, is_busy, ventilating, alerts, last_seen)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, NOW())
        ON DUPLICATE KEY UPDATE
            temp_indoor = VALUES(temp_indoor), temp_outdoor = VALUES(temp_outdoor), mode = VALUES(mode),
            last_action = VALUES(last_action), is_busy = VALUES(is_busy), ventilating = VALUES(ventilating),
            alerts = VALUES(alerts), last_seen = NOW()
    ')->execute([
        $old['id'] ?? 1,
        $input['temp_indoor'] ?? null,
        $input['temp_outdoor'] ?? null,
        ($input['mode'] ?? '') === 'AUTO' ? 'AUTO' : 'MANUAL',
        $action,
        empty($input['is_busy']) ? 0 : 1,
        empty($input['ventilating']) ? 0 : 1,
        json_encode($input['alerts'] ?? [], JSON_UNESCAPED_UNICODE),
    ]);

    // Unbekannte Position: letzten Wert stehen lassen, aber als unsicher markieren.
    $stmt = $db->prepare('
        UPDATE gate_status SET position = COALESCE(?, position), position_known = ?, moving = ?
        WHERE motor_name = ?
    ');
    foreach (is_array($input['gates'] ?? null) ? $input['gates'] : [] as $name => $gate) {
        $position = isset($gate['position']) ? max(0, min(100, (int)$gate['position'])) : null;
        $moving = in_array($gate['moving'] ?? null, ['OPEN', 'CLOSE'], true) ? $gate['moving'] : null;
        $stmt->execute([$position, $position === null ? 0 : 1, $moving, $name]);
    }
}

function piConfig($db) {
    $settings = $db->query('SELECT setting_key, setting_value FROM system_settings')->fetchAll(PDO::FETCH_KEY_PAIR);

    $auto = $db->query('SELECT motor_name, auto_enabled FROM gate_auto_mode')->fetchAll(PDO::FETCH_KEY_PAIR);
    $enabled = $db->query('SELECT motor_name, enabled FROM gate_status')->fetchAll(PDO::FETCH_KEY_PAIR);
    $gates = [];
    foreach (knownGates() as $name) {
        $gates[$name] = [
            'auto' => (bool)(int)($auto[$name] ?? 1),
            'enabled' => (bool)(int)($enabled[$name] ?? 1),
        ];
    }

    $vent = $db->query('SELECT enabled, midday_enabled, evening_enabled FROM ventilation_config WHERE id = 1')->fetch() ?: [];
    $custom = $db->query('
        SELECT name, start_time AS start, end_time AS end FROM custom_ventilation_phases
        WHERE enabled = 1 ORDER BY start_time
    ')->fetchAll();

    $switches = [];
    foreach ($db->query('SELECT name, state FROM gpio_switches ORDER BY id') as $row) {
        $switches[] = ['name' => $row['name'], 'on' => (int)$row['state'] === 0]; // Active Low
    }

    return [
        'settings' => (object)$settings,
        'gates' => $gates,
        'ventilation' => [
            'morning' => (bool)(int)($vent['enabled'] ?? 0),
            'midday' => (bool)(int)($vent['midday_enabled'] ?? 0),
            'evening' => (bool)(int)($vent['evening_enabled'] ?? 0),
            'custom' => $custom,
        ],
        'switches' => $switches,
    ];
}

function pruneOldRows($db) {
    $db->exec('DELETE FROM logs WHERE created_at < NOW() - INTERVAL 90 DAY');
    $db->exec('DELETE FROM commands WHERE created_at < NOW() - INTERVAL 90 DAY');
    $db->exec('DELETE FROM login_failures WHERE created_at < NOW() - INTERVAL 1 DAY');
}
