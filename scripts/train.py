"""
scripts/train.py — Entraînement initial depuis le CSV historique

Usage :
    python scripts/train.py
    python scripts/train.py --csv data/autre_fichier.csv --contamination 0.02
"""
import argparse
import logging
import pickle
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from app.config import CSV_TRAIN_PATH, CONTAMINATION
from app import isolation_forest as IF
from app.profiler import BaselineProfiler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("train")


def load_csv(path: str) -> pd.DataFrame:
    logger.info(f"📂 Chargement CSV : {path}")
    df = pd.read_csv(path)
    df["measured_at"] = pd.to_datetime(df["measured_at"], utc=True)
    df["value"]       = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["value"])
    logger.info(
        f"   → {len(df)} lignes | "
        f"{df['sensor_id'].nunique()} capteurs | "
        f"{df['room_name'].nunique()} salles"
    )
    return df


def main():
    parser = argparse.ArgumentParser(description="Entraîne les modèles IF depuis un CSV")
    parser.add_argument("--csv",           default=CSV_TRAIN_PATH,  help="Chemin du CSV")
    parser.add_argument("--contamination", default=CONTAMINATION, type=float)
    args = parser.parse_args()

    # 1. Chargement CSV
    df = load_csv(args.csv)

    # 2. Profils baseline
    profiler = BaselineProfiler()
    profiler.fit(df)

    # 3. Entraînement IF
    models = IF.train(df, args.contamination)
    if not models:
        logger.error("❌ Aucun modèle entraîné — vérifiez le CSV")
        sys.exit(1)

    # 4. Sauvegarde modèles
    IF.save_models(models)

    # 5. Sauvegarde profiler
    Path("models").mkdir(exist_ok=True)
    with open("models/profiler.pkl", "wb") as f:
        pickle.dump(profiler, f)
    logger.info("💾 Profiler sauvegardé → models/profiler.pkl")

    logger.info(
        f"\n✅ Entraînement terminé !\n"
        f"   Modèles  : models/if_models.pkl\n"
        f"   Profiler : models/profiler.pkl\n"
        f"   Salles   : {list(models.keys())}\n"
        f"   ⚠ N'oublie pas d'exécuter scripts/init_db.sql dans pgAdmin avant python main.py"
    )


if __name__ == "__main__":
    main()
