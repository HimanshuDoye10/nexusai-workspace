"""Idempotent CLI script to seed 3-tier enterprise knowledge into MongoDB and Qdrant."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from qdrant_client import models  # noqa: E402

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.constants import AccessLevelType  # noqa: E402
from app.services.llm_service import GeminiService  # noqa: E402
from app.services.mongo_service import MongoDataService  # noqa: E402
from app.services.vector_store import QdrantVectorStoreService  # noqa: E402

SEED_DOCUMENTS: list[dict[str, Any]] = [
    {
        "source": "company_holidays_2026.md",
        "department": "general",
        "owner_id": "ceo",
        "access_level": "public",
        "text": (
            "# 2026 Company Holiday Calendar\n"
            "Official paid company holidays for 2026:\n"
            "- Jan 1: New Year's Day\n"
            "- Jan 26: Republic Day\n"
            "- May 25: Memorial Day\n"
            "- Jul 4: Independence Day\n"
            "- Oct 2: Gandhi Jayanti\n"
            "- Dec 25: Christmas Day\n"
            "All full-time employees also receive 2 floating cultural holidays per year."
        ),
    },
    {
        "source": "employee_handbook.md",
        "department": "general",
        "owner_id": "ceo",
        "access_level": "public",
        "text": (
            "# General Employee Handbook\n"
            "Core working hours are 10:00 AM to 4:00 PM local time with hybrid flexibility. "
            "All new employees must complete Admin onboarding verification before accessing "
            "internal company systems. Use NexusAI Workspace to submit leave, IT, or expense requests."
        ),
    },
    {
        "source": "hr_leave_policy.md",
        # Company-wide: managers only see public documents under their department or "general".
        "department": "general",
        "owner_id": "hr_mgr",
        "access_level": "public",
        "text": (
            "# HR Leave and Attendance Policy\n"
            "Annual leave allowances per verified employee:\n"
            "- Casual Leave: 12 days/year\n"
            "- Sick Leave: 8 days/year\n"
            "- Earned Leave: 15 days/year\n"
            "Leave requests of 3 days or fewer require notification to both HR and the reporting "
            "manager at least 24 hours in advance. Extended leaves over 5 days require HR Manager sign-off.\n"
            "Casual and earned leave must be requested at least one day before it starts. Sick leave "
            "may be filed on the day or up to 7 days afterwards. Leave is counted in calendar days, "
            "including both the start and end date.\n"
            "Casual or earned leave over 5 days must be requested at least 14 calendar days in advance. "
            "Sick leave is exempt from this notice period.\n"
            "Requests with no day between them count as one stretch of leave for these 5-day limits."
        ),
    },
    {
        "source": "it_incident_runbook.md",
        "department": "technology",
        "owner_id": "tech_mgr",
        "access_level": "department",
        "text": (
            "# IT Access and Incident Runbook\n"
            "Severity levels:\n"
            "- P0 Critical: Production outage or security breach; page on-call and notify Executive Admin.\n"
            "- P1 High: Major service degradation; 30-minute SLA.\n"
            "- P2/P3 Normal: Standard software access or laptop provisioning; 24-hour SLA.\n"
            "New hire GitHub, SSO, and laptop setup is triggered automatically by HRAgent handoffs."
        ),
    },
    {
        "source": "sales_enterprise_playbook.md",
        "department": "sales",
        "owner_id": "sales_mgr",
        "access_level": "department",
        "text": (
            "# Sales Enterprise Pricing Playbook\n"
            "Standard Enterprise tier starts at $48,000 ARR with Net-30 payment terms. "
            "Discounts above 15% or Net-60 payment terms require FinanceAgent approval, and any "
            "custom MSA redlines must be routed to LegalAgent before signature."
        ),
    },
    {
        "source": "marketing_brand_guidelines.md",
        "department": "marketing",
        "owner_id": "mkt_mgr",
        "access_level": "department",
        "text": (
            "# Marketing Brand and Campaign Guidelines\n"
            "All external AI product claims, customer case studies, and Q4 ad budgets above $25,000 "
            "require LegalAgent compliance check and FinanceAgent budget sign-off prior to launch."
        ),
    },
    {
        "source": "finance_expense_policy.md",
        "department": "finance",
        "owner_id": "fin_mgr",
        "access_level": "department",
        "text": (
            "# Finance Expense and Reimbursement Policy\n"
            "Employees may submit travel, equipment, software, meals, conference, and home-office expenses "
            "with itemized receipts. Claims up to $500 undergo standard Finance review; claims up to $2,500 "
            "may be approved by the Finance Manager, while claims over $2,500 require CEO or CTO approval. "
            "Self-approval is prohibited."
        ),
    },
    {
        "source": "support_refund_sla_kb.md",
        "department": "support",
        "owner_id": "support_mgr",
        "access_level": "department",
        "text": (
            "# Customer Support Troubleshooting and Refund Escalation Policy\n"
            "Support SLAs: Platinum accounts receive 15-minute P0 and 30-minute P1 first response; "
            "Gold accounts receive 4-hour response.\n"
            "Technical crashes, API 5xx errors, or SSO failures must be escalated via a linked Technology "
            "ticket to TechAgent. Duplicate charges, SLA outage credits, or billing refund requests must "
            "be escalated to FinanceAgent for refund claim review. Expansion opportunities or churn risks "
            "are flagged to SalesAgent."
        ),
    },
    {
        "source": "legal_nda_msa_guide.md",
        "department": "legal",
        "owner_id": "legal_mgr",
        "access_level": "department",
        "text": (
            "# Legal Standard NDA and MSA Guide\n"
            "Mutual NDAs use the standard 2-year confidentiality term and Delaware governing law. "
            "Liability caps below 1x annual contract value or unlimited indemnity clauses must be flagged to Executive Admin."
        ),
    },
    {
        "source": "executive_q4_board_memo.md",
        "department": "executive",
        "owner_id": "ceo",
        "access_level": "executive",
        "text": (
            "# Confidential Q4 Board and M&A Strategy Memo\n"
            "Strictly confidential for CEO and CTO only: Project Horizon targets acquiring a European "
            "vector-infra startup in Q1 with a $18M cash-and-equity budget and 12% ARR expansion goal."
        ),
    },
    {
        "source": "alice_personal_notes.md",
        "department": "sales",
        "owner_id": "alice",
        "access_level": "private",
        "text": (
            "# Alice Personal Sales Account Notes\n"
            "Acme Corp VP of Engineering prefers a pilot deployment in January before signing the full enterprise MSA."
        ),
    },
]


def _remove_seeded_copies(docs_col, q_client, collection_name: str, source: str) -> None:
    """Delete earlier seeder-written copies of a source. User uploads are never touched."""
    docs_col.delete_many({"source": source, "metadata.seeded": True})
    if q_client.collection_exists(collection_name):
        q_client.delete(
            collection_name=collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="source", match=models.MatchValue(value=source)
                        ),
                        models.FieldCondition(
                            key="seeded", match=models.MatchValue(value=True)
                        ),
                    ]
                )
            ),
            wait=True,
        )


def seed_knowledge_base(
    settings: Settings | None = None,
    *,
    reset: bool = False,
) -> dict[str, int]:
    """Seed sample 3-tier documents idempotently into MongoDB and Qdrant."""
    cfg = settings or get_settings()
    gemini_service = GeminiService(cfg)
    mongo_service = MongoDataService(cfg)
    vector_service = QdrantVectorStoreService(cfg, gemini_service)

    try:
        if not mongo_service.ping():
            raise RuntimeError("MongoDB is not reachable. Start MongoDB before seeding.")
        if not vector_service.is_ready():
            raise RuntimeError("Qdrant is not reachable. Start Qdrant before seeding.")

        docs_col = mongo_service._documents_collection()
        q_client, _ = vector_service._get_clients()

        if reset:
            docs_col.delete_many({})
            if q_client.collection_exists(cfg.active_qdrant_collection):
                q_client.delete_collection(cfg.active_qdrant_collection)

        inserted = 0
        skipped = 0
        chunks_total = 0

        for item in SEED_DOCUMENTS:
            access_level: AccessLevelType = item["access_level"]
            seeded_copies = list(
                docs_col.find({"source": item["source"], "metadata.seeded": True})
            )
            up_to_date = len(seeded_copies) == 1 and (
                seeded_copies[0].get("department") == item["department"]
                and seeded_copies[0].get("owner_id") == item["owner_id"]
                and seeded_copies[0].get("access_level") == access_level
                and seeded_copies[0].get("content") == item["text"]
            )
            if up_to_date:
                skipped += 1
                continue
            if seeded_copies:
                _remove_seeded_copies(
                    docs_col, q_client, cfg.active_qdrant_collection, item["source"]
                )

            _, chunks = vector_service.ingest_text(
                text=item["text"],
                source=item["source"],
                department=item["department"],
                owner_id=item["owner_id"],
                access_level=access_level,
                metadata={"seeded": True},
            )
            mongo_service.save_document(
                source=item["source"],
                content=item["text"],
                department=item["department"],
                owner_id=item["owner_id"],
                access_level=access_level,
                metadata={"seeded": True},
                chunks_created=chunks,
            )
            inserted += 1
            chunks_total += chunks

        return {
            "total_seed_docs": len(SEED_DOCUMENTS),
            "inserted": inserted,
            "skipped": skipped,
            "chunks_indexed": chunks_total,
            "mongo_documents": int(docs_col.count_documents({})),
            "qdrant_vectors": vector_service.get_vector_count(),
        }
    finally:
        mongo_service.close()
        asyncio.run(vector_service.aclose())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed 3-tier enterprise documents into MongoDB and Qdrant."
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear existing documents and Qdrant collection before seeding.",
    )
    args = parser.parse_args()
    summary = seed_knowledge_base(reset=args.reset)
    print("Seed Summary:", summary)


if __name__ == "__main__":
    main()
