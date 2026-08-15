from backend.app.pipeline.stories import cluster_articles, fallback_story_clusters, top_story_clusters


def _article(article_id: int, title: str) -> dict:
    return {
        "id": article_id,
        "title": title,
        "score": 0.9,
        "source_name": "源A",
        "source_names": ["源A"],
        "takeaway": f"摘要 {article_id}",
        "summary": "",
    }


def test_cluster_articles_groups_same_story():
    articles = [
        _article(1, "Gemini 3.7 Flash 发布：谷歌新模型性能大幅提升"),
        _article(2, "谷歌发布 Gemini 3.7 Flash，编码能力大幅提升"),
        _article(3, "OpenAI 发布 GPT-5.6，Agent 能力再升级"),
        _article(4, "DeepSeek Harness 开源框架公测"),
    ]
    clusters = cluster_articles(articles)
    assert len(clusters) == 3
    first_ids = {article["id"] for article in clusters[0]["articles"]}
    assert first_ids == {1, 2}


def test_fallback_story_clusters_exports_sources():
    clusters = cluster_articles(
        [
            _article(1, "Gemini 3.7 Flash 发布"),
            _article(2, "谷歌发布 Gemini 3.7 Flash"),
        ]
    )
    stories = fallback_story_clusters(clusters)
    assert len(stories) == 1
    assert stories[0]["article_ids"] == [1, 2]
    assert stories[0]["source_names"] == ["源A"]
    assert stories[0]["summary"]


def test_top_story_clusters_keeps_highest_scoring_and_merges_dropped():
    articles = [
        _article(1, "Gemini 3.7 Flash 发布：谷歌新模型性能大幅提升"),
        _article(2, "谷歌发布 Gemini 3.7 Flash，编码能力大幅提升"),
        _article(3, "OpenAI 发布 GPT-5.6，Agent 能力再升级"),
        _article(4, "DeepSeek Harness 开源框架公测"),
        _article(5, "英伟达发布新一代显卡"),
        _article(6, "NVIDIA 新款 GPU 亮相"),
    ]
    for index, article in enumerate(articles):
        article["score"] = 0.95 - index * 0.01
    clusters = cluster_articles(articles)
    assert len(clusters) >= 4
    kept = top_story_clusters(clusters, 2)
    assert len(kept) == 2
    kept_ids = {
        member["id"] for cluster in kept for member in cluster["articles"]
    }
    assert kept_ids == {1, 2, 3, 4, 5, 6}
    top_ids = {
        cluster["representative"]["id"] for cluster in kept
    }
    assert top_ids == {1, 3}


def test_top_story_clusters_keeps_all_when_under_limit():
    clusters = cluster_articles(
        [
            _article(1, "Gemini 3.7 Flash 发布"),
            _article(2, "OpenAI 发布 GPT-5.6"),
        ]
    )
    kept = top_story_clusters(clusters, 10)
    assert len(kept) == len(clusters)
