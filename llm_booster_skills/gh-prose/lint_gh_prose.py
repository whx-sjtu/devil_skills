#!/usr/bin/env python3
"""Form checks for GitHub prose. Usage: lint_gh_prose.py --kind KIND FILE. Exit 1 on hits."""

import argparse
import re
import sys
from pathlib import Path

LANGUAGES = ("English", "中文")
BUDGET = {
    "issue": 150,
    "brief": 250,
    "pr": 300,
    "ruling": 150,
    "review": 200,
    "comment": 80,
    "inline": 60,
}
STATE = re.compile(
    r"\b(Closes|Fixes|Part of|Blocked|Claimed|Needs owner ruling|Ready|No blocking|APPROVE|REQUEST CHANGES|Round \d+ pushed)\b"
)
PATTERNS = {
    "private ref (link it or say it)": r"\u00a7|\b[DPTW]\d+(\.\d+)?\b|[Pp]rinciple \d|\bthe brief\b|\b[Dd]oc \d+",
    "line number (cite path + symbol)": r"\.(py|sh|json|md|ya?ml|toml|cpp|h)`?:\d+|`:\d+`",
    "process narration": r"(?i)md5|docker cp|git archive|__file__|tarball",
    "round history in body": r"(?i)\bround \d",
    "non-English text": r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]",
    "em dash": "\u2014",
    "emoji": r"[\U0001F300-\U0001FAFF\u2600-\u27BF]",
}


def visible(text):
    """Text outside <details> and fenced code: where budgets apply."""
    text = re.sub(r"<details>.*?</details>", "", text, flags=re.S)
    return re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)


def lint(text, kind, language="English"):
    if language not in LANGUAGES:
        raise ValueError(f"不支持的 publish_language / language: {language!r}；仅支持 English、中文")
    out = visible(text)
    lines = out.splitlines()
    hits = []
    # 中文逐字计数，其余内容仍按空白分词，避免整段中文只算一词。
    counted = re.sub(r"([\u4e00-\u9fff])", r" \1 ", out) if language == "中文" else out
    words = len(counted.split())
    if words > BUDGET[kind]:
        hits.append(f"{words} words outside <details>/code, budget {BUDGET[kind]}")
    bold = re.sub(r"`[^`]*`", "", out).count("**") // 2
    if bold > 3:
        hits.append(f"{bold} bold spans, max 3")
    first = next((l for l in lines if l.strip()), "")
    has_state = STATE.search(first) or (
        language == "中文" and re.match(r"[\s#>*_]*(待评审|已更新|无阻塞|需要确认)", first)
    )
    if kind not in ("issue", "brief", "inline") and not has_state:
        hits.append(f"first line states no state or ask: {first[:60]!r}")
    verdict = r"[\s#>*_]*(APPROVE|REQUEST CHANGES)\b.*\b[0-9a-f]{7,40}\b"
    if kind == "review" and not re.match(verdict, first):
        hits.append(f"first line is no verdict naming its head sha: {first[:60]!r}")
    for n, line in enumerate(lines, 1):
        line = re.sub(r"\[[^\]]*\]\([^)]*\)", "", line)  # a linked ref is fine
        for name, pat in PATTERNS.items():
            if name == "non-English text" and language == "中文":
                pat = r"[\u3040-\u30ff\uac00-\ud7af]"
            if name == "round history in body" and kind in ("comment", "review"):
                continue
            if name.startswith("line number") and kind == "inline":
                continue  # GitHub pins an inline comment to a commit
            m = re.search(pat, line)
            if m:
                hits.append(f"line {n}: {name}: {m.group(0)!r}")
    for block in re.findall(r"(?m)(?:^[ \t]*(?:[-*] |\d+\. |\|).*\n?)+", out):
        run = sum(not re.match(r"\s*\|[-| :]+\|\s*$", l) for l in block.splitlines())
        if run > 6:  # ponytail: 5 items + a table header, lists get the same slack
            hits.append(f"list/table of {run} lines, max 5 items")
    return hits


def project_language():
    """从工作目录向上查找最近的项目语言设置。"""
    cwd = Path.cwd()
    for directory in (cwd, *cwd.parents):
        overlay = directory / ".claude" / "agent-team.md"
        if overlay.is_file():
            text = overlay.read_text(encoding="utf-8")
            frontmatter = re.match(r"---\n(.*?)\n---(?:\n|$)", text, re.S)
            if not frontmatter:
                raise ValueError(f"{overlay}: 缺少完整的 --- 前置配置块")
            language = None
            for line in frontmatter.group(1).splitlines():
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                key, sep, value = line.partition(":")
                if line[0].isspace() or not sep or not key.strip() or not value.strip():
                    raise ValueError(f"{overlay}: 配置行必须为顶层非空 key: value: {line!r}")
                if key.strip() == "publish_language":
                    if language is not None:
                        raise ValueError(f"{overlay}: publish_language 重复设置")
                    language = value.strip()
            return language if language is not None else "English"
    return "English"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=BUDGET, required=True)
    ap.add_argument("--language", choices=LANGUAGES, help="覆盖项目发布语言")
    ap.add_argument("file")
    a = ap.parse_args()
    try:
        language = a.language if a.language is not None else project_language()
        hits = lint(Path(a.file).read_text(encoding="utf-8"), a.kind, language)
    except (OSError, ValueError) as e:
        ap.error(str(e))
    print("\n".join(hits) or "clean")
    sys.exit(1 if hits else 0)
