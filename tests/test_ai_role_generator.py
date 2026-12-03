"""
Tests for AI Role Generator and Verified URL Generation Engine
"""

import pytest
from core.ai_role_generator import AIRoleGenerator

def test_validate_gemini_key_format():
    is_valid, msg = AIRoleGenerator.validate_gemini_key("")
    assert is_valid is False
    assert "empty" in msg.lower()

    is_valid, msg = AIRoleGenerator.validate_gemini_key("invalid_key_123")
    assert is_valid is False

def test_validate_groq_key_format():
    is_valid, msg = AIRoleGenerator.validate_groq_key("")
    assert is_valid is False
    assert "empty" in msg.lower()

    is_valid, msg = AIRoleGenerator.validate_groq_key("invalid_groq_key_123")
    assert is_valid is False

def test_validate_llm_key_unified():
    is_valid, msg = AIRoleGenerator.validate_llm_key("gemini", "")
    assert is_valid is False
    is_valid, msg = AIRoleGenerator.validate_llm_key("groq", "")
    assert is_valid is False

def test_deterministic_role_synthesis():
    dummy_profile = {
        "candidate": {
            "name": "Alex Candidate",
            "professional_title": "Cloud & DevOps Engineer",
            "experience_years": 4.0
        },
        "skills": {
            "primary": {"items": ["AWS", "Docker", "Kubernetes", "Terraform", "CI/CD", "Linux"]}
        },
        "summaries": {
            "primary": "Cloud & DevOps Engineer with 4 years automating infrastructure."
        }
    }
    result = AIRoleGenerator.generate_roles(dummy_profile, api_key=None)
    assert "primary_domain" in result
    assert "direct_roles" in result
    assert "cross_roles" in result
    assert len(result["direct_roles"]) >= 3
    assert len(result["cross_roles"]) >= 2
    assert "core_search_keywords" in result

def test_build_verified_job_links():
    links = AIRoleGenerator.build_verified_job_links("Google", "DevOps Engineer")
    assert "career_portal" in links
    assert "linkedin_jobs" in links
    assert "naukri_jobs" in links

    assert "linkedin.com/jobs/search" in links["linkedin_jobs"]
    assert "sortBy=DD" in links["linkedin_jobs"]
    assert "Google" in links["linkedin_jobs"]
    assert "DevOps" in links["linkedin_jobs"]

    assert "naukri.com" in links["naukri_jobs"]
    assert "careers.google.com" in links["career_portal"]


def test_validate_gemini_key_discovers_active_models(monkeypatch):
    """Ensure new user keys supporting only gemini-2.5-flash validate without hitting retired gemini-1.5-flash 404."""
    from unittest.mock import Mock
    import core.ai_role_generator as arg_mod

    called_urls = []

    def fake_get(url, timeout=8):
        called_urls.append(url)
        resp = Mock()
        resp.status_code = 200
        resp.json.return_value = {
            "models": [
                {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
                {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
            ]
        }
        return resp

    def fake_post(url, json=None, timeout=8, **kwargs):
        called_urls.append(url)
        resp = Mock()
        if "gemini-2.5-flash" in url:
            resp.status_code = 200
            resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}
        else:
            resp.status_code = 404
            resp.text = "not found"
        return resp

    monkeypatch.setattr(arg_mod.requests, "get", fake_get)
    monkeypatch.setattr(arg_mod.requests, "post", fake_post)

    ok, msg = AIRoleGenerator.validate_gemini_key("AIzaTestNewAccountKey")
    assert ok is True
    assert "gemini-2.5-flash" in msg
    assert not any("gemini-1.5-flash" in u for u in called_urls)

