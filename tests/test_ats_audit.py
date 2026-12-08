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


def test_work_exp_ignores_education_and_italic_headers_not_bullets():
    doc_with_edu_and_italics = """# Boobesh S
**GenAI Engineer** | Agentic AI & Scalable Python Systems
boobesh@example.com | +91 9876543210 | linkedin.com/in/boobesh

## Professional Summary
AI/GenAI Software Engineer designing multi-agent workflows and RAG systems.

## Technical Skills
- Python, FastAPI, LangGraph, PostgreSQL, pgvector, Docker, Azure

## Work Experience
### **Software Engineer (AI / GenAI)** - **Corent Technology**
*Chennai, India | January 2023 - Present*
*Python Backend & AI Engineering Team*
*Role: Core Engineer Driving Architecture & Implementation*
- **Multi-Agent Orchestration:** Architected a 2-tier agent orchestration system using Google ADK and FastAPI.
- **RAG Retrieval Pipeline:** Built semantic search with PostgreSQL pgvector and embeddings.

## Education
- B.Sc Computer Science, Mar Gregorios College (2019 - 2022)
"""
    rep = ProATSAuditEngine.evaluate_pro_ats(
        candidate_markdown=doc_with_edu_and_italics,
        jd_text=SAMPLE_JD,
        role_title="Senior AI Platform Engineer",
        company_name="PwC India",
        candidate_profile_yaml="candidate:\n  name: Boobesh S\n  experience_years: 7.0\n",
    )
    # Authentic tenure from Jan 2023 - Present must be ~3.9 yrs, NOT 7.0 from B.Sc 2019-2022
    assert 3.5 <= rep["candidate_exp_years"] <= 4.5
    findings = rep["findings"]
    excerpts = [f["excerpt"] for f in findings]
    assert not any("January 2023 - Present" in ex for ex in excerpts)
    assert not any("Python Backend & AI Engineering Team" in ex for ex in excerpts)
    assert not any("Role: Core Engineer" in ex for ex in excerpts)

    # Distinct bullets should get unique recommendations (not copy-pasted boilerplate)
    imp_recs = [f["recommendation"] for f in findings if f["category"] == "improvable" and f["id"].startswith("imp-metric")]
    if len(imp_recs) >= 2:
        assert imp_recs[0] != imp_recs[1]


def test_daily_cached_analysis_and_new_jobs_detection(monkeypatch):
    import asyncio
    import time
    from core.company_crawler import CompanyService
    from core.db_engine import get_session_factory
    from core.db_models import CompanyJob

    seeded_ids = []

    async def seed_job(job_code: str, title: str):
        session_factory = get_session_factory()
        async with session_factory() as s:
            existing = (await s.execute(
                __import__("sqlalchemy").select(CompanyJob).where(CompanyJob.job_id == job_code)
            )).scalar_one_or_none()
            if not existing:
                obj = CompanyJob(
                    job_id=job_code,
                    company_name="Nexus Cloud Corp",
                    company_group="AI_Startup",
                    title=title,
                    location="Bengaluru, India",
                    work_mode="Hybrid",
                    min_exp=3.0,
                    max_exp=6.0,
                    must_have_skills=["Python", "FastAPI", "Kubernetes"],
                    nice_to_have_skills=["Terraform"],
                    skills_required=["Python", "FastAPI", "Kubernetes", "Terraform"],
                    raw_description=SAMPLE_JD,
                    source_channel="Career Page (Universal)",
                    url=f"https://careers.nexuscloud.example/jobs/{job_code}",
                    is_active=True,
                )
                s.add(obj)
                await s.commit()
                await s.refresh(obj)
                return obj
            return existing

    async def fake_sync_daily_jobs(session, candidate_domain=None):
        rows = (await session.execute(
            __import__("sqlalchemy").select(CompanyJob).where(CompanyJob.is_active == True)
        )).scalars().all()
        return list(rows)

    monkeypatch.setattr(CompanyService, "sync_daily_jobs", fake_sync_daily_jobs)

    with TestClient(app) as client:
        asyncio.run(seed_job("CACHE-JOB-1", "Senior AI Platform Engineer"))
        login_res = client.post("/api/auth/dev-login", json={"email": "boobesh2509@gmail.com"})
        assert login_res.status_code == 200
        headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

        # Saving profile invalidates any stale cache for this user
        save_res = client.post(
            "/api/profile/save",
            json={
                "profile_yaml": "candidate:\n  name: Cache Tester\n  professional_title: Senior GenAI Engineer\n  experience_years: 4.5\nverified_skills:\n  - python\n  - fastapi\n  - kubernetes\n",
                "candidate_name": "Cache Tester",
                "professional_title": "Senior GenAI Engineer",
                "experience_years": 4.5,
                "verified_skills": ["python", "fastapi", "kubernetes"],
            },
            headers=headers,
        )
        assert save_res.status_code in (200, 201)

        # Before first run, cached endpoint shows evaluated_today=False
        pre_cache = client.get("/api/analyze/cached?include_results=true", headers=headers)
        assert pre_cache.status_code == 200
        assert pre_cache.json()["evaluated_today"] is False

        # First run populates daily cache
        start1 = client.post(
            "/api/analyze/start",
            json={"selected_group": "All", "selected_channel": "All", "force": False},
            headers=headers,
        )
        assert start1.status_code == 202
        assert start1.json()["status"] == "RUNNING"

        for _ in range(30):
            st_res = client.get("/api/analyze/status?since_index=0", headers=headers)
            if st_res.json().get("status") == "COMPLETED":
                break
            time.sleep(0.1)

        cached1 = client.get("/api/analyze/cached?include_results=true", headers=headers)
        assert cached1.status_code == 200
        c1 = cached1.json()
        assert c1["evaluated_today"] is True
        assert c1["has_cached_results"] is True
        assert c1["new_jobs_available"] is False
        assert c1["new_jobs_count"] == 0
        assert isinstance(c1["results"], dict)

        # Second automatic start within 24h returns COMPLETED & cached=True without re-running
        start2 = client.post(
            "/api/analyze/start",
            json={"selected_group": "All", "selected_channel": "All", "force": False},
            headers=headers,
        )
        assert start2.status_code == 202
        assert start2.json()["status"] == "COMPLETED"
        assert start2.json().get("cached") is True

        # Adding a new synced job triggers new_jobs_available=True without auto-running
        asyncio.run(seed_job("CACHE-JOB-2", "Staff GenAI Architect"))
        cached2 = client.get("/api/analyze/cached?include_results=false", headers=headers)
        assert cached2.status_code == 200
        c2 = cached2.json()
        assert c2["evaluated_today"] is True
        assert c2["new_jobs_available"] is True
        assert c2["new_jobs_count"] >= 1
        assert c2["results"] is None

        # Explicit Re-evaluate (force=True) triggers a fresh RUNNING task
        start_force = client.post(
            "/api/analyze/start",
            json={"selected_group": "All", "selected_channel": "All", "force": True},
            headers=headers,
        )
        assert start_force.status_code == 202
        assert start_force.json()["status"] == "RUNNING"
        for _ in range(30):
            if client.get("/api/analyze/status?since_index=0", headers=headers).json().get("status") == "COMPLETED":
                break
            time.sleep(0.1)


def test_score_guard_already_present_and_chat_prompts(monkeypatch):
    from core.chat_agent_service import GeneralAgent

    report = ProATSAuditEngine.evaluate_pro_ats(
        candidate_markdown=SAMPLE_DOC_MD,
        jd_text=SAMPLE_JD,
        role_title="Senior AI Platform Engineer",
        company_name="Nexus Cloud Corp",
    )
    already = report.get("already_present")
    assert isinstance(already, dict)
    assert len(already["matched_must_haves"]) >= 3
    assert len(already["strong_bullets"]) >= 1
    assert "Email" in already["contact_detected"]
    assert len(already["sections_detected"]) >= 3

    findings = report.get("findings") or []
    for f in findings:
        assert str(f.get("suggested_default", "")).lower() != "remove"
        assert f.get("rephrase_prompt")
        assert f.get("star_gather_prompt")

    # Simulate an LLM rework trying to strip keywords and reduce ATS score
    def bad_llm_rework(*args, **kwargs):
        degraded_doc = "# Arjun Mehta\nSummary\nSoftware engineer.\n"
        return degraded_doc, "Fake Bad LLM", ["Stripped everything"]

    monkeypatch.setattr(ProATSAuditEngine, "_call_llm_rework", bad_llm_rework)

    safe_items = [
        {
            "id": f["id"],
            "category": f["category"],
            "section": f.get("section", ""),
            "title": f.get("title", ""),
            "excerpt": f.get("excerpt", ""),
            "user_feedback": f.get("suggested_default") or "Apply score-safe upgrade",
            "action": "apply",
        }
        for f in findings
        if f.get("category") in ("unwanted", "improvable")
    ] or [{"id": "imp-dummy", "category": "improvable", "user_feedback": "Apply safe polish", "action": "apply"}]

    rework_res = ProATSAuditEngine.rework_document_for_feedback(
        candidate_markdown=SAMPLE_DOC_MD,
        jd_text=SAMPLE_JD,
        feedback_items=safe_items,
        role_title="Senior AI Platform Engineer",
        company_name="Nexus Cloud Corp",
        parsed_jd_override=report["parsed_job_data"],
    )
    assert rework_res["score_after"] >= rework_res["score_before"]
    assert rework_res["score_delta"] >= 0.0
    assert "FastAPI" in rework_res["updated_markdown"]

    # Chat classifier routes STAR discovery interview cleanly, then user's answer to Document Editor
    star_prompt = findings[0]["star_gather_prompt"]
    assert GeneralAgent.classify_task(star_prompt, []) == "STAR_COACH"
    follow_hist = [{"role": "assistant", "content": "Share the production issue, what system you owned, and measurable outcome for a STAR bullet."}]
    assert GeneralAgent.classify_task("Resolved Redis lock contention under peak load reducing p99 latency 42%", follow_hist) == "DOCUMENT_EDITOR"


def test_resolve_authentic_experience_ignores_legacy_7yr_and_supports_till_date():
    from core.cv_analyzer import DocumentProfileAnalyzer

    # 1. Till Date / MM/YYYY work dates + BSc without dots + Academic Credentials section
    doc = """# Candidate
## Work Experience
Software Engineer - Corent
01/2023 - Till Date
- Built Python FastAPI services.

## Academic Credentials
BSc Computer Science (2019 - 2022)
"""
    calc = DocumentProfileAnalyzer.compute_work_experience_years(doc)
    assert calc is not None and 3.5 <= calc <= 4.5

    # 2. Legacy stale YAML (experience_years: 7.0 + synthetic fallback 2019 - Present)
    stale_yaml = """
candidate:
  name: Candidate
  professional_title: Software Engineer
  experience_years: 7.0
summaries:
  primary: AI Engineer with 3+ years of production experience building FastAPI and GenAI systems.
experience:
  - company: Technical Experience
    role: Software Engineer
    period:
      display: 2019 - Present
    bullets:
      - Built production FastAPI microservices.
education:
  - degree: BSc Computer Science
    institution: Mar Gregorios College
    year: 2019 - 2022
"""
    ctx = ProATSAuditEngine.prepare_candidate_context("# Candidate\n## Work Experience\n- Built APIs.", stale_yaml)
    assert ctx["matcher"].candidate_exp_years <= 4.0
    assert ctx["matcher"].candidate_exp_years != 7.0

    # 3. Legacy YAML where B.Sc / M.Sc were misclassified under experience with experience_years: 7.0
    misclassified_yaml = """
candidate:
  name: Boobesh S
  professional_title: Software Engineer
  experience_years: 7.0
experience:
  - company: B.Sc Computer Science
    role: Mar Gregorios College of Arts & Science
    period:
      display: 2019 - 2022
    bullets:
      - Designed multi-agent AI workflows
  - company: M.Sc Cyber Forensic
    role: University of Madras
    period:
      display: 2022 - 2024
"""
    ctx2 = ProATSAuditEngine.prepare_candidate_context("", misclassified_yaml)
    assert ctx2["matcher"].candidate_exp_years == 3.0


def test_eval_cache_sidecar_meta_and_legacy_prefix_scan():
    import os
    import json
    import api.main as api_main

    uid = "unit-cache-sidecar-user"
    api_main._invalidate_user_eval_cache(uid)
    try:
        sample_res = {
            "total_analyzed": 1,
            "exact_matches_count": 1,
            "action_needed_count": 0,
            "cross_domain_count": 0,
            "divergent_count": 0,
            "no_openings_count": 0,
            "all_results": [{"db_job_id": "job-42", "ats_score": 88.0}],
        }
        api_main._save_user_eval_cache(uid, sample_res, active_db_count=5)

        gz_p = api_main._eval_cache_gz_path(uid)
        meta_p = api_main._eval_meta_path(uid)
        legacy_p = api_main._eval_cache_path(uid)
        assert os.path.exists(gz_p)
        assert os.path.exists(meta_p)
        assert not os.path.exists(legacy_p)

        # Clear RAM metadata cache and verify compact gz omits duplicate buckets while meta loads without reading gz
        api_main._USER_EVAL_META_CACHE.clear()
        import gzip
        with gzip.open(gz_p, "rt", encoding="utf-8") as gf:
            on_disk = json.load(gf)
        assert "all_results" in on_disk["results"]
        assert "divergent" not in on_disk["results"]

        meta = api_main._load_user_eval_meta(uid)
        assert meta is not None
        assert meta["evaluated_db_job_ids"] == ["job-42"]
        assert meta["active_jobs_at_eval"] == 5
        assert "results" not in meta

        # Simulate legacy bloated uncompressed JSON with corrupt/unparsed tail inside results
        api_main._invalidate_user_eval_cache(uid)
        legacy_prefix = json.dumps({
            "cache_version": api_main.EVAL_CACHE_SCHEMA_VERSION,
            "evaluated_at": "2026-12-08T08:00:00",
            "evaluated_date": "2026-12-08",
            "evaluated_db_job_ids": ["legacy-1", "legacy-2"],
            "active_jobs_at_eval": 2,
            "results": {"huge": "x" * 2000},
        })
        with open(legacy_p, "w", encoding="utf-8") as f:
            f.write(legacy_prefix)
        legacy_meta = api_main._load_user_eval_meta(uid)
        assert legacy_meta is not None
        assert legacy_meta["evaluated_db_job_ids"] == ["legacy-1", "legacy-2"]
        assert os.path.exists(meta_p)
    finally:
        api_main._invalidate_user_eval_cache(uid)








