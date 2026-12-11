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


def check_content_moderation(title: str, summary: str, body: str, *, automatic: bool = False) -> None:
    try:
        automaton, version = load_lexicon()
    except (ImportError, OSError, ValueError, BadZipFile):
        logger.exception("publication_lexicon_unavailable")
        raise ModerationHold(503, "内容词库暂不可用，稿件未公开，请稍后重试") from None

    review = None
    observed = set()
    for field, value in (("标题", title), ("摘要", summary), ("正文", body)):
        text = normalize_text(value)
        for end, (length, category, whole_ascii) in automaton.iter(text):
            start = end + 1 - length
            if whole_ascii and (
                (start > 0 and ASCII_WORD.fullmatch(text[start - 1]))
                or (end + 1 < len(text) and ASCII_WORD.fullmatch(text[end + 1]))
            ):
                continue
            if category in BLOCK_CATEGORIES:
                raise ModerationHold(409, f"{field}命中政治红线词表（{category}，词库 {version}），请修改后再发布")
            if category in OBSERVATION_CATEGORIES:
                observed.add(category)
            elif automatic and review is None:
                review = (field, category)

    if review:
        field, category = review
        raise ModerationHold(409, f"{field}命中{category}（词库 {version}），请人工审核后发布")
    if observed:
        logger.info("publication_lexicon_observed version=%s categories=%s", version, ",".join(sorted(observed)))
