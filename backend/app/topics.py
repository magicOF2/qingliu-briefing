from __future__ import annotations

import time
from typing import Any

from .db import Database

MAX_TOPICS = 10


def list_topics(db: Database, include_disabled: bool = True) -> list[dict[str, Any]]:
    sql = "SELECT * FROM topics"
    if not include_disabled:
        sql += " WHERE enabled=1"
    rows = db.query(sql + " ORDER BY id")
    favorite_ids = {
        int(item["item_id"]) for item in db.query("SELECT item_id FROM favorites WHERE item_type='topic'")
    }
    for row in rows:
        row["favorite"] = int(row["id"] in favorite_ids)
    return rows


def get_topic(db: Database, topic_id: int) -> dict[str, Any] | None:
    return db.query_one("SELECT * FROM topics WHERE id=?", (topic_id,))


def create_topic(db: Database, payload: dict[str, Any]) -> dict[str, Any]:
    if db.query("SELECT COUNT(*) AS c FROM topics")[0]["c"] >= MAX_TOPICS:
        raise ValueError(f"主题数量不能超过 {MAX_TOPICS}")
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    topic_id = db.execute(
        "INSERT INTO topics(name,description,keywords,threshold,enabled,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
        (
            str(payload["name"]).strip(),
            str(payload.get("description") or "").strip(),
            str(payload.get("keywords") or "").strip(),
            float(payload.get("threshold", 0.5)),
            int(bool(payload.get("enabled", True))),
            now,
            now,
        ),
    )
    return get_topic(db, topic_id)  # type: ignore[return-value]


def update_topic(db: Database, topic_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    current = get_topic(db, topic_id)
    if not current:
        return None
    merged = {**current, **payload}
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        "UPDATE topics SET name=?, description=?, keywords=?, threshold=?, enabled=?, updated_at=? WHERE id=?",
        (
            str(merged["name"]).strip(),
            str(merged.get("description") or "").strip(),
            str(merged.get("keywords") or "").strip(),
            float(merged.get("threshold", 0.5)),
            int(bool(merged.get("enabled", True))),
            now,
            topic_id,
        ),
    )
    return get_topic(db, topic_id)


def delete_topic(db: Database, topic_id: int) -> bool:
    current = get_topic(db, topic_id)
    if not current:
        return False
    db.execute("DELETE FROM topics WHERE id=?", (topic_id,))
    return True


def list_topic_sources(db: Database, topic_id: int) -> list[dict[str, Any]]:
    return db.query(
        """
        SELECT ts.topic_id, ts.source_id, ts.weight, ts.enabled,
               ts.created_at AS associated_at, ts.updated_at,
               s.name, s.url, s.category, s.enabled AS source_enabled,
               s.weight AS source_weight
        FROM topic_sources ts
        JOIN sources s ON s.id = ts.source_id
        WHERE ts.topic_id=?
        ORDER BY ts.enabled DESC, ts.weight DESC, s.name
        """,
        (topic_id,),
    )


def replace_topic_sources(
    db: Database,
    topic_id: int,
    sources: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    existing_ids = {int(row["id"]) for row in db.query("SELECT id FROM sources")}
    default_weights = {int(row["id"]): int(row["weight"] or 1) for row in db.query("SELECT id, weight FROM sources")}
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    db.execute("DELETE FROM topic_sources WHERE topic_id=?", (topic_id,))
    rows = []
    for entry in sources:
        source_id = int(entry["source_id"])
        if source_id not in existing_ids:
            continue
        weight = int(entry.get("weight") or default_weights.get(source_id, 1))
        rows.append(
            (
                topic_id,
                source_id,
                max(1, min(5, weight)),
                int(bool(entry.get("enabled", True))),
                now,
                now,
            )
        )
    if rows:
        db.executemany(
            "INSERT INTO topic_sources(topic_id,source_id,weight,enabled,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            rows,
        )
    return list_topic_sources(db, topic_id)
