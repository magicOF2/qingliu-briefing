from __future__ import annotations

import argparse
import json
import sys

from .main import run


def main() -> None:
    parser = argparse.ArgumentParser(prog="qingliu")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("run", help="启动 Web 服务").add_argument("--once", action="store_true")
    translate_parser = sub.add_parser("translate-stories", help="重新生成历史简报的中英文话题总结")
    translate_parser.add_argument("--digest-id", type=int, default=None, help="只处理指定简报 ID")
    args = parser.parse_args()
    if args.command == "run" and getattr(args, "once", False):
        from .db import get_db
        from .runner import run_pipeline

        db = get_db()
        result = run_pipeline(db)
        print(result)
        return
    if args.command == "translate-stories":
        from .db import get_db
        from .story_translate import translate_digests

        db = get_db()
        processed = translate_digests(db, args.digest_id)
        for item in processed:
            if item.get("skipped"):
                print(f"skip digest {item['digest_id']}: {item['articles']} articles (limit 30)")
            else:
                print(
                    f"digest {item['digest_id']}: zh={item['zh_stories']} stories, "
                    f"en={item['en_stories']} stories"
                )
        db.close()
        return
    run()


if __name__ == "__main__":
    main()
