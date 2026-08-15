"""文章全文抓取：用 trafilatura 提取正文，缓存在 articles.full_text。"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx
import trafilatura

from ..db import Database
from .url_safety import validate_public_url

logger = logging.getLogger("qingliu.fulltext")

# 单篇抓取超时
FETCH_TIMEOUT = 15.0
# 正文最小长度，太短视为抓取失败（可能是登录墙/反爬页）
MIN_FULL_TEXT = 200


def fetch_full_text(url: str) -> str:
    """抓取并提取文章正文，失败返回空字符串。"""
    url = (url or "").strip()
    if not url:
        return ""
    try:
        validate_public_url(url)
    except ValueError as exc:
        logger.warning("fulltext: 非法 URL %s: %s", url, exc)
        return ""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    try:
        with httpx.Client(
            timeout=FETCH_TIMEOUT,
            follow_redirects=True,
            headers=headers,
        ) as client:
            resp = client.get(url)
            resp.raise_for_status()
            html = resp.text
    except Exception as exc:
        logger.info("fulltext: 抓取失败 %s: %s", url, exc)
        return ""
    try:
        extracted = trafilatura.extract(html, include_comments=False, include_tables=False)
    except Exception as exc:
        logger.warning("fulltext: 正文提取失败 %s: %s", url, exc)
        return ""
    text = (extracted or "").strip()
    if len(text) < MIN_FULL_TEXT:
        # 太短多半是反爬/登录页，不缓存
        return ""
    return text


def ensure_full_text(db: Database, article: dict[str, Any] | int) -> dict[str, Any]:
    """返回带 full_text 的文章；未抓取过则现场抓取并缓存。

    article 可以是 dict（行）或 int（id）。返回 dict（若传入 int 则补查询）。
    """
    if isinstance(article, dict):
        row = dict(article)
    else:
        row = db.query_one(
            "SELECT a.*, COALESCE(s.name, '未知') AS source_name "
            "FROM articles a LEFT JOIN sources s ON a.source_id=s.id WHERE a.id=?",
            (int(article),),
        )
        if not row:
            raise LookupError("文章不存在")
    if row.get("full_text"):
        return row
    url = str(row.get("url") or "")
    text = fetch_full_text(url)
    if text:
        db.execute(
            "UPDATE articles SET full_text=? WHERE id=?",
            (text[:200_000], int(row["id"])),
        )
        row["full_text"] = text
    return row


def fetch_missing_for_digest(db: Database, article_ids: list[int]) -> dict[int, str]:
    """批量抓取某简报缺失的全文（话题/文章页预取用），返回 {article_id: full_text}。

    控制并发与总量，避免管线/页面卡顿。
    """
    from concurrent.futures import ThreadPoolExecutor

    if not article_ids:
        return {}
    placeholders = ",".join("?" for _ in article_ids)
    rows = db.query(
        f"SELECT id, url, full_text FROM articles WHERE id IN ({placeholders})",
        article_ids,
    )
    missing = [row for row in rows if not row.get("full_text")]
    result: dict[int, str] = {}
    if not missing:
        return result

    def _work(row: dict[str, Any]) -> tuple[int, str] | None:
        text = fetch_full_text(str(row.get("url") or ""))
        if not text:
            return None
        db.execute(
            "UPDATE articles SET full_text=? WHERE id=?",
            (text[:200_000], int(row["id"])),
        )
        return int(row["id"]), text

    started = time.time()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for outcome in pool.map(_work, missing):
            if outcome:
                result[outcome[0]] = outcome[1]
    logger.info(
        "fulltext: 预取完成 %d/%d 篇，耗时 %.1fs",
        len(result),
        len(missing),
        time.time() - started,
    )
    return result
