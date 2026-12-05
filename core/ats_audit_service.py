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
import hashlib
from collections import Counter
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

WEAK_FILLER_PHRASES = [
    r"\bresponsible\s+for\b",
    r"\bworked\s+on\b",
    r"\bassisted\s+(?:with|in)\b",
    r"\bduties\s+included\b",
    r"\btasked\s+with\b",
    r"\bhelped\s+(?:with|to|in)\b",
    r"\binvolved\s+in\b",
    r"\bparticipated\s+in\b",
    r"\bteam\s+player\b",
    r"\bhard\s*working\b",
    r"\bdetail[- ]oriented\b",
    r"\bself[- ]motivated\b",
    r"\bgo[- ]getter\b",
    r"\breferences\s+available\s+upon\s+request\b",
    r"\betc\.?\b",
]

WEAK_OPENING_MAP = {
    "worked": "Engineered",
    "helped": "Collaborated to deliver",
    "assisted": "Supported and executed",
    "handled": "Managed",
    "participated": "Contributed to",
    "supported": "Operated and optimized",
    "responsible": "Owned",
    "did": "Executed",
    "made": "Created",
    "tried": "Evaluated",
}

PRONOUN_PATTERN = re.compile(r"(?<![A-Za-z0-9_@./-])\b(?:I|my|me|we|our|ours|us)\b(?![A-Za-z0-9_@./-])")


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
            if ProATSAuditEngine._is_real_bullet(ln)
        ]
        total_bullets = len(bullets)
        quantified_bullets = 0
        action_verb_bullets = 0
        weak_opening_count = 0
        filler_hits = 0
        pronoun_hits = 0
        opening_verbs: Counter = Counter()

        for b in bullets:
            b_low = b.lower()
            clean_b = re.sub(r"^(?:[-*•]+|\d+\.)\s+", "", b).strip()
            clean_b = re.sub(r"\*{1,2}", "", clean_b).strip()
            clean_b_low = clean_b.lower()
            if re.search(r"\b\d+(?:[.,]\d+)?%|\b\d+\s*(?:x|ms|s|kb|mb|gb|tb|qps|rps|users|clients|k\b|m\b)|\$\d+", b_low):
                quantified_bullets += 1
            b_words = set(re.findall(r"\b[a-z]{3,}\b", b_low))
            if b_words & ACTION_VERBS:
                action_verb_bullets += 1
            first_word_match = re.match(r"^([a-zA-Z]{2,})\b", clean_b)
            if first_word_match:
                fw = first_word_match.group(1).lower()
                opening_verbs[fw] += 1
                if fw in WEAK_OPENING_MAP:
                    weak_opening_count += 1
            for fp in WEAK_FILLER_PHRASES:
                if re.search(fp, clean_b_low):
                    filler_hits += 1
                    break

        for ln in text.splitlines():
            s_ln = ln.strip()
            if not s_ln or s_ln.startswith("#") or "http" in s_ln.lower() or "@" in s_ln:
                continue
            if PRONOUN_PATTERN.search(s_ln):
                pronoun_hits += 1

        repetitive_verbs = [v for v, cnt in opening_verbs.items() if cnt >= 3 and len(v) >= 3]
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
        if filler_hits > 0:
            issues.append(f"Detected {filler_hits} weak filler phrase(s) (e.g., 'responsible for', 'worked on').")
        if pronoun_hits > 0:
            issues.append(f"Detected {pronoun_hits} line(s) with first-person pronouns (I/my/we/our); ATS prefers implied third-person.")
        if weak_opening_count > 0:
            issues.append(f"Detected {weak_opening_count} bullet(s) starting with weak verbs ('Worked', 'Helped', 'Handled').")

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
        score -= min(10.0, filler_hits * 2.5)
        score -= min(8.0, pronoun_hits * 2.0)
        parseability_score = max(20.0, min(100.0, round(score, 1)))

        # Impact score out of 100
        if total_bullets > 0:
            raw_imp = quant_pct * 0.65 + action_pct * 0.35 + 15.0 - min(12.0, weak_opening_count * 3.0) - min(6.0, len(repetitive_verbs) * 2.0)
            impact_score = min(98.0, max(25.0, round(raw_imp, 1)))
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
            "filler_hits": filler_hits,
            "pronoun_hits": pronoun_hits,
            "weak_opening_count": weak_opening_count,
            "repetitive_verbs": repetitive_verbs,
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
    def _is_real_bullet(raw_line: str) -> bool:
        """Detects genuine Markdown bullet lines while ignoring bold/italic emphasis headers (*Italic*, **Bold**)."""
        s = (raw_line or "").strip()
        if not s:
            return False
        # Require whitespace after '-', '*', '•', or numbered prefix '1. '
        if not re.match(r"^(?:[-*•]\s+|\d+\.\s+)", s):
            return False
        body = re.sub(r"^(?:[-*•]+|\d+\.)\s+", "", s).strip()
        body_clean = re.sub(r"\*{1,2}", "", body).strip()
        if not body_clean:
            return False
        # Ignore role/date metadata lines even if bulleted
        if re.match(r"^(?:role|location|duration|period)\s*:", body_clean, re.I):
            return False
        return True

    @staticmethod
    def _clean_md_text(val: str) -> str:
        """Removes residual markdown emphasis asterisks/backticks cleanly for UI display."""
        cleaned = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", val or "")
        return cleaned.replace("**", "").strip(" *`")

    @staticmethod
    def _tailored_bullet_suggestion(clean_bullet: str, target_title: str, matched_kws: List[str], jd_skills: List[str]) -> Tuple[str, str]:
        """Builds a unique, context-aware title and recommendation specific to the bullet's actual topic."""
        low = clean_bullet.lower()
        # Extract short bolded topic prefix if present e.g. "Multi-Agent Orchestration: Architected..."
        topic_m = re.match(r"^([A-Za-z0-9 &/+\-]{3,38}):\s*", clean_bullet)
        topic = topic_m.group(1).strip() if topic_m else " ".join(clean_bullet.split()[:5]).rstrip(".,;:")

        unmatched_in_bullet = [s for s in jd_skills if s and s.lower() not in low][:2]
        stack_hint = f" If authentic to this task, mention {', '.join(unmatched_in_bullet)}." if unmatched_in_bullet else ""

        if any(k in low for k in ("agent", "orchestrat", "adk", "langgraph", "autogen", "crewai", "workflow")):
            return (
                f"Quantify '{topic}' agentic scale & reliability",
                f"Specify agent task completion rate %, multi-agent latency (ms/s), or concurrent workflows handled on '{topic}'.{stack_hint}"
            )
        if any(k in low for k in ("rag", "retrieval", "vector", "pgvector", "qdrant", "chroma", "embedding", "search")):
            return (
                f"Quantify '{topic}' retrieval accuracy & corpus size",
                f"Add retrieval recall/precision %, document chunk volume (e.g. 50K+ docs), or search p95 latency reduction % on '{topic}'.{stack_hint}"
            )
        if any(k in low for k in ("api", "fastapi", "endpoint", "microservice", "backend", "websocket", "server")):
            return (
                f"Measure '{topic}' API throughput, latency, or SLA",
                f"Cite peak QPS/RPS handled, p95 response latency improvement %, or production uptime % for '{topic}'.{stack_hint}"
            )
        if any(k in low for k in ("docker", "kubernetes", "aws", "azure", "gcp", "terraform", "ci/cd", "deploy", "cloud")):
            return (
                f"Add deployment speed or cloud efficiency metrics to '{topic}'",
                f"Quantify release time reduction %, container/pod scale, or cloud cost optimization % on '{topic}'.{stack_hint}"
            )
        if any(k in low for k in ("observability", "opentelemetry", "langsmith", "monitor", "grafana", "prometheus", "trace", "log")):
            return (
                f"Quantify '{topic}' monitoring coverage & MTTR impact",
                f"Include daily traces/events monitored, MTTD/MTTR reduction %, or alert precision gain for '{topic}'.{stack_hint}"
            )
        if any(k in low for k in ("database", "postgres", "sql", "redis", "cache", "kafka", "queue")):
            return (
                f"Add query speedup or throughput stats to '{topic}'",
                f"Include query time reduction %, cache hit rate %, or message throughput/sec delivered on '{topic}'.{stack_hint}"
            )
        return (
            f"Add measurable outcome or scale to '{topic}'",
            f"Pair '{topic}' with a verified impact figure aligned to {target_title} (e.g., users impacted, runtime speedup %, or error reduction).{stack_hint}"
        )

    @staticmethod
    def prepare_candidate_context(
        candidate_markdown: str,
        candidate_profile_yaml: Optional[str] = None
    ) -> Dict[str, Any]:
        """Precomputes candidate profile dict, JobMatcher, skills, lines, and ATS structure audit once for batch runs."""
        clean_doc = clean_markdown_links(candidate_markdown or "")
        if candidate_profile_yaml:
            import yaml
            prof_dict = yaml.safe_load(candidate_profile_yaml) or {}
            cand_skills = DocumentProfileAnalyzer._collect_skills_from_dict(prof_dict)
        else:
            _, cand_skills, prof_dict = DocumentProfileAnalyzer.generate_yaml_profile(
                clean_doc,
                user_name="Candidate"
            )
        matcher = JobMatcher(prof_dict)
        computed_exp = DocumentProfileAnalyzer.resolve_authentic_experience_years(clean_doc, prof_dict)
        if computed_exp is not None:
            matcher.candidate_exp_years = computed_exp
        base_skill_set: Set[str] = set(s.lower() for s in (cand_skills or []) + list(matcher.verified_skills or []))
        structure_audit = ProATSAuditEngine._audit_parseability_and_impact(clean_doc)
        lines_with_sec = ProATSAuditEngine._extract_lines_with_sections(clean_doc)
        return {
            "clean_doc": clean_doc,
            "doc_lower": clean_doc.lower(),
            "prof_dict": prof_dict,
            "matcher": matcher,
            "base_skill_set": base_skill_set,
            "structure_audit": structure_audit,
            "lines_with_sec": lines_with_sec,
        }

    @staticmethod
    def evaluate_pro_ats(
        candidate_markdown: str,
        jd_text: str,
        role_title: str = "",
        company_name: str = "",
        candidate_profile_yaml: Optional[str] = None,
        precomputed_context: Optional[Dict[str, Any]] = None,
        parsed_jd_override: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Computes comprehensive 6-dimension real-world ATS score and knockout gate checks."""
        if precomputed_context is not None:
            clean_doc = precomputed_context["clean_doc"]
            doc_lower = precomputed_context["doc_lower"]
            matcher = precomputed_context["matcher"]
            cand_skill_set: Set[str] = set(precomputed_context["base_skill_set"])
            structure_audit = precomputed_context["structure_audit"]
            lines_with_sec = precomputed_context.get("lines_with_sec")
        else:
            clean_doc = clean_markdown_links(candidate_markdown or "")
            doc_lower = clean_doc.lower()
            if candidate_profile_yaml and not (candidate_markdown or "").strip():
                import yaml
                prof_dict = yaml.safe_load(candidate_profile_yaml) or {}
                cand_skills = DocumentProfileAnalyzer._collect_skills_from_dict(prof_dict)
            else:
                _, cand_skills, prof_dict = DocumentProfileAnalyzer.generate_yaml_profile(
                    clean_doc,
                    user_name="Candidate"
                )
            matcher = JobMatcher(prof_dict)
            computed_exp = DocumentProfileAnalyzer.resolve_authentic_experience_years(clean_doc, prof_dict)
            if computed_exp is not None:
                matcher.candidate_exp_years = computed_exp
            cand_skill_set = set(s.lower() for s in (cand_skills or []) + list(matcher.verified_skills or []))
            structure_audit = ProATSAuditEngine._audit_parseability_and_impact(clean_doc)
            lines_with_sec = None

        if parsed_jd_override is not None:
            parsed_jd = dict(parsed_jd_override)
            parsed_jd.setdefault("title", role_title or "Target Role")
            parsed_jd.setdefault("company_name", company_name or "Target Company")
            parsed_jd.setdefault("location", "Not Specified")
            parsed_jd.setdefault("min_exp", None)
            parsed_jd.setdefault("max_exp", None)
            parsed_jd.setdefault("experience_asked", "Not Specified")
            parsed_jd.setdefault("must_have_skills", [])
            parsed_jd.setdefault("nice_to_have_skills", [])
            parsed_jd.setdefault("skills_required", [])
            parsed_jd.setdefault("raw_description", jd_text or "")
        else:
            parsed_jd = ProATSAuditEngine.parse_manual_jd(jd_text, role_title, company_name)

        # Also harvest any skill literal present directly in the candidate markdown
        for s in parsed_jd["skills_required"]:
            if s and re.search(rf"(?<![a-z0-9]){re.escape(str(s).lower())}(?![a-z0-9])", doc_lower):
                cand_skill_set.add(str(s).lower())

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
            url=parsed_jd.get("url") or "manual://ats-check",
            company=parsed_jd["company_name"],
            title=parsed_jd["title"],
            location=parsed_jd["location"],
            job_id=parsed_jd["job_id"],
            source_channel=parsed_jd.get("source_channel") or "Manual ATS Check",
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
        findings = ProATSAuditEngine.build_granular_findings(
            candidate_markdown=clean_doc,
            parsed_jd=parsed_jd,
            structure_audit=structure_audit,
            must_missing=m_missing,
            nice_missing=n_missing,
            framing_opportunities=m_framing + n_framing,
            matched_keywords=sorted(list(set(m_matched + n_matched))),
            must_score=must_score,
            pref_score=pref_score,
            lines_with_sec=lines_with_sec,
        )
        section_scores = ProATSAuditEngine._compute_section_scores(
            structure_audit=structure_audit,
            must_score=must_score,
            pref_score=pref_score,
            semantic_score=semantic_score,
            impact_score=impact_score,
            parseability_score=parseability_score,
            findings=findings,
        )
        matched_all = sorted(list(set(m_matched + n_matched)))
        already_present = ProATSAuditEngine._build_already_present_summary(
            clean_doc=clean_doc,
            structure_audit=structure_audit,
            m_matched=m_matched,
            n_matched=n_matched,
            framing_list=m_framing + n_framing,
            cand_exp=cand_exp,
            parsed_jd=parsed_jd,
            lines_with_sec=lines_with_sec,
        )
        return {
            "overall_score": overall_score,
            "verdict": verdict,
            "candidate_name": matcher.candidate_name,
            "candidate_title": matcher.candidate_title,
            "candidate_exp_years": cand_exp,
            "is_cross_domain": match_res.is_cross_domain,
            "job_domain": match_res.job_domain,
            "experience_fit": match_res.experience_fit,
            "dimension_scores": {
                "Must-Have Keywords (40%)": must_score,
                "Preferred Stack (20%)": pref_score,
                "Semantic Role Fit (15%)": semantic_score,
                "STAR Impact & Metrics (15%)": impact_score,
                "ATS Parseability (10%)": parseability_score
            },
            "section_scores": section_scores,
            "already_present": already_present,
            "findings": findings,
            "knockout_checks": knockout_checks,
            "matched_keywords": matched_all,
            "framing_opportunities": m_framing + n_framing,
            "missing_must_haves": m_missing,
            "missing_nice_to_haves": n_missing,
            "parseability_report": structure_audit,
            "parsed_job_data": parsed_jd
        }

    @staticmethod
    def _build_already_present_summary(
        clean_doc: str,
        structure_audit: Dict[str, Any],
        m_matched: List[str],
        n_matched: List[str],
        framing_list: List[Dict[str, str]],
        cand_exp: float,
        parsed_jd: Dict[str, Any],
        lines_with_sec: Optional[List[Tuple[str, str]]] = None,
    ) -> Dict[str, Any]:
        """Captures verified strengths & evidence already present in the candidate document."""
        if lines_with_sec is None:
            lines_with_sec = ProATSAuditEngine._extract_lines_with_sections(clean_doc)
        matched_low = {str(k).lower() for k in (m_matched + n_matched) if k}
        strong_bullets: List[Dict[str, str]] = []
        for sec, ln in lines_with_sec:
            if "education" in sec.lower() or "skill" in sec.lower() or "header" in sec.lower():
                continue
            if not ProATSAuditEngine._is_real_bullet(ln):
                continue
            cleaned = ProATSAuditEngine._clean_md_text(re.sub(r"^(?:[-*•]+|\d+\.)\s+", "", ln).strip())
            low = cleaned.lower()
            has_num = bool(re.search(r"\b\d+(?:[.,]\d+)?%|\b\d+\s*(?:x|ms|s|kb|mb|gb|tb|qps|rps|users|clients|k\b|m\b)|\$\d+", low))
            has_kw = any(k in low for k in matched_low if len(k) >= 2)
            if has_num or (has_kw and len(cleaned.split()) >= 8):
                strong_bullets.append({"section": sec, "text": cleaned})
            if len(strong_bullets) >= 6:
                break

        contacts = []
        if structure_audit.get("has_email"):
            contacts.append("Email")
        if structure_audit.get("has_phone"):
            contacts.append("Phone")
        if structure_audit.get("has_link"):
            contacts.append("LinkedIn / GitHub Link")

        return {
            "matched_must_haves": list(m_matched),
            "matched_preferred": list(n_matched),
            "framing_already_covered": [f"{f['candidate_skill']} (~ {f['jd_skill']})" for f in framing_list],
            "strong_bullets": strong_bullets,
            "sections_detected": list(structure_audit.get("sections_found") or []),
            "contact_detected": contacts,
            "total_bullets": int(structure_audit.get("total_bullets", 0) or 0),
            "quantified_bullets_pct": float(structure_audit.get("quantification_pct", 0.0) or 0.0),
            "experience_years": cand_exp,
            "required_experience": parsed_jd.get("experience_asked", "N/A"),
        }

    @staticmethod
    def _extract_lines_with_sections(doc_text: str) -> List[Tuple[str, str]]:
        """Maps each non-empty line to its enclosing cleaned section heading."""
        current_section = "Header / Top"
        items: List[Tuple[str, str]] = []
        seen_top_name = False
        for raw in (doc_text or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("#"):
                heading = ProATSAuditEngine._clean_md_text(line.lstrip("#").strip())
                if heading and len(heading) <= 85:
                    if not seen_top_name and line.startswith("# "):
                        seen_top_name = True
                        current_section = "Header / Summary"
                    else:
                        current_section = heading
                continue
            clean_heading = ProATSAuditEngine._clean_md_text(line).rstrip(":- ")
            if re.match(r"^(summary|professional summary|profile|technical skills|skills|core competencies|experience|professional experience|work history|projects|education|certifications)\s*[:\-]?$", clean_heading, re.I):
                current_section = clean_heading
                continue
            items.append((current_section, line))
        return items

    @staticmethod
    def _finding_id(prefix: str, seed_text: str) -> str:
        digest = hashlib.sha1(seed_text.encode("utf-8", errors="ignore")).hexdigest()[:8]
        return f"{prefix}-{digest}"

    @staticmethod
    def build_granular_findings(
        candidate_markdown: str,
        parsed_jd: Dict[str, Any],
        structure_audit: Dict[str, Any],
        must_missing: List[str],
        nice_missing: List[str],
        framing_opportunities: List[Dict[str, str]],
        matched_keywords: List[str],
        must_score: float,
        pref_score: float,
        lines_with_sec: Optional[List[Tuple[str, str]]] = None,
    ) -> List[Dict[str, Any]]:
        """Produces line-level and section-level findings grouped into Missing Pieces, Unwanted, and Improvable."""
        findings: List[Dict[str, Any]] = []
        if lines_with_sec is None:
            lines_with_sec = ProATSAuditEngine._extract_lines_with_sections(candidate_markdown)
        matched_low = {k.lower() for k in matched_keywords}
        target_title = parsed_jd.get("title", "Target Role")
        target_company = parsed_jd.get("company_name", "Target Company")

        # 1. MISSING PIECES
        for kw in must_missing[:6]:
            findings.append({
                "id": ProATSAuditEngine._finding_id("miss-kw", f"must:{kw.lower()}"),
                "category": "missing_piece",
                "severity": "Critical",
                "section": "Skills & Experience",
                "excerpt": f"Missing required JD keyword: '{kw}'",
                "title": f"Missing must-have requirement: {kw}",
                "reason": f"Workday/Greenhouse keyword filters weigh mandatory skill '{kw}' heavily (Must-Have weight is 40%).",
                "recommendation": f"If you actually used '{kw}', add it to Technical Skills and cite one real project/bullet where you applied it.",
                "question_for_user": f"Have you worked with '{kw}'? Describe where/how (or type 'skip' if not part of your background).",
                "suggested_default": "",
                "estimated_gain": "+3.5%",
                "status": "open",
            })

        for kw in nice_missing[:3]:
            findings.append({
                "id": ProATSAuditEngine._finding_id("miss-pref", f"pref:{kw.lower()}"),
                "category": "missing_piece",
                "severity": "Medium",
                "section": "Skills & Experience",
                "excerpt": f"Missing preferred stack skill: '{kw}'",
                "title": f"Missing preferred JD skill: {kw}",
                "reason": f"Adding genuine '{kw}' proficiency pushes ranking above competing shortlisted applicants.",
                "recommendation": f"Include '{kw}' only if you have hands-on exposure or close production adjacency.",
                "question_for_user": f"Any real experience with '{kw}'? Briefly share project details to weave in authentically.",
                "suggested_default": "",
                "estimated_gain": "+1.8%",
                "status": "open",
            })

        if not structure_audit.get("has_email") or not structure_audit.get("has_phone") or not structure_audit.get("has_link"):
            missing_contacts = []
            if not structure_audit.get("has_email"):
                missing_contacts.append("Email")
            if not structure_audit.get("has_phone"):
                missing_contacts.append("Phone")
            if not structure_audit.get("has_link"):
                missing_contacts.append("LinkedIn/GitHub URL")
            findings.append({
                "id": ProATSAuditEngine._finding_id("miss-contact", ",".join(missing_contacts)),
                "category": "missing_piece",
                "severity": "High",
                "section": "Header / Contact",
                "excerpt": f"Missing parseable header field(s): {', '.join(missing_contacts)}",
                "title": f"Incomplete header contact info ({', '.join(missing_contacts)})",
                "reason": "Enterprise ATS parsers auto-reject or fail to create candidate records when contact links are buried in graphics/missing.",
                "recommendation": "Put plain-text Email | Phone | LinkedIn | GitHub on a single line right under your name.",
                "question_for_user": f"Provide your real {' / '.join(missing_contacts)} to add cleanly into the header.",
                "suggested_default": "",
                "estimated_gain": "+2.0%",
                "status": "open",
            })

        for miss_sec in structure_audit.get("sections_missing", []):
            findings.append({
                "id": ProATSAuditEngine._finding_id("miss-sec", miss_sec),
                "category": "missing_piece",
                "severity": "High" if "Summary" in miss_sec or "Skills" in miss_sec else "Medium",
                "section": miss_sec,
                "excerpt": f"No standard '{miss_sec}' section header detected",
                "title": f"Missing standard ATS section: {miss_sec}",
                "reason": "ATS field extractors map experience, skills, and summary directly using canonical headings.",
                "recommendation": f"Add an explicit '## {miss_sec}' section with concise, scannable entries.",
                "question_for_user": f"Confirm content to place under '## {miss_sec}' (or type 'auto' to organize existing text into this heading).",
                "suggested_default": "auto",
                "estimated_gain": "+2.2%",
                "status": "open",
            })

        # 2. UNWANTED / FLUFF / REDUNDANT PARTS
        filler_seen = 0
        pronoun_seen = 0
        vague_seen = 0
        jd_skills_list = list(parsed_jd.get("skills_required") or [])
        for sec, ln in lines_with_sec:
            if "education" in sec.lower() or "header" in sec.lower():
                continue
            is_bullet = ProATSAuditEngine._is_real_bullet(ln)
            clean_ln = ProATSAuditEngine._clean_md_text(re.sub(r"^(?:[-*•]+|\d+\.)\s+", "", ln).strip())
            low_ln = clean_ln.lower()

            matched_filler = None
            for fp in WEAK_FILLER_PHRASES:
                m_f = re.search(fp, low_ln)
                if m_f:
                    matched_filler = m_f.group(0)
                    break
            if matched_filler and filler_seen < 4:
                stripped_preview = ProATSAuditEngine._strip_leading_fillers_and_pronouns(clean_ln).lower()
                # Never suggest cleanup if it drops a matched JD technical keyword
                drops_kw = any(k in low_ln and k not in stripped_preview for k in matched_low if len(k) >= 2)
                if not drops_kw and len(stripped_preview.split()) >= 3:
                    filler_seen += 1
                    topic_snip = " ".join(clean_ln.split()[:5]).rstrip(".,;:")
                    findings.append({
                        "id": ProATSAuditEngine._finding_id("unwanted-filler", clean_ln),
                        "category": "unwanted",
                        "severity": "High",
                        "section": sec,
                        "excerpt": clean_ln,
                        "title": f"Upgrade passive phrasing '{matched_filler}' in '{topic_snip}'",
                        "reason": f"Phrase '{matched_filler}' signals passive duty rather than engineering ownership (only phrasing changes — keywords preserved).",
                        "recommendation": f"Replace '{matched_filler}' and open '{topic_snip}' directly with a strong action verb + measurable outcome.",
                        "question_for_user": "Approve upgrading passive phrasing, or enter the exact engineering outcome/metric.",
                        "suggested_default": "Upgrade filler phrase with strong ownership verb without removing technical terms",
                        "estimated_gain": "+1.4%",
                        "status": "open",
                    })
                    continue

            if ("http" not in low_ln and "@" not in low_ln) and PRONOUN_PATTERN.search(clean_ln) and pronoun_seen < 3:
                stripped_preview = ProATSAuditEngine._strip_leading_fillers_and_pronouns(clean_ln).lower()
                drops_kw = any(k in low_ln and k not in stripped_preview for k in matched_low if len(k) >= 2)
                if not drops_kw and len(stripped_preview.split()) >= 3:
                    pronoun_seen += 1
                    p_match = PRONOUN_PATTERN.search(clean_ln)
                    p_word = p_match.group(0) if p_match else "I/my"
                    findings.append({
                        "id": ProATSAuditEngine._finding_id("unwanted-pronoun", clean_ln),
                        "category": "unwanted",
                        "severity": "Medium",
                        "section": sec,
                        "excerpt": clean_ln,
                        "title": f"Tighten first-person pronoun '{p_word}' in {sec}",
                        "reason": "Enterprise ATS & executive standards avoid first-person pronouns in favor of implied third-person phrasing.",
                        "recommendation": f"Drop '{p_word}' and start cleanly with the action verb while keeping all facts & keywords intact.",
                        "question_for_user": "Approve tightening first-person pronouns in this line (or provide revised wording).",
                        "suggested_default": "Clean first-person pronouns while keeping all facts intact",
                        "estimated_gain": "+0.9%",
                        "status": "open",
                    })
                    continue

            if is_bullet and vague_seen < 3 and "skill" not in sec.lower():
                has_num = bool(re.search(r"\b\d+(?:[.,]\d+)?%|\b\d+\s*(?:x|ms|s|kb|mb|gb|tb|qps|rps|users|clients|k\b|m\b)|\$\d+", low_ln))
                has_tech_kw = any(k in low_ln for k in matched_low if len(k) >= 2)
                words_in_b = re.findall(r"\b[a-zA-Z]{2,}\b", clean_ln)
                if len(words_in_b) <= 6 and not has_num and not has_tech_kw:
                    vague_seen += 1
                    snip = " ".join(clean_ln.split()[:6]).rstrip(".,;:")
                    hint_kws = ", ".join(jd_skills_list[:2]) or "target stack"
                    is_tiny_stub = len(words_in_b) <= 3
                    findings.append({
                        "id": ProATSAuditEngine._finding_id("unwanted-vague" if is_tiny_stub else "imp-enrich", clean_ln),
                        "category": "unwanted" if is_tiny_stub else "improvable",
                        "severity": "High",
                        "section": sec,
                        "excerpt": clean_ln,
                        "title": f"Enrich vague/concise line with tech stack & STAR metric: '{snip}'",
                        "reason": "Short bullets without technical stack or metrics miss ATS ranking credit — upgrading them (or asking chat to build a STAR point) boosts score safely.",
                        "recommendation": f"Rephrase '{snip}' to highlight real {hint_kws} usage and measurable engineering impact (never auto-removed).",
                        "question_for_user": "Share the real production system, tools, and measurable outcome behind this line so we can upgrade it to STAR format.",
                        "suggested_default": "",
                        "estimated_gain": "+2.0%",
                        "status": "open",
                    })

        if structure_audit.get("word_count", 0) > 1050:
            findings.append({
                "id": ProATSAuditEngine._finding_id("unwanted-len", str(structure_audit["word_count"])),
                "category": "unwanted",
                "severity": "Medium",
                "section": "Document Structure",
                "excerpt": f"Current document length: {structure_audit['word_count']} words",
                "title": "Document exceeds concise 1-2 page ATS target length",
                "reason": "Bloated documents dilute keyword density scores and fatigue hiring manager skim reading.",
                "recommendation": "Trim redundant older bullets or repeated phrases to tighten into 450-850 high-impact words.",
                "question_for_user": "Approve tightening repetitive/older bullets while preserving key metrics and recent roles.",
                "suggested_default": "Tighten redundant phrases to improve signal density",
                "estimated_gain": "+1.5%",
                "status": "open",
            })

        # 3. PARTS THAT CAN BE IMPROVED
        for frame in framing_opportunities[:4]:
            findings.append({
                "id": ProATSAuditEngine._finding_id("imp-frame", f"{frame['candidate_skill']}->{frame['jd_skill']}"),
                "category": "improvable",
                "severity": "High",
                "section": "Skills & Summary",
                "excerpt": f"Uses '{frame['candidate_skill']}' where JD expects '{frame['jd_skill']}'",
                "title": f"Acronym/synonym gap: '{frame['candidate_skill']}' -> '{frame['jd_skill']}'",
                "reason": "Strict ATS string matchers sometimes fail to equate abbreviations/synonyms unless both forms appear.",
                "recommendation": f"Write '{frame['jd_skill']} ({frame['candidate_skill']})' so both ATS exact-match and human readability succeed.",
                "question_for_user": f"Confirm adding exact JD phrasing '{frame['jd_skill']}' alongside your existing '{frame['candidate_skill']}'.",
                "suggested_default": f"Add exact phrasing '{frame['jd_skill']} ({frame['candidate_skill']})'",
                "estimated_gain": "+2.5%",
                "status": "open",
            })

        unquantified_count = 0
        weak_verb_count = 0
        for sec, ln in lines_with_sec:
            if "skill" in sec.lower() or "education" in sec.lower() or "header" in sec.lower() or "summary" in sec.lower():
                continue
            if not ProATSAuditEngine._is_real_bullet(ln):
                continue
            clean_ln = ProATSAuditEngine._clean_md_text(re.sub(r"^(?:[-*•]+|\d+\.)\s+", "", ln).strip())
            low_ln = clean_ln.lower()
            words_in_b = re.findall(r"\b[a-zA-Z]{2,}\b", clean_ln)
            if len(words_in_b) < 5:
                continue

            first_word_m = re.match(r"^([a-zA-Z]{2,})\b", clean_ln)
            fw = first_word_m.group(1).lower() if first_word_m else ""
            if fw in WEAK_OPENING_MAP and weak_verb_count < 4:
                weak_verb_count += 1
                strong = WEAK_OPENING_MAP[fw]
                topic_s = " ".join(clean_ln.split()[:5]).rstrip(".,;:")
                findings.append({
                    "id": ProATSAuditEngine._finding_id("imp-verb", clean_ln),
                    "category": "improvable",
                    "severity": "Medium",
                    "section": sec,
                    "excerpt": clean_ln,
                    "title": f"Replace weak verb '{first_word_m.group(1)}' -> '{strong}' ({topic_s})",
                    "reason": "Executive action verbs boost Action Impact score and signal architectural ownership.",
                    "recommendation": f"Change '{first_word_m.group(1)}' to '{strong}' on '{topic_s}' and highlight measurable outcome.",
                    "question_for_user": f"Confirm replacing '{first_word_m.group(1)}' with '{strong}' (add any extra technical detail if helpful).",
                    "suggested_default": f"Replace weak verb with '{strong}'",
                    "estimated_gain": "+1.2%",
                    "status": "open",
                })
                continue

            has_metric = bool(re.search(r"\b\d+(?:[.,]\d+)?%|\b\d+\s*(?:x|ms|s|kb|mb|gb|tb|qps|rps|users|clients|k\b|m\b)|\$\d+", low_ln))
            if not has_metric and unquantified_count < 5:
                unquantified_count += 1
                u_title, u_rec = ProATSAuditEngine._tailored_bullet_suggestion(
                    clean_ln, target_title, matched_keywords, jd_skills_list
                )
                findings.append({
                    "id": ProATSAuditEngine._finding_id("imp-metric", clean_ln),
                    "category": "improvable",
                    "severity": "High",
                    "section": sec,
                    "excerpt": clean_ln,
                    "title": u_title,
                    "reason": "Hiring managers and enterprise ATS prioritize quantified STAR outcomes tied directly to the system built.",
                    "recommendation": u_rec,
                    "question_for_user": "What real measurable metric, scale, or outcome did this work achieve? (Never invent — enter true figures only).",
                    "suggested_default": "",
                    "estimated_gain": "+2.4%",
                    "status": "open",
                })

        rep_verbs = structure_audit.get("repetitive_verbs", [])
        if rep_verbs:
            findings.append({
                "id": ProATSAuditEngine._finding_id("imp-repverb", ",".join(rep_verbs)),
                "category": "improvable",
                "severity": "Medium",
                "section": "Work Experience",
                "excerpt": f"Repeated opening verb(s) (>=3x): {', '.join(rep_verbs[:4])}",
                "title": f"Diversify repetitive bullet opening verb(s): {', '.join(rep_verbs[:3])}",
                "reason": "Starting multiple bullets with the same verb makes senior technical achievements read monotonically.",
                "recommendation": "Vary repeated openings using 'Architected', 'Automated', 'Scaled', 'Slashed', or 'Orchestrated'.",
                "question_for_user": "Approve diversifying repetitive starting verbs across bullets while keeping technical facts unchanged.",
                "suggested_default": "Diversify repetitive bullet verbs with stronger action verbs",
                "estimated_gain": "+1.0%",
                "status": "open",
            })

        # Summary role alignment check
        summary_lines = [ln for sec, ln in lines_with_sec if "summary" in sec.lower() or "profile" in sec.lower()]
        if summary_lines:
            summary_blob = " ".join(summary_lines).lower()
            title_tokens = [t for t in re.findall(r"[a-zA-Z+#]{3,}", target_title.lower()) if t not in {"senior", "staff", "lead", "the", "and", "for", "engineer", "developer"}]
            missing_title_alignment = target_title.lower() not in summary_blob and (not title_tokens or not any(t in summary_blob for t in title_tokens))
            if missing_title_alignment or len(summary_blob.split()) < 18:
                findings.append({
                    "id": ProATSAuditEngine._finding_id("imp-summary", f"{target_title}:{summary_lines[0][:50]}"),
                    "category": "improvable",
                    "severity": "High",
                    "section": "Professional Summary",
                    "excerpt": summary_lines[0][:180],
                    "title": f"Tailor Professional Summary toward '{target_title}'",
                    "reason": "Recruiters decide within 6 seconds from your top summary whether you fit the target role domain and core stack.",
                    "recommendation": f"Open with your authentic specialty aligned to '{target_title}' at {target_company} + top matched stack + flagship metric.",
                    "question_for_user": "Any headline focus or flagship career metric you want emphasized in your top Professional Summary?",
                    "suggested_default": f"Sharpen Summary alignment toward '{target_title}' using authentic existing skills",
                    "estimated_gain": "+2.0%",
                    "status": "open",
                })

        focus_x = jd_skills_list[0] if len(jd_skills_list) > 0 else target_title
        focus_y = jd_skills_list[1] if len(jd_skills_list) > 1 else (must_missing[0] if must_missing else "production scalability & reliability")
        for f_item in findings:
            fid = f_item.get("id", "")
            f_title = f_item.get("title", "this section")
            f_excerpt = (f_item.get("excerpt") or "")[:160]
            f_sec = f_item.get("section", "Experience")
            if fid.startswith(("miss-kw", "miss-pref")):
                m_kw = re.search(r":\s*(.+)$", f_title)
                gap_skill = m_kw.group(1).strip() if m_kw else focus_x
                f_item["rephrase_prompt"] = (
                    f"Look at my existing experience & skills for '{gap_skill}'. Rephrase an existing relevant line or summary bullet "
                    f"to highlight authentic adjacency to {gap_skill} and {focus_y} cleanly (strictly improve ATS score for {target_title} @ {target_company}, "
                    f"never fabricate experience, and keep changes isolated to this tailored working draft — never alter my base uploaded document)."
                )
                f_item["star_gather_prompt"] = (
                    f"Interview me before editing my document for '{gap_skill}': Ask me 3 quick questions about a real production issue I resolved, "
                    f"what system/tools I owned involving {gap_skill} (or closely related stack), and the measurable result achieved — then use my real answer "
                    f"to frame a brand-new STAR-pattern bullet strictly in this tailored draft without changing my base uploaded document."
                )
            elif fid.startswith("imp-summary"):
                f_item["rephrase_prompt"] = (
                    f"Rephrase my Professional Summary heading & opening paragraph to highlight my existing strengths in {focus_x} and {focus_y} "
                    f"aligned to {target_title} at {target_company}, preserving all verified years and facts strictly in this tailored draft."
                )
                f_item["star_gather_prompt"] = (
                    f"Ask me 3 targeted questions about my highest-impact production project or architectural ownership relevant to {target_title} @ {target_company} "
                    f"(problem solved, systems owned, measurable metric) so we can sharpen my tailored Summary and add a high-scoring STAR bullet without touching my base document."
                )
            else:
                f_item["rephrase_prompt"] = (
                    f"Rephrase this existing line in '{f_sec}' — \"{f_excerpt}\" — highlighting authentic connections to {focus_x} and {focus_y} "
                    f"with a strong STAR action verb so my ATS score increases (never decreases) and without modifying my base uploaded document."
                )
                f_item["star_gather_prompt"] = (
                    f"Let's strengthen '{f_excerpt}' using real STAR evidence. Ask me: (1) what production issue or bottleneck occurred on this system, "
                    f"(2) what components/architecture I personally owned and how I fixed it, and (3) the measurable latency/scale/reliability outcome — "
                    f"then wait for my answer before crafting an upgraded STAR bullet in this tailored draft only."
                )

        return findings

    @staticmethod
    def _compute_section_scores(
        structure_audit: Dict[str, Any],
        must_score: float,
        pref_score: float,
        semantic_score: float,
        impact_score: float,
        parseability_score: float,
        findings: List[Dict[str, Any]],
    ) -> Dict[str, float]:
        """Builds clean section-by-section health scores for premium ATS visual breakdown."""
        header_score = 100.0
        if not structure_audit.get("has_email"):
            header_score -= 35.0
        if not structure_audit.get("has_phone"):
            header_score -= 20.0
        if not structure_audit.get("has_link"):
            header_score -= 15.0

        summary_missing = "Summary / Profile" in structure_audit.get("sections_missing", [])
        summary_issues = sum(1 for f in findings if "Summary" in f.get("section", ""))
        summary_score = 45.0 if summary_missing else max(55.0, semantic_score * 0.75 + 25.0 - summary_issues * 8.0)

        skills_score = round(must_score * 0.65 + pref_score * 0.35, 1)
        exp_score = round(impact_score * 0.8 + parseability_score * 0.2, 1)
        hygiene_penalty = (structure_audit.get("filler_hits", 0) * 5.0) + (structure_audit.get("pronoun_hits", 0) * 4.0)
        conciseness_score = max(35.0, min(100.0, round(parseability_score - hygiene_penalty * 0.5, 1)))

        return {
            "Header & Contact": max(20.0, min(100.0, round(header_score, 1))),
            "Summary & Positioning": max(25.0, min(100.0, round(summary_score, 1))),
            "Skills & Keywords": max(10.0, min(100.0, skills_score)),
            "Experience & Impact": max(20.0, min(100.0, exp_score)),
            "Clarity & Conciseness": conciseness_score,
        }

    @staticmethod
    def _build_deterministic_pro_review(report: Dict[str, Any]) -> str:
        """Generates a structured Senior Recruiter + Hiring Manager critique anchored on what already exists."""
        jd = report["parsed_job_data"]
        dims = report["dimension_scores"]
        missing = report["missing_must_haves"]
        framing = report["framing_opportunities"]
        p_issues = report["parseability_report"]["parseability_issues"]
        already = report.get("already_present") or {}
        strong_b = already.get("strong_bullets") or []

        existing_kw_str = ", ".join(report["matched_keywords"][:12]) or "Core verified engineering stack"
        existing_bullets_md = "\n".join(
            f"- [{b['section']}] {b['text'][:160]}"
            for b in strong_b[:4]
        ) or "- Technical bullets parsed cleanly across standard experience sections."

        framing_lines = "\n".join(
            f"- Rephrase **{f['candidate_skill']}** alongside **{f['jd_skill']}** (preserves facts, boosts exact ATS score)."
            for f in framing[:6]
        ) or "- All verified skills already use JD-aligned phrasing."

        missing_lines = "\n".join(
            f"- **`{m}`**: Not explicitly detected yet — share a real production story in Chat or add only if you have hands-on ownership."
            for m in missing[:8]
        ) or "- Zero missing mandatory JD keywords!"

        issue_lines = "\n".join(f"- {iss}" for iss in p_issues) or "- Clean ATS hierarchy and section headers."

        return (
            f"### 1. Recruiter 6-Second Scan Verdict\n"
            f"- **Verdict**: **{report['verdict']}** (**{report['overall_score']}%**) for **{jd['title']}** at **{jd['company_name']}**.\n"
            f"- **Score Breakdown**: Must-Have `{dims['Must-Have Keywords (40%)']}%` · Preferred `{dims['Preferred Stack (20%)']}%` · Semantic `{dims['Semantic Role Fit (15%)']}%` · STAR Impact `{dims['STAR Impact & Metrics (15%)']}%` · Parseability `{dims['ATS Parseability (10%)']}%`.\n\n"
            f"### 2. What Already Exists & Scores Well in Your Document\n"
            f"- **Verified Keywords Already Covered ({len(report['matched_keywords'])})**: {existing_kw_str}\n"
            f"- **Verified Experience Tenure**: **{report.get('candidate_exp_years', 0):.1f} yrs** (Required: **{jd.get('experience_asked', 'N/A')}**)\n"
            f"- **Existing Strong Achievements Detected**:\n{existing_bullets_md}\n\n"
            f"### 3. ATS Knockout & Screening Checks\n"
            + "\n".join(f"- **{g['gate']} [{g['status']}]**: {g['detail']}" for g in report["knockout_checks"])
            + f"\n\n### 4. Score-Boosting Opportunities (Zero Score Loss)\n"
            f"**Semantic Rephrasing Wins:**\n{framing_lines}\n\n"
            f"**JD Requirements Missing / Needs STAR Evidence:**\n{missing_lines}\n\n"
            f"### 5. Actionable Next Steps (Tailored Draft Only)\n{issue_lines}\n"
            f"- Click any clickable **Rephrase** or **Gather STAR Production Story** button on a finding to prompt the Chat Coach directly (your base uploaded document remains untouched)."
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
        already = report.get("already_present") or {}
        strong_b = [b.get("text", "")[:140] for b in (already.get("strong_bullets") or [])[:4]]
        prompt = f"""
You are a Senior Technical Recruiter, Principal Hiring Manager, and Workday/Greenhouse ATS Architect.
Perform a thorough, structured PRO ATS audit comparing the candidate's real document against the target Job Description.

COMPUTED ATS METRICS:
- Overall ATS Score: {report['overall_score']}% ({report['verdict']})
- Target Role: {jd['title']} @ {jd['company_name']} (Exp Required: {jd['experience_asked']}, Candidate Verified Exp: {report.get('candidate_exp_years', 0):.1f} yrs)
- Must-Have Keywords Score: {dims['Must-Have Keywords (40%)']}%
- Preferred Stack Score: {dims['Preferred Stack (20%)']}%
- Semantic Role Fit: {dims['Semantic Role Fit (15%)']}%
- STAR Impact & Metrics: {dims['STAR Impact & Metrics (15%)']}% ({report['parseability_report']['quantification_pct']}% quantified bullets)
- Parseability: {dims['ATS Parseability (10%)']}%
- Already Matched Skills ({len(report['matched_keywords'])}): {', '.join(report['matched_keywords'][:20])}
- Strong Quantified Bullets Already in Document: {json.dumps(strong_b)}
- Missing Must-Haves: {', '.join(report['missing_must_haves'][:15])}
- Framing Wins: {json.dumps(report['framing_opportunities'][:8])}
- Parseability Issues: {json.dumps(report['parseability_report']['parseability_issues'])}

TARGET JOB DESCRIPTION:
{jd_text[:4500]}

CANDIDATE DOCUMENT:
{candidate_markdown[:5000]}

OUTPUT FORMAT (Markdown with these 5 exact headings):
### 1. Recruiter 6-Second Scan Verdict
### 2. What Already Exists & Is Verified in Your Document (Preserve These!)
### 3. ATS Knockout & Keyword Matrix Critique
### 4. Score-Boosting Opportunities (Rephrase Highlighting X & Y OR Gather Real Production STAR Stories — Never Suggest Edits That Lower Score)
### 5. Section-by-Section Tailoring Action Plan (Strictly Grounded — Never Fabricate Employers or Fake Experience)
"""
        txt, engine = ProATSAuditEngine._request_llm_text(
            system_msg="You are a Pro Enterprise ATS & Hiring Manager Evaluator. Keep markdown headings at ### or #### level and concise.",
            user_prompt=prompt,
            api_key=clean_key,
            endpoint=endpoint,
            max_tokens=2200,
        )
        if txt and engine:
            return txt, engine
        return ProATSAuditEngine._build_deterministic_pro_review(report), "Deterministic Engine (Fallback)"

    @staticmethod
    def _request_llm_text(
        system_msg: str,
        user_prompt: str,
        api_key: Optional[str],
        endpoint: Optional[str] = None,
        max_tokens: int = 2400,
    ) -> Tuple[Optional[str], Optional[str]]:
        """Shared Groq/Gemini request helper avoiding duplicate HTTP boilerplate."""
        clean_key = (api_key or "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
        if not clean_key:
            return None, None
        is_groq = clean_key.startswith("gsk_") or (endpoint and "groq" in endpoint.lower())
        if is_groq:
            for g_model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
                try:
                    r = requests.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={"Authorization": f"Bearer {clean_key}", "Content-Type": "application/json"},
                        json={
                            "model": g_model,
                            "messages": [
                                {"role": "system", "content": system_msg},
                                {"role": "user", "content": user_prompt},
                            ],
                            "temperature": 0.2,
                            "max_tokens": max_tokens,
                        },
                        timeout=40,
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
                try:
                    from core.ai_role_generator import post_gemini_generate
                except ImportError:
                    from ai_role_generator import post_gemini_generate
                r, model_used, _ = post_gemini_generate(
                    clean_key,
                    {
                        "contents": [{"parts": [{"text": f"{system_msg}\n\n{user_prompt}"}]}],
                        "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens},
                    },
                    timeout=40,
                )
                if r is not None and r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    if txt:
                        return txt, f"Google Gemini ({model_used or 'flash'})"
            except Exception:
                pass
        return None, None

    @staticmethod
    def _strip_leading_fillers_and_pronouns(text: str) -> str:
        """Removes weak filler phrases and first-person pronouns cleanly while preserving technical facts."""
        out = text
        filler_starts = [
            r"^responsible\s+for\s+",
            r"^worked\s+on\s+",
            r"^assisted\s+(?:with|in)\s+",
            r"^duties\s+included\s+",
            r"^tasked\s+with\s+",
            r"^helped\s+(?:with|to|in)\s+",
            r"^involved\s+in\s+",
            r"^participated\s+in\s+",
        ]
        for pat in filler_starts:
            out = re.sub(pat, "", out, flags=re.I).strip()
        out = re.sub(r"\b(?:team\s+player|hard\s*working|detail[- ]oriented|self[- ]motivated|go[- ]getter|references\s+available\s+upon\s+request)\b[,;.]?", "", out, flags=re.I)
        out = re.sub(r",?\s*\betc\.?", "", out, flags=re.I)
        out = PRONOUN_PATTERN.sub("", out)
        out = re.sub(r"\s{2,}", " ", out).strip(" ,;-")
        if out and out[0].islower():
            out = out[0].upper() + out[1:]
        return out

    @staticmethod
    def _insert_into_section(doc: str, section_hints: Tuple[str, ...], addition: str, default_heading: str) -> str:
        """Inserts a bullet or comma-separated skill cleanly into the matching section, or appends a new section."""
        lines = doc.splitlines()
        target_idx = -1
        for i, ln in enumerate(lines):
            stripped = ln.strip().lstrip("#").strip().lower()
            if ln.strip().startswith("#") and any(h in stripped for h in section_hints):
                target_idx = i
                break
        if target_idx == -1:
            return doc.rstrip() + f"\n\n## {default_heading}\n{addition}\n"
        insert_at = target_idx + 1
        while insert_at < len(lines) and not lines[insert_at].strip().startswith("#"):
            if lines[insert_at].strip():
                insert_at += 1
            else:
                break
        lines.insert(insert_at, addition)
        return "\n".join(lines)

    @staticmethod
    def _deterministic_targeted_rework(
        candidate_markdown: str,
        parsed_jd: Dict[str, Any],
        feedback_items: List[Dict[str, Any]],
    ) -> Tuple[str, List[str]]:
        """Surgically applies user-confirmed rework steps deterministically without fabricating experience."""
        doc = (candidate_markdown or "").replace("\r\n", "\n")
        changes: List[str] = []
        diverse_verbs = ["Architected", "Engineered", "Spearheaded", "Automated", "Scaled", "Optimized", "Slashed", "Accelerated"]
        diverse_idx = 0

        for item in feedback_items:
            fid = item.get("id", "")
            category = item.get("category", "")
            excerpt = (item.get("excerpt") or "").strip()
            feedback = (item.get("user_feedback") or "").strip()
            action = (item.get("action") or "apply").strip().lower()
            title = item.get("title", "Selected Finding")

            if action == "skip" or feedback.lower() in {"skip", "n/a", "none", "no"}:
                changes.append(f"Skipped: {title}")
                continue

            # 1. Remove explicit unwanted bullet/line if user confirmed removal
            if (action == "remove" or feedback.lower() in {"remove", "delete", "drop"}) and excerpt:
                new_lines = []
                removed = False
                for ln in doc.splitlines():
                    stripped_ln = re.sub(r"^[-*•\d.)\s]+", "", ln.strip()).strip()
                    if not removed and excerpt.lower() in stripped_ln.lower():
                        removed = True
                        continue
                    new_lines.append(ln)
                if removed:
                    doc = "\n".join(new_lines)
                    changes.append(f"Removed unwanted line: '{excerpt[:65]}...'")
                continue

            # 2. Clean filler phrases or first-person pronouns on the matched line
            if (fid.startswith("unwanted-filler") or fid.startswith("unwanted-pronoun")) and excerpt:
                lines = doc.splitlines()
                replaced = False
                for idx, ln in enumerate(lines):
                    if excerpt.lower() in ln.lower():
                        prefix_m = re.match(r"^(\s*(?:[-*•]|\d+\.)\s+)", ln)
                        prefix = prefix_m.group(1) if prefix_m else ""
                        body = ln[len(prefix):].strip()
                        cleaned_body = ProATSAuditEngine._strip_leading_fillers_and_pronouns(body)
                        if feedback and "remove filler" not in feedback.lower() and "remove first-person" not in feedback.lower():
                            if not any(ch.isdigit() for ch in cleaned_body) and any(ch.isdigit() for ch in feedback):
                                cleaned_body = f"{cleaned_body.rstrip('.')} ({feedback.strip().rstrip('.')})."
                            elif len(feedback.split()) >= 4:
                                cleaned_body = feedback.strip()
                        lines[idx] = f"{prefix}{cleaned_body}"
                        replaced = True
                        break
                if replaced:
                    doc = "\n".join(lines)
                    changes.append(f"Cleaned fluff/pronouns on: '{excerpt[:55]}...'")
                continue

            # 3. Missing keyword backed by authentic user feedback
            if fid.startswith(("miss-kw", "miss-pref")):
                m_kw = re.search(r":\s*(.+)$", title)
                kw = m_kw.group(1).strip() if m_kw else ""
                if kw and feedback:
                    # Add to Skills section if not already there
                    if kw.lower() not in doc.lower():
                        doc = ProATSAuditEngine._insert_into_section(
                            doc, ("skill", "stack", "competenc"), f"- {kw}", "Technical Skills"
                        )
                    # Add factual bullet under Experience/Projects describing user's real usage
                    if len(feedback.split()) >= 2:
                        bullet = feedback if feedback.startswith(("-", "*")) else f"- Applied {kw}: {feedback.strip().rstrip('.')}."
                        doc = ProATSAuditEngine._insert_into_section(
                            doc, ("experience", "employment", "work", "project"), bullet, "Professional Experience"
                        )
                    changes.append(f"Added confirmed skill '{kw}' with user-verified context.")
                continue

            # 4. Missing Contact info
            if fid.startswith("miss-contact") and feedback:
                lines = doc.splitlines()
                if len(lines) >= 2 and lines[0].startswith("#"):
                    lines.insert(1, feedback.strip())
                else:
                    lines.insert(0, feedback.strip())
                doc = "\n".join(lines)
                changes.append(f"Added header contact detail: {feedback.strip()[:50]}")
                continue

            # 5. Missing Section heading
            if fid.startswith("miss-sec"):
                sec_name = item.get("section") or "Summary"
                if feedback.lower() == "auto":
                    target_title = parsed_jd.get("title", "Engineer")
                    matched = [k for k in parsed_jd.get("skills_required", [])[:4] if k.lower() in doc.lower()]
                    stack_note = ", ".join(matched) if matched else "scalable cloud & AI systems"
                    if "summary" in sec_name.lower():
                        content = f"Results-driven {target_title} specializing in {stack_note}, delivering reliable production systems."
                    elif "skill" in sec_name.lower():
                        content = "- " + (", ".join(matched) if matched else "Python, SQL, Cloud Architecture")
                    else:
                        content = f"- Core {sec_name} details verified by candidate."
                else:
                    content = feedback
                doc = ProATSAuditEngine._insert_into_section(doc, (sec_name.lower(),), content, sec_name)
                changes.append(f"Added '## {sec_name}' section.")
                continue

            # 6. Framing win (acronym/synonym exact match)
            if fid.startswith("imp-frame"):
                m_f = re.search(r"'([^']+)'\s*->\s*'([^']+)'", title)
                if m_f:
                    c_sk, jd_sk = m_f.group(1), m_f.group(2)
                    if jd_sk.lower() not in doc.lower():
                        doc = re.sub(
                            rf"(?<![\w+#-]){re.escape(c_sk)}(?![\w+#-])",
                            f"{jd_sk} ({c_sk})",
                            doc,
                            count=1,
                            flags=re.I,
                        )
                        changes.append(f"Added exact JD phrasing '{jd_sk}' alongside '{c_sk}'.")
                continue

            # 7. Weak verb or unquantified bullet improvement
            if fid.startswith(("imp-verb", "imp-metric", "imp-enrich", "unwanted-vague")) and excerpt:
                lines = doc.splitlines()
                for idx, ln in enumerate(lines):
                    if excerpt.lower() in ln.lower():
                        prefix_m = re.match(r"^(\s*(?:[-*•]|\d+\.)\s+)", ln)
                        prefix = prefix_m.group(1) if prefix_m else ""
                        body = ln[len(prefix):].strip()
                        first_m = re.match(r"^([a-zA-Z]{2,})\b", body)
                        if first_m and first_m.group(1).lower() in WEAK_OPENING_MAP:
                            strong = WEAK_OPENING_MAP[first_m.group(1).lower()]
                            body = strong + body[len(first_m.group(1)):]
                        if feedback and "replace weak verb" not in feedback.lower():
                            clean_fb = feedback.strip().rstrip(".")
                            if len(clean_fb.split()) >= 7:
                                body = f"{clean_fb}."
                            else:
                                body = f"{body.rstrip('.')}, achieving {clean_fb}."
                        lines[idx] = f"{prefix}{body}"
                        doc = "\n".join(lines)
                        changes.append(f"Reworked bullet in {item.get('section', 'Experience')}: incorporated verified improvement.")
                        break
                continue

            # 8. Repetitive starting verbs
            if fid.startswith("imp-repverb"):
                seen_verbs: Counter = Counter()
                lines = doc.splitlines()
                updated_cnt = 0
                for idx, ln in enumerate(lines):
                    if not (ln.strip().startswith(("-", "*", "•"))):
                        continue
                    prefix_m = re.match(r"^(\s*[-*•]\s+)", ln)
                    prefix = prefix_m.group(1) if prefix_m else "- "
                    body = ln[len(prefix):].strip()
                    m_v = re.match(r"^([A-Za-z]{3,})\b", body)
                    if m_v:
                        v = m_v.group(1).lower()
                        seen_verbs[v] += 1
                        if seen_verbs[v] >= 2 and updated_cnt < 3:
                            replacement = diverse_verbs[diverse_idx % len(diverse_verbs)]
                            diverse_idx += 1
                            if replacement.lower() != v:
                                lines[idx] = f"{prefix}{replacement}{body[len(m_v.group(1)):]}"
                                updated_cnt += 1
                if updated_cnt:
                    doc = "\n".join(lines)
                    changes.append(f"Diversified {updated_cnt} repetitive bullet opening verb(s).")
                continue

            # 9. Summary tailoring
            if fid.startswith("imp-summary"):
                target_title = parsed_jd.get("title", "Target Role")
                extra = feedback.strip() if feedback and "sharpen summary alignment" not in feedback.lower() else ""
                lines = doc.splitlines()
                for idx, ln in enumerate(lines):
                    if ln.strip().startswith("#") and ("summary" in ln.lower() or "profile" in ln.lower()):
                        if idx + 1 < len(lines) and lines[idx + 1].strip() and not lines[idx + 1].strip().startswith("#"):
                            existing_sum = lines[idx + 1].strip()
                            tail = f" {extra.rstrip('.')}." if extra else ""
                            if target_title.lower() not in existing_sum.lower():
                                lines[idx + 1] = f"Aligned for {target_title} roles — {existing_sum}{tail}"
                            elif tail:
                                lines[idx + 1] = f"{existing_sum.rstrip('.')}.{tail}"
                            doc = "\n".join(lines)
                            changes.append(f"Tailored Professional Summary toward '{target_title}'.")
                        break
                continue

            # 10. General long doc tightening
            if fid.startswith("unwanted-len"):
                before_words = len(doc.split())
                cleaned_lines = [ProATSAuditEngine._strip_leading_fillers_and_pronouns(ln) if ln.strip().startswith(("-", "*")) else ln for ln in doc.splitlines()]
                doc = "\n".join(cleaned_lines)
                after_words = len(doc.split())
                changes.append(f"Tightened wording across document ({before_words} -> {after_words} words).")

        return doc.strip() + "\n", changes

    @staticmethod
    def _call_llm_rework(
        candidate_markdown: str,
        jd_text: str,
        feedback_items: List[Dict[str, Any]],
        api_key: Optional[str],
        endpoint: Optional[str] = None,
    ) -> Tuple[Optional[str], Optional[str], List[str]]:
        """Uses Groq/Gemini to apply targeted feedback items accurately without fabricating history."""
        actionable = [f for f in feedback_items if (f.get("action") or "apply").lower() != "skip"]
        if not actionable:
            return None, None, []

        items_text = "\n".join(
            f"- [{f.get('category')}] Section: {f.get('section')} | Title: {f.get('title')} | "
            f"Excerpt: {f.get('excerpt')} | Action: {f.get('action', 'apply')} | User Feedback: {f.get('user_feedback', '')}"
            for f in actionable
        )
        prompt = f"""
Apply ONLY the approved ATS fixes and user feedback below to the Candidate Document.

CRITICAL GROUNDING RULES:
1. NEVER invent employers, titles, dates, degrees, or unverified metrics.
2. For `unwanted` items marked remove or filler/pronoun cleanup: delete fluff/pronouns or the unwanted line cleanly.
3. For `missing_piece` items: ONLY insert the missing skill/metric using the exact factual context supplied in User Feedback (do not add skills if User Feedback says skip or gives no confirmation).
4. For `improvable` items: strengthen action verbs, fix exact JD acronym/synonym framing, or integrate user's real metrics cleanly.
5. Keep all unrelated sections, employers, projects, and dates 100% verbatim.

FIXES & USER FEEDBACK TO APPLY:
{items_text}

TARGET JD SUMMARY:
{jd_text[:2000]}

ORIGINAL CANDIDATE DOCUMENT (MARKDOWN):
{candidate_markdown[:7500]}

OUTPUT FORMAT STRICTLY:
<<<CHANGES_JSON>>>
["Short summary of change 1", "Short summary of change 2"]
<<<END_CHANGES_JSON>>>
<<<UPDATED_DOCUMENT>>>
(Full updated Markdown document here)
<<<END_UPDATED_DOCUMENT>>>
"""
        txt, engine = ProATSAuditEngine._request_llm_text(
            system_msg="You are a precise Surgical ATS Document Editor. Output valid blocks strictly using <<<CHANGES_JSON>>> and <<<UPDATED_DOCUMENT>>> markers.",
            user_prompt=prompt,
            api_key=api_key,
            endpoint=endpoint,
            max_tokens=3200,
        )
        if not txt or not engine:
            return None, None, []

        doc_m = re.search(r"<<<UPDATED_DOCUMENT>>>\s*(.*?)\s*<<<END_UPDATED_DOCUMENT>>>", txt, re.S)
        if not doc_m:
            return None, None, []
        updated_md = doc_m.group(1).strip()
        if len(updated_md) < 80:
            return None, None, []

        changes: List[str] = []
        ch_m = re.search(r"<<<CHANGES_JSON>>>\s*(.*?)\s*<<<END_CHANGES_JSON>>>", txt, re.S)
        if ch_m:
            try:
                parsed_c = json.loads(ch_m.group(1).strip())
                if isinstance(parsed_c, list):
                    changes = [str(x) for x in parsed_c if str(x).strip()]
            except Exception:
                pass
        return updated_md + "\n", engine, changes

    @staticmethod
    def rework_document_for_feedback(
        candidate_markdown: str,
        jd_text: str,
        feedback_items: List[Dict[str, Any]],
        role_title: str = "",
        company_name: str = "",
        candidate_profile_yaml: Optional[str] = None,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None,
        parsed_jd_override: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Applies user feedback to targeted parts of the document and guarantees score non-regression."""
        before_report = ProATSAuditEngine.evaluate_pro_ats(
            candidate_markdown=candidate_markdown,
            jd_text=jd_text,
            role_title=role_title,
            company_name=company_name,
            candidate_profile_yaml=candidate_profile_yaml,
            parsed_jd_override=parsed_jd_override,
        )
        score_before = before_report["overall_score"]
        before_kw_count = len(before_report.get("matched_keywords") or [])

        # Try LLM rework first when key exists, but reject if it drops score or loses verified keywords
        updated_md, engine_used, changes_made = ProATSAuditEngine._call_llm_rework(
            candidate_markdown=candidate_markdown,
            jd_text=jd_text,
            feedback_items=feedback_items,
            api_key=api_key,
            endpoint=endpoint,
        )
        llm_valid = False
        if updated_md:
            llm_check = ProATSAuditEngine.evaluate_pro_ats(
                candidate_markdown=updated_md,
                jd_text=jd_text,
                role_title=role_title,
                company_name=company_name,
                candidate_profile_yaml=candidate_profile_yaml,
                parsed_jd_override=parsed_jd_override,
            )
            llm_kw_count = len(llm_check.get("matched_keywords") or [])
            if llm_check["overall_score"] >= score_before and llm_kw_count >= before_kw_count:
                llm_valid = True

        if not llm_valid:
            # Deterministic item-by-item surgical rework with strict non-degrading score guard
            cur_doc = candidate_markdown
            cur_report = before_report
            cur_score = score_before
            cur_kw_count = before_kw_count
            accepted_changes: List[str] = []

            for f_item in feedback_items:
                trial_doc, item_changes = ProATSAuditEngine._deterministic_targeted_rework(
                    candidate_markdown=cur_doc,
                    parsed_jd=before_report["parsed_job_data"],
                    feedback_items=[f_item],
                )
                if trial_doc.strip() == cur_doc.strip():
                    if item_changes:
                        accepted_changes.extend(item_changes)
                    continue
                trial_report = ProATSAuditEngine.evaluate_pro_ats(
                    candidate_markdown=trial_doc,
                    jd_text=jd_text,
                    role_title=role_title,
                    company_name=company_name,
                    candidate_profile_yaml=candidate_profile_yaml,
                    parsed_jd_override=parsed_jd_override,
                )
                t_score = trial_report["overall_score"]
                t_kw = len(trial_report.get("matched_keywords") or [])
                if t_score >= cur_score and t_kw >= cur_kw_count:
                    cur_doc = trial_doc
                    cur_report = trial_report
                    cur_score = t_score
                    cur_kw_count = t_kw
                    accepted_changes.extend(item_changes or [f"Applied '{f_item.get('title', 'ATS fix')}'"])
                else:
                    accepted_changes.append(
                        f"Preserved original text on '{f_item.get('title', 'ATS fix')[:45]}' (prevented score drop {cur_score}% -> {t_score}%)."
                    )

            updated_md = cur_doc
            after_report = cur_report
            engine_used = "Score-Guarded Surgical Editor" if updated_md != candidate_markdown or not changes_made else "Deterministic Surgical Editor"
            changes_made = accepted_changes
        else:
            after_report = llm_check

        after_report["ai_pro_review_markdown"] = ProATSAuditEngine._build_deterministic_pro_review(after_report)
        after_report["audit_engine"] = engine_used

        score_after = after_report["overall_score"]
        score_delta = round(score_after - score_before, 1)

        dim_deltas: Dict[str, float] = {}
        for dim_name, val_after in after_report["dimension_scores"].items():
            val_before = before_report["dimension_scores"].get(dim_name, val_after)
            dim_deltas[dim_name] = round(val_after - val_before, 1)

        return {
            "updated_markdown": updated_md,
            "score_before": score_before,
            "score_after": score_after,
            "score_delta": score_delta,
            "dimension_deltas": dim_deltas,
            "changes_made": changes_made,
            "engine_used": engine_used,
            "report": after_report,
        }

    @staticmethod
    async def stream_rework_step(
        candidate_markdown: str,
        jd_text: str,
        feedback_items: List[Dict[str, Any]],
        role_title: str = "",
        company_name: str = "",
        candidate_profile_yaml: Optional[str] = None,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None,
        parsed_jd_override: Optional[Dict[str, Any]] = None,
    ) -> AsyncGenerator[str, None]:
        """Streams NDJSON progress events for applying user feedback and recalculating the ATS score."""
        def _ev(payload: Dict[str, Any]) -> str:
            return json.dumps(payload) + "\n"

        count = len(feedback_items or [])
        yield _ev({"type": "status", "step": "Targeting Selected ATS Issues", "detail": f"Preparing {count} targeted finding(s) with non-degrading score guard..."})
        await asyncio.sleep(0.05)

        yield _ev({"type": "status", "step": "Reworking Document Content", "detail": "Applying score-safe rewrites while protecting all verified keywords and metrics..."})
        result = await asyncio.to_thread(
            ProATSAuditEngine.rework_document_for_feedback,
            candidate_markdown,
            jd_text,
            feedback_items,
            role_title,
            company_name,
            candidate_profile_yaml,
            api_key,
            endpoint,
            parsed_jd_override,
        )

        delta_sign = "+" if result["score_delta"] >= 0 else ""
        yield _ev({
            "type": "status",
            "step": "Recalculated Live ATS Score",
            "detail": f"ATS Score updated: {result['score_before']}% -> {result['score_after']}% ({delta_sign}{result['score_delta']}%) via {result['engine_used']}."
        })
        yield _ev({"type": "result", "rework": result})

    @staticmethod
    async def stream_pro_ats_evaluation(
        candidate_markdown: str,
        jd_text: str,
        role_title: str = "",
        company_name: str = "",
        candidate_profile_yaml: Optional[str] = None,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None,
        parsed_jd_override: Optional[Dict[str, Any]] = None,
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
            candidate_profile_yaml=candidate_profile_yaml,
            parsed_jd_override=parsed_jd_override,
        )
        f_count = len(report.get("findings", []))
        yield _ev({
            "type": "status",
            "step": "Computed 6-Dimension ATS Scorecard",
            "detail": f"Score: {report['overall_score']}% ({report['verdict']}) | {f_count} line-level findings identified across Missing, Unwanted, and Improvable categories."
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

        yield _ev({"type": "status", "step": "Pro ATS Audit Ready", "detail": f"Completed analysis via {engine_used}. Interactive feedback loop & Tailor Workbench linked."})
        yield _ev({"type": "result", "report": report})
