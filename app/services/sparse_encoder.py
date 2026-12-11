"""BM25 sparse vectors for Qdrant hybrid search, with no model download.

Documents get the BM25 term-frequency part of the score; Qdrant supplies the
IDF part itself when the sparse vector is configured with ``Modifier.IDF``, so
the IDF stays correct as documents are added. Queries get a weight of 1 per
distinct term, so a document's score is the BM25 sum over the matched terms.
"""

import re
import zlib
from collections import Counter

# Standard BM25 constants, and the assumed average chunk length in tokens.
BM25_K1 = 1.2
BM25_B = 0.75
BM25_AVG_DOC_LEN = 256.0

_WORD_RE = re.compile(r"[a-z0-9]+")
# Identifiers such as LR-0002, EXP_0001, v2.4 or PUB-POL-002 are also kept whole.
_COMPOUND_RE = re.compile(r"[a-z0-9]+(?:[-_./][a-z0-9]+)+")

STOPWORDS = frozenset(
    """
    a about above after again against all am an and any are as at be because been
    before being below between both but by can could did do does doing down during
    each few for from further had has have having he her here hers herself him
    himself his how i if in into is it its itself just me more most my myself no nor
    not now of off on once only or other our ours ourselves out over own same she
    should so some such than that the their theirs them themselves then there these
    they this those through to too under until up very was we were what when where
    which while who whom why will with would you your yours yourself yourselves
    please tell show give get let us
    """.split()
)

SparseBatch = tuple[list[list[int]], list[list[float]]]


def tokenize(text: str) -> list[str]:
    """Lowercase words without stopwords, plus whole identifiers such as LR-0002."""
    lowered = text.lower()
    tokens = [t for t in _WORD_RE.findall(lowered) if t not in STOPWORDS]
    tokens.extend(_COMPOUND_RE.findall(lowered))
    return tokens


def token_index(token: str) -> int:
    """Map a token to a stable sparse-vector index (Qdrant indices are uint32)."""
    return zlib.crc32(token.encode("utf-8"))


def _counts_by_index(tokens: list[str]) -> Counter[int]:
    counts: Counter[int] = Counter()
    for token, count in Counter(tokens).items():
        counts[token_index(token)] += count
    return counts


def encode_document(text: str) -> tuple[list[int], list[float]]:
    """Return BM25 term-frequency weights for one document chunk."""
    tokens = tokenize(text)
    if not tokens:
        return [], []
    length_norm = 1.0 - BM25_B + BM25_B * (len(tokens) / BM25_AVG_DOC_LEN)
    counts = _counts_by_index(tokens)
    indices = sorted(counts)
    values = [
        counts[i] * (BM25_K1 + 1.0) / (counts[i] + BM25_K1 * length_norm) for i in indices
    ]
    return indices, values


def encode_query(text: str) -> tuple[list[int], list[float]]:
    """Return a weight of 1 for each distinct query term."""
    indices = sorted({token_index(t) for t in tokenize(text)})
    return indices, [1.0] * len(indices)


def sparse_doc_fn(texts: list[str]) -> SparseBatch:
    """Batch document encoder in the shape LlamaIndex's QdrantVectorStore expects."""
    encoded = [encode_document(t) for t in texts]
    return [e[0] for e in encoded], [e[1] for e in encoded]


def sparse_query_fn(texts: list[str]) -> SparseBatch:
    """Batch query encoder in the shape LlamaIndex's QdrantVectorStore expects."""
    encoded = [encode_query(t) for t in texts]
    return [e[0] for e in encoded], [e[1] for e in encoded]
