"""Tests for the rule-based query router and routed search."""

import asyncio
from pathlib import Path

import pytest
from llama_index.core.schema import NodeWithScore, TextNode

from app.core.security import AuthenticatedUser, build_qdrant_access_filter
from app.services.query_router import content_words, route_query, split_sub_queries
from app.services.vector_store import interleave_merge
from tests.test_hybrid_search import MisleadingEmbedding, _hybrid_service

ALICE = AuthenticatedUser(id="5", username="alice", role="employee", department="sales")


@pytest.mark.parametrize(
    "query",
    ["LR-0002", "status of LR-0002", "PUB-POL-002 effective date", 'find "Gandhi Jayanti"'],
)
def test_short_id_and_quoted_lookups_route_to_bm25(query: str) -> None:
    plan = route_query(query)
    assert plan.strategy == "sparse"
    assert plan.queries == [query]


@pytest.mark.parametrize(
    "query",
    [
        "how many sick days do I get per year",
        "NDA and MSA review process",  # a bare "and" joins one request
        "Explain why expense claim EXP-0001 was rejected and what I should change",
        "can I also carry forward unused leave",  # "also" alone leaves one real part
        "what is the",
        "",
    ],
)
def test_single_requests_route_to_hybrid(query: str) -> None:
    assert route_query(query).strategy == "hybrid"


def test_separate_requests_route_to_multi_query() -> None:
    plan = route_query("What is the leave policy? What is the expense limit for client dinners?")
    assert plan.strategy == "multi"
    assert plan.queries == ["What is the leave policy", "What is the expense limit for client dinners"]

    also = route_query("refund SLA for duplicate charges and also P0 incident escalation steps")
    assert also.queries == ["refund SLA for duplicate charges", "P0 incident escalation steps"]

    many = split_sub_queries("; ".join(f"policy topic {i}" for i in range(10)))
    assert len(many) == 4  # capped


def test_content_words_ignore_ids_and_stopwords() -> None:
    assert content_words("what is the status of LR-0002") == ["status"]


def ranked(ids: list[str]) -> list[NodeWithScore]:
    return [NodeWithScore(node=TextNode(id_=i, text=i), score=0.0) for i in ids]


def test_interleave_keeps_each_parts_best_match() -> None:
    # "shared" is second for both parts; RRF would rank it first and push out "b1".
    merged = interleave_merge([ranked(["a1", "shared"]), ranked(["b1", "shared"])], top_k=2)
    assert [m.node.node_id for m in merged] == ["a1", "b1"]
    merged = interleave_merge([ranked(["a1", "shared"]), ranked(["b1", "shared"])], top_k=5)
    assert [m.node.node_id for m in merged] == ["a1", "b1", "shared"]
    assert interleave_merge([[], []]) == []


def test_routed_search_covers_every_part_of_a_multi_question(tmp_path: Path) -> None:
    service = _hybrid_service(tmp_path, MisleadingEmbedding())
    try:
        docs = [
            "Office holidays include Republic Day and Gandhi Jayanti.",
            "Refund SLA: duplicate charges are refunded within 5 business days.",
            "P0 incident escalation: page the on-call engineer within 15 minutes.",
            "Leave request LR-0002 for casual leave was approved.",
        ]
        for i, text in enumerate(docs):
            service.ingest_text(
                text, source=f"doc_{i}.md", department="general", owner_id="ceo", access_level="public"
            )
        alice = build_qdrant_access_filter(ALICE)

        hits, plan = asyncio.run(
            service.search(
                "refund SLA for duplicate charges and also P0 incident escalation steps",
                top_k=2,
                filters=alice,
            )
        )
        assert plan.strategy == "multi"
        assert {h.node.metadata["source"] for h in hits} == {"doc_1.md", "doc_2.md"}

        hits, plan = asyncio.run(service.search("LR-0002", top_k=1, filters=alice))
        assert plan.strategy == "sparse"
        assert hits[0].node.metadata["source"] == "doc_3.md"
    finally:
        asyncio.run(service.aclose())
