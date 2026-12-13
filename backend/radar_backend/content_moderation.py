"""Local publication scan using the bundled Sensitive-lexicon snapshot."""

import logging
import re
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unicodedata import normalize
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException

logger = logging.getLogger(__name__)
LEXICON_PATH = Path(__file__).with_name("data") / "sensitive-lexicon.zip"
BLOCK_CATEGORIES = {"政治类型", "反动词库"}
OBSERVATION_CATEGORIES = {
    "微信输入法内置词库26.11.7",
    "网易前端过滤敏感词库",
    "零时-Tencent",
}
ASCII_WORD = re.compile(r"[a-z0-9_]")
ASCII_TERM = re.compile(r"[a-z0-9]+")


class ModerationHold(HTTPException):
    """Publication must stop, but generated drafts can still be saved."""


def normalize_text(text: str) -> str:
    return normalize("NFKC", text).lower()


@lru_cache(maxsize=1)
def load_lexicon():
    import ahocorasick

    data = LEXICON_PATH.read_bytes()
    entries = {}
    categories = set()
    with ZipFile(BytesIO(data)) as archive:
        for name in sorted(archive.namelist()):
            parts = name.split("/")
            if len(parts) != 3 or parts[1] != "Vocabulary" or not name.endswith(".txt"):
                continue
            category = parts[2].removesuffix(".txt")
            for line in archive.read(name).decode("utf-8-sig").splitlines():
                word = normalize_text(line.strip())
                # Single characters in aggregate lists match ordinary prose too broadly.
                if len(word) < 2:
                    continue
                categories.add(category)
                previous = entries.get(word)
                if (category in BLOCK_CATEGORIES or previous is None
                        or (previous in OBSERVATION_CATEGORIES and category not in OBSERVATION_CATEGORIES)):
                    entries[word] = category

    if not BLOCK_CATEGORIES <= categories:
        raise ValueError("Required moderation categories are missing")

    automaton = ahocorasick.Automaton()
    for word, category in entries.items():
        automaton.add_word(word, (len(word), category, ASCII_TERM.fullmatch(word) is not None))
    automaton.make_automaton()
    return automaton, sha256(data).hexdigest()[:12]


# Only classify the matched span. A medical phrase elsewhere cannot clear a hit.
MEDICAL_PHRASES = {
    "信息": re.compile(r"(?:登记|注册|公示|受理|披露|申报|审评|临床|药品|试验|用药|安全性|原文|监管|公告|审批|企业|公开|项目|研究|来源|产品|变更|备案|药物|招募|药监局|上市许可|招标|专利|说明书|适应症|标签|平台|证据)信息|信息(?:披露|公示|登记|平台|公开|发布)"),
    "安全": re.compile(r"安全性|药品安全|用药安全|药物安全|安全信号"),
    "公开信": re.compile(r"公开信息"),
}


def classify(word, category, text, start, end):
    if category in BLOCK_CATEGORIES:
        return "block"
    if category in OBSERVATION_CATEGORIES:
        return "observe"
    pattern = MEDICAL_PHRASES.get(word)
    if pattern and any(m.start() <= start and m.end() >= end for m in
                       pattern.finditer(text, max(0, start-8), end+8)):
        return "medical"
    return "review"


def moderation_report(title, summary, body, *, review_medical=False):
    try:
        automaton, version = load_lexicon()
    except (ImportError, OSError, ValueError, BadZipFile):
        logger.exception("publication_lexicon_unavailable")
        raise ModerationHold(503, "内容词库暂不可用，稿件未公开，请稍后重试") from None

    hits = {}
    for field, value in (("标题", title), ("摘要", summary), ("正文", body)):
        text = normalize_text(value)
        for last, (length, category, whole_ascii) in automaton.iter(text):
            end = last + 1
            start = end - length
            if whole_ascii and (
                (start > 0 and ASCII_WORD.fullmatch(text[start - 1]))
                or (end < len(text) and ASCII_WORD.fullmatch(text[end]))
            ):
                continue
            word = text[start:end]
            level = classify(word, category, text, start, end)
            if review_medical and level == "medical":
                level = "review"
            key = (level, field, word)
            if key not in hits:
                hits[key] = dict(field=field, word=word, level=level, category=category,
                                 context=text[max(0, start-36):end+36], count=0)
            hits[key]["count"] += 1
    ordered = sorted(hits.values(), key=lambda h: ("block", "review", "medical", "observe").index(h["level"]))
    return {"version": version, "hits": ordered[:100], "total": len(ordered)}


def check_content_moderation(title: str, summary: str, body: str, *, automatic: bool = False, review_medical=False) -> None:
    report = moderation_report(title, summary, body, review_medical=review_medical)
    for hit in report["hits"]:
        field, category = hit["field"], hit["category"]
        detail = f"{category}，词库 {report['version']}"
        if hit["level"] == "block":
            raise ModerationHold(409, f"{field}命中政治红线词表（{detail}），请修改后再发布")
        if automatic and hit["level"] == "review":
            raise ModerationHold(409, f"{field}命中{detail}，请人工审核后发布")
