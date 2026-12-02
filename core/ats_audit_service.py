"""
Enterprise Pro ATS Audit & Multi-Perspective Evaluation Engine
==============================================================
Simulates real-world enterprise ATS screening (Workday / Greenhouse / Taleo)
plus multi-perspective AI evaluation (Recruiter 6-second scan, Hiring Manager
technical review, Knockout Gates, STAR Impact Quantification, and Parseability)
for any manually uploaded candidate document and manual Job Description.
"""

import os
import re
import json
import asyncio
from typing import Dict, Any, List, Optional, Tuple, Set, AsyncGenerator
import requests

try:
    from core.cv_analyzer import DocumentProfileAnalyzer
    from core.job_sync_service import ExperienceParser, JobSyncEngine
    from core.profile_optimizer import detect_skill_equivalences, clean_markdown_links
    from analyzer.matcher import JobMatcher
    from analyzer.models import JobPosting
except ImportError:
    from cv_analyzer import DocumentProfileAnalyzer
    from job_sync_service import ExperienceParser, JobSyncEngine
    from profile_optimizer import detect_skill_equivalences, clean_markdown_links
    from analyzer.matcher import JobMatcher
    from analyzer.models import JobPosting


ACTION_VERBS = {
    "architected", "engineered", "spearheaded", "optimized", "deployed", "automated",
    "reduced", "scaled", "designed", "implemented", "built", "developed", "slashed",
    "migrated", "configured", "integrated", "led", "orchestrated", "authored",
    "accelerated", "modeled", "benchmarked", "delivered", "established", "refactored"
}


class ProATSAuditEngine:
    """Deterministic + AI multi-perspective real-world ATS evaluation engine."""

    @staticmethod
    def parse_uploaded_document(file_bytes: bytes, filename: str) -> Dict[str, Any]:
        """Extracts raw text, editable markdown, and structural metrics from PDF/DOCX/MD/TXT."""
        raw_text = DocumentProfileAnalyzer.extract_text(file_bytes, filename)
        cleaned = clean_markdown_links((raw_text or "").replace("\r\n", "\n").strip())
        yaml_str, skills, prof_dict = DocumentProfileAnalyzer.generate_yaml_profile(
            cleaned,
            user_name="Candidate"
        )
        # Preserve clean markdown if uploaded as .md/.txt; otherwise build clean Markdown from sections
        if filename.lower().endswith((".md", ".markdown")):
            doc_markdown = cleaned
        else:
            doc_markdown = ProATSAuditEngine._structured_dict_to_markdown(prof_dict, cleaned)

        parseability = ProATSAuditEngine._audit_parseability_and_impact(doc_markdown)
        return {
            "raw_text": cleaned,
            "markdown": doc_markdown,
            "profile_yaml": yaml_str,
            "profile_dict": prof_dict,
            "detected_skills": skills,
            "metrics": parseability
        }

    @staticmethod
    def _structured_dict_to_markdown(prof_dict: Dict[str, Any], fallback_text: str) -> str:
        """Converts parsed profile dict into clean ATS-editable Markdown while preserving text."""
        if not prof_dict or not prof_dict.get("experience"):
            return fallback_text
        cand = prof_dict.get("candidate", {})
        parts = [f"# {cand.get('name', 'Candidate')}"]
        contact_bits = [b for b in [cand.get("email"), cand.get("phone"), cand.get("location"), cand.get("linkedin")] if b]
        if contact_bits:
            parts.append(" | ".join(str(b) for b in contact_bits))
        if cand.get("summary"):
            parts.append(f"\n## Professional Summary\n{cand['summary']}")
        skills_list = DocumentProfileAnalyzer._collect_skills_from_dict(prof_dict)
        if skills_list:
            parts.append(f"\n## Core Technical Skills\n- " + ", ".join(skills_list))
        exp_list = prof_dict.get("experience", [])
        if isinstance(exp_list, list) and exp_list:
            parts.append("\n## Professional Experience")
            for exp in exp_list:
                if not isinstance(exp, dict):
                    continue
                role = exp.get("role") or exp.get("title") or "Engineer"
                comp = exp.get("company") or "Employer"
                period = exp.get("period") or ""
                parts.append(f"\n### {role} — {comp}" + (f" ({period})" if period else ""))
                for b in exp.get("bullets", []):
                    parts.append(f"- {b}")
        projects = prof_dict.get("projects", [])
        if isinstance(projects, list) and projects:
            parts.append("\n## Projects")
            for p in projects:
                if isinstance(p, dict):
                    parts.append(f"\n### {p.get('name', 'Project')}")
                    for b in p.get("bullets", []):
                        parts.append(f"- {b}")
        edu = prof_dict.get("education", [])
        if isinstance(edu, list) and edu:
            parts.append("\n## Education")
            for e in edu:
                parts.append(f"- {e if isinstance(e, str) else json.dumps(e)}")
        rendered = "\n".join(parts).strip()
        return rendered if len(rendered) >= 200 else fallback_text

    @staticmethod
    def _audit_parseability_and_impact(doc_text: str) -> Dict[str, Any]:
        """Evaluates real-world ATS parseability, section coverage, and STAR metric density."""
        text = clean_markdown_links(doc_text or "")
        low = text.lower()
        words = re.findall(r"\b[\w+#.-]+\b", text)
        word_count = len(words)

        has_email = bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text))
        has_phone = bool(re.search(r"(?:\+?\d[\d\s\-()]{7,16}\d)", text))
        has_link = bool(re.search(r"(?:linkedin\.com|github\.com|gitlab\.com|portfolio)", low))

        expected_sections = {
            "Summary / Profile": bool(re.search(r"(?:summary|profile|objective)", low)),
            "Skills / Stack": bool(re.search(r"(?:technical\s+skills|core\s+competencies|skills|tech\s+stack)", low)),
            "Work Experience": bool(re.search(r"(?:experience|employment|work\s+history)", low)),
            "Education": bool(re.search(r"(?:education|b\.tech|b\.e|m\.tech|bachelor|master|university)", low)),
        }
        sections_found = [k for k, v in expected_sections.items() if v]
        sections_missing = [k for k, v in expected_sections.items() if not v]

        bullets = [
            ln.strip() for ln in text.splitlines()
            if ln.strip().startswith(("-", "*", "•")) or re.match(r"^\d+\.\s+", ln.strip())
        ]
        total_bullets = len(bullets)
        quantified_bullets = 0
        action_verb_bullets = 0
        for b in bullets:
            b_low = b.lower()
            if re.search(r"\b\d+(?:[.,]\d+)?%|\b\d+\s*(?:x|ms|s|kb|mb|gb|tb|qps|rps|users|clients|k\b|m\b)|\$\d+", b_low):
                quantified_bullets += 1
            b_words = set(re.findall(r"\b[a-z]{3,}\b", b_low))
            if b_words & ACTION_VERBS:
                action_verb_bullets += 1

        quant_pct = round((quantified_bullets / total_bullets) * 100, 1) if total_bullets > 0 else 0.0
        action_pct = round((action_verb_bullets / total_bullets) * 100, 1) if total_bullets > 0 else 0.0

        issues: List[str] = []
        if not has_email:
            issues.append("Missing machine-readable email address in header.")
        if not has_phone:
            issues.append("Missing phone number in standard parseable format.")
        if not has_link:
            issues.append("No LinkedIn or GitHub profile URL detected.")
        for miss_sec in sections_missing:
            issues.append(f"Missing standard ATS section heading: '{miss_sec}'.")
        if word_count < 220:
            issues.append(f"Document is thin ({word_count} words); enterprise ATS prefers 350-850 words.")
        elif word_count > 1300:
            issues.append(f"Document is verbose ({word_count} words); keep focused to 1-2 pages (400-950 words).")
        if total_bullets == 0:
            issues.append("No bullet points detected; long paragraphs reduce ATS readability and recruiter scan speed.")
        elif quant_pct < 35.0:
            issues.append(f"Low STAR quantification ({quant_pct}% of bullets contain metrics); aim for >= 45%.")

        # Parseability score out of 100
        score = 100.0
        if not has_email:
            score -= 15.0
        if not has_phone:
            score -= 8.0
        if not has_link:
            score -= 5.0
        score -= len(sections_missing) * 10.0
        if word_count < 220 or word_count > 1300:
            score -= 10.0
        if total_bullets == 0:
            score -= 15.0
        parseability_score = max(20.0, min(100.0, round(score, 1)))

        # Impact score out of 100
        if total_bullets > 0:
            impact_score = min(98.0, max(30.0, round(quant_pct * 0.65 + action_pct * 0.35 + 15.0, 1)))
        else:
            impact_score = 30.0

        return {
            "word_count": word_count,
            "total_bullets": total_bullets,
            "quantified_bullets": quantified_bullets,
            "quantification_pct": quant_pct,
            "action_verb_pct": action_pct,
            "has_email": has_email,
            "has_phone": has_phone,
            "has_link": has_link,
            "sections_found": sections_found,
            "sections_missing": sections_missing,
            "parseability_issues": issues,
            "parseability_score": parseability_score,
            "impact_score": impact_score
        }

    @staticmethod
    def parse_manual_jd(jd_text: str, role_title: str = "", company_name: str = "") -> Dict[str, Any]:
        """Extracts title, company, experience requirements, location/work mode, and segregated skills from manual JD."""
        clean_jd = (jd_text or "").strip()
        lines = [ln.strip() for ln in clean_jd.splitlines() if ln.strip()]

        resolved_title = (role_title or "").strip()
        if not resolved_title and lines:
            for ln in lines[:6]:
                if 3 <= len(ln) <= 90 and not ln.lower().startswith(("about ", "we are ", "job description")):
                    resolved_title = re.sub(r"^(?:job\s*title|role|position)\s*[:\-]\s*", "", ln, flags=re.I).strip()
                    break
        if not resolved_title:
            resolved_title = "Target Technical Role"

        resolved_company = (company_name or "").strip()
        if not resolved_company:
            m_co = re.search(r"(?:company|organization|about)\s*[:\-]\s*([A-Z][A-Za-z0-9&., ]{2,40})", clean_jd)
            resolved_company = m_co.group(1).strip() if m_co else "Manual Target Company"

        exp_text, min_exp, max_exp = ExperienceParser.parse_experience(resolved_title, clean_jd)
        must_have, nice_to_have, all_skills = JobSyncEngine.segregate_skills_from_jd(resolved_title, clean_jd)

        # Fallback: capture additional technical tokens explicitly mentioned in manual JD
        if len(all_skills) < 4:
            extra_terms = [
                "python", "java", "go", "golang", "typescript", "javascript", "react", "node.js",
                "fastapi", "django", "flask", "spring boot", "sql", "postgresql", "mysql", "mongodb",
                "redis", "kafka", "aws", "azure", "gcp", "docker", "kubernetes", "terraform",
                "ci/cd", "linux", "git", "rag", "langchain", "langgraph", "llm", "genai",
                "machine learning", "deep learning", "pytorch", "tensorflow", "spark", "databricks",
                "snowflake", "airflow", "opentelemetry", "prometheus", "grafana", "rest apis", "microservices"
            ]
            low_jd = clean_jd.lower()
            for term in extra_terms:
                if term not in all_skills and re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", low_jd):
                    all_skills.append(term)
                    if not must_have or len(must_have) < 6:
                        must_have.append(term)
                    else:
                        nice_to_have.append(term)

        low_jd = clean_jd.lower()
        work_mode = "Remote" if "remote" in low_jd else ("Hybrid" if "hybrid" in low_jd else "On-site")
        loc_match = re.search(r"(?:location|city|work\s*location)\s*[:\-]\s*([^\n\r]{2,60})", clean_jd, re.I)
        location = loc_match.group(1).strip() if loc_match else ("Remote" if work_mode == "Remote" else "Not Specified")

        return {
            "job_id": f"MAN-{abs(hash(resolved_title + resolved_company + clean_jd[:200])) % 10000000}",
            "title": resolved_title,
            "company_name": resolved_company,
            "location": location,
            "work_mode": work_mode,
            "experience_asked": exp_text,
            "min_exp": min_exp,
            "max_exp": max_exp,
            "must_have_skills": must_have,
            "nice_to_have_skills": nice_to_have,
            "skills_required": all_skills,
            "raw_description": clean_jd,
            "source_channel": "Manual ATS Check"
        }

    @staticmethod
    def evaluate_pro_ats(
        candidate_markdown: str,
        jd_text: str,
        role_title: str = "",
        company_name: str = "",
        candidate_profile_yaml: Optional[str] = None
    ) -> Dict[str, Any]:
        """Computes comprehensive 6-dimension real-world ATS score and knockout gate checks."""
        clean_doc = clean_markdown_links(candidate_markdown or "")
        parsed_jd = ProATSAuditEngine.parse_manual_jd(jd_text, role_title, company_name)

        # Build / merge candidate profile dictionary for JobMatcher
        if candidate_profile_yaml and not candidate_markdown.strip():
            import yaml
            prof_dict = yaml.safe_load(candidate_profile_yaml) or {}
            cand_skills = DocumentProfileAnalyzer._collect_skills_from_dict(prof_dict)
        else:
            _, cand_skills, prof_dict = DocumentProfileAnalyzer.generate_yaml_profile(
                clean_doc,
                user_name="Candidate"
            )

        matcher = JobMatcher(prof_dict)
        cand_skill_set: Set[str] = set(s.lower() for s in (cand_skills or []) + list(matcher.verified_skills or []))
        doc_lower = clean_doc.lower()

        # Also harvest any skill literal present directly in the candidate markdown
        for s in parsed_jd["skills_required"]:
            if re.search(rf"(?<![a-z0-9]){re.escape(s.lower())}(?![a-z0-9])", doc_lower):
                cand_skill_set.add(s.lower())

        must_haves = parsed_jd["must_have_skills"] or parsed_jd["skills_required"][:6]
        nice_to_haves = [s for s in parsed_jd["nice_to_have_skills"] if s not in must_haves]

        m_matched, m_framing, m_missing = detect_skill_equivalences(cand_skill_set, must_haves)
        n_matched, n_framing, n_missing = detect_skill_equivalences(cand_skill_set, nice_to_haves)

        # Dimension 1: Exact Must-Have Keyword Match (40% weight)
        if must_haves:
            must_score = ((len(m_matched) + 0.65 * len(m_framing)) / len(must_haves)) * 100.0
        else:
            must_score = 75.0
        must_score = min(100.0, round(must_score, 1))

        # Dimension 2: Preferred & Ecosystem Stack (20% weight)
        if nice_to_haves:
            pref_score = ((len(n_matched) + 0.65 * len(n_framing)) / len(nice_to_haves)) * 100.0
        else:
            pref_score = min(92.0, must_score)
        pref_score = min(100.0, round(pref_score, 1))

        # Dimension 3: Semantic & Role Alignment via JobMatcher (15% weight)
        posting = JobPosting(
            url="manual://ats-check",
            company=parsed_jd["company_name"],
            title=parsed_jd["title"],
            location=parsed_jd["location"],
            job_id=parsed_jd["job_id"],
            source_channel="Manual ATS Check",
            min_experience_years=parsed_jd["min_exp"],
            max_experience_years=parsed_jd["max_exp"],
            must_have_skills=must_haves,
            nice_to_have_skills=nice_to_haves,
            tech_stack=parsed_jd["skills_required"],
            raw_markdown=parsed_jd["raw_description"]
        )
        match_res = matcher.evaluate_job(posting)
        semantic_score = round(match_res.semantic_match_score, 1)

        # Dimension 4 & 5: STAR Impact & ATS Parseability (15% + 10% weight)
        structure_audit = ProATSAuditEngine._audit_parseability_and_impact(clean_doc)
        impact_score = structure_audit["impact_score"]
        parseability_score = structure_audit["parseability_score"]

        # Dimension 6: Hard Knockout Gates
        cand_exp = matcher.candidate_exp_years
        min_req = parsed_jd["min_exp"]
        max_req = parsed_jd["max_exp"]
        exp_gap = (min_req - cand_exp) if min_req else 0.0
        if min_req is None or cand_exp >= min_req:
            exp_gate = {"gate": "Experience Requirement", "status": "PASS", "detail": f"Candidate {cand_exp:.1f} yrs meets required {parsed_jd['experience_asked']}."}
            exp_penalty = 0.0
        elif exp_gap <= 1.5:
            exp_gate = {"gate": "Experience Requirement", "status": "WARN", "detail": f"Slightly below range ({cand_exp:.1f} yrs vs {parsed_jd['experience_asked']}); highlight senior ownership."}
            exp_penalty = 6.0
        else:
            exp_gate = {"gate": "Experience Requirement", "status": "FAIL", "detail": f"Hard ATS Knockout Risk: {cand_exp:.1f} yrs vs {parsed_jd['experience_asked']} required."}
            exp_penalty = 16.0

        domain_gate = {
            "gate": "Role & Domain Alignment",
            "status": "PASS" if not match_res.is_cross_domain else "WARN",
            "detail": f"Candidate '{matcher.candidate_title}' evaluated for '{parsed_jd['title']}' ({match_res.job_domain})."
        }
        parse_gate = {
            "gate": "ATS Machine Parseability",
            "status": "PASS" if parseability_score >= 75 else ("WARN" if parseability_score >= 55 else "FAIL"),
            "detail": f"{len(structure_audit['sections_found'])}/4 standard sections, {structure_audit['total_bullets']} bullets parsed ({parseability_score}% clean)."
        }
        knockout_checks = [exp_gate, domain_gate, parse_gate]

        overall_raw = (
            must_score * 0.40
            + pref_score * 0.20
            + semantic_score * 0.15
            + impact_score * 0.15
            + parseability_score * 0.10
            - exp_penalty
        )
        overall_score = max(5.0, min(99.0, round(overall_raw, 1)))

        if overall_score >= 78.0 and exp_gate["status"] != "FAIL":
            verdict = "Strong Shortlist (Top 10% ATS Tier)"
        elif overall_score >= 60.0:
            verdict = "Recruiter Review (Borderline - Needs Optimization)"
        else:
            verdict = "High ATS Filter Risk (Significant Gaps / Knockout)"

        parsed_jd["match_score"] = overall_score
        return {
            "overall_score": overall_score,
            "verdict": verdict,
            "candidate_name": matcher.candidate_name,
            "candidate_title": matcher.candidate_title,
            "candidate_exp_years": cand_exp,
            "dimension_scores": {
                "Must-Have Keywords (40%)": must_score,
                "Preferred Stack (20%)": pref_score,
                "Semantic Role Fit (15%)": semantic_score,
                "STAR Impact & Metrics (15%)": impact_score,
                "ATS Parseability (10%)": parseability_score
            },
            "knockout_checks": knockout_checks,
            "matched_keywords": sorted(list(set(m_matched + n_matched))),
            "framing_opportunities": m_framing + n_framing,
            "missing_must_haves": m_missing,
            "missing_nice_to_haves": n_missing,
            "parseability_report": structure_audit,
            "parsed_job_data": parsed_jd
        }

    @staticmethod
    def _build_deterministic_pro_review(report: Dict[str, Any]) -> str:
        """Generates a structured Senior Recruiter + Hiring Manager critique when LLM is unavailable."""
        jd = report["parsed_job_data"]
        dims = report["dimension_scores"]
        missing = report["missing_must_haves"]
        framing = report["framing_opportunities"]
        p_issues = report["parseability_report"]["parseability_issues"]

        framing_lines = "\n".join(
            f"- Reframe **{f['candidate_skill']}** explicitly as **{f['jd_skill']}** (exact ATS string match)."
            for f in framing[:6]
        ) or "- No acronym/synonym mismatches detected."

        missing_lines = "\n".join(
            f"- **`{m}`**: Missing exact match in your Skills & Experience sections."
            for m in missing[:8]
        ) or "- All extracted must-have keywords are present!"

        issue_lines = "\n".join(f"- {iss}" for iss in p_issues) or "- Clean ATS hierarchy and section headers."

        return (
            f"### 1. Recruiter 6-Second Scan Verdict\n"
            f"- **Verdict**: **{report['verdict']}** (**{report['overall_score']}%**) for **{jd['title']}** at **{jd['company_name']}**.\n"
            f"- **Primary Strength**: Semantic fit scored **{dims['Semantic Role Fit (15%)']}%** with **{len(report['matched_keywords'])}** exact technical keyword matches.\n\n"
            f"### 2. ATS Knockout & Screening Breakdown\n"
            + "\n".join(f"- **{g['gate']} [{g['status']}]**: {g['detail']}" for g in report["knockout_checks"])
            + f"\n\n### 3. Semantic Framing Quick Wins (Zero Fabrication)\n{framing_lines}\n\n"
            f"### 4. Critical Missing Must-Have Keywords\n{missing_lines}\n\n"
            f"### 5. Structural & STAR Impact Improvements\n{issue_lines}\n"
            f"- **Action Plan**: Ask the chat agent below to apply framing synonyms, tune your Professional Summary for **{jd['company_name']}**, or click **Open in Document Tailor Workbench (Alter & Save)** to edit and export your tailored PDF."
        )

    @staticmethod
    def _call_llm_pro_review(
        candidate_markdown: str,
        jd_text: str,
        report: Dict[str, Any],
        api_key: Optional[str],
        endpoint: Optional[str] = None
    ) -> Tuple[str, str]:
        """Calls Groq or Gemini for deep multi-perspective ATS & Hiring Manager audit."""
        clean_key = (api_key or "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
        if not clean_key:
            return ProATSAuditEngine._build_deterministic_pro_review(report), "Deterministic Engine"

        jd = report["parsed_job_data"]
        dims = report["dimension_scores"]
        prompt = f"""
You are a Senior Technical Recruiter, Principal Hiring Manager, and Workday/Greenhouse ATS Architect.
Perform an exhaustive, brutally honest PRO ATS audit comparing the candidate's real document against the target Job Description.

COMPUTED ATS METRICS:
- Overall ATS Score: {report['overall_score']}% ({report['verdict']})
- Target Role: {jd['title']} @ {jd['company_name']} (Exp Required: {jd['experience_asked']})
- Must-Have Keywords Score: {dims['Must-Have Keywords (40%)']}%
- Preferred Stack Score: {dims['Preferred Stack (20%)']}%
- Semantic Role Fit: {dims['Semantic Role Fit (15%)']}%
- STAR Impact & Metrics: {dims['STAR Impact & Metrics (15%)']}% ({report['parseability_report']['quantification_pct']}% quantified bullets)
- Parseability: {dims['ATS Parseability (10%)']}%
- Matched Skills: {', '.join(report['matched_keywords'][:20])}
- Missing Must-Haves: {', '.join(report['missing_must_haves'][:15])}
- Framing Wins: {json.dumps(report['framing_opportunities'][:8])}
- Parseability Issues: {json.dumps(report['parseability_report']['parseability_issues'])}

TARGET JOB DESCRIPTION:
{jd_text[:4500]}

CANDIDATE DOCUMENT:
{candidate_markdown[:5000]}

OUTPUT FORMAT (Markdown with these 5 exact headings):
### 1. Recruiter 6-Second Scan Verdict
### 2. ATS Knockout & Keyword Matrix Critique
### 3. Hiring Manager Architectural & Depth Evaluation
### 4. Parseability, Formatting & STAR Quantification Audit
### 5. Exact Section-by-Section Fix Plan (Strictly Grounded — Never Fabricate Employers or Fake Experience)
"""
        is_groq = clean_key.startswith("gsk_") or (endpoint and "groq" in endpoint.lower())
        if is_groq:
            groq_models = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]
            for g_model in groq_models:
                try:
                    r = requests.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={"Authorization": f"Bearer {clean_key}", "Content-Type": "application/json"},
                        json={
                            "model": g_model,
                            "messages": [
                                {"role": "system", "content": "You are a Pro Enterprise ATS & Hiring Manager Evaluator. Keep markdown headings at ### or #### level and concise."},
                                {"role": "user", "content": prompt}
                            ],
                            "temperature": 0.2,
                            "max_tokens": 2200
                        },
                        timeout=35
                    )
                    if r.status_code == 200:
                        txt = r.json()["choices"][0]["message"]["content"].strip()
                        if txt:
                            return txt, f"Groq ({g_model})"
                    elif r.status_code == 404:
                        continue
                except Exception:
                    continue
        else:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={clean_key}"
                r = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2200}
                    },
                    timeout=35
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    if txt:
                        return txt, "Google Gemini (2.0 Flash)"
            except Exception:
                pass

        return ProATSAuditEngine._build_deterministic_pro_review(report), "Deterministic Engine (Fallback)"

    @staticmethod
    async def stream_pro_ats_evaluation(
        candidate_markdown: str,
        jd_text: str,
        role_title: str = "",
        company_name: str = "",
        candidate_profile_yaml: Optional[str] = None,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None
    ) -> AsyncGenerator[str, None]:
        """Yields live NDJSON progress events followed by the final Pro ATS Audit report."""
        def _ev(payload: Dict[str, Any]) -> str:
            return json.dumps(payload) + "\n"

        yield _ev({"type": "status", "step": "Parsing Candidate Document", "detail": "Checking ATS header parseability, section headings, bullet points, and STAR metrics..."})
        await asyncio.sleep(0.05)

        yield _ev({"type": "status", "step": "Deconstructing Target JD", "detail": "Extracting mandatory requirements, preferred stack, seniority, and knockout gates..."})
        await asyncio.sleep(0.05)

        report = ProATSAuditEngine.evaluate_pro_ats(
            candidate_markdown=candidate_markdown,
            jd_text=jd_text,
            role_title=role_title,
            company_name=company_name,
            candidate_profile_yaml=candidate_profile_yaml
        )
        yield _ev({
            "type": "status",
            "step": "Computed 6-Dimension ATS Scorecard",
            "detail": f"Score: {report['overall_score']}% ({report['verdict']}) | {len(report['matched_keywords'])} matched, {len(report['missing_must_haves'])} missing must-haves."
        })
        await asyncio.sleep(0.05)

        yield _ev({"type": "status", "step": "Running Pro AI Recruiter & Hiring Manager Audit", "detail": "Generating deep multi-perspective critique and actionable bullet rewrites..."})
        ai_review, engine_used = await asyncio.to_thread(
            ProATSAuditEngine._call_llm_pro_review,
            candidate_markdown,
            jd_text,
            report,
            api_key,
            endpoint
        )
        report["ai_pro_review_markdown"] = ai_review
        report["audit_engine"] = engine_used

        yield _ev({"type": "status", "step": "Pro ATS Audit Ready", "detail": f"Completed analysis via {engine_used}. Interactive chat & Tailor Workbench linked."})
        yield _ev({"type": "result", "report": report})
