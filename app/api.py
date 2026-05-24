"""
api.py — API REST FastAPI
Expose les anomalies stockées en PostgreSQL au frontend React.

Endpoints :
  GET  /anomalies           → liste filtrée
  GET  /anomalies/counts    → compteurs par sévérité
  GET  /anomalies/{id}      → détail d'une anomalie
  PUT  /anomalies/{id}/acknowledge → acquitter

Port : 8085 (VITE_ALERT_URL dans le frontend)
"""
from datetime import datetime
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.database import (
    fetch_anomalies,
    fetch_anomaly_by_id,
    fetch_anomaly_counts,
    acknowledge_anomaly,
)

app = FastAPI(
    title="WaveOn IoT — Anomaly Detection API",
    description="API REST pour consulter et acquitter les anomalies détectées",
    version="1.0.0",
)

# ── CORS (frontend React sur localhost:5173) ──────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000", "*"],
    allow_methods=["GET", "PUT", "OPTIONS"],
    allow_headers=["*"],
)


# ── Schéma de réponse ────────────────────────────────────────
class AnomalyDto(BaseModel):
    id: int
    sensor_id: Optional[str]
    sensor_type: Optional[str]
    room_name: Optional[str]
    anomaly_type: str
    severity: str
    value: Optional[float]
    z_score: Optional[float]
    detail: Optional[str]
    action: Optional[str]
    detected_at: datetime
    acknowledged: bool
    notified: bool = False          # champ attendu par le frontend

    class Config:
        from_attributes = True


class CountsDto(BaseModel):
    total: int
    critical: int
    high: int
    medium: int
    low: int
    unacked: int


# ── Helpers ───────────────────────────────────────────────────
def _to_dto(row: dict) -> AnomalyDto:
    return AnomalyDto(
        id           = row["id"],
        sensor_id    = row.get("sensor_id"),
        sensor_type  = row.get("sensor_type"),
        room_name    = row.get("room_name"),
        anomaly_type = row["anomaly_type"],
        severity     = row["severity"],
        value        = row.get("value"),
        z_score      = row.get("z_score"),
        detail       = row.get("detail"),
        action       = row.get("action"),
        detected_at  = row["detected_at"],
        acknowledged = row["acknowledged"],
        notified     = False,
    )


# ── Routes ────────────────────────────────────────────────────

@app.get("/anomalies", response_model=list[AnomalyDto], summary="Liste des anomalies")
def get_anomalies(
    limit:    int             = Query(50,   ge=1, le=500),
    severity: Optional[str]  = Query(None, description="critical | high | medium | low"),
    room:     Optional[str]  = Query(None, description="Filtre partiel sur room_name"),
    unacked:  bool           = Query(False, description="Seulement les non acquittées"),
):
    """
    Retourne la liste des anomalies filtrées.
    Appelé par `getAnomalies()` dans api.ts.
    """
    rows = fetch_anomalies(limit=limit, severity=severity, room=room, unacked=unacked)
    return [_to_dto(r) for r in rows]


@app.get("/anomalies/counts", response_model=CountsDto, summary="Compteurs par sévérité")
def get_counts():
    """
    Retourne les compteurs globaux (total, par sévérité, non acquittées).
    """
    return fetch_anomaly_counts()


@app.get("/anomalies/{anomaly_id}", response_model=AnomalyDto, summary="Détail d'une anomalie")
def get_anomaly(anomaly_id: int):
    row = fetch_anomaly_by_id(anomaly_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Anomalie {anomaly_id} introuvable")
    return _to_dto(row)


@app.put("/anomalies/{anomaly_id}/acknowledge", response_model=AnomalyDto, summary="Acquitter une anomalie")
def ack_anomaly(anomaly_id: int):
    """
    Marque l'anomalie comme acquittée (acknowledged = TRUE).
    Appelé par `acknowledgeAnomaly()` dans api.ts.
    """
    row = acknowledge_anomaly(anomaly_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Anomalie {anomaly_id} introuvable")
    return _to_dto(row)


@app.get("/health", summary="Health check")
def health():
    return {"status": "ok"}


# ── Démarrage standalone ──────────────────────────────────────
if __name__ == "__main__":
    uvicorn.run("app.api:app", host="0.0.0.0", port=8085, reload=False)
