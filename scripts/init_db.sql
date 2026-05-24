-- ============================================================
-- WaveOn IoT — Anomaly Detection Service
-- Script d'initialisation de la base de données
-- À exécuter dans pgAdmin sur la base : buildingdb
-- ============================================================

-- 1. Création de la table
CREATE TABLE IF NOT EXISTS anomaly_alerts (
    id              BIGSERIAL PRIMARY KEY,
    sensor_id       TEXT,
    sensor_type     TEXT,
    room_name       TEXT,
    anomaly_type    TEXT        NOT NULL,
    severity        TEXT        NOT NULL,
    value           DOUBLE PRECISION,
    z_score         DOUBLE PRECISION,
    detail          TEXT,
    action          TEXT,
    detected_at     TIMESTAMPTZ NOT NULL,
    acknowledged    BOOLEAN     DEFAULT FALSE,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Index
CREATE INDEX IF NOT EXISTS idx_alerts_room     ON anomaly_alerts(room_name);
CREATE INDEX IF NOT EXISTS idx_alerts_severity ON anomaly_alerts(severity);
CREATE INDEX IF NOT EXISTS idx_alerts_detected ON anomaly_alerts(detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_ack      ON anomaly_alerts(acknowledged);

-- 3. Vérification
SELECT 'Table anomaly_alerts créée avec succès ✅' AS status;
SELECT column_name, data_type FROM information_schema.columns
WHERE table_name = 'anomaly_alerts'
ORDER BY ordinal_position;
