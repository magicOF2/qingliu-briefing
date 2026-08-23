"""i18n 键完整性校验：对比 t('key') 使用与 i18n.js 定义。"""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "frontend"
i18n_src = (root / "src" / "i18n.js").read_text(encoding="utf-8")


def extract_const_section(text: str, name: str) -> set[str]:
    """提取 `const <name> = { ... };` 顶层键（2 空格缩进）。"""
    m = re.search(rf"const {name}\s*=\s*\{{", text)
    if not m:
        return set()
    start = m.end()
    depth, i = 1, start
    while i < len(text) and depth > 0:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    body = text[start : i - 1]
    # 顶层键形如 "\n  key:"（恰好 2 空格缩进）
    return set(re.findall(r"^ {2}(\w+)\s*:", body, re.MULTILINE))


zh_keys = extract_const_section(i18n_src, "zh")
en_keys = extract_const_section(i18n_src, "en")
print(f"zh defined: {len(zh_keys)}, en defined: {len(en_keys)}")

used = set()
for pattern in ("*.vue", "*.js"):
    for f in (root / "src").rglob(pattern):
        content = f.read_text(encoding="utf-8")
        used.update(re.findall(r"\bt\('(\w+)'", content))
print(f"keys used in views/code: {len(used)}")

missing_zh = sorted(used - zh_keys)
missing_en = sorted(used - en_keys)
en_gap = sorted(zh_keys - en_keys)
if missing_zh:
    print("USED but MISSING in zh:", missing_zh)
else:
    print("all used keys exist in zh OK")
if missing_en:
    print("USED but MISSING in en:", missing_en)
else:
    print("all used keys exist in en OK")
if en_gap:
    print("defined in zh but NOT translated in en:", en_gap)
else:
    print("zh/en key sets aligned OK")
sys.exit(0)
