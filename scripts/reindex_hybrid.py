"""Rebuild the hybrid (dense + BM25) Qdrant collection from documents stored in MongoDB.

MongoDB keeps each ingested document's full text and RBAC metadata, so the hybrid
collection can be rebuilt without re-uploading files. The dense-only collection
is never touched, so setting RETRIEVAL_MODE=dense switches back to it at once.

Usage:
    python scripts/reindex_hybrid.py            # build only if the collection is missing
    python scripts/reindex_hybrid.py --rebuild  # drop and rebuild the hybrid collection
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from llama_index.core import Document  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.services.llm_service import GeminiService  # noqa: E402
from app.services.mongo_service import MongoDataService  # noqa: E402
from app.services.vector_store import QdrantVectorStoreService  # noqa: E402

RBAC_FIELDS = ("source", "department", "owner_id", "access_level")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rebuild", action="store_true", help="drop the hybrid collection first")
    args = parser.parse_args()

    settings = get_settings()
    if settings.retrieval_mode != "hybrid":
        print("RETRIEVAL_MODE is not 'hybrid'; nothing to do.")
        return 1

    mongo = MongoDataService(settings)
    vector = QdrantVectorStoreService(settings, GeminiService(settings))
    client, _ = vector._get_clients()
    collection = vector.collection_name

    try:
        if client.collection_exists(collection):
            if not args.rebuild:
                print(f"'{collection}' already exists; pass --rebuild to recreate it.")
                return 0
            client.delete_collection(collection)
            print(f"Dropped '{collection}'.")

        docs_col = mongo.collection(settings.mongo_documents_collection)
        total_docs = total_chunks = 0
        for record in docs_col.find({}, {"content": 1, "metadata": 1, **dict.fromkeys(RBAC_FIELDS, 1)}):
            content = record.get("content") or ""
            if not content.strip():
                continue
            # The top-level RBAC fields are authoritative over the copy inside metadata.
            metadata = {**(record.get("metadata") or {}), **{f: record[f] for f in RBAC_FIELDS}}
            _, chunks = vector.index_documents([Document(text=content, metadata=metadata)])
            total_docs += 1
            total_chunks += chunks
            print(f"  {metadata['source']}: {chunks} chunk(s)")

        print(f"Indexed {total_docs} document(s), {total_chunks} chunk(s) into '{collection}'.")
        return 0
    finally:
        asyncio.run(vector.aclose())
        mongo.close()


if __name__ == "__main__":
    raise SystemExit(main())
