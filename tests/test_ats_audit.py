import json
import pytest
from fastapi.testclient import TestClient
from api.main import app
from core.ats_audit_service import ProATSAuditEngine


SAMPLE_DOC_MD = """# Arjun Mehta
arjun@example.com | +91 9876543210 | linkedin.com/in/arjunmehta | Bengaluru, India

## Professional Summary
Senior Backend & GenAI Engineer with 4.5 years of experience architecting scalable Python APIs, RAG pipelines, and Kubernetes microservices.

## Core Technical Skills
- Python, FastAPI, PostgreSQL, Docker, Kubernetes, AWS, Terraform, RAG, LangChain, CI/CD

## Professional Experience
### Senior Software Engineer — CloudScale Labs (2022 - Present)
- Architected FastAPI microservices handling 12,000 QPS with 99.95% uptime on AWS EKS.
- Engineered Retrieval-Augmented Generation pipelines reducing search latency by 45%.
- Automated Terraform and CI/CD workflows cutting release cycle time by 60%.

## Education
- B.Tech in Computer Science, NIT Surathkal (2020)
"""

SAMPLE_JD = """
Senior AI Platform Engineer — Nexus Cloud Corp
Location: Bengaluru, India (Hybrid)

Responsibilities:
- Build scalable FastAPI microservices and distributed systems on AWS and Kubernetes.
- Architect production Generative AI (GenAI) and RAG workflows with PostgreSQL pgvector.
- Optimize CI/CD and Terraform Infrastructure as Code pipelines.

Requirements:
- 4+ years of backend engineering experience in Python, FastAPI, Docker, and Kubernetes.
- Strong hands-on experience with RAG, LangChain, PostgreSQL, and Terraform.
- Experience with Kafka event streaming is a plus.
"""


def test_pro_ats_parse_and_evaluate():
    parsed = ProATSAuditEngine.parse_uploaded_document(SAMPLE_DOC_MD.encode("utf-8"), "candidate_cv.md")
    assert parsed["metrics"]["has_email"] is True
    assert parsed["metrics"]["has_phone"] is True
    assert parsed["metrics"]["total_bullets"] >= 3
    assert parsed["metrics"]["quantification_pct"] >= 50.0

    report = ProATSAuditEngine.evaluate_pro_ats(
        candidate_markdown=SAMPLE_DOC_MD,
        jd_text=SAMPLE_JD,
        role_title="Senior AI Platform Engineer",
        company_name="Nexus Cloud Corp"
    )
    assert report["overall_score"] >= 70.0
    assert len(report["dimension_scores"]) == 5
    assert len(report["knockout_checks"]) == 3
    assert any(g["status"] == "PASS" for g in report["knockout_checks"])
    assert "python" in report["matched_keywords"]
    assert "kubernetes" in report["matched_keywords"]


def test_manual_ats_endpoints_parse_and_stream():
    with TestClient(app) as client:
        login_res = client.post("/api/auth/dev-login", json={"email": "boobesh2509@gmail.com"})
        assert login_res.status_code == 200
        token = login_res.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Test /api/ats/parse-document
        parse_res = client.post(
            "/api/ats/parse-document",
            files={"file": ("candidate_profile.md", SAMPLE_DOC_MD.encode("utf-8"), "text/markdown")},
            headers=headers
        )
        assert parse_res.status_code == 200
        p_json = parse_res.json()
        assert p_json["metrics"]["word_count"] > 50

        # 2. Test /api/ats/pro-evaluate-stream
        stream_res = client.post(
            "/api/ats/pro-evaluate-stream",
            json={
                "candidate_markdown": SAMPLE_DOC_MD,
                "jd_text": SAMPLE_JD,
                "role_title": "Senior AI Platform Engineer",
                "company_name": "Nexus Cloud Corp"
            },
            headers=headers
        )
        assert stream_res.status_code == 200
        events = [json.loads(ln) for ln in stream_res.text.splitlines() if ln.strip()]
        status_events = [e for e in events if e.get("type") == "status"]
        result_events = [e for e in events if e.get("type") == "result"]
        assert len(status_events) >= 3
        assert len(result_events) == 1
        final_rep = result_events[0]["report"]
        assert final_rep["overall_score"] >= 70.0
        assert "ai_pro_review_markdown" in final_rep
        assert final_rep["parsed_job_data"]["job_id"].startswith("MAN-")
