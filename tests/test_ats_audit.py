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


NOISY_DRAFT_MD = """# Arjun Mehta
arjun@example.com | +91 9876543210 | linkedin.com/in/arjunmehta

## Professional Summary
Backend engineer focusing on APIs and cloud apps.

## Core Technical Skills
- Python, FastAPI, Docker, PostgreSQL

## Professional Experience
### Software Engineer — CloudScale Labs (2021 - Present)
- Responsible for building backend Python APIs for enterprise users.
- I worked on optimizing PostgreSQL queries for internal reporting.
- Helped team members with general code reviews.
- Daily tasks.

## Education
- B.Tech Computer Science, NIT Surathkal (2020)
"""


def test_granular_findings_and_surgical_rework():
    report = ProATSAuditEngine.evaluate_pro_ats(
        candidate_markdown=NOISY_DRAFT_MD,
        jd_text=SAMPLE_JD,
        role_title="Senior AI Platform Engineer",
        company_name="Nexus Cloud Corp",
    )
    findings = report.get("findings") or []
    categories = {f["category"] for f in findings}
    assert "missing_piece" in categories
    assert "unwanted" in categories
    assert "improvable" in categories
    assert "section_scores" in report
    assert report["parseability_report"]["filler_hits"] >= 1
    assert report["parseability_report"]["pronoun_hits"] >= 1

    # Gather realistic user feedback for a mix of categories
    feedback_items = []
    for f in findings:
        fid = f["id"]
        if f["category"] == "unwanted":
            if "vague" in fid:
                feedback_items.append({**f, "user_feedback": "remove", "action": "remove"})
            else:
                feedback_items.append({**f, "user_feedback": "Remove filler phrase and focus on 99.9% SLA ownership", "action": "apply"})
        elif f["category"] == "missing_piece" and "kubernetes" in f["title"].lower():
            feedback_items.append({**f, "user_feedback": "Deployed 8 FastAPI microservices on AWS EKS Kubernetes cutting deploy time 40%", "action": "apply"})
        elif f["category"] == "improvable" and ("metric" in fid or "verb" in fid):
            feedback_items.append({**f, "user_feedback": "cut p95 query latency by 42% across 500K daily requests", "action": "apply"})

    assert len(feedback_items) >= 3
    reworked = ProATSAuditEngine.rework_document_for_feedback(
        candidate_markdown=NOISY_DRAFT_MD,
        jd_text=SAMPLE_JD,
        feedback_items=feedback_items,
        role_title="Senior AI Platform Engineer",
        company_name="Nexus Cloud Corp",
    )
    updated_md = reworked["updated_markdown"]
    assert "Daily tasks." not in updated_md
    assert "Responsible for " not in updated_md
    assert "Kubernetes" in updated_md
    assert reworked["score_after"] > reworked["score_before"]
    assert reworked["score_delta"] > 0
    assert len(reworked["changes_made"]) >= 2


def test_ats_rework_stream_endpoint():
    with TestClient(app) as client:
        login_res = client.post("/api/auth/dev-login", json={"email": "boobesh2509@gmail.com"})
        assert login_res.status_code == 200
        headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

        eval_report = ProATSAuditEngine.evaluate_pro_ats(
            candidate_markdown=NOISY_DRAFT_MD,
            jd_text=SAMPLE_JD,
            role_title="Senior AI Platform Engineer",
            company_name="Nexus Cloud Corp",
        )
        unwanted = [f for f in eval_report["findings"] if f["category"] == "unwanted"]
        assert unwanted
        fb_payload = [
            {
                "id": unwanted[0]["id"],
                "category": unwanted[0]["category"],
                "section": unwanted[0]["section"],
                "title": unwanted[0]["title"],
                "excerpt": unwanted[0]["excerpt"],
                "question_for_user": unwanted[0]["question_for_user"],
                "user_feedback": "cut API latency by 35% serving 10K RPM",
                "action": "apply",
            }
        ]

        res = client.post(
            "/api/ats/rework-stream",
            json={
                "candidate_markdown": NOISY_DRAFT_MD,
                "jd_text": SAMPLE_JD,
                "role_title": "Senior AI Platform Engineer",
                "company_name": "Nexus Cloud Corp",
                "feedback_items": fb_payload,
            },
            headers=headers,
        )
        assert res.status_code == 200
        events = [json.loads(ln) for ln in res.text.splitlines() if ln.strip()]
        status_ev = [e for e in events if e.get("type") == "status"]
        result_ev = [e for e in events if e.get("type") == "result"]
        assert len(status_ev) >= 2
        assert len(result_ev) == 1
        rework_data = result_ev[0]["rework"]
        assert rework_data["score_after"] >= rework_data["score_before"]
        assert "report" in rework_data
        assert "findings" in rework_data["report"]


def test_background_pro_analysis_start_and_status(monkeypatch):
    import time
    from core.company_crawler import CompanyService

    class FakeJob:
        id = 901
        job_id = "JOB-BG-1"
        company_name = "Nexus Cloud Corp"
        company_group = "AI_Startup"
        title = "Senior AI Platform Engineer"
        location = "Bengaluru, India"
        work_mode = "Hybrid"
        min_exp = 3.0
        max_exp = 6.0
        must_have_skills = ["Python", "FastAPI", "Kubernetes"]
        nice_to_have_skills = ["Terraform"]
        skills_required = ["Python", "FastAPI", "Kubernetes", "Terraform"]
        raw_description = SAMPLE_JD
        source_channel = "Career Page"
        url = "https://careers.nexuscloud.example/jobs/1"

    async def fake_sync_daily_jobs(session, candidate_domain=None):
        return [FakeJob()]

    monkeypatch.setattr(CompanyService, "sync_daily_jobs", fake_sync_daily_jobs)

    with TestClient(app) as client:
        login_res = client.post("/api/auth/dev-login", json={"email": "boobesh2509@gmail.com"})
        assert login_res.status_code == 200
        headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

        # Ensure candidate profile exists in test DB
        save_res = client.post(
            "/api/profile/save",
            json={
                "profile_yaml": "candidate:\n  name: Arjun Mehta\n  professional_title: Senior GenAI Engineer\n  experience_years: 4.5\nverified_skills:\n  - python\n  - fastapi\n  - kubernetes\n",
                "candidate_name": "Arjun Mehta",
                "professional_title": "Senior GenAI Engineer",
                "experience_years": 4.5,
                "verified_skills": ["python", "fastapi", "kubernetes"],
            },
            headers=headers,
        )
        assert save_res.status_code in (200, 201)

        start_res = client.post(
            "/api/analyze/start",
            json={"selected_group": "All", "selected_channel": "All"},
            headers=headers,
        )
        assert start_res.status_code == 202
        start_json = start_res.json()
        assert start_json["status"] == "RUNNING"
        assert start_json["task_id"]

        collected_items = []
        since_idx = 0
        final_status = None
        for _ in range(25):
            st_res = client.get(f"/api/analyze/status?since_index={since_idx}", headers=headers)
            assert st_res.status_code == 200
            st_json = st_res.json()
            if st_json.get("new_items"):
                collected_items.extend(st_json["new_items"])
            since_idx = st_json.get("next_index", since_idx)
            final_status = st_json.get("status")
            if final_status == "COMPLETED":
                break
            time.sleep(0.1)

        assert final_status == "COMPLETED"
        assert len(collected_items) >= 1
        first_item = collected_items[0]
        assert "pro_ats_report" in first_item
        pro_rep = first_item["pro_ats_report"]
        assert pro_rep["overall_score"] > 0
        assert len(pro_rep["dimension_scores"]) == 5
        assert len(pro_rep["knockout_checks"]) == 3
        assert "section_scores" in pro_rep
        assert "findings" in pro_rep
        assert "ai_pro_review_markdown" in pro_rep


