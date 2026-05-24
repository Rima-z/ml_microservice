"""
main.py — Point d'entrée du microservice

Lance en parallèle :
  - Thread 1 : Consommateur Kafka (détection temps réel)
  - Thread 2 : API REST FastAPI sur le port 8085 (lecture frontend)
"""
import logging
import pickle
import signal
import sys
import threading
from pathlib import Path

import uvicorn

from app.config   import KAFKA_TOPIC, KAFKA_BOOTSTRAP
from app.consumer import AnomalyConsumer
from app import isolation_forest as IF

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("main")


def load_profiler():
    path = Path("models/profiler.pkl")
    if not path.exists():
        logger.error("❌ models/profiler.pkl introuvable — lancez d'abord : python scripts/train.py")
        sys.exit(1)
    with open(path, "rb") as f:
        return pickle.load(f)


def main():
    logger.info("=" * 60)
    logger.info("  WaveOn IoT — Anomaly Detection Microservice")
    logger.info(f"  Kafka  : {KAFKA_BOOTSTRAP} → {KAFKA_TOPIC}")
    logger.info("  API    : http://localhost:8085")
    logger.info("=" * 60)

    # ── Chargement des modèles ───────────────────────────────
    models   = IF.load_models()
    profiler = load_profiler()
    logger.info(f"✅ Modèles chargés : {list(models.keys())}")

    # ── Thread 1 : Kafka consumer ────────────────────────────
    consumer = AnomalyConsumer(models=models, profiler=profiler)

    kafka_thread = threading.Thread(
        target=consumer.run,
        name="kafka-consumer",
        daemon=True,
    )

    # ── Thread 2 : FastAPI (uvicorn) ─────────────────────────
    api_config = uvicorn.Config(
        "app.api:app",
        host="0.0.0.0",
        port=8085,
        log_level="warning",   # évite les logs uvicorn trop verbeux
        access_log=False,
    )
    api_server = uvicorn.Server(api_config)

    api_thread = threading.Thread(
        target=api_server.run,
        name="fastapi-server",
        daemon=True,
    )

    # ── Gestion arrêt propre ─────────────────────────────────
    def _shutdown(sig, frame):
        logger.info("🛑 Signal reçu — arrêt en cours…")
        consumer.stop()
        api_server.should_exit = True

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT,  _shutdown)

    # ── Démarrage ────────────────────────────────────────────
    kafka_thread.start()
    api_thread.start()
    logger.info("🚀 Kafka consumer + API REST démarrés")

    kafka_thread.join()
    api_thread.join()
    logger.info("👋 Microservice arrêté proprement")


if __name__ == "__main__":
    main()
