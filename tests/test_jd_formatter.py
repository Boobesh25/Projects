import pytest
from core.jd_formatter import JobDescriptionFormatter


def test_clean_raw_html():
    raw_html = "&lt;p&gt;We are looking for an &amp;lt;strong&amp;gt;AI Engineer&amp;lt;/strong&amp;gt;.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;li&gt;FastAPI&lt;/li&gt;&lt;/ul&gt;"
    cleaned = JobDescriptionFormatter.clean_raw_html(raw_html)
    assert "<p>" not in cleaned
    assert "&lt;" not in cleaned
    assert "- Python" in cleaned
    assert "- FastAPI" in cleaned


def test_get_full_job_description_authentic_snippet_preserved():
    job = {
        "company_name": "LTIMindtree",
        "title": "AI Systems Engineer (Python, RAG, LangChain)",
        "source_channel": "Naukri",
        "raw_description": "Develop enterprise RAG systems using vector databases (Qdrant, ChromaDB), LangChain orchestration, and Python FastAPI microservices."
    }
    result = JobDescriptionFormatter.get_full_job_description(job)
    # Authentic text must be preserved verbatim, without synthetic fabrication
    assert "Develop enterprise RAG systems using vector databases" in result
    assert "Feed Notice" in result


def test_get_full_job_description_authentic_ats():
    long_desc = "Authentic full job description from Greenhouse ATS.\n\n" + ("Detailed requirements and responsibilities for software development. " * 30)
    job = {
        "company_name": "GitLab",
        "title": "Engineering Manager",
        "raw_description": long_desc
    }
    result = JobDescriptionFormatter.get_full_job_description(job)
    # Authentic long description should be preserved verbatim
    assert "Authentic full job description" in result
    assert len(result) >= 300
    assert "Feed Notice" not in result


def test_worker_clean_html_fragment_and_cap_description():
    from scripts.cloud_sync_worker import clean_html_fragment, cap_description

    escaped_schema_html = (
        '&lt;p class=&quot;elementtoproof&quot;&gt;&lt;span&gt;Mission-critical software team.&lt;/span&gt;&lt;/p&gt;'
        '&lt;style&gt;.foo { color: red; }&lt;/style&gt;&lt;br&gt;'
        '&lt;p&gt;&lt;strong&gt;Key Responsibilities&lt;/strong&gt;&lt;/p&gt;'
        '&lt;ul&gt;&lt;li&gt;Build scalable Python APIs&lt;/li&gt;&lt;li&gt;Optimize PostgreSQL clusters&lt;/li&gt;&lt;/ul&gt;'
    )
    cleaned = clean_html_fragment(escaped_schema_html)
    assert "<p" not in cleaned
    assert "<style" not in cleaned
    assert "color: red" not in cleaned
    assert "Mission-critical software team." in cleaned
    assert "- Build scalable Python APIs" in cleaned
    assert "- Optimize PostgreSQL clusters" in cleaned

    # Ensure long JD > 2500 chars is NOT cut off at 2500 and respects sentence boundaries at ceiling
    long_text = ("Build scalable systems using Python, FastAPI, Kubernetes, and PostgreSQL. " * 100).strip()
    assert len(long_text) > 5000
    kept = cap_description(long_text, limit=15000)
    assert kept == long_text
    capped = cap_description(long_text, limit=4000)
    assert len(capped) <= 4000
    assert capped.endswith(".")
