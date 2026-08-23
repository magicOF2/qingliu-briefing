from __future__ import annotations

import logging
import os
import secrets
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.security import HTTPBearer
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .config import AppSettings, get_data_dir, get_project_root, store
from .db import Database, get_db
from .pipeline.source_suggest import suggest_sources_for_topic
from .runner import run_pipeline
from .scheduler import reload_scheduler, start_scheduler
from .topics import (
    create_topic,
    delete_topic,
    get_topic,
    list_topic_sources,
    list_topics,
    replace_topic_sources,
    update_topic,
)

VERSION = "0.3.0"
bearer = HTTPBearer(auto_error=False)
_scheduler = None


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("qingliu")
    if logger.handlers:
        return logger
    log_dir = get_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_dir / "qingliu.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger


def ensure_stdio() -> None:
    """Keep Uvicorn logging happy in windowed PyInstaller builds where stdio can be None."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - devnull replacement required
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 - devnull replacement required


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        global _scheduler
        configure_logging()
        db = get_db()
        _scheduler = start_scheduler(db)
        yield
        if _scheduler:
            _scheduler.shutdown(wait=False)
        db.close()

    app = FastAPI(title="清流简报", version=VERSION, lifespan=lifespan)

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        if request.url.path.startswith("/api") and request.url.path not in {
            "/api/health",
            "/api/onboarding/status",
        }:
            settings = store.settings
            if settings.security.lan_mode:
                auth = request.headers.get("Authorization", "")
                expected = f"Bearer {settings.security.access_token}"
                # 常量时间比较，避免令牌逐字节时序侧信道
                if not secrets.compare_digest(auth, expected):
                    return JSONResponse({"detail": "未授权：缺少或错误的访问令牌"}, status_code=401)
        return await call_next(request)

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        logging.getLogger("qingliu.http").info(
            "%s %s -> %s (%sms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response

    @app.get("/api/health")
    def health():
        db = get_db()
        counts = {
            "topics": db.query("SELECT COUNT(*) AS c FROM topics")[0]["c"],
            "sources": db.query("SELECT COUNT(*) AS c FROM sources")[0]["c"],
            "articles": db.query("SELECT COUNT(*) AS c FROM articles")[0]["c"],
            "digests": db.query("SELECT COUNT(*) AS c FROM digests")[0]["c"],
        }
        return {
            "status": "ok",
            "version": VERSION,
            "onboarding_completed": store.settings.onboarding_completed,
            "lan_mode": store.settings.security.lan_mode,
            "counts": counts,
        }

    @app.get("/api/stats")
    def stats(db: Database = Depends(get_db)):
        """管线运行历史 + 源健康聚合，供状态看板展示。"""
        runs = db.query(
            "SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT 30"
        )
        for run in runs:
            run["push_errors"] = parse_json_value(run.get("push_errors"), [])
        source_health = db.query(
            "SELECT s.id, s.name, s.enabled, COALESCE(st.consecutive_failures,0) AS consecutive_failures, "
            "COALESCE(st.total_success,0) AS total_success, COALESCE(st.total_failures,0) AS total_failures, "
            "COALESCE(st.last_success_at,'') AS last_success_at, COALESCE(st.last_error_at,'') AS last_error_at, "
            "COALESCE(st.last_error,'') AS last_error "
            "FROM sources s LEFT JOIN source_stats st ON st.source_id=s.id ORDER BY s.id"
        )
        totals = db.query_one(
            "SELECT COUNT(*) AS runs, SUM(collected) AS collected, SUM(selected) AS selected, "
            "SUM(digests) AS digests, AVG(duration_seconds) AS avg_duration "
            "FROM pipeline_runs WHERE status='success'"
        ) or {}
        llm_usage = store.settings.llm.daily_call_limit
        try:
            from .pipeline.scorer import LLMUsageTracker

            usage = LLMUsageTracker().snapshot()
            llm_count = int(usage.get("count") or 0)
        except Exception:
            llm_count = 0
        return {
            "runs": runs,
            "source_health": source_health,
            "totals": {
                "runs": int(totals.get("runs") or 0),
                "collected": int(totals.get("collected") or 0),
                "selected": int(totals.get("selected") or 0),
                "digests": int(totals.get("digests") or 0),
                "avg_duration": round(float(totals.get("avg_duration") or 0), 1),
            },
            "llm": {
                "daily_call_limit": llm_usage,
                "count": llm_count,
            },
        }

    @app.get("/api/topics")
    def topics(db: Database = Depends(get_db)):
        return list_topics(db)

    @app.post("/api/topics")
    def topics_create(payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        try:
            return create_topic(db, payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.put("/api/topics/{topic_id}")
    def topics_update(topic_id: int, payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        topic = update_topic(db, topic_id, payload)
        if not topic:
            raise HTTPException(404, "主题不存在")
        return topic

    @app.delete("/api/topics/{topic_id}")
    def topics_delete(topic_id: int, db: Database = Depends(get_db)):
        if not delete_topic(db, topic_id):
            raise HTTPException(404, "主题不存在")
        return {"ok": True}

    @app.get("/api/topics/{topic_id}/sources")
    def topic_sources_get(topic_id: int, db: Database = Depends(get_db)):
        if not get_topic(db, topic_id):
            raise HTTPException(404, "主题不存在")
        return list_topic_sources(db, topic_id)

    @app.put("/api/topics/{topic_id}/sources")
    def topic_sources_replace(
        topic_id: int,
        payload: dict[str, Any] = Body(...),
        db: Database = Depends(get_db),
    ):
        if not get_topic(db, topic_id):
            raise HTTPException(404, "主题不存在")
        sources = payload.get("sources", [])
        if not isinstance(sources, list):
            raise HTTPException(400, "sources 必须是数组")
        return replace_topic_sources(db, topic_id, sources)

    @app.post("/api/topics/{topic_id}/suggest-sources")
    async def topic_sources_suggest(topic_id: int, db: Database = Depends(get_db)):
        topic = get_topic(db, topic_id)
        if not topic:
            raise HTTPException(404, "主题不存在")
        settings = store.settings
        return await run_in_threadpool(suggest_sources_for_topic, db, settings, topic)

    @app.get("/api/sources")
    def sources(db: Database = Depends(get_db)):
        return db.query(
            "SELECT s.*, COALESCE(st.consecutive_failures, 0) AS consecutive_failures, "
            "COALESCE(st.total_success, 0) AS total_success, "
            "COALESCE(st.total_failures, 0) AS total_failures, "
            "COALESCE(st.last_success_at, '') AS last_success_at, "
            "COALESCE(st.last_error_at, '') AS last_error_at, "
            "COALESCE(st.last_error, '') AS last_error "
            "FROM sources s LEFT JOIN source_stats st ON st.source_id=s.id ORDER BY s.id"
        )

    @app.post("/api/sources")
    def sources_create(payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        name, url, error = _validate_source_payload(payload)
        if error:
            raise HTTPException(400, error)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            source_id = db.execute(
                "INSERT INTO sources(name,url,category,enabled,weight,rsshub_url,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    name,
                    url,
                    str(payload.get("category") or "").strip(),
                    int(bool(payload.get("enabled", True))),
                    int(payload.get("weight", 1)),
                    str(payload.get("rsshub_url") or "").strip(),
                    now,
                    now,
                ),
            )
        except Exception as exc:
            if "UNIQUE" in str(exc):
                raise HTTPException(400, "该源 URL 已存在") from exc
            raise
        return db.query_one("SELECT * FROM sources WHERE id=?", (source_id,))

    @app.put("/api/sources/{source_id}")
    def sources_update(source_id: int, payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        current = db.query_one("SELECT * FROM sources WHERE id=?", (source_id,))
        if not current:
            raise HTTPException(404, "源不存在")
        merged = {**current, **payload}
        name, url, error = _validate_source_payload(merged)
        if error:
            raise HTTPException(400, error)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            db.execute(
                "UPDATE sources SET name=?, url=?, category=?, enabled=?, weight=?, rsshub_url=?, updated_at=? WHERE id=?",
                (
                    name,
                    url,
                    str(merged.get("category") or "").strip(),
                    int(bool(merged.get("enabled", True))),
                    int(merged.get("weight", 1)),
                    str(merged.get("rsshub_url") or "").strip(),
                    now,
                    source_id,
                ),
            )
        except Exception as exc:
            if "UNIQUE" in str(exc):
                raise HTTPException(400, "该源 URL 已存在") from exc
            raise
        return db.query_one("SELECT * FROM sources WHERE id=?", (source_id,))

    @app.delete("/api/sources/{source_id}")
    def sources_delete(source_id: int, db: Database = Depends(get_db)):
        if not db.query_one("SELECT id FROM sources WHERE id=?", (source_id,)):
            raise HTTPException(404, "源不存在")
        db.execute("DELETE FROM sources WHERE id=?", (source_id,))
        return {"ok": True}

    @app.get("/api/opml")
    def opml_export(db: Database = Depends(get_db)):
        from .opml import export_opml

        return {"opml": export_opml(db)}

    @app.post("/api/opml")
    def opml_import(payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        from .opml import import_opml

        try:
            created = import_opml(db, str(payload.get("opml") or ""))
        except Exception as exc:
            raise HTTPException(400, f"OPML 解析失败: {exc}") from exc
        return {"created": created}

    @app.get("/api/settings")
    def get_settings():
        data = store.settings.model_dump()
        if data["llm"]["api_key"]:
            data["llm"]["api_key"] = mask_secret(data["llm"]["api_key"])
        if data["push"]["feishu_app_secret"]:
            data["push"]["feishu_app_secret"] = mask_secret(data["push"]["feishu_app_secret"])
        if data["push"]["smtp_password"]:
            data["push"]["smtp_password"] = mask_secret(data["push"]["smtp_password"])
        return data

    @app.put("/api/settings")
    def update_settings(payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        current = store.settings.model_dump()
        merged = deep_merge(current, payload)
        if is_masked(merged.get("llm", {}).get("api_key")):
            merged["llm"]["api_key"] = current["llm"]["api_key"]
        if is_masked(merged.get("push", {}).get("feishu_app_secret")):
            merged["push"]["feishu_app_secret"] = current["push"]["feishu_app_secret"]
        if is_masked(merged.get("push", {}).get("smtp_password")):
            merged["push"]["smtp_password"] = current["push"]["smtp_password"]
        settings = AppSettings.model_validate(merged)
        store.save(settings)
        reload_scheduler(_scheduler, db)
        # 与 GET 一致：响应中的敏感字段必须掩码，避免明文回传给前端
        data = store.settings.model_dump()
        if data["llm"]["api_key"]:
            data["llm"]["api_key"] = mask_secret(data["llm"]["api_key"])
        if data["push"]["feishu_app_secret"]:
            data["push"]["feishu_app_secret"] = mask_secret(data["push"]["feishu_app_secret"])
        if data["push"]["smtp_password"]:
            data["push"]["smtp_password"] = mask_secret(data["push"]["smtp_password"])
        return data

    @app.post("/api/settings/reset-token")
    def reset_token():
        settings = store.settings
        settings.security.access_token = secrets.token_urlsafe(32)
        store.save(settings)
        return {"access_token": settings.security.access_token}

    @app.get("/api/onboarding/status")
    def onboarding_status(db: Database = Depends(get_db)):
        s = store.settings
        return {
            "completed": s.onboarding_completed,
            "has_llm_key": bool(s.llm.api_key),
            "has_ntfy": bool(s.push.ntfy_topic),
            "has_feishu": bool(s.push.feishu_app_id and s.push.feishu_app_secret and s.push.feishu_recipient),
            "push_enabled": s.push.enabled,
            "topics": db.query("SELECT COUNT(*) AS c FROM topics WHERE enabled=1")[0]["c"],
            "sources": db.query("SELECT COUNT(*) AS c FROM sources WHERE enabled=1")[0]["c"],
        }

    @app.post("/api/onboarding/complete")
    def onboarding_complete(payload: dict[str, Any] = Body(default={}), db: Database = Depends(get_db)):
        settings = store.settings
        if isinstance(payload.get("llm"), dict):
            llm = payload["llm"]
            if not is_masked(llm.get("api_key")):
                settings.llm.api_key = str(llm.get("api_key") or settings.llm.api_key)
            settings.llm.base_url = str(llm.get("base_url") or settings.llm.base_url)
            settings.llm.model = str(llm.get("model") or settings.llm.model)
        if isinstance(payload.get("push"), dict):
            for key in ("ntfy_server", "ntfy_topic", "feishu_app_id", "feishu_app_secret", "feishu_recipient_type", "feishu_recipient"):
                value = payload["push"].get(key)
                if value is None:
                    continue
                if key == "feishu_app_secret" and is_masked(value):
                    continue
                setattr(settings.push, key, str(value))
            settings.push.enabled = bool(payload["push"].get("enabled", settings.push.enabled))
        settings.onboarding_completed = True
        store.save(settings)
        return onboarding_status(db)

    @app.get("/api/digests/latest")
    def latest_digests(limit: int = Query(20, ge=1, le=100), db: Database = Depends(get_db)):
        rows = db.query(
            "SELECT d.*, COALESCE(t.name, '综合') AS topic_name FROM digests d LEFT JOIN topics t ON d.topic_id=t.id ORDER BY d.date DESC, d.id DESC LIMIT ?",
            (limit,),
        )
        for row in rows:
            row["article_count"] = len(parse_json_list(row.get("article_ids")))
        return rows

    @app.get("/api/digests/groups")
    def digest_groups(db: Database = Depends(get_db)):
        rows = db.query(
            "SELECT d.*, COALESCE(t.name, '综合') AS topic_name "
            "FROM digests d LEFT JOIN topics t ON d.topic_id=t.id "
            "ORDER BY CASE WHEN d.topic_id IS NULL THEN 1 ELSE 0 END, d.topic_id, d.date DESC, d.id DESC"
        )
        groups: dict[Any, dict[str, Any]] = {}
        for row in rows:
            topic_id = row.get("topic_id")
            group = groups.setdefault(
                topic_id,
                {"topic_id": topic_id, "topic_name": row["topic_name"], "versions": []},
            )
            group["versions"].append(
                {
                    "id": int(row["id"]),
                    "date": row["date"],
                    "title": row["title"],
                    "created_at": row["created_at"],
                    "status": row["status"],
                    "article_count": len(parse_json_list(row.get("article_ids"))),
                }
            )
        favorite_topic_ids = {
            int(item["item_id"]) for item in db.query("SELECT item_id FROM favorites WHERE item_type='topic'")
        }
        result = []
        for group in groups.values():
            group["latest"] = group["versions"][0]
            group["version_count"] = len(group["versions"])
            group["favorite"] = int(group["topic_id"] in favorite_topic_ids) if group["topic_id"] is not None else 0
            result.append(group)
        return result

    @app.get("/api/digests/{digest_id}")
    def digest_detail(digest_id: int, db: Database = Depends(get_db)):
        row = db.query_one(
            "SELECT d.*, COALESCE(t.name, '综合') AS topic_name FROM digests d LEFT JOIN topics t ON d.topic_id=t.id WHERE d.id=?",
            (digest_id,),
        )
        if not row:
            raise HTTPException(404, "简报不存在")
        row["deep_summaries"] = parse_json_map(row.get("deep_summaries"))
        row["story_clusters"] = parse_json_value(row.get("story_clusters"), [])
        row["story_clusters_en"] = parse_json_value(row.get("story_clusters_en"), [])
        ids = parse_json_list(row.get("article_ids"))
        articles = []
        if ids:
            placeholders = ",".join("?" for _ in ids)
            articles = db.query(
                f"SELECT a.*, COALESCE(s.name, '未知') AS source_name, COALESCE(r.state, 'unread') AS read_state, "
                f"CASE WHEN af.article_id IS NOT NULL THEN 'dislike' ELSE '' END AS feedback, "
                f"CASE WHEN fav.item_id IS NOT NULL THEN 1 ELSE 0 END AS favorite "
                f"FROM articles a LEFT JOIN sources s ON a.source_id=s.id LEFT JOIN read_state r ON r.article_id=a.id "
                f"LEFT JOIN article_feedback af ON af.article_id=a.id AND af.feedback='dislike' "
                f"LEFT JOIN favorites fav ON fav.item_type='article' AND fav.item_id=a.id "
                f"WHERE a.id IN ({placeholders}) ORDER BY a.score DESC",
                ids,
            )
        for article in articles:
            article["source_names"] = parse_json_str_list(article.get("source_names"))
            # 全文不在列表接口返回，阅读时按需加载
            article.pop("full_text", None)
        return {**row, "articles": articles}

    @app.get("/api/digests/{digest_id}/export")
    def digest_export(digest_id: int, db: Database = Depends(get_db)):
        from urllib.parse import quote

        row = db.query_one("SELECT content_md, title FROM digests WHERE id=?", (digest_id,))
        if not row:
            raise HTTPException(404, "简报不存在")
        # RFC 5987：文件名含中文/特殊字符时需同时提供 ASCII 回退与 filename*
        ascii_name = row["title"].encode("ascii", "ignore").decode().strip() or "digest"
        ascii_name = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in ascii_name)[:80]
        encoded_name = quote(row["title"])
        headers = {
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}.md\"; filename*=UTF-8''{encoded_name}.md"
            )
        }
        return PlainTextResponse(row["content_md"], headers=headers)

    @app.post("/api/digests/translate-stories")
    def translate_stories(payload: dict[str, Any] = Body(default={}), db: Database = Depends(get_db)):
        import threading

        from .story_translate import _update_job, translate_digests

        digest_id = payload.get("digest_id")
        if digest_id is not None:
            digest_id = int(digest_id)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        job_id = db.execute(
            "INSERT INTO background_jobs(type,status,progress,message,created_at) VALUES (?,?,?,?,?)",
            ("translate-stories", "running", 0, "", now),
        )

        def _run():
            try:
                translate_digests(db, digest_id, job_id)
            except Exception as exc:
                _update_job(db, job_id, status="failed", message=str(exc)[:500])

        thread = threading.Thread(
            target=_run,
            daemon=True,
        )
        thread.start()
        return {"started": True, "job_id": job_id}

    @app.get("/api/jobs/{job_id}")
    def job_detail(job_id: int, db: Database = Depends(get_db)):
        row = db.query_one("SELECT * FROM background_jobs WHERE id=?", (job_id,))
        if not row:
            raise HTTPException(404, "任务不存在")
        return row

    @app.get("/api/favorites")
    def favorites(db: Database = Depends(get_db)):
        topics = db.query(
            "SELECT f.id AS favorite_id, f.created_at AS favorited_at, t.* "
            "FROM favorites f JOIN topics t ON t.id=f.item_id "
            "WHERE f.item_type='topic' ORDER BY f.id DESC"
        )
        articles = db.query(
            "SELECT f.id AS favorite_id, f.created_at AS favorited_at, a.*, "
            "COALESCE(s.name, '未知') AS source_name, COALESCE(r.state, 'unread') AS read_state, "
            "CASE WHEN af.article_id IS NOT NULL THEN 'dislike' ELSE '' END AS feedback "
            "FROM favorites f JOIN articles a ON a.id=f.item_id "
            "LEFT JOIN sources s ON s.id=a.source_id "
            "LEFT JOIN read_state r ON r.article_id=a.id "
            "LEFT JOIN article_feedback af ON af.article_id=a.id AND af.feedback='dislike' "
            "WHERE f.item_type='article' ORDER BY f.id DESC"
        )
        for article in articles:
            article["source_names"] = parse_json_str_list(article.get("source_names"))
            article["favorite"] = 1
            article.pop("full_text", None)

        # 收藏的话题（story）：item_id = digest_id * 1000 + story_id
        story_rows = db.query(
            "SELECT f.id AS favorite_id, f.created_at AS favorited_at, f.item_id, d.id AS digest_id, "
            "COALESCE(t.name, '综合') AS topic_name, d.date AS digest_date, d.story_clusters "
            "FROM favorites f JOIN digests d ON d.id = f.item_id / 1000 "
            "LEFT JOIN topics t ON t.id = d.topic_id "
            "WHERE f.item_type='story' ORDER BY f.id DESC"
        )
        stories = []
        for row in story_rows:
            story_id = int(row["item_id"]) % 1000
            clusters = parse_json_value(row.get("story_clusters"), [])
            story = next((item for item in clusters if int(item.get("story_id", -1)) == story_id), None)
            if not story:
                continue
            article_ids = [int(item) for item in (story.get("article_ids") or [])]
            story_articles = []
            if article_ids:
                placeholders = ",".join("?" for _ in article_ids)
                rows = db.query(
                    f"SELECT a.id, a.title, a.url, a.published_at, a.summary, a.takeaway, "
                    f"COALESCE(s.name, '未知') AS source_name "
                    f"FROM articles a LEFT JOIN sources s ON a.source_id=s.id "
                    f"WHERE a.id IN ({placeholders})",
                    article_ids,
                )
                by_id = {int(r["id"]): r for r in rows}
                for aid in article_ids:
                    detail = by_id.get(aid)
                    if not detail:
                        continue
                    story_articles.append(
                        {
                            "id": int(detail["id"]),
                            "title": detail.get("title") or "",
                            "url": detail.get("url") or "",
                            "source_name": detail.get("source_name") or "",
                            "published_at": detail.get("published_at") or "",
                            "summary": detail.get("summary") or "",
                            "takeaway": detail.get("takeaway") or "",
                        }
                    )
            stories.append(
                {
                    "favorite_id": int(row["favorite_id"]),
                    "favorited_at": row.get("favorited_at"),
                    "digest_id": int(row["digest_id"]),
                    "topic_name": row.get("topic_name"),
                    "digest_date": row.get("digest_date"),
                    "story_id": story_id,
                    "story_title": story.get("story_title") or "",
                    "summary": story.get("summary") or "",
                    "article_ids": article_ids,
                    "articles": story_articles,
                    "source_count": int(story.get("source_count") or 0),
                    "source_names": list(story.get("source_names") or []),
                }
            )
        return {"topics": topics, "articles": articles, "stories": stories}

    @app.put("/api/favorites")
    def set_favorite(payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        item_type = str(payload.get("item_type") or "")
        try:
            item_id = int(payload.get("item_id") or 0)
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "item_id 必须是数字") from exc
        favorite = bool(payload.get("favorite", True))
        if item_type not in {"article", "topic", "story"}:
            raise HTTPException(400, "item_type 必须是 article / topic / story")
        if item_type == "story":
            # item_id = digest_id * 1000 + story_id
            digest_id = item_id // 1000
            story_id = item_id % 1000
            if not db.query_one("SELECT id FROM digests WHERE id=?", (digest_id,)):
                raise HTTPException(404, "简报不存在")
            clusters = parse_json_value(
                db.query_one("SELECT story_clusters FROM digests WHERE id=?", (digest_id,)).get("story_clusters"),
                [],
            )
            if not any(int(item.get("story_id", -1)) == story_id for item in clusters):
                raise HTTPException(404, "话题不存在")
        else:
            table = "articles" if item_type == "article" else "topics"
            if not db.query_one(f"SELECT id FROM {table} WHERE id=?", (item_id,)):
                raise HTTPException(404, "收藏对象不存在")
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        if favorite:
            db.execute(
                "INSERT INTO favorites(item_type,item_id,created_at) VALUES (?,?,?) "
                "ON CONFLICT(item_type,item_id) DO NOTHING",
                (item_type, item_id, now),
            )
        else:
            db.execute(
                "DELETE FROM favorites WHERE item_type=? AND item_id=?",
                (item_type, item_id),
            )
        return {"item_type": item_type, "item_id": item_id, "favorite": favorite}

    @app.get("/api/articles")
    def articles(
        topic: int | None = Query(None),
        date: str | None = Query(None),
        status: str = Query("selected"),
        read_state: str | None = Query(None),
        q: str | None = Query(None),
        favorite: bool | None = Query(None),
        sort: str = Query("score"),
        limit: int = Query(50, ge=1, le=200),
        db: Database = Depends(get_db),
    ):
        clauses = ["1=1"]
        params: list[Any] = []
        if topic is not None:
            clauses.append("a.topic_id=?")
            params.append(topic)
        if date:
            clauses.append("date(a.collected_at)=?")
            params.append(date)
        if status:
            clauses.append("a.status=?")
            params.append(status)
        if read_state:
            clauses.append("COALESCE(r.state, 'unread')=?")
            params.append(read_state)
        if q:
            clauses.append("(a.title LIKE ? OR a.summary LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%"])
        if favorite:
            clauses.append("fav.item_id IS NOT NULL")
        query_limit = limit * 3 if topic is None else limit
        params.append(query_limit)
        order_by = (
            "a.collected_at DESC, a.score DESC"
            if sort == "time"
            else "a.score DESC, a.collected_at DESC"
        )
        rows = db.query(
            "SELECT a.*, COALESCE(s.name, '未知') AS source_name, COALESCE(r.state, 'unread') AS read_state, "
            "CASE WHEN af.article_id IS NOT NULL THEN 'dislike' ELSE '' END AS feedback, "
            "CASE WHEN fav.item_id IS NOT NULL THEN 1 ELSE 0 END AS favorite "
            "FROM articles a LEFT JOIN sources s ON a.source_id=s.id LEFT JOIN read_state r ON r.article_id=a.id "
            "LEFT JOIN article_feedback af ON af.article_id=a.id AND af.feedback='dislike' "
            "LEFT JOIN favorites fav ON fav.item_type='article' AND fav.item_id=a.id "
            f"WHERE {' AND '.join(clauses)} ORDER BY {order_by} LIMIT ?",
            params,
        )
        for article in rows:
            article["source_names"] = parse_json_str_list(article.get("source_names"))
            article.pop("full_text", None)
        if topic is None:
            unique: dict[str, dict[str, Any]] = {}
            for article in rows:
                key = article.get("url_hash") or article.get("url")
                if key not in unique or (article.get("score") or 0) > (unique[key].get("score") or 0):
                    unique[key] = article
            rows = list(unique.values())[:limit]
        return rows

    @app.get("/api/articles/{article_id}/content")
    def article_content(article_id: int, db: Database = Depends(get_db)):
        """懒加载文章全文：优先返回缓存，未抓取则现场抓取并缓存。"""
        from .pipeline.fulltext import ensure_full_text

        try:
            article = ensure_full_text(db, article_id)
        except LookupError as exc:
            raise HTTPException(404, "文章不存在") from exc
        return {
            "id": int(article["id"]),
            "title": article.get("title") or "",
            "url": article.get("url") or "",
            "source_name": article.get("source_name") or "",
            "published_at": article.get("published_at") or "",
            "takeaway": article.get("takeaway") or "",
            "full_text": article.get("full_text") or "",
            "summary": article.get("summary") or "",
        }

    @app.put("/api/articles/{article_id}/read")
    def mark_read(article_id: int, payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        if not db.query_one("SELECT id FROM articles WHERE id=?", (article_id,)):
            raise HTTPException(404, "文章不存在")
        state = str(payload.get("state", "read"))
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            "INSERT INTO read_state(article_id,state,updated_at) VALUES (?,?,?) "
            "ON CONFLICT(article_id) DO UPDATE SET state=excluded.state, updated_at=excluded.updated_at",
            (article_id, state, now),
        )
        return {"article_id": article_id, "state": state}

    @app.put("/api/articles/{article_id}/feedback")
    def article_feedback(article_id: int, payload: dict[str, Any] = Body(...), db: Database = Depends(get_db)):
        if not db.query_one("SELECT id FROM articles WHERE id=?", (article_id,)):
            raise HTTPException(404, "文章不存在")
        feedback = str(payload.get("feedback") or "")
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        if feedback not in {"like", "dislike"}:
            db.execute("DELETE FROM article_feedback WHERE article_id=?", (article_id,))
            return {"article_id": article_id, "feedback": ""}
        db.execute(
            "INSERT INTO article_feedback(article_id,feedback,updated_at) VALUES (?,?,?) "
            "ON CONFLICT(article_id,feedback) DO UPDATE SET updated_at=excluded.updated_at",
            (article_id, feedback, now),
        )
        return {"article_id": article_id, "feedback": feedback}

    @app.post("/api/pipeline/run")
    def trigger_pipeline(payload: dict[str, Any] = Body(default={}), db: Database = Depends(get_db)):
        """异步启动管线：创建 background_job 后立即返回 job_id，前端轮询进度。"""
        import threading

        from .story_translate import _update_job

        settings = store.settings
        push = bool(payload.get("push", True))
        collect = bool(payload.get("collect", True))
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        job_id = db.execute(
            "INSERT INTO background_jobs(type,status,progress,message,created_at) VALUES (?,?,?,?,?)",
            ("pipeline", "running", 5, "任务已开始", now),
        )

        def _run():
            try:
                _update_job(db, job_id, progress=10, message="正在采集与打分…")
                result = run_pipeline(db, settings, collect, push)
                if result.get("skipped"):
                    _update_job(db, job_id, status="failed", progress=100, message=str(result.get("reason") or "已有任务在运行"))
                    return
                _update_job(
                    db,
                    job_id,
                    status="success",
                    progress=100,
                    message=(
                        f"采集 {result.get('collected', 0)} 篇，精选 {result.get('selected', 0)} 篇，"
                        f"生成 {result.get('digests', 0)} 份简报"
                    ),
                )
            except Exception as exc:
                _update_job(db, job_id, status="failed", progress=100, message=str(exc)[:500])

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()
        return {"started": True, "job_id": job_id}

    @app.get("/api/pipeline/status")
    def pipeline_status(db: Database = Depends(get_db)):
        """当前是否有管线在运行（含启动即跑），供前端按钮状态判断。"""
        running = False
        lock_path = db.data_dir / "pipeline.lock"
        if lock_path.exists():
            try:
                age = time.time() - lock_path.stat().st_mtime
                running = age < 30 * 60  # 与 PipelineLock.STALE_SECONDS 一致
            except OSError:
                running = False
        if not running:
            row = db.query_one(
                "SELECT id FROM background_jobs WHERE type='pipeline' AND status='running' ORDER BY id DESC LIMIT 1"
            )
            running = row is not None
        latest = db.query_one(
            "SELECT * FROM background_jobs WHERE type='pipeline' ORDER BY id DESC LIMIT 1"
        )
        return {"running": running, "latest": latest}

    @app.post("/api/push/test")
    async def test_push(payload: dict[str, Any] = Body(default={})):
        from .push import PushMessage, get_channel

        channel_name = str(payload.get("channel") or "all")
        settings = store.settings
        message = PushMessage(
            title="清流简报测试消息",
            body="如果你收到这条消息，说明推送通道配置成功。",
            link=payload.get("link") or "",
        )
        results = []
        channels = ["ntfy", "feishu", "email"] if channel_name == "all" else [channel_name]
        for name in channels:
            channel = get_channel(name)
            if not channel:
                results.append({"channel": name, "ok": False, "error": "通道不存在"})
                continue
            try:
                results.append(channel.send(settings.push, message))
            except Exception as exc:
                results.append({"channel": name, "ok": False, "error": str(exc)})
        return {"results": results}

    _mount_frontend(app)
    return app


def get_frontend_dist() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "frontend" / "dist"
    return get_project_root() / "frontend" / "dist"


def _mount_frontend(app: FastAPI) -> None:
    dist = get_frontend_dist()
    if not dist.exists():
        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        def index_placeholder():
            return "<h2>清流简报后端已启动</h2><p>前端尚未构建。请运行 <code>npm run build</code> 后刷新。</p>"
        return

    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    app.mount("/icons", StaticFiles(directory=dist / "icons"), name="icons") if (dist / "icons").exists() else None

    no_cache_files = {"sw.js", "registerSW.js", "manifest.webmanifest", "favicon.svg"}

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        file_path = dist / full_path
        if full_path and file_path.is_file():
            headers = {"Cache-Control": "no-store"} if full_path in no_cache_files else None
            return FileResponse(file_path, headers=headers)
        return HTMLResponse(
            (dist / "index.html").read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store"},
        )


def mask_secret(value: str) -> str:
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "*" * max(0, len(value) - 8) + value[-4:]


def _validate_source_payload(payload: dict[str, Any]) -> tuple[str, str, str | None]:
    """校验源表单，返回 (name, url, error)。name/url 必填且 URL 必须是 http(s)。"""
    name = str(payload.get("name") or "").strip()
    url = str(payload.get("url") or "").strip()
    if not name:
        return "", "", "源名称不能为空"
    if len(name) > 200:
        return "", "", "源名称过长（最多 200 字符）"
    if not url:
        return "", "", "源 URL 不能为空"
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return "", "", "源 URL 必须是以 http:// 或 https:// 开头的有效地址"
    return name, url, None

def is_masked(value: Any) -> bool:
    return isinstance(value, str) and "*" in value


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def parse_json_list(value: Any) -> list[int]:
    import json

    try:
        data = json.loads(value or "[]")
        return [int(item) for item in data]
    except Exception:
        return []


def parse_json_str_list(value: Any) -> list[str]:
    import json

    try:
        data = json.loads(value or "[]")
        return [str(item) for item in data]
    except Exception:
        return []


def parse_json_map(value: Any) -> dict[str, str]:
    import json

    try:
        data = json.loads(value or "{}")
        return {str(key): str(item) for key, item in data.items()}
    except Exception:
        return {}


def parse_json_value(value: Any, default: Any) -> Any:
    import json

    try:
        return json.loads(value)
    except Exception:
        return default


def find_free_port(host: str, port: int) -> int:
    for candidate in range(port, port + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, candidate))
                return candidate
            except OSError:
                continue
    return port


def open_browser_when_ready(url: str, host: str, port: int) -> None:
    for _ in range(100):
        try:
            with socket.create_connection((host, port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.2)
    webbrowser.open(url)


def run() -> None:
    import uvicorn

    ensure_stdio()
    configure_logging()
    settings = store.settings
    host = "0.0.0.0" if settings.security.lan_mode else settings.host
    # 端口被占时临时递增即可，不要写回配置，避免端口永久漂移
    port = find_free_port(host, settings.port)
    url = f"http://{'127.0.0.1' if host == '0.0.0.0' else host}:{port}"
    connect_host = "127.0.0.1" if host == "0.0.0.0" else host
    if settings.auto_open_browser:
        threading.Thread(
            target=open_browser_when_ready,
            args=(url, connect_host, port),
            daemon=True,
        ).start()
    try:
        uvicorn.run(
            app,
            host=host,
            port=port,
            log_level="info",
            log_config=None,
            access_log=False,
        )
    except KeyboardInterrupt:
        # Windows 上 Ctrl+C 时 uvicorn 会抛 KeyboardInterrupt/CancelledError，这里优雅退出
        logging.getLogger("qingliu").info("收到停止信号，清流简报已退出")


app = create_app()
