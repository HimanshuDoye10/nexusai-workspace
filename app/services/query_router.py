"""Rule-based query router: picks a retrieval strategy for each search query.

Rules are free, fast and predictable, so they run first. Each plan records the
rule that fired, which makes routing decisions easy to inspect and test.

Strategies:
- sparse: BM25 only. Short lookups of record IDs (LR-0002, PUB-POL-002) or quoted
  exact phrases. No embedding call is made.
- multi: the query asks several separate things. Each part is searched on its
  own (hybrid), in parallel, and the results are interleaved so every part
  keeps its best match.
- hybrid: everything else. BM25 + dense vectors fused with RRF; the safest default.

A plan is marked not confident when the default (hybrid) was chosen but the
query shows signs the rules cannot settle: two requests joined by a plain "and"
or commas, several question words, or a very long query. Only those go to the
Gemini fallback router (llm_router.py); confident plans cost no LLM call.

The vector store still falls back to dense on its own when a query has no
keyword terms at all.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from app.services.sparse_encoder import STOPWORDS

Strategy = Literal["sparse", "hybrid", "multi"]

# Record codes such as LR-0002, EXP-0001, TKT-12 or PUB-POL-002.
ID_RE = re.compile(r"\b[A-Za-z]{2,6}(?:-[A-Za-z]{2,6})*-\d{2,}\b")
QUOTED_RE = re.compile(r"[\"“]([^\"”]{2,})[\"”]")
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")

# Phrases that join two separate requests. A bare "and" is deliberately not a
# splitter: "NDA and MSA review" is one request, not two.
SPLIT_RE = re.compile(
    r"\?\s+|;\s*|\n+|\s+(?:and\s+also|as\s+well\s+as|and\s+then|also)\s+",
    re.IGNORECASE,
)

MAX_LOOKUP_TERMS = 3  # an ID lookup carries at most this many other content words
MIN_PART_TERMS = 2  # a split part needs this many content words to stand alone
MAX_SUB_QUERIES = 4

# Ambiguity signals that send a default (hybrid) plan to the Gemini fallback.
QUESTION_WORD_RE = re.compile(r"\b(?:what|how|when|where|which|who|why)\b", re.IGNORECASE)
JOINER_RE = re.compile(r"\s+and\s+|,", re.IGNORECASE)
MIN_JOINED_TERMS = 6  # "and"/commas only matter in a query with this many content words
LONG_QUERY_TERMS = 14


@dataclass(frozen=True)
class RoutePlan:
    """The chosen strategy, the queries to run, and the rule that decided it."""

    strategy: Strategy
    queries: list[str] = field(default_factory=list)
    reason: str = ""
    reranked: bool = False
    confident: bool = True
    decided_by: Literal["rules", "gemini"] = "rules"


def content_words(text: str) -> list[str]:
    """Words that carry meaning: not stopwords, not record IDs."""
    without_ids = ID_RE.sub(" ", text)
    return [w for w in WORD_RE.findall(without_ids.lower()) if w not in STOPWORDS]


def split_sub_queries(query: str) -> list[str]:
    """Split a query into separate requests, keeping only parts that stand alone."""
    parts = [p.strip(" ?.,") for p in SPLIT_RE.split(query)]
    parts = [p for p in parts if len(content_words(p)) >= MIN_PART_TERMS]
    return parts[:MAX_SUB_QUERIES]


def route_query(query: str) -> RoutePlan:
    """Choose a retrieval strategy for one query."""
    text = query.strip()
    if not text:
        return RoutePlan("hybrid", [text], "empty query")

    parts = split_sub_queries(text)
    if len(parts) > 1:
        return RoutePlan("multi", parts, f"{len(parts)} separate requests")

    ids = ID_RE.findall(text)
    quoted = QUOTED_RE.findall(text)
    if (ids or quoted) and len(content_words(text)) <= MAX_LOOKUP_TERMS:
        what = f"record ID {ids[0].upper()}" if ids else "quoted exact phrase"
        return RoutePlan("sparse", [text], f"short lookup of a {what}")

    doubt = ambiguity(text)
    if doubt:
        return RoutePlan("hybrid", [text], f"default: keyword + meaning ({doubt})", confident=False)
    return RoutePlan("hybrid", [text], "default: keyword + meaning")


def ambiguity(text: str) -> str:
    """Why the rules cannot be sure that one hybrid search fits, or "" if they can."""
    words = len(content_words(text))
    if len(QUESTION_WORD_RE.findall(text)) >= 2:
        return "several question words"
    if words >= MIN_JOINED_TERMS and JOINER_RE.search(text):
        return "may join separate requests"
    if words >= LONG_QUERY_TERMS:
        return "long query"
    return ""
