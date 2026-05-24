"""
isolation_forest.py — Modèle Isolation Forest par salle
+ moteur d'explication intelligente (Bloc 5 du notebook enrichi)
"""
import logging
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from app.config import CONTAMINATION

logger = logging.getLogger(__name__)

MODEL_PATH = Path("models/if_models.pkl")

FEATURE_COLS = [
    "energy", "humidity", "temperature", "occupancy", "luminosity",
    "energy_delta", "temperature_delta", "humidity_delta",
    "hour_sin", "hour_cos",
]

FEATURES_REELLES = [
    "energy", "humidity", "temperature", "occupancy", "luminosity",
    "energy_delta", "temperature_delta", "humidity_delta",
]

HEURE_NUIT = (0, 6)
HEURE_PEAK = (8, 18)


# ─────────────────────────────────────────────────────────────
# Entraînement
# ─────────────────────────────────────────────────────────────

def build_pivot(df: pd.DataFrame) -> pd.DataFrame:
    pivot = df.pivot_table(
        index=["room_name", "measured_at"],
        columns="sensor_type",
        values="value",
        aggfunc="mean",
    ).reset_index()
    for col in ["energy", "temperature", "humidity"]:
        if col in pivot.columns:
            pivot[f"{col}_delta"] = pivot.groupby("room_name")[col].diff().abs()
    pivot["hour_sin"] = np.sin(2 * np.pi * pivot["measured_at"].dt.hour / 24)
    pivot["hour_cos"] = np.cos(2 * np.pi * pivot["measured_at"].dt.hour / 24)
    return pivot


def train(df: pd.DataFrame, contamination: float = CONTAMINATION) -> dict:
    """
    Entraîne un modèle IF par salle.
    Retourne un dict room_name → (model, feature_list).
    """
    pivot = build_pivot(df)
    models = {}
    for room, group in pivot.groupby("room_name"):
        cols_ok = [
            c for c in FEATURE_COLS
            if c in group.columns and group[c].notna().sum() > 10
        ]
        if len(cols_ok) < 2:
            logger.warning(f"⚠ {room} ignorée — pas assez de features ({len(cols_ok)})")
            continue
        X = group[cols_ok].dropna()
        if len(X) < 10:
            logger.warning(f"⚠ {room} ignorée — trop peu de lignes ({len(X)})")
            continue
        model = IsolationForest(
            n_estimators=200,
            contamination=contamination,
            random_state=42,
            max_samples="auto",
        )
        model.fit(X)
        models[room] = (model, cols_ok)
        logger.info(f"✅ IF entraîné : {room} | {len(X)} pts | {len(cols_ok)} features")
    return models


def save_models(models: dict):
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(MODEL_PATH, "wb") as f:
        pickle.dump(models, f)
    logger.info(f"💾 Modèles sauvegardés → {MODEL_PATH}")


def load_models() -> dict:
    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Aucun modèle trouvé à {MODEL_PATH}. "
            "Lancez d'abord : python scripts/train.py"
        )
    with open(MODEL_PATH, "rb") as f:
        models = pickle.load(f)
    logger.info(f"✅ Modèles chargés : {list(models.keys())}")
    return models


# ─────────────────────────────────────────────────────────────
# Prédiction sur un batch de mesures
# ─────────────────────────────────────────────────────────────

def predict_batch(df: pd.DataFrame, models: dict, profiler) -> list[dict]:
    """
    Détecte les anomalies multivariées sur un DataFrame brut.
    Retourne une liste de dicts prêts pour insert_alerts_batch().
    """
    pivot = build_pivot(df)
    results = []

    for room, group in pivot.groupby("room_name"):
        if room not in models:
            continue
        model, cols_ok = models[room]
        X = group[cols_ok].dropna()
        if X.empty:
            continue

        scores = model.decision_function(X)
        preds  = model.predict(X)

        for idx, (score, pred) in enumerate(zip(scores, preds)):
            if pred != -1:
                continue
            row = group.iloc[idx]

            # Filtre fiabilité ≥2 features réelles
            nb_real = sum(
                1 for c in FEATURES_REELLES
                if c in row.index and pd.notna(row[c])
            )
            if nb_real < 2:
                continue

            detail, action = _explain(row, score, profiler.room_stats(room))
            severity = (
                "critical" if score < -0.30
                else "high" if score < -0.15
                else "medium"
            )

            results.append({
                "sensor_id":    f"{room}--if",
                "sensor_type":  "multivariate",
                "room_name":    room,
                "anomaly_type": "multivariate",
                "severity":     severity,
                "value":        0.0,
                "z_score":      round(float(score), 4),
                "detail":       detail,
                "action":       action,
                "detected_at":  row["measured_at"],
            })

    logger.debug(f"IF : {len(results)} anomalie(s) multivariée(s)")
    return results


# ─────────────────────────────────────────────────────────────
# Moteur d'explication intelligente
# ─────────────────────────────────────────────────────────────

def _explain(row: pd.Series, score: float, stats: dict) -> tuple[str, str]:
    """
    Analyse pourquoi ce point est isolé et génère :
    - detail : phrase lisible décrivant les anomalies observées
    - action : mesure corrective recommandée
    """
    heure  = row["measured_at"].hour if hasattr(row["measured_at"], "hour") else None
    clues  = []
    actions = []

    # ── Température ──────────────────────────────────────────
    temp = _val(row, "temperature")
    if temp is not None:
        mu, sd = stats.get("temperature_mean"), stats.get("temperature_std")
        if mu and sd and sd > 0:
            z = (temp - mu) / sd
            if z > 3:
                clues.append(
                    f"température anormalement haute ({temp:.1f}°C, +{z:.1f}σ "
                    f"par rapport à la normale de {mu:.1f}°C pour cette salle)"
                )
                actions.append("Vérifier la climatisation / possible surchauffe équipement")
            elif z < -3:
                clues.append(
                    f"température anormalement basse ({temp:.1f}°C, {z:.1f}σ "
                    f"vs normale {mu:.1f}°C)"
                )
                actions.append("Vérifier le chauffage ou une fenêtre ouverte")
            elif abs(z) > 1.5:
                clues.append(f"température légèrement hors norme ({temp:.1f}°C vs {mu:.1f}°C)")

    # ── Humidité ─────────────────────────────────────────────
    hum = _val(row, "humidity")
    if hum is not None:
        mu, sd = stats.get("humidity_mean"), stats.get("humidity_std")
        if mu and sd and sd > 0:
            z = (hum - mu) / sd
            if z > 3:
                clues.append(f"humidité excessive ({hum:.1f}%, +{z:.1f}σ vs normale {mu:.1f}%)")
                actions.append("Contrôler fuites / activer déshumidificateur")
            elif z < -3:
                clues.append(f"air trop sec ({hum:.1f}%, {z:.1f}σ vs normale {mu:.1f}%)")
                actions.append("Vérifier le système de ventilation / humidificateur")

    # ── Énergie ──────────────────────────────────────────────
    nrj = _val(row, "energy")
    if nrj is not None:
        mu, sd = stats.get("energy_mean"), stats.get("energy_std")
        if mu and sd and sd > 0:
            z = (nrj - mu) / sd
            if z > 3:
                clues.append(
                    f"consommation énergétique très élevée ({nrj:.1f}, +{z:.1f}σ "
                    f"vs normale {mu:.1f})"
                )
                actions.append("Auditer les appareils actifs / détecter équipement défectueux")
            elif z < -2:
                clues.append(
                    f"consommation anormalement faible ({nrj:.1f} vs normale {mu:.1f}) "
                    f"— possible panne silencieuse"
                )
                actions.append("Vérifier si l'équipement est éteint ou en panne")

    # ── Delta énergie ────────────────────────────────────────
    d_nrj = _val(row, "energy_delta")
    if d_nrj is not None:
        mu, sd = stats.get("energy_delta_mean"), stats.get("energy_delta_std")
        if mu and sd and sd > 0 and (d_nrj - mu) / sd > 2.5:
            clues.append(f"variation d'énergie soudaine (Δ={d_nrj:.1f} vs normale Δ={mu:.1f})")
            actions.append("Inspecter mise en marche anormale d'un équipement")

    # ── Delta température ────────────────────────────────────
    d_temp = _val(row, "temperature_delta")
    if d_temp is not None:
        mu, sd = stats.get("temperature_delta_mean"), stats.get("temperature_delta_std")
        if mu and sd and sd > 0 and (d_temp - mu) / sd > 2.5:
            clues.append(f"variation thermique rapide (Δ={d_temp:.2f}°C en un relevé)")
            actions.append("Inspecter source de chaleur ou courant d'air soudain")

    # ── Occupation × heure ───────────────────────────────────
    occ = _val(row, "occupancy")
    if occ is not None and heure is not None:
        if occ > 0 and HEURE_NUIT[0] <= heure < HEURE_NUIT[1]:
            clues.append(
                f"présence détectée en pleine nuit ({heure}h00) "
                f"alors que la salle devrait être vide"
            )
            actions.append("Vérifier accès non autorisé / fausse détection capteur occupancy")
        elif occ == 0 and HEURE_PEAK[0] <= heure < HEURE_PEAK[1] and nrj and nrj > 0:
            clues.append(
                f"salle vide en heure ouvrée ({heure}h00) "
                f"mais consommation électrique active ({nrj:.1f})"
            )
            actions.append("Vérifier équipements laissés allumés inutilement")

    # ── Luminosité ───────────────────────────────────────────
    lum = _val(row, "luminosity")
    if lum is not None:
        mu, sd = stats.get("luminosity_mean"), stats.get("luminosity_std")
        if mu and sd and sd > 0:
            z = (lum - mu) / sd
            if occ == 0 and lum > mu + sd and heure is not None and HEURE_NUIT[0] <= heure < HEURE_NUIT[1]:
                clues.append(f"lumière allumée la nuit avec salle vide ({lum:.0f} lux)")
                actions.append("Vérifier la gestion automatique de l'éclairage")
            elif z > 3:
                clues.append(f"luminosité anormalement haute ({lum:.0f} lux, +{z:.1f}σ)")

    # ── Contexte horaire ─────────────────────────────────────
    if heure is not None:
        if HEURE_NUIT[0] <= heure < HEURE_NUIT[1]:
            clues.append(f"activité détectée en horaire nuit ({heure}h00)")
        elif not (HEURE_PEAK[0] <= heure < HEURE_PEAK[1]):
            clues.append(f"heure hors pic ({heure}h00 — hors heures ouvrées)")

    # ── Fallback : combinaison subtile ───────────────────────
    if not clues:
        clues.append(
            f"combinaison inhabituelle entre capteurs de la salle "
            f"(aucune variable extrême seule, mais leur conjonction est rare — "
            f"score IF={score:.3f})"
        )
        actions.append("Surveiller les relevés suivants pour confirmer une tendance")

    detail = "⚠ " + " | ".join(clues)
    action = " → ".join(dict.fromkeys(actions))  # déduplique tout en gardant l'ordre
    return detail, action


def _val(row: pd.Series, col: str):
    """Retourne la valeur ou None si absente/NaN."""
    if col not in row.index:
        return None
    v = row[col]
    return None if pd.isna(v) else float(v)
