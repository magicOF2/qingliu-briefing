import time

from backend.app import main
from backend.app.config import SettingsStore
from backend.app.db import Database
from fastapi.testclient import TestClient


def _make_app(tmp_path, monkeypatch):
    monkeypatch.setenv("QINGLIU_DISABLE_SCHEDULER", "1")
    monkeypatch.setenv("QINGLIU_DATA_DIR", str(tmp_path))
    database = Database(tmp_path)
    database.seed_defaults()
    settings_store = SettingsStore(tmp_path)
    monkeypatch.setattr(main, "get_db", lambda: database)
    monkeypatch.setattr(main, "store", settings_store)
    return main.create_app(), database


def test_health_and_auth(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert client.get("/api/topics").status_code == 200
    database.close()


def test_settings_update_display_mode(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        data = client.get("/api/settings").json()
        assert data["digest"]["display_mode"] == "topic"
        assert data["digest"]["max_stories_per_digest"] == 10

        response = client.put(
            "/api/settings",
            json={
                "digest": {
                    "display_mode": "article",
                    "max_articles_per_digest": 25,
                    "deep_summary_count": 5,
                }
            },
        )
        assert response.status_code == 200
        updated = response.json()
        assert updated["digest"]["display_mode"] == "article"
        assert updated["digest"]["max_articles_per_digest"] == 25
        assert updated["digest"]["deep_summary_count"] == 5

        # 旧字段仍兼容
        response = client.put("/api/settings", json={"digest": {"display_mode": "topic"}})
        assert response.json()["digest"]["display_mode"] == "topic"
    database.close()


def test_settings_update_masks_secrets(tmp_path, monkeypatch):
    """PUT /api/settings 响应中的 API key / 飞书 Secret / SMTP 密码必须掩码，不能回传明文。"""
    app, database = _make_app(tmp_path, monkeypatch)
    main.store.settings.llm.api_key = "sk-1234567890abcdef"
    main.store.settings.push.feishu_app_secret = "feishu-secret-xyz"
    main.store.settings.push.smtp_password = "smtp-pass-xyz"
    main.store.save()

    with TestClient(app) as client:
        # 保存任意设置，响应不应包含明文密钥
        response = client.put("/api/settings", json={"host": "127.0.0.1"})
        data = response.json()
        assert "sk-1234567890abcdef" not in data["llm"]["api_key"]
        assert "*" in data["llm"]["api_key"]
        assert "feishu-secret-xyz" not in data["push"]["feishu_app_secret"]
        assert "smtp-pass-xyz" not in data["push"]["smtp_password"]

        # GET 也应掩码
        data = client.get("/api/settings").json()
        assert "sk-1234567890abcdef" not in data["llm"]["api_key"]
        assert "*" in data["llm"]["api_key"]
    database.close()


def test_lan_mode_requires_token(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    main.store.settings.security.lan_mode = True
    main.store.save()
    with TestClient(app) as client:
        assert client.get("/api/topics").status_code == 401
        token = main.store.settings.security.access_token
        assert client.get("/api/topics", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    database.close()


def test_topic_sources_endpoints(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    topic = database.query_one("SELECT id FROM topics ORDER BY id LIMIT 1")
    source_rows = database.query("SELECT id, weight FROM sources ORDER BY id LIMIT 2")
    with TestClient(app) as client:
        rows = client.get(f"/api/topics/{topic['id']}/sources").json()
        assert rows
        payload = [
            {"source_id": row["id"], "weight": row["weight"], "enabled": True}
            for row in source_rows
        ]
        response = client.put(f"/api/topics/{topic['id']}/sources", json={"sources": payload})
        assert response.status_code == 200
        assert len(response.json()) == 2
    database.close()


def test_article_feedback_endpoint(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-13 00:00:00"
    article_id = database.execute(
        "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,status) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("https://x.com/1", "hash1", "测试文章", "摘要", "正文", "", now, "selected"),
    )
    with TestClient(app) as client:
        response = client.put(f"/api/articles/{article_id}/feedback", json={"feedback": "dislike"})
        assert response.status_code == 200
        assert response.json()["feedback"] == "dislike"
        rows = database.query("SELECT * FROM article_feedback")
        assert len(rows) == 1
        response = client.put(f"/api/articles/{article_id}/feedback", json={"feedback": "none"})
        assert response.status_code == 200
        assert response.json()["feedback"] == ""
        assert len(database.query("SELECT * FROM article_feedback")) == 0
    database.close()


def test_articles_dedupes_by_url_hash(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-13 00:00:00"
    for topic_id in (1, 2):
        database.execute(
            "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,topic_id,status,score) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("https://x.com/1", "same-hash", "重复标题", "摘要", "正文", "", now, topic_id, "selected", 0.8),
        )
    with TestClient(app) as client:
        rows = client.get("/api/articles?status=selected").json()
        assert len(rows) == 1
        assert "feedback" in rows[0]
    database.close()


def test_stats_endpoint(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    database.execute(
        "INSERT INTO pipeline_runs(started_at,duration_seconds,collected,candidates,selected,digests,push_ok,push_failed,push_errors,llm_calls,status,error) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        ("2026-08-15 09:00:00", 120.5, 400, 30, 20, 4, 2, 1, '[{"channel":"ntfy","error":"boom"}]', 60, "success", ""),
    )
    with TestClient(app) as client:
        data = client.get("/api/stats").json()
    assert data["totals"]["runs"] == 1
    assert data["totals"]["collected"] == 400
    assert data["totals"]["selected"] == 20
    assert data["runs"][0]["push_failed"] == 1
    assert data["runs"][0]["push_errors"][0]["channel"] == "ntfy"
    assert "source_health" in data
    database.close()


def test_article_content_endpoint(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-15 00:00:00"
    article_id = database.execute(
        "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,status,full_text) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        ("https://example.com/x", "hx", "测试", "摘要", "正文", "", now, "selected", "已有正文内容"),
    )
    with TestClient(app) as client:
        data = client.get(f"/api/articles/{article_id}/content").json()
    assert data["full_text"] == "已有正文内容"
    database.close()


def test_digest_groups_endpoint_groups_by_topic(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-13 00:00:00"
    database.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,overview,deep_summaries,article_ids,created_at,status) VALUES (?,?,?,?,?,?,?,?,?)",
        ("2026-08-13", 1, "AI 前沿 · 2026-08-13", "内容", "速览", "{}", "[1]", now, "published"),
    )
    database.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,overview,deep_summaries,article_ids,created_at,status) VALUES (?,?,?,?,?,?,?,?,?)",
        ("2026-08-14", 1, "AI 前沿 · 2026-08-14", "内容2", "速览2", "{}", "[1,2]", now, "published"),
    )
    database.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,overview,deep_summaries,article_ids,created_at,status) VALUES (?,?,?,?,?,?,?,?,?)",
        ("2026-08-14", 2, "科技公司 · 2026-08-14", "内容3", "速览3", "{}", "[3]", now, "published"),
    )
    with TestClient(app) as client:
        groups = client.get("/api/digests/groups").json()
    assert len(groups) == 2
    ai_group = next(group for group in groups if group["topic_id"] == 1)
    assert ai_group["version_count"] == 2
    assert ai_group["latest"]["date"] == "2026-08-14"
    assert ai_group["latest"]["article_count"] == 2
    database.close()


def test_digest_detail_returns_story_clusters(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-13 00:00:00"
    digest_id = database.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,overview,deep_summaries,story_clusters,article_ids,created_at,status) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            "2026-08-13",
            1,
            "AI 前沿 · 2026-08-13",
            "内容",
            "速览",
            "{}",
            '[{"story_id":0,"story_title":"Gemini 3.7 Flash 发布","summary":"综合总结","article_ids":[]}]',
            "[]",
            now,
            "published",
        ),
    )
    with TestClient(app) as client:
        data = client.get(f"/api/digests/{digest_id}").json()
    assert data["story_clusters"][0]["story_title"] == "Gemini 3.7 Flash 发布"
    database.close()


def test_read_later_filter(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-13 00:00:00"
    article_id = database.execute(
        "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,status) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("https://x.com/later", "hash-later", "稍后读文章", "摘要", "正文", "", now, "selected"),
    )
    with TestClient(app) as client:
        client.put(f"/api/articles/{article_id}/read", json={"state": "later"})
        later_rows = client.get("/api/articles?status=selected&read_state=later").json()
        assert len(later_rows) == 1
        assert later_rows[0]["id"] == article_id
        assert client.get("/api/articles?status=selected&read_state=read").json() == []
    database.close()


def test_favorites_endpoints(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-13 00:00:00"
    article_id = database.execute(
        "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,status) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("https://x.com/fav", "hash-fav", "收藏文章", "摘要", "正文", "", now, "selected"),
    )
    topic_id = database.query_one("SELECT id FROM topics ORDER BY id LIMIT 1")["id"]
    with TestClient(app) as client:
        response = client.put("/api/favorites", json={"item_type": "article", "item_id": article_id, "favorite": True})
        assert response.status_code == 200
        client.put("/api/favorites", json={"item_type": "topic", "item_id": topic_id, "favorite": True})
        data = client.get("/api/favorites").json()
        assert any(item["id"] == article_id for item in data["articles"])
        assert any(item["id"] == topic_id for item in data["topics"])
        client.put("/api/favorites", json={"item_type": "article", "item_id": article_id, "favorite": False})
        data = client.get("/api/favorites").json()
        assert not any(item["id"] == article_id for item in data["articles"])
    database.close()


def test_story_favorites_endpoints(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-15 00:00:00"
    # 插入话题引用的文章
    article_1 = database.execute(
        "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,status,published_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        ("https://x.com/story-a", "hash-a", "谷歌新模型报道", "摘要", "正文", "", now, "selected", now),
    )
    digest_id = database.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,overview,deep_summaries,story_clusters,article_ids,created_at,status) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            "2026-08-15",
            1,
            "AI 前沿 · 2026-08-15",
            "内容",
            "速览",
            "{}",
            f'[{{"story_id":0,"story_title":"谷歌发布新模型","summary":"详细概括","article_ids":[{article_1}],"source_names":["源A"],"source_count":1}},'
            '{"story_id":1,"story_title":"OpenAI 新动作","summary":"概括二","article_ids":[2],"source_names":["源B"],"source_count":1}]',
            f"[{article_1},2]",
            now,
            "published",
        ),
    )
    story_key = digest_id * 1000 + 0
    with TestClient(app) as client:
        # 收藏话题
        response = client.put(
            "/api/favorites",
            json={"item_type": "story", "item_id": story_key, "favorite": True},
        )
        assert response.status_code == 200
        data = client.get("/api/favorites").json()
        assert len(data["stories"]) == 1
        assert data["stories"][0]["story_title"] == "谷歌发布新模型"
        assert data["stories"][0]["digest_id"] == digest_id
        assert data["stories"][0]["summary"] == "详细概括"
        # 附带文章详情（标题、来源、URL、时间）
        assert len(data["stories"][0]["articles"]) == 1
        story_article = data["stories"][0]["articles"][0]
        assert story_article["title"] == "谷歌新模型报道"
        assert story_article["url"] == "https://x.com/story-a"
        assert story_article["source_name"] == "未知"
        assert story_article["published_at"]
        # 取消收藏
        client.put("/api/favorites", json={"item_type": "story", "item_id": story_key, "favorite": False})
        data = client.get("/api/favorites").json()
        assert data["stories"] == []
        # 收藏不存在的话题 -> 404
        response = client.put(
            "/api/favorites",
            json={"item_type": "story", "item_id": digest_id * 1000 + 99, "favorite": True},
        )
        assert response.status_code == 404
    database.close()


def test_pipeline_run_async(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        response = client.post("/api/pipeline/run", json={"collect": False, "push": False})
        assert response.status_code == 200
        job_id = response.json()["job_id"]
        assert job_id > 0
        # 等待任务完成
        job = {"status": "running"}
        for _ in range(50):
            job = client.get(f"/api/jobs/{job_id}").json()
            if job["status"] in {"success", "failed"}:
                break
            time.sleep(0.1)
        assert job["status"] in {"success", "failed"}
        # status 接口可用
        status = client.get("/api/pipeline/status").json()
        assert "running" in status
        assert "latest" in status
    database.close()


def test_background_job_progress(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        response = client.post("/api/digests/translate-stories", json={})
        assert response.status_code == 200
        job_id = response.json()["job_id"]
        job = {"status": "pending"}
        for _ in range(30):
            job = client.get(f"/api/jobs/{job_id}").json()
            if job["status"] in {"success", "failed"}:
                break
            time.sleep(0.1)
        assert job["status"] == "success"
        assert job["progress"] == 100
    database.close()


def test_article_search_and_filters(tmp_path, monkeypatch):
    app, database = _make_app(tmp_path, monkeypatch)
    now = "2026-08-13 00:00:00"
    first = database.execute(
        "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,status,score) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        ("https://x.com/gemini", "hash-gemini", "Gemini 3.7 Flash 发布", "摘要", "正文", "", now, "selected", 0.8),
    )
    second = database.execute(
        "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,status,score) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        ("https://x.com/deepseek", "hash-deepseek", "DeepSeek V4 Pro 上线", "摘要", "正文", "", now, "selected", 0.9),
    )
    with TestClient(app) as client:
        assert len(client.get("/api/articles?q=Gemini").json()) == 1
        client.put("/api/favorites", json={"item_type": "article", "item_id": first, "favorite": True})
        favorite_rows = client.get("/api/articles?favorite=true").json()
        assert [row["id"] for row in favorite_rows] == [first]
        client.put("/api/favorites", json={"item_type": "article", "item_id": second, "favorite": True})
        rows = client.get("/api/articles?favorite=true&sort=score").json()
        assert rows[0]["id"] == second
    database.close()


def test_source_create_validation(tmp_path, monkeypatch):
    """源创建/编辑必须有输入校验：缺名称/缺 URL/非法 URL 返回 400 而非 500。"""
    app, database = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        # 缺 name / 缺 url：应 400
        assert client.post("/api/sources", json={"url": "https://example.com/feed"}).status_code == 400
        assert client.post("/api/sources", json={"name": "示例"}).status_code == 400
        # 非法 URL 协议：应 400
        response = client.post("/api/sources", json={"name": "示例", "url": "ftp://example.com/feed"})
        assert response.status_code == 400
        # 合法创建
        response = client.post("/api/sources", json={"name": "示例源", "url": "https://example.com/feed"})
        assert response.status_code == 200
        source_id = response.json()["id"]
        # 重复 URL：应 400 且带提示
        response = client.post("/api/sources", json={"name": "另一个", "url": "https://example.com/feed"})
        assert response.status_code == 400
        assert "已存在" in response.json()["detail"]
        # 编辑时同样校验
        response = client.put(f"/api/sources/{source_id}", json={"name": "", "url": "https://example.com/feed"})
        assert response.status_code == 400
        response = client.put(f"/api/sources/{source_id}", json={"name": "新名字"})
        assert response.status_code == 200
        assert response.json()["name"] == "新名字"
    database.close()


def test_digest_export_filename_encoding(tmp_path, monkeypatch):
    """中文标题导出时 Content-Disposition 必须含 RFC 5987 filename* 编码。"""
    from urllib.parse import unquote

    app, database = _make_app(tmp_path, monkeypatch)
    digest_id = database.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,created_at) VALUES (?,?,?,?,?)",
        ("2026-08-23", None, "AI 前沿 · 今日简报", "# 内容", "2026-08-23 08:00:00"),
    )
    with TestClient(app) as client:
        response = client.get(f"/api/digests/{digest_id}/export")
        assert response.status_code == 200
        disposition = response.headers["content-disposition"]
        assert "filename*=" in disposition and "UTF-8''" in disposition
        encoded = disposition.split("filename*=UTF-8''")[1].removesuffix(".md")
        assert unquote(encoded) == "AI 前沿 · 今日简报"
    database.close()
