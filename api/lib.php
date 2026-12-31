<?php
/**
 * Gemeinsame Hilfsfunktionen der API.
 *
 * config.php enthält nur noch Zugangsdaten. Ältere config.php-Dateien bringen
 * einige dieser Funktionen selbst mit, deshalb die function_exists-Prüfungen.
 * Alles Sicherheitsrelevante hat neue Namen und kommt immer aus dieser Datei.
 */

const LOGIN_MAX_FAILURES = 10;      // je IP-Adresse ...
const LOGIN_WINDOW_MINUTES = 15;    // ... in diesem Zeitraum

if (!function_exists('getDB')) {
    function getDB() {
        static $pdo = null;
        if ($pdo === null) {
            $pdo = new PDO(
                'mysql:host=' . DB_HOST . ';dbname=' . DB_NAME . ';charset=utf8mb4',
                DB_USER,
                DB_PASS,
                [
                    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
                    PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
                    PDO::ATTR_EMULATE_PREPARES => false,
                ]
            );
        }
        return $pdo;
    }
}

if (!function_exists('sendJSON')) {
    function sendJSON($data, $code = 200) {
        http_response_code($code);
        header('Content-Type: application/json; charset=utf-8');
        echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        exit;
    }
}

if (!function_exists('logMessage')) {
    function logMessage($level, $message) {
        try {
            getDB()->prepare('INSERT INTO logs (level, message) VALUES (?, ?)')->execute([$level, $message]);
        } catch (Exception $e) {
            error_log('Log Error: ' . $e->getMessage());
        }
    }
}

if (!function_exists('startSession')) {
    function startSession() {
        if (session_status() === PHP_SESSION_NONE) {
            session_start();
        }
    }
}

if (!function_exists('isLoggedIn')) {
    function isLoggedIn() {
        startSession();
        return isset($_SESSION['logged_in']) && $_SESSION['logged_in'] === true;
    }
}

if (!function_exists('doLogout')) {
    function doLogout() {
        startSession();
        $_SESSION = [];
        session_destroy();
    }
}

function hasValidApiKey() {
    $key = $_SERVER['HTTP_X_API_KEY'] ?? '';
    // Ohne die Konstante (alte config.php) bleibt der Schlüssel in der URL
    // erlaubt, damit die alte Pi-Software während der Umstellung weiterläuft.
    $allowUrl = defined('ALLOW_API_KEY_IN_URL') ? ALLOW_API_KEY_IN_URL : true;
    if ($key === '' && $allowUrl) {
        $key = $_GET['api_key'] ?? '';
    }
    return is_string($key) && $key !== '' && hash_equals(API_KEY, $key);
}

/** Nur der Pi. */
function requireApiKey() {
    if (!hasValidApiKey()) {
        sendJSON(['error' => 'Unauthorized'], 401);
    }
}

/** Angemeldete Weboberfläche oder der Pi. */
function requireAccess() {
    if (!hasValidApiKey() && !isLoggedIn()) {
        sendJSON(['error' => 'Unauthorized'], 401);
    }
}

function passwordMatches($password) {
    if (!is_string($password)) {
        return false;
    }
    // password_hash() beginnt mit "$"; sonst ist es der alte SHA-256-Hash.
    if (strpos(WEB_PASSWORD_HASH, '$') === 0) {
        return password_verify($password, WEB_PASSWORD_HASH);
    }
    return hash_equals(strtolower(WEB_PASSWORD_HASH), hash('sha256', $password));
}

function loginBlocked($ip) {
    $stmt = getDB()->prepare(
        'SELECT COUNT(*) FROM login_failures
         WHERE ip = ? AND created_at > NOW() - INTERVAL ' . LOGIN_WINDOW_MINUTES . ' MINUTE'
    );
    $stmt->execute([$ip]);
    return (int)$stmt->fetchColumn() >= LOGIN_MAX_FAILURES;
}

function readJSON() {
    $input = json_decode(file_get_contents('php://input'), true);
    if (!is_array($input)) {
        sendJSON(['error' => 'Invalid JSON'], 400);
    }
    return $input;
}
