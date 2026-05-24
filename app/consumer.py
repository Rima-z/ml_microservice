"""
consumer.py — Consommateur Kafka temps réel
Reçoit les mesures capteur → détecte anomalies → stocke + notifie
"""
import json
import logging
import threading
import time
from datetime import datetime, timezone, timedelta

import pandas as pd
from kafka import KafkaConsumer

from app.config import (
    KAFKA_BOOTSTRAP, KAFKA_TOPIC, KAFKA_GROUP_ID, KAFKA_BATCH_SIZE,
    RETRAIN_EVERY_HOURS, TRAINING_WINDOW_DAYS, CONTAMINATION,
)
from app.database  import insert_alerts_batch, fetch_recent_training_data
from app.detectors import run_all_rules
from app.notifier  import notify_all
from app import isolation_forest as IF

logger = logging.getLogger(__name__)


class AnomalyConsumer:
    """
    Consomme le topic Kafka `building.sensor.readings`,
    accumule les mesures dans un buffer, puis à chaque KAFKA_BATCH_SIZE
    messages déclenche la détection complète (règles + IF).
    """

    def __init__(self, models: dict, profiler):
        self.models   = models
        self.profiler = profiler
        self.buffer: list[dict] = []
        self._last_retrain = datetime.now(tz=timezone.utc)
        self._lock  = threading.Lock()
        self._stop  = threading.Event()

        self.consumer = KafkaConsumer(
            KAFKA_TOPIC,
            bootstrap_servers=KAFKA_BOOTSTRAP,
            group_id=KAFKA_GROUP_ID,
            auto_offset_reset="latest",
            enable_auto_commit=True,
            value_deserializer=lambda b: json.loads(b.decode("utf-8")),
            consumer_timeout_ms=1000,   # permet de checker _stop régulièrement
        )
        logger.info(
            f"🚀 Consommateur Kafka démarré — "
            f"topic={KAFKA_TOPIC} | batch={KAFKA_BATCH_SIZE}"
        )

    # ── Boucle principale ────────────────────────────────────
    def run(self):
        try:
            while not self._stop.is_set():
                for msg in self.consumer:
                    if self._stop.is_set():
                        break
                    self._handle_message(msg.value)
                    if len(self.buffer) >= KAFKA_BATCH_SIZE:
                        self._process_batch()

                # Vider le buffer si timeout sans nouveaux messages
                if self.buffer:
                    self._process_batch()

                # Réentraînement périodique
                self._maybe_retrain()

        except KeyboardInterrupt:
            logger.info("🛑 Arrêt demandé par l'utilisateur")
        finally:
            self.consumer.close()
            logger.info("✅ Consommateur Kafka fermé proprement")

    def stop(self):
        self._stop.set()

    # ── Parsing d'un message Kafka ───────────────────────────
    def _handle_message(self, payload: dict):
        """
        Compatible avec le format publié par building-service (camelCase) :
        {
          "sensorId":   "temp-001",       ← camelCase (Jackson @JsonProperty)
          "sensorType": "temperature",
          "roomName":   "Salle Réunion A",
          "measuredAt": "2025-06-01T14:32:00Z",
          "value":      23.7,
          "unit":       "°C",
          "status":     "ok",
          "label":      "Capteur Temp 1",
          "ifcGlobalId": "3Abc..."
        }
        Les champs snake_case sont aussi acceptés pour compatibilité.
        """
        try:
            # ── Résolution camelCase → snake_case ──────────────
            sensor_id   = payload.get("sensorId")   or payload.get("sensor_id")
            sensor_type = payload.get("sensorType") or payload.get("sensor_type")
            room_name   = payload.get("roomName")   or payload.get("room_name", "unknown")
            raw_ts      = payload.get("measuredAt") or payload.get("measured_at")
            value       = payload.get("value")
            unit        = payload.get("unit", "")

            if sensor_id is None or sensor_type is None or value is None:
                raise KeyError(f"Champs obligatoires manquants : sensorId/sensorType/value")

            # ── Parsing de measuredAt (ISO string ou epoch secondes) ──
            if raw_ts is None:
                measured_at = datetime.now(tz=timezone.utc)
            elif isinstance(raw_ts, (int, float)):
                measured_at = pd.to_datetime(raw_ts, unit="s", utc=True)
            else:
                measured_at = pd.to_datetime(str(raw_ts), utc=True)

            self.buffer.append({
                "sensor_id":   str(sensor_id),
                "sensor_type": str(sensor_type),
                "room_name":   str(room_name),
                "measured_at": measured_at,
                "value":       float(value),
                "unit":        str(unit),
            })
        except (KeyError, ValueError, TypeError) as e:
            logger.warning(f"⚠ Message ignoré (parsing) : {e} — payload={payload}")

    # ── Traitement d'un batch ────────────────────────────────
    def _process_batch(self):
        with self._lock:
            if not self.buffer:
                return
            batch      = self.buffer.copy()
            self.buffer = []

        df = pd.DataFrame(batch)
        logger.info(f"📦 Batch reçu : {len(df)} mesures — traitement en cours…")

        # ── Règles simples ───────────────────────────────────
        rule_alerts = run_all_rules(df, self.profiler)

        # ── Isolation Forest ─────────────────────────────────
        if_alerts = IF.predict_batch(df, self.models, self.profiler)

        all_alerts = rule_alerts + if_alerts

        if not all_alerts:
            logger.info("✅ Aucune anomalie détectée dans ce batch")
            return

        # ── Stockage PostgreSQL ──────────────────────────────
        insert_alerts_batch(all_alerts)

        # ── Notifications ────────────────────────────────────
        notify_all(all_alerts)

        # ── Log récapitulatif ────────────────────────────────
        for a in all_alerts:
            logger.warning(
                f"🚨 [{a['severity'].upper()}] {a['room_name']} | "
                f"{a['anomaly_type']} | {a['detail'][:100]}"
            )

    # ── Réentraînement automatique ───────────────────────────
    def _maybe_retrain(self):
        if RETRAIN_EVERY_HOURS <= 0:
            return
        now  = datetime.now(tz=timezone.utc)
        diff = (now - self._last_retrain).total_seconds() / 3600
        if diff < RETRAIN_EVERY_HOURS:
            return

        logger.info("🔄 Réentraînement automatique du modèle IF…")
        try:
            df_train = fetch_recent_training_data(TRAINING_WINDOW_DAYS)
            if len(df_train) < 100:
                logger.warning("⚠ Pas assez de données pour réentraîner — ignoré")
                return
            self.profiler.fit(df_train)
            new_models = IF.train(df_train, CONTAMINATION)
            IF.save_models(new_models)
            with self._lock:
                self.models = new_models
            self._last_retrain = now
            logger.info("✅ Réentraînement terminé")
        except Exception as e:
            logger.error(f"❌ Réentraînement échoué : {e}")
