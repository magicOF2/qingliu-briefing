from backend.app.pipeline.dedup import deduplicate, url_hash
from backend.app.pipeline.filter import prefilter
from backend.app.pipeline.models import CandidateArticle, RawArticle


def test_prefilter_matches_keywords(db, test_source):
    raw = RawArticle(test_source, "源", "https://x.com/1", "OpenAI 发布新模型", "大模型产品", "正文")
    result = prefilter([raw], db)
    assert result
    assert result[0].topics


def test_prefilter_excludes_unmatched(db, test_source):
    raw = RawArticle(test_source, "源", "https://x.com/2", "今日天气不错", "旅游美食", "正文")
    assert prefilter([raw], db) == []


def test_deduplicate_three_layers(db):
    items = [
        CandidateArticle(1, "源", "https://x.com/a1", url_hash("https://x.com/a1"), "标题重复", "摘要", "正文", "fp1", "", topics=[1]),
        CandidateArticle(1, "源", "https://x.com/a2", url_hash("https://x.com/a2"), "标题重复", "摘要", "更长正文", "fp2", "", topics=[1]),
    ]
    kept = deduplicate(items, db)
    assert len(kept) == 1
    assert "更长正文" in kept[0].content


def test_deduplicate_counts_multi_source_cluster(db):
    items = [
        CandidateArticle(1, "源A", "https://x.com/a1", url_hash("https://x.com/a1"), "同一重大新闻", "摘要1", "正文A", "fpa", "", topics=[1]),
        CandidateArticle(2, "源B", "https://x.com/a2", url_hash("https://x.com/a2"), "同一重大新闻", "摘要2", "正文B", "fpb", "", topics=[1]),
        CandidateArticle(3, "源C", "https://x.com/a3", url_hash("https://x.com/a3"), "同一重大新闻", "摘要3", "正文C", "fpc", "", topics=[1]),
    ]
    kept = deduplicate(items, db)
    assert len(kept) == 1
    assert kept[0].source_count == 3
    assert kept[0].confidence == "verified"
    assert set(kept[0].source_names) == {"源A", "源B", "源C"}


def test_deduplicate_merges_topic_membership(db):
    items = [
        CandidateArticle(1, "源A", "https://x.com/a1", url_hash("https://x.com/a1"), "同一新闻", "摘要1", "正文A", "fpa", "", topics=[1], topic_weights={1: 3}),
        CandidateArticle(2, "源B", "https://x.com/a2", url_hash("https://x.com/a2"), "同一新闻", "摘要2", "正文B", "fpb", "", topics=[2], topic_weights={2: 2}),
    ]
    kept = deduplicate(items, db)
    assert len(kept) == 1
    assert set(kept[0].topics) == {1, 2}
    assert kept[0].topic_weights == {1: 3, 2: 2}
