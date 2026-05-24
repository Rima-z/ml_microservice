# WaveOn IoT — Anomaly Detection Microservice

Microservice Python de détection d'anomalies en **temps réel** via Kafka,
avec stockage PostgreSQL et alertes Email/Webhook.

---

## Architecture

```
Kafka topic
  building.sensor.readings
        │
        ▼
  AnomalyConsumer          (app/consumer.py)
  ┌─────────────────────────────────────────┐
  │  Buffer KAFKA_BATCH_SIZE messages       │
  │                                         │
  │  ┌──────────────────────────────────┐   │
  │  │  Règles simples (detectors.py)   │   │
  │  │  spike | frozen | out_of_range   │   │
  │  │  unstable                        │   │
  │  └──────────────────────────────────┘   │
  │  ┌──────────────────────────────────┐   │
  │  │  Isolation Forest (1 modèle/     │   │
  │  │  salle) + explication intelligente│  │
  │  └──────────────────────────────────┘   │
  └─────────────────────────────────────────┘
        │
        ├──▶ PostgreSQL  anomaly_alerts
        ├──▶ Email SMTP  (batch)
        └──▶ Webhook     (par alerte)
```

---

## Format des messages Kafka

```json
{
  "sensor_id":   "temp-001",
  "sensor_type": "temperature",
  "room_name":   "Salle Réunion A",
  "measured_at": "2025-06-01T14:32:00Z",
  "value":       23.7,
  "unit":        "°C"
}
```

Champs supportés pour `sensor_type` :
`temperature` | `humidity` | `energy` | `occupancy` | `luminosity`

---

## Installation & démarrage

### 1. Prérequis

```bash
pip install -r requirements.txt
```

### 2. Configuration

Copiez et éditez le fichier `.env` (déjà pré-rempli avec vos paramètres).

### 3. Placer le CSV d'entraînement

```bash
mkdir -p data
cp /chemin/vers/sensor_measurements_raw.csv data/
```

### 4. Entraîner les modèles

```bash
python scripts/train.py
# → génère models/if_models.pkl et models/profiler.pkl
```

### 5. Démarrer le service

```bash
python main.py
```

---

## Démarrage avec Docker

```bash
# Build
docker-compose build

# Entraînement (une seule fois)
docker-compose run --rm anomaly-service python scripts/train.py

# Démarrage
docker-compose up -d anomaly-service
```

---

## Schéma PostgreSQL créé automatiquement

```sql
CREATE TABLE anomaly_alerts (
    id              BIGSERIAL PRIMARY KEY,
    sensor_id       TEXT,
    sensor_type     TEXT,
    room_name       TEXT,
    anomaly_type    TEXT,        -- spike | frozen | out_of_range | unstable | multivariate
    severity        TEXT,        -- critical | high | medium | low
    value           DOUBLE PRECISION,
    z_score         DOUBLE PRECISION,
    detail          TEXT,        -- explication lisible
    action          TEXT,        -- mesure recommandée
    detected_at     TIMESTAMPTZ,
    acknowledged    BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
```

### Requêtes utiles pour le frontend

```sql
-- Alertes non acquittées, les plus récentes d'abord
SELECT * FROM anomaly_alerts
WHERE acknowledged = FALSE
ORDER BY detected_at DESC
LIMIT 50;

-- Compter par sévérité
SELECT severity, COUNT(*) FROM anomaly_alerts
WHERE detected_at > NOW() - INTERVAL '24 hours'
GROUP BY severity;

-- Acquitter une alerte
UPDATE anomaly_alerts SET acknowledged = TRUE WHERE id = $1;
```

---

## Réentraînement automatique

Configurable via `.env` :
- `RETRAIN_EVERY_HOURS=24` → réentraîne toutes les 24h depuis PostgreSQL
- `TRAINING_WINDOW_DAYS=30` → utilise les 30 derniers jours
- `RETRAIN_EVERY_HOURS=0` → désactivé

---

## Variables d'environnement

| Variable | Description | Défaut |
|---|---|---|
| `KAFKA_BATCH_SIZE` | Nbre de messages avant traitement | `30` |
| `CONTAMINATION` | Taux d'anomalies attendu (IF) | `0.01` |
| `RETRAIN_EVERY_HOURS` | Fréquence de réentraînement | `24` |
| `WEBHOOK_URL` | URL webhook (vide = désactivé) | — |
| `SMTP_*` / `ALERT_*` | Config email | — |
