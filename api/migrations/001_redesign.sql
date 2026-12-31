-- Einmalig auf der bestehenden Datenbank ausführen, VOR dem Hochladen der neuen API.
-- Vorher sichern! Die alte API und die alte Pi-Software laufen danach weiter.

SET NAMES utf8mb4;

ALTER TABLE status
    ADD COLUMN ventilating TINYINT(1) NOT NULL DEFAULT 0 COMMENT '1 = zeitgesteuerte Lüftung läuft',
    ADD COLUMN alerts TEXT DEFAULT NULL COMMENT 'Warnungen des Pi als JSON-Liste',
    ADD COLUMN last_seen TIMESTAMP NULL DEFAULT NULL COMMENT 'Letzter Kontakt des Pi';

ALTER TABLE gate_status
    ADD COLUMN position_known TINYINT(1) NOT NULL DEFAULT 1 COMMENT '0 = Position unbekannt',
    ADD COLUMN moving VARCHAR(5) DEFAULT NULL COMMENT 'OPEN, CLOSE oder NULL';

ALTER TABLE commands
    MODIFY COLUMN status ENUM('pending', 'executing', 'completed', 'failed', 'expired') DEFAULT 'pending';

CREATE TABLE IF NOT EXISTS login_failures (
    id INT PRIMARY KEY AUTO_INCREMENT,
    ip VARCHAR(45) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_ip_created (ip, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Fehlte bisher im Schema; auf dem laufenden Server existiert sie schon.
CREATE TABLE IF NOT EXISTS system_settings (
    setting_key VARCHAR(50) PRIMARY KEY,
    setting_value VARCHAR(255) NOT NULL,
    setting_type VARCHAR(20) NOT NULL DEFAULT 'string',
    description VARCHAR(255) DEFAULT NULL,
    category VARCHAR(50) NOT NULL DEFAULT 'general',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO system_settings (setting_key, setting_value, setting_type, description, category) VALUES
('MOTOR_OVERRUN', '10', 'int', 'Nachlauf in den Endschalter (Sekunden)', 'motor'),
('CONTROL_INTERVAL', '180', 'int', 'Abstand zwischen zwei Regelschritten (Sekunden)', 'temperature'),
('WATER_OFFLINE_MINUTES', '30', 'int', 'Bewässerung aus nach Minuten ohne Serverkontakt (0 = nie)', 'network');

-- Nur wenn noch der alte Standardwert eingestellt ist
UPDATE system_settings SET setting_value = '2' WHERE setting_key = 'INTERVAL_FAST' AND setting_value = '3';
