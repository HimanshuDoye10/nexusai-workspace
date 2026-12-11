"""Compare retrieval strategies on a labelled question set.

Each question lists the document(s) that should come back. For every strategy
the script reports:
- recall@k: share of the expected documents found in the top k
- MRR: 1 / rank of the first expected document (0 when none is found)
- all-found: share of questions where every expected document is in the top k

Searches run with admin-level visibility (no RBAC filter) because the question is
whether the right chunk ranks well, not who may see it.

Usage:
    python scripts/eval_retrieval.py
    python scripts/eval_retrieval.py --k 3 --set path/to/questions.json --show-misses
    python scripts/eval_retrieval.py --pause 12   # free tier: about 5 questions a minute
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.services.llm_service import GeminiService  # noqa: E402
from app.services.vector_store import QdrantVectorStoreService  # noqa: E402

DEFAULT_SET = Path(__file__).with_name("retrieval_eval_set.json")
# "rules" = rule router only; "+gemini" adds the fallback router; "+rerank" adds reranking.
STRATEGIES = ("dense", "sparse", "hybrid", "rules", "rules+gemini", "rules+gemini+rerank")


async def run_strategy(vector: QdrantVectorStoreService, strategy: str, query: str, k: int) -> list[str]:
    if strategy.startswith("rules"):
        nodes, _ = await vector.search(
            query,
            top_k=k,
            llm_routing="+gemini" in strategy,
            rerank=strategy.endswith("+rerank"),
        )
    else:
        nodes = await vector.retrieve(query, top_k=k, mode=strategy)
    sources: list[str] = []
    for node in nodes:
        source = (node.node.metadata or {}).get("source", "")
        if source not in sources:
            sources.append(source)
    return sources


async def evaluate(questions: list[dict], k: int, show_misses: bool, pause: float) -> None:
    settings = get_settings()
    if settings.retrieval_mode != "hybrid":
        raise SystemExit("RETRIEVAL_MODE must be 'hybrid' to compare strategies.")
    vector = QdrantVectorStoreService(settings, GeminiService(settings))
    totals = {s: {"recall": 0.0, "mrr": 0.0, "all": 0} for s in STRATEGIES}
    try:
        for number, item in enumerate(questions):
            if pause and number:
                await asyncio.sleep(pause)  # stay under the Gemini requests-per-minute limit
            expected = item["expected"]
            for strategy in STRATEGIES:
                found = await run_strategy(vector, strategy, item["query"], k)
                hits = [src for src in expected if src in found]
                ranks = [found.index(src) + 1 for src in hits]
                totals[strategy]["recall"] += len(hits) / len(expected)
                totals[strategy]["mrr"] += 1.0 / min(ranks) if ranks else 0.0
                totals[strategy]["all"] += int(len(hits) == len(expected))
                if show_misses and len(hits) < len(expected):
                    missing = sorted(set(expected) - set(hits))
                    print(f"  miss [{strategy}] {item['query']!r} -> missing {missing}")
    finally:
        await vector.aclose()

    n = len(questions)
    print(f"\n{n} questions, top {k}")
    print(f"{'strategy':20} {'recall@' + str(k):>10} {'MRR':>7} {'all-found':>10}")
    for strategy in STRATEGIES:
        t = totals[strategy]
        print(f"{strategy:20} {t['recall'] / n:>10.2f} {t['mrr'] / n:>7.2f} {t['all'] / n:>10.2f}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--k", type=int, default=5, help="results per query (default 5)")
    parser.add_argument("--set", type=Path, default=DEFAULT_SET, help="question set JSON file")
    parser.add_argument("--show-misses", action="store_true", help="list every missed document")
    parser.add_argument(
        "--pause", type=float, default=0.0, help="seconds between questions (free-tier rate limits)"
    )
    args = parser.parse_args()
    questions = json.loads(args.set.read_text(encoding="utf-8"))
    asyncio.run(evaluate(questions, args.k, args.show_misses, args.pause))


if __name__ == "__main__":
    main()
