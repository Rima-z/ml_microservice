"""
profiler.py — Profils baseline par capteur (moyenne, std, percentiles)
Identique au Bloc 3 du notebook, extrait en classe réutilisable.
"""
import logging
import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


class BaselineProfiler:
    """Calcule les statistiques normales par capteur."""

    def __init__(self):
        self.profiles: dict = {}        # sensor_id → stats dict
        self.room_profiles: dict = {}   # room_name → feature stats (pour IF)

    # ── Entraînement ────────────────────────────────────────
    def fit(self, df: pd.DataFrame):
        """Calcule les profils capteur et salle à partir d'un DataFrame brut."""
        self.profiles = {}
        self.room_profiles = {}

        # Profils par capteur (pour les règles simples)
        for sensor_id, group in df.groupby("sensor_id"):
            vals = group["value"].dropna()
            if len(vals) < 5:
                continue
            self.profiles[sensor_id] = {
                "mean":        float(vals.mean()),
                "std":         float(vals.std()),
                "p05":         float(vals.quantile(0.05)),
                "p25":         float(vals.quantile(0.25)),
                "p75":         float(vals.quantile(0.75)),
                "p95":         float(vals.quantile(0.95)),
                "median":      float(vals.median()),
                "count":       int(len(vals)),
                "sensor_type": group["sensor_type"].iloc[0],
                "room_name":   group["room_name"].iloc[0],
            }

        # Profils par salle (pour l'explication IF)
        pivot = self._pivot(df)
        feature_cols = [
            "energy", "humidity", "temperature", "occupancy", "luminosity",
            "energy_delta", "temperature_delta", "humidity_delta",
        ]
        for room, grp in pivot.groupby("room_name"):
            entry = {}
            for col in feature_cols:
                if col in grp.columns:
                    vals = grp[col].dropna()
                    if len(vals) > 3:
                        entry[f"{col}_mean"] = float(vals.mean())
                        entry[f"{col}_std"]  = float(vals.std())
            self.room_profiles[room] = entry

        logger.info(
            f"✅ Profils calculés — {len(self.profiles)} capteurs | "
            f"{len(self.room_profiles)} salles"
        )

    # ── Helpers ─────────────────────────────────────────────
    def get(self, sensor_id: str) -> dict | None:
        return self.profiles.get(sensor_id)

    def z_score(self, sensor_id: str, value: float) -> float | None:
        p = self.get(sensor_id)
        if p is None or p["std"] == 0:
            return None
        return (value - p["mean"]) / p["std"]

    def room_stats(self, room_name: str) -> dict:
        return self.room_profiles.get(room_name, {})

    # ── Pivot interne ────────────────────────────────────────
    @staticmethod
    def _pivot(df: pd.DataFrame) -> pd.DataFrame:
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
