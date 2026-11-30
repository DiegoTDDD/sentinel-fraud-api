"""Policy sections and BM25 keyword retrieval (pure Python, deterministic)."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from importlib import resources

STOPWORDS = frozenset(
    """a an and are as at be been before but by can could do does for from had has have how
    i if in into is it its may might must no not of on or our over shall should so than that
    the their them then there these they this to too under up was we were what when where
    which while who will with within without would you your""".split()
)
HEADING = re.compile(r"^##\s+(?:\[([A-Za-z0-9][A-Za-z0-9.\-]*)\]\s*)?(.+?)\s*$")


@dataclass(frozen=True)
class Section:
    section_id: str
    title: str
    text: str
    document_id: int | None = None  # None = default pack


def _stem(word: str) -> str:
    for suffix, keep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)] + keep
    return word


def tokenize(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9]+", folded)
    return [_stem(w) for w in words if len(w) > 1 and w not in STOPWORDS]


def split_sections(markdown: str, fallback_prefix: str,
                   document_id: int | None = None) -> list[Section]:
    """Split on ``##`` headings. ``## [ID] Title`` keeps ID; others get ``PREFIX-n``."""
    sections: list[Section] = []
    current: tuple[str, str] | None = None
    body: list[str] = []

    def flush() -> None:
        if current:
            text = "\n".join(body).strip()
            sections.append(Section(current[0], current[1], text, document_id))

    for line in markdown.splitlines():
        match = HEADING.match(line)
        if match:
            flush()
            sid = match.group(1) or f"{fallback_prefix}-{len(sections) + 1}"
            current, body = (sid.upper(), match.group(2).strip()), []
        elif current:
            body.append(line)
    flush()
    return sections


class BM25Index:
    """Okapi BM25 over section title + text (title weighted twice)."""

    def __init__(self, sections: list[Section], k1: float = 1.5, b: float = 0.75):
        self.sections = sections
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenize(f"{s.title} {s.title} {s.text}")) for s in sections]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg_len = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        df: Counter[str] = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, k: int = 5) -> list[tuple[Section, float]]:
        terms = tokenize(query)
        scored: list[tuple[float, int]] = []
        for i, doc in enumerate(self.docs):
            score = 0.0
            norm = self.k1 * (1 - self.b + self.b * self.lengths[i] / (self.avg_len or 1))
            for t in terms:
                tf = doc.get(t, 0)
                if tf:
                    score += self.idf[t] * tf * (self.k1 + 1) / (tf + norm)
            if score > 0:
                scored.append((score, i))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [(self.sections[i], round(s, 4)) for s, i in scored[:k]]


def load_default_pack() -> list[Section]:
    text = resources.files("sentinel").joinpath("policies/default_pack.md").read_text("utf-8")
    return split_sections(text, fallback_prefix="DEFAULT")
