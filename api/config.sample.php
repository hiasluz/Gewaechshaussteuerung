<?php
/**
 * Gewächshaus REST API - Konfiguration (SAMPLE)
 * 
 * Kopiere diese Datei nach config.php und trage deine Daten ein.
 */

// Fehlerbehandlung
error_reporting(E_ALL);
ini_set('display_errors', 0);
ini_set('log_errors', 1);

// Datenbank-Konfiguration
define('DB_HOST', 'localhost');
define('DB_NAME', 'DEINE_DATENBANK');
define('DB_USER', 'DEIN_USER');
define('DB_PASS', 'DEIN_PASSWORT');

// API-Sicherheit
define('API_KEY', 'DEIN_GERAET_API_KEY');

// Schlüssel auch als URL-Parameter annehmen? URLs landen in Server-Logs, deshalb
// nur auf true setzen, wenn der Webserver den Header X-API-Key entfernt.
define('ALLOW_API_KEY_IN_URL', false);

// Web-Interface Passwort. Hash erzeugen mit:
//   php -r 'echo password_hash(readline("Passwort: "), PASSWORD_DEFAULT), PHP_EOL;'
// Ein alter SHA-256-Hash funktioniert weiterhin.
define('WEB_PASSWORD_HASH', 'DEIN_PASSWORD_HASH');

// Timezone
date_default_timezone_set('Europe/Berlin');

// Session-Konfiguration
ini_set('session.cookie_httponly', 1);
ini_set('session.cookie_secure', 1); // Nur über HTTPS
ini_set('session.cookie_samesite', 'Strict');
