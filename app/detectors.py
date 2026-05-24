"""
detectors.py — Détecteurs à règles simples (Bloc 4 du notebook)
Spike | Frozen | Out-of-range | Instability
"""
import logging
from datetime import datetime, timezone

import pandas as pd

logger = logging.getLogger(__name__)

# ── Seuils métier ─────────────────────────────────────────────
THRESHOLDS = {
    "energy": {
        "max_delta_per_min": 20,
        "frozen_minutes":    120,
    },
    "temperature": {
        "min_value":         10.0,
        "max_value":         40.0,
        "max_delta_per_min":  3.0,
        "frozen_minutes":    180,
    },
    "humidity": {
        "min_value":         10.0,
        "max_value":         95.0,
        "frozen_minutes":    180,
    },
    "occupancy": {
        "max_value":          1,
        "frozen_minutes":    480,
    },
    "luminosity": {
        "frozen_minutes":   1440,
    },
}

ACTION_MAP = {
    "out_of_range": "Vérifier la plage de fonctionnement du capteur / recalibrer",
    "spike":        "Inspecter la source du pic (équipement, capteur défectueux, court-circuit)",
    "frozen":       "Contrôler la connectivité du capteur — probable panne ou déconnexion",
    "unstable":     "Analyser la tendance sur 24h — recalibrage ou remplacement du capteur conseillé",
}


def _base(row: pd.Series, sensor_id: str, stype: str, profiler,
          anomaly_type: str, severity: str, value: float,
          z_score, detail: str) -> dict:
    return {
        "sensor_id":    sensor_id,
        "sensor_type":  stype,
        "room_name":    row["room_name"],
        "anomaly_type": anomaly_type,
        "severity":     severity,
        "value":        value,
        "z_score":      z_score,
        "detail":       detail,
        "action":       ACTION_MAP.get(anomaly_type, "Surveiller les prochaines mesures"),
        "detected_at":  row["measured_at"],
    }


# ── Règle 1 : Hors plage physique ────────────────────────────
def check_range(df: pd.DataFrame, profiler) -> list[dict]:
    results = []
    for sensor_id, group in df.groupby("sensor_id"):
        stype = group["sensor_type"].iloc[0]
        cfg   = THRESHOLDS.get(stype, {})
        lo    = cfg.get("min_value")
        hi    = cfg.get("max_value")
        if lo is None and hi is None:
            continue
        for _, row in group.iterrows():
            v = row["value"]
            if (lo is not None and v < lo) or (hi is not None and v > hi):
                direction = "trop bas" if (lo and v < lo) else "trop haut"
                detail = (
                    f"Valeur {v:.2f} hors plage autorisée [{lo}, {hi}] "
                    f"({direction}) — plage normale du capteur {stype}"
                )
                results.append(_base(
                    row, sensor_id, stype, profiler,
                    "out_of_range", "high", v,
                    profiler.z_score(sensor_id, v), detail
                ))
    return results


# ── Règle 2 : Pic brutal ──────────────────────────────────────
def check_spike(df: pd.DataFrame, profiler) -> list[dict]:
    results = []
    for sensor_id, group in df.groupby("sensor_id"):
        stype     = group["sensor_type"].iloc[0]
        cfg       = THRESHOLDS.get(stype, {})
        max_delta = cfg.get("max_delta_per_min")
        if max_delta is None or len(group) < 2:
            continue
        g = group.sort_values("measured_at").copy()
        g["delta_val"] = g["value"].diff().abs()
        g["delta_min"] = g["measured_at"].diff().dt.total_seconds() / 60
        g["rate"]      = g["delta_val"] / g["delta_min"]
        for _, row in g[g["rate"] > max_delta].dropna().iterrows():
            sev = "critical" if row["rate"] > max_delta * 3 else "high"
            detail = (
                f"Pic brutal détecté : variation de {row['delta_val']:.1f} unités "
                f"en {row['delta_min']:.0f} min ({row['rate']:.1f}/min) — "
                f"seuil autorisé : {max_delta}/min"
            )
            results.append(_base(
                row, sensor_id, stype, profiler,
                "spike", sev, row["value"],
                profiler.z_score(sensor_id, row["value"]), detail
            ))
    return results


# ── Règle 3 : Capteur figé ────────────────────────────────────
def _spans_weekend(start, end) -> bool:
    cur = start
    while cur <= end:
        if cur.weekday() in (5, 6):
            return True
        cur += pd.Timedelta(hours=1)
    return False


def check_frozen(df: pd.DataFrame, profiler) -> list[dict]:
    results = []
    for sensor_id, group in df.groupby("sensor_id"):
        stype      = group["sensor_type"].iloc[0]
        cfg        = THRESHOLDS.get(stype, {})
        frozen_min = cfg.get("frozen_minutes")
        if frozen_min is None or len(group) < 2:
            continue
        g         = group.sort_values("measured_at").reset_index(drop=True)
        run_start = g.iloc[0]["measured_at"]
        run_val   = g.iloc[0]["value"]
        for _, row in g.iloc[1:].iterrows():
            if row["value"] == run_val:
                dur = (row["measured_at"] - run_start).total_seconds() / 60
                if _spans_weekend(run_start, row["measured_at"]):
                    continue
                if dur >= frozen_min:
                    sev = "critical" if dur >= frozen_min * 2 else "medium"
                    detail = (
                        f"Capteur figé à {run_val} depuis {dur:.0f} min "
                        f"(seuil : {frozen_min} min) — "
                        f"probable déconnexion ou capteur mort"
                    )
                    results.append(_base(
                        row, sensor_id, stype, profiler,
                        "frozen", sev, run_val, None, detail
                    ))
                    break
            else:
                run_start = row["measured_at"]
                run_val   = row["value"]
    return results


# ── Règle 4 : Instabilité globale (z-score > 4) ───────────────
def check_instability(df: pd.DataFrame, profiler, z_threshold: float = 4.0) -> list[dict]:
    results = []
    for sensor_id, group in df.groupby("sensor_id"):
        stype = group["sensor_type"].iloc[0]
        z     = profiler.z_score(sensor_id, group["value"].mean())
        if z is None or abs(z) < z_threshold:
            continue
        p = profiler.get(sensor_id)
        sev = "critical" if abs(z) >= 6 else "high"
        detail = (
            f"Capteur globalement instable : z-score={z:.2f} "
            f"(moyenne capteur={p['mean']:.2f}, "
            f"moyenne actuelle={group['value'].mean():.2f}) — "
            f"déviation persistante hors norme"
        )
        results.append({
            "sensor_id":    sensor_id,
            "sensor_type":  stype,
            "room_name":    group["room_name"].iloc[0],
            "anomaly_type": "unstable",
            "severity":     sev,
            "value":        round(float(group["value"].mean()), 3),
            "z_score":      round(z, 3),
            "detail":       detail,
            "action":       ACTION_MAP["unstable"],
            "detected_at":  group["measured_at"].max(),
        })
    return results


def run_all_rules(df: pd.DataFrame, profiler) -> list[dict]:
    """Lance les 4 règles et retourne la liste consolidée."""
    results = (
        check_range(df, profiler)
        + check_spike(df, profiler)
        + check_frozen(df, profiler)
        + check_instability(df, profiler)
    )
    logger.debug(f"Règles simples : {len(results)} anomalie(s) détectée(s)")
    return results
