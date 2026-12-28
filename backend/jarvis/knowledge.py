"""Local knowledge + memory retrieval: chunking and a dependency-free BM25 ranker.

No embeddings, no vector database, no network: a small Okapi BM25 index over words runs in
milliseconds on a personal knowledge base and works fully offline. The ranking is deliberately
isolated here so a future embedding backend can sit beside it without touching callers.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

DEFAULT_CHUNK_CHARS = 1100
DEFAULT_CHUNK_OVERLAP = 160
MAX_CHUNKS_PER_DOC = 600

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

# Small English stop-word list; questions and glue words would otherwise dominate short chunks.
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "could", "did",
        "do", "does", "doing", "for", "from", "had", "has", "have", "having", "he", "her",
        "here", "hers", "him", "his", "how", "i", "if", "in", "into", "is", "it", "its", "just",
        "me", "more", "most", "my", "no", "nor", "not", "of", "on", "only", "or", "other",
        "our", "ours", "out", "over", "own", "please", "same", "she", "should", "so", "some",
        "such", "than", "that", "the", "their", "theirs", "them", "then", "there", "these",
        "they", "this", "those", "through", "to", "too", "under", "until", "up", "very", "was",
        "we", "were", "what", "when", "where", "which", "while", "who", "whom", "why", "will",
        "with", "would", "you", "your", "yours",
    }
)


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens, dropping one-character tokens and common English stop words."""
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(text.lower()):
        token = match.group(0)
        if len(token) < 2:
            continue
        if token in _STOPWORDS and not token.isdigit():
            continue
        tokens.append(token)
    return tokens


def _split_units(text: str, max_chars: int) -> list[str]:
    units: list[str] = []
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    for paragraph in paragraphs:
        if len(paragraph) <= max_chars:
            units.append(paragraph)
            continue
        sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", paragraph)]
        for sentence in sentences:
            if not sentence:
                continue
            while len(sentence) > max_chars:
                cut = sentence.rfind(" ", 0, max_chars)
                if cut < max_chars // 2:
                    cut = max_chars
                piece = sentence[:cut].strip()
                if piece:
                    units.append(piece)
                sentence = sentence[cut:].strip()
            if sentence:
                units.append(sentence)
    return units


def chunk_text(
    text: str,
    *,
    max_chars: int = DEFAULT_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_CHUNK_OVERLAP,
    max_chunks: int = MAX_CHUNKS_PER_DOC,
) -> list[str]:
    """Split text into overlapping, paragraph-aware chunks of at most roughly `max_chars`."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []
    if max_chars < 80:
        raise ValueError("max_chars must be at least 80")
    units = _split_units(normalized, max_chars)
    chunks: list[str] = []
    current = ""
    for unit in units:
        if not current:
            current = unit
        elif len(current) + 2 + len(unit) <= max_chars:
            current = f"{current}\n\n{unit}"
        else:
            chunks.append(current)
            if len(chunks) >= max_chunks:
                return chunks
            tail = ""
            if overlap_chars > 0:
                tail = current[-overlap_chars:]
                space = tail.find(" ")
                if 0 <= space < len(tail) - 1:
                    tail = tail[space + 1 :]
                tail = tail.strip()
            candidate = f"{tail}\n\n{unit}".strip() if tail else unit
            current = candidate if len(candidate) <= max_chars else unit
    if current:
        chunks.append(current)
    return chunks[:max_chunks]


@dataclass(frozen=True)
class RankedItem:
    index: int
    score: float
    item: Mapping[str, Any]


class BM25Index:
    """Okapi BM25 over pre-tokenized documents (k1=1.5, b=0.75)."""

    def __init__(self, documents: Sequence[Sequence[str]]) -> None:
        self._documents = [list(doc) for doc in documents]
        self._lengths = [len(doc) for doc in self._documents]
        self._frequencies = [Counter(doc) for doc in self._documents]
        self._average_length = (
            sum(self._lengths) / len(self._lengths) if self._documents else 0.0
        )
        self._document_frequency: Counter[str] = Counter()
        for freq in self._frequencies:
            for term in freq:
                self._document_frequency[term] += 1
        self._size = len(self._documents)

    def _idf(self, term: str) -> float:
        df = self._document_frequency.get(term, 0)
        # Lucene-style BM25 idf, always non-negative.
        return math.log(1.0 + (self._size - df + 0.5) / (df + 0.5))

    def scores(self, query_tokens: Iterable[str]) -> list[float]:
        query = list(query_tokens)
        if not query or not self._documents or self._average_length <= 0:
            return [0.0] * self._size
        k1, b = 1.5, 0.75
        result: list[float] = []
        for index, freq in enumerate(self._frequencies):
            score = 0.0
            length = self._lengths[index]
            norm = 1.0 - b + b * (length / self._average_length)
            for term, query_count in Counter(query).items():
                tf = freq.get(term, 0)
                if tf == 0:
                    continue
                idf = self._idf(term)
                score += query_count * idf * (tf * (k1 + 1.0)) / (tf + k1 * norm)
            result.append(score)
        return result

    def search(self, query: str, limit: int = 5) -> list[tuple[int, float]]:
        scores = self.scores(tokenize(query))
        ranked = sorted(
            ((index, score) for index, score in enumerate(scores) if score > 0),
            key=lambda pair: (-pair[1], pair[0]),
        )
        return ranked[: max(1, limit)]


def rank_items(
    query: str,
    items: Sequence[Mapping[str, Any]],
    *,
    text_key: str = "content",
    limit: int = 5,
    min_score: float = 0.0,
) -> list[RankedItem]:
    """Rank mapping items by BM25 relevance to `query`; ties keep original order."""
    if not items:
        return []
    texts = [str(item.get(text_key, "")) for item in items]
    index = BM25Index([tokenize(text) for text in texts])
    results: list[RankedItem] = []
    for position, score in index.search(query, limit):
        if score < min_score:
            continue
        results.append(RankedItem(index=position, score=round(score, 4), item=items[position]))
    return results


__all__ = [
    "DEFAULT_CHUNK_CHARS",
    "DEFAULT_CHUNK_OVERLAP",
    "BM25Index",
    "RankedItem",
    "chunk_text",
    "rank_items",
    "tokenize",
]
