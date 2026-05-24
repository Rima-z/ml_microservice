"""
database.py — Connexion PostgreSQL et opérations CRUD
La table anomaly_alerts est créée via scripts/init_db.sql (pgAdmin).
"""
import logging
import psycopg2
import psycopg2.extras
from app.config import DB_DSN

logger = logging.getLogger(__name__)


def get_connection():
    return psycopg2.connect(DB_DSN)


def insert_alert(alert: dict) -> int:
    sql = """
        INSERT INTO anomaly_alerts
            (sensor_id, sensor_type, room_name, anomaly_type, severity,
             value, z_score, detail, action, detected_at)
        VALUES
            (%(sensor_id)s, %(sensor_type)s, %(room_name)s, %(anomaly_type)s, %(severity)s,
             %(value)s, %(z_score)s, %(detail)s, %(action)s, %(detected_at)s)
        RETURNING id
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, alert)
            row_id = cur.fetchone()[0]
        conn.commit()
    return row_id


def insert_alerts_batch(alerts: list[dict]):
    if not alerts:
        return
    sql = """
        INSERT INTO anomaly_alerts
            (sensor_id, sensor_type, room_name, anomaly_type, severity,
             value, z_score, detail, action, detected_at)
        VALUES
            (%(sensor_id)s, %(sensor_type)s, %(room_name)s, %(anomaly_type)s, %(severity)s,
             %(value)s, %(z_score)s, %(detail)s, %(action)s, %(detected_at)s)
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            psycopg2.extras.execute_batch(cur, sql, alerts)
        conn.commit()
    logger.info(f"💾 {len(alerts)} alerte(s) insérée(s) en base")


def fetch_recent_training_data(window_days: int = 30):
    import pandas as pd
    sql = f"""
        SELECT sensor_id, sensor_type, room_name, measured_at, value
        FROM sensor_measurements
        WHERE measured_at >= NOW() - INTERVAL '{window_days} days'
        ORDER BY sensor_id, measured_at
    """
    with get_connection() as conn:
        df = pd.read_sql_query(sql, conn)
    df["measured_at"] = pd.to_datetime(df["measured_at"], utc=True)
    return df


# ── Requêtes REST (utilisées par l'API FastAPI) ───────────────

def fetch_anomalies(
    limit: int = 50,
    severity: str | None = None,
    room: str | None = None,
    unacked: bool = False,
) -> list[dict]:
    conditions = []
    params: list = []

    if severity:
        conditions.append("severity = %s")
        params.append(severity)
    if room:
        conditions.append("room_name ILIKE %s")
        params.append(f"%{room}%")
    if unacked:
        conditions.append("acknowledged = FALSE")

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    sql = f"""
        SELECT id, sensor_id, sensor_type, room_name, anomaly_type,
               severity, value, z_score, detail, action,
               detected_at, acknowledged, created_at
        FROM anomaly_alerts
        {where}
        ORDER BY detected_at DESC
        LIMIT %s
    """
    params.append(limit)

    with get_connection() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return [dict(r) for r in rows]


def fetch_anomaly_by_id(anomaly_id: int) -> dict | None:
    sql = """
        SELECT id, sensor_id, sensor_type, room_name, anomaly_type,
               severity, value, z_score, detail, action,
               detected_at, acknowledged, created_at
        FROM anomaly_alerts WHERE id = %s
    """
    with get_connection() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, (anomaly_id,))
            row = cur.fetchone()
    return dict(row) if row else None


def acknowledge_anomaly(anomaly_id: int) -> dict | None:
    sql = """
        UPDATE anomaly_alerts
        SET acknowledged = TRUE
        WHERE id = %s
        RETURNING id, sensor_id, sensor_type, room_name, anomaly_type,
                  severity, value, z_score, detail, action,
                  detected_at, acknowledged, created_at
    """
    with get_connection() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, (anomaly_id,))
            row = cur.fetchone()
        conn.commit()
    return dict(row) if row else None


def fetch_anomaly_counts() -> dict:
    sql = """
        SELECT
            COUNT(*)                                          AS total,
            COUNT(*) FILTER (WHERE severity = 'critical')    AS critical,
            COUNT(*) FILTER (WHERE severity = 'high')        AS high,
            COUNT(*) FILTER (WHERE severity = 'medium')      AS medium,
            COUNT(*) FILTER (WHERE severity = 'low')         AS low,
            COUNT(*) FILTER (WHERE acknowledged = FALSE)     AS unacked
        FROM anomaly_alerts
    """
    with get_connection() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql)
            row = cur.fetchone()
    return dict(row)
