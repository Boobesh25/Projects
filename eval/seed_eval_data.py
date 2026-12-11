"""Seed evaluation database and vector store with sample documents and tables."""

import asyncio
import hashlib
import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv

load_dotenv()

from src.config.vertex import is_vertex_configured
from src.database import init_db
from src.database.csv_tables import load_csv_to_postgres
from src.database.repository import DocumentRegistryRepo
from src.rag.chunker import chunk_document
from src.rag.vectorstore import vectorstore


async def seed_eval_environment(user_id: str = "ci_eval_test_user"):
    """Initialize DB and seed sample documents and CSV data for evaluation."""
    print(f"🌱 Initializing database and seeding data for user '{user_id}'...")

    configured, config_err = is_vertex_configured()
    if not configured:
        raise RuntimeError(f"Vertex AI must be configured before seeding eval embeddings: {config_err}")

    # 1. Initialize Postgres tables
    await init_db()
    print("✅ Database initialized successfully.")

    # 2. Seed sample CSV sales table for SQL Analyst
    sample_csv = (
        b"id,product,category,revenue,sales_count\n"
        b"1,Pro Subscription,SaaS,12000,10\n"
        b"2,Enterprise License,SaaS,45000,5\n"
        b"3,Consulting Pack,Services,8000,4\n"
        b"4,Starter Plan,SaaS,3000,20\n"
    )
    schema = await load_csv_to_postgres(user_id, "sales_dataset.csv", sample_csv)
    await DocumentRegistryRepo.register_document(
        user_id=user_id,
        filename="sales_dataset.csv",
        doc_type="csv",
        summary="Sales dataset with columns id, product, category, revenue, sales_count.",
        metadata={
            "columns": [c["name"] for c in schema["columns"]],
            "column_types": {c["name"]: c["type"] for c in schema["columns"]},
            "row_count": schema["row_count"],
            "file_hash": hashlib.sha256(sample_csv).hexdigest()[:16],
            "file_size": len(sample_csv),
        },
        storage_ref=schema["table_name"],
    )
    print(f"✅ Seeded SQL table '{schema['table_name']}' with {schema['row_count']} records.")

    # 3. Seed sample document (AI_ML_RAG_Study_Guide.md) into Qdrant vectorstore
    doc_path = Path(__file__).parent.parent / "docs" / "AI_ML_RAG_Study_Guide.md"
    if not doc_path.exists():
        raise FileNotFoundError(f"Sample document not found: {doc_path}")

    content = doc_path.read_text(encoding="utf-8")
    chunks = chunk_document(content, max_chunk_size=1000, min_chunk_size=100)
    stored_count = await vectorstore.store_chunks(user_id, chunks, "AI_ML_RAG_Study_Guide.md")
    await DocumentRegistryRepo.register_document(
        user_id=user_id,
        filename="AI_ML_RAG_Study_Guide.md",
        doc_type="text",
        summary="AI/ML/RAG study guide covering RAG components, chunking, vector stores, and deployment.",
        metadata={
            "chunk_count": stored_count,
            "char_count": len(content),
            "file_hash": hashlib.sha256(content.encode("utf-8")).hexdigest()[:16],
            "file_size": len(content.encode("utf-8")),
        },
        storage_ref=f"qdrant:{vectorstore._collection_name(user_id)}",
    )
    print(f"✅ Seeded {stored_count} document chunks into Qdrant for '{user_id}'.")
    print("🎉 Seeding complete!\n")


if __name__ == "__main__":
    target_user = sys.argv[1] if len(sys.argv) > 1 else "ci_eval_test_user"
    asyncio.run(seed_eval_environment(target_user))
