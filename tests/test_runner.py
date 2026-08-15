from backend.app.config import AppSettings
from backend.app.pipeline.models import CandidateArticle
from backend.app.runner import _digest_input_limit, _load_disliked, _prelimit_candidates, _select_for_digest


def test_select_for_digest_caps_and_diversifies():
    articles = []
    for index in range(30):
        articles.append(
            {
                "id": index + 1,
                "source_name": "源A" if index % 2 == 0 else "源B",
                "score": round(1.0 - index / 100.0, 3),
                "title": f"文章 {index + 1}",
            }
        )
    result = _select_for_digest(articles, 20)
    assert len(result) <= 20
    assert sum(1 for a in result if a["source_name"] == "源A") <= 6
    assert sum(1 for a in result if a["source_name"] == "源B") <= 6


def test_prelimit_candidates_keeps_top_per_topic():
    candidates = [
        CandidateArticle(1, "源", f"https://x.com/{i}", f"h{i}", "s", "c", "fp", "", "", topics=[1])
        for i in range(10)
    ]
    for index, item in enumerate(candidates):
        item.score = index / 10.0
    kept = _prelimit_candidates(candidates, {1: {"id": 1}}, 3)
    assert len(kept) == 3
    assert {item.url for item in kept} == {"https://x.com/7", "https://x.com/8", "https://x.com/9"}


def test_load_disliked(db):
    now = "2026-08-13 00:00:00"
    article_id = db.execute(
        "INSERT INTO articles(source_id,url,url_hash,title,summary,content_snippet,content_hash,collected_at,topic_id,status) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (1, "https://x.com/1", "h1", "标题", "摘要", "正文", "", now, 1, "selected"),
    )
    db.execute(
        "INSERT INTO article_feedback(article_id,feedback,updated_at) VALUES (?,?,?)",
        (article_id, "dislike", now),
    )
    disliked = _load_disliked(db)
    assert 1 in disliked["source_ids"]
    assert 1 in disliked["topic_ids"]


def test_digest_input_limit_by_mode():
    settings = AppSettings()
    settings.digest.display_mode = "topic"
    settings.digest.max_stories_per_digest = 10
    assert _digest_input_limit(settings) == 30

    settings.digest.display_mode = "article"
    settings.digest.max_articles_per_digest = 20
    assert _digest_input_limit(settings) == 20


def test_digest_message_link_uses_public_base_url():
    from backend.app.runner import _digest_message

    settings = AppSettings()
    # 未配置 base_url -> 相对路径
    msg = _digest_message("AI 前沿", [{"title": "t", "score": 0.9}], 5, settings)
    assert msg.link == "/digest/5"

    # 配置 base_url -> 完整链接（手机可点击直达）
    settings.push.public_base_url = "http://192.168.1.100:8765"
    msg = _digest_message("AI 前沿", [{"title": "t", "score": 0.9}], 5, settings)
    assert msg.link == "http://192.168.1.100:8765/digest/5"
