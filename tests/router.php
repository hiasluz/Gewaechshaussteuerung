<?php
// Nur für Tests: php -S 127.0.0.1:8099 -t web tests/router.php
if (strpos($_SERVER['REQUEST_URI'], '/api/') === 0) {
    $_SERVER['SCRIPT_NAME'] = '/api/index.php';
    require __DIR__ . '/../api/index.php';
    return true;
}
return false;
