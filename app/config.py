"""
config.py — Chargement centralisé de la configuration depuis .env
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ── Base de données ───────────────────────────────────────────
DB_HOST     = os.getenv("DB_HOST", "localhost")
DB_PORT     = int(os.getenv("DB_PORT", 5432))
DB_NAME     = os.getenv("DB_NAME", "buildingdb")
DB_USER     = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

DB_URL = f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
DB_DSN = f"host={DB_HOST} port={DB_PORT} dbname={DB_NAME} user={DB_USER} password={DB_PASSWORD}"

# ── CSV d'entraînement ────────────────────────────────────────
CSV_TRAIN_PATH = os.getenv("CSV_TRAIN_PATH", "data/sensor_measurements_raw.csv")

# ── Kafka ─────────────────────────────────────────────────────
KAFKA_BOOTSTRAP  = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
KAFKA_TOPIC      = os.getenv("KAFKA_TOPIC", "building.sensor.readings")
KAFKA_GROUP_ID   = os.getenv("KAFKA_GROUP_ID", "anomaly-service-group")
KAFKA_BATCH_SIZE = int(os.getenv("KAFKA_BATCH_SIZE", 30))

# ── Réentraînement automatique ────────────────────────────────
RETRAIN_EVERY_HOURS  = int(os.getenv("RETRAIN_EVERY_HOURS", 24))
TRAINING_WINDOW_DAYS = int(os.getenv("TRAINING_WINDOW_DAYS", 30))

# ── Isolation Forest ──────────────────────────────────────────
CONTAMINATION = float(os.getenv("CONTAMINATION", 0.01))

# ── Alertes Webhook ───────────────────────────────────────────
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")

# ── Alertes Email SMTP ────────────────────────────────────────
SMTP_HOST     = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT     = int(os.getenv("SMTP_PORT", 587))
SMTP_USER     = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
ALERT_FROM    = os.getenv("ALERT_FROM", "")
ALERT_TO      = os.getenv("ALERT_TO", "")
