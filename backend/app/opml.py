from __future__ import annotations

import time
from xml.etree import ElementTree as ET

from .db import Database
from .pipeline.url_safety import validate_public_url


def export_opml(db: Database) -> str:
    root = ET.Element("opml", version="2.0")
    head = ET.SubElement(root, "head")
    ET.SubElement(head, "title").text = "清流简报订阅源"
    body = ET.SubElement(root, "body")
    for row in db.query("SELECT * FROM sources ORDER BY id"):
        ET.SubElement(
            body,
            "outline",
            text=str(row["name"]),
            title=str(row["name"]),
            type="rss",
            xmlUrl=str(row["url"]),
        )
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def import_opml(db: Database, xml_text: str) -> int:
    root = ET.fromstring(xml_text)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    created = 0
    existing = {
        str(row["url"]).strip().lower()
        for row in db.query("SELECT url FROM sources")
    }
    for outline in root.iter("outline"):
        url = str(outline.get("xmlUrl") or outline.get("url") or "").strip()
        if not url:
            continue
        try:
            validate_public_url(url)
        except ValueError:
            continue
        if url.lower() in existing:
            continue
        name = str(outline.get("text") or outline.get("title") or url).strip()
        db.execute(
            "INSERT INTO sources(name,url,category,enabled,weight,rsshub_url,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (name, url, "导入", 1, 1, "", now, now),
        )
        existing.add(url.lower())
        created += 1
    return created
