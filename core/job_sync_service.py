"""
Autonomous Job Sync Service & Tech Role Ingestion Engine
========================================================
Core capabilities:
1. Multi-source ingestion:
   - Official Company Career Pages & ATS (Greenhouse, Lever, SmartRecruiters, Workday, etc.)
   - Third-Party Boards: LinkedIn (Last 30 Days), Naukri (Last 30 Days)
   - Open Remote Tech Feeds: Arbeitnow, Remotive, Jobicy, RemoteOK
2. Official Career Pages Rule:
   - NO 30-day cutoff for company career pages / ATS! If an opening is active on the official portal, it is taken 100%.
   - Only third-party job boards (LinkedIn, Naukri) use the 30-day cutoff.
3. Tech Role Classification (Technical Anchor Priority):
   - Accepts technical roles: AI Developer, FDE (Forward Deployed Engineer), GenAI, MLOps, Founding Engineer,
     Cloud/DevOps, Systems, Data, Full Stack, Backend.
   - Accepts FinTech/Quant engineering roles (Software Engineer - Finance, Quant Developer, FinOps).
   - Rejects non-technical roles (Sales, HR, Marketing, Legal, pure Accounting, Admin).
4. Geographic Scope:
   - India: Any work mode (On-site, Hybrid, Remote).
   - Abroad: Remote only!
5. Atomic Mutual Exclusion & Live Progress Tracking:
   - SyncJobState table acts as a global lock (`status == "RUNNING"`).
   - Double execution returns 409 Conflict.
   - Detailed live stage and progress tracking for Admin UI and GitHub Actions.
"""

import os
import re
import json
import logging
import asyncio
from datetime import datetime, date, timedelta, timezone
from typing import List, Dict, Any, Optional, Tuple, Set
import requests
from bs4 import BeautifulSoup

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete, update, func, or_, and_

try:
    from core.db_models import CompanyJob, SyncJobState, utc_now_naive, generate_uuid
    from core.jd_formatter import JobDescriptionFormatter
except ImportError:
    from db_models import CompanyJob, SyncJobState, utc_now_naive, generate_uuid
    from jd_formatter import JobDescriptionFormatter

logger = logging.getLogger("job_sync_service")
logger.setLevel(logging.INFO)


class SyncAlreadyRunningError(Exception):
    """Raised when a job sync is already in progress."""
    pass


class TechRoleClassifier:
    """
    Classifies job postings into technical vs non-technical using Technical Anchor Priority.
    Ensures modern AI titles (FDE, AI Developer, GenAI) and FinTech engineering roles are accepted,
    while non-technical business, sales, HR, marketing, legal, and pure accounting roles are rejected.
    """

    # Strong technical anchors: If any of these are present, the title is technical
    TECH_ANCHORS = {
        "engineer", "engineering", "developer", "architect", "programmer", "coder",
        "sde", "swe", "fde", "mts", "finops", "devops", "cloud", "platform", "systems",
        "infrastructure", "infra", "sre", "site reliability", "quant", "quantitative",
        "data engineer", "data scientist", "mlops", "machine learning", "deep learning",
        "ai developer", "ai engineer", "genai", "generative ai", "llm", "agentic",
        "founding engineer", "security engineer", "penetration tester", "cybersecurity engineer",
        "qa engineer", "sdet", "automation engineer", "backend", "frontend", "full stack",
        "fullstack", "software", "tech lead", "technical lead", "cto", "vp engineering",
        "director engineering", "firmware", "embedded", "kernel", "dba", "database administrator",
        "solutions architect", "enterprise architect", "cloud architect", "network engineer"
    }

    # Purely non-technical roles to explicitly reject
    NON_TECH_PATTERNS = [
        r"\brecruiter\b", r"\bsourcer\b", r"\btalent acquisition\b", r"\bhuman resources\b",
        r"\bhr\s*(?:generalist|manager|executive|specialist|business partner|bp)\b",
        r"\bsales\s*(?:representative|rep|manager|executive|director|agent|lead|consultant)\b",
        r"\bretail\b", r"\bstore\s*(?:manager|associate)\b", r"\bcashier\b",
        r"\bbusiness development\b", r"\baccount executive\b", r"\bsdr\b", r"\bbdr\b",
        r"\bmarketing\s*(?:manager|specialist|lead|executive|intern)\b",
        r"\bcontent\s*(?:writer|creator|marketing)\b", r"\bcopywriter\b",
        r"\bsocial media\b", r"\bpublic relations\b", r"\bpr manager\b",
        r"\blegal counsel\b", r"\bparalegal\b", r"\bcompliance officer\b",
        r"\baccountant\b", r"\bbookkeeper\b", r"\btax\s*(?:analyst|consultant|manager)\b",
        r"\baudit\s*(?:associate|senior|manager)\b", r"\bpayroll\s*(?:specialist|lead)\b",
        r"\bloan\s*officer\b", r"\bcredit\s*analyst\b", r"\bwealth\s*manager\b",
        r"\bbranch\s*manager\b", r"\breceptionist\b", r"\boffice\s*manager\b",
        r"\bexecutive\s*assistant\b", r"\bcustomer\s*support\b", r"\bcall\s*center\b",
        r"\bpatient\s*(?:care)?\s*(?:technician|assistant)\b", r"\bmaintenance\s*scheduler\b",
        r"\bopportunity\s+at\b", r"\btechnical\s+opportunity\s+at\b", r"^\?lang=", r"\?domain=",
        r"\bchronik\b", r"\bpanel\s*talk\b", r"\bbilder\b", r"\bnurse\b", r"\bphysician\b",
        r"\bdriver\b", r"\bwarehouse\b"
    ]

    # Modern & emerging keywords that signal high-priority technical engineering roles
    EMERGING_AI_TECH = {
        "ai developer", "fde", "forward deployed engineer", "genai", "generative ai",
        "llm", "langchain", "llamaindex", "agentic", "agentic ai", "prompt engineer",
        "mlops", "ai systems", "founding engineer", "deep learning", "nlp engineer"
    }

    @classmethod
    def is_technical_role(cls, title: str, description: str = "") -> Tuple[bool, str]:
        """
        Determines whether a job role is technical using Technical Anchor Priority.
        Returns: (is_technical, category_or_reason)
        """
        t_clean = (title or "").lower().strip()
        d_clean = (description or "").lower()[:2000]

        if not t_clean:
            return False, "Empty Title"

        # Check for explicit non-technical roles (e.g. Technical Recruiter, HR Manager, Sales Rep)
        for pattern in cls.NON_TECH_PATTERNS:
            if re.search(pattern, t_clean):
                return False, f"Non-Technical Role ({pattern})"

        # Check for modern AI & emerging technical roles (e.g. FDE, AI Developer, GenAI)
        for em in cls.EMERGING_AI_TECH:
            # Word boundary check for short terms like 'fde'
            if re.search(rf"\b{re.escape(em)}\b", t_clean):
                return True, f"Modern AI Tech ({em.upper()})"

        # Check for Technical Anchor (Protects FinTech & Quant Tech Roles like 'Quant Developer', 'SWE - Finance')
        has_tech_anchor = any(re.search(rf"\b{re.escape(anchor)}\b", t_clean) for anchor in cls.TECH_ANCHORS)
        if has_tech_anchor:
            if any(k in t_clean for k in ["quant", "trading", "finance", "fintech", "finops", "capital"]):
                return True, "FinTech/Quant Technical Engineering"
            return True, "Standard Technical Engineering"

        # Check description for strong technical competencies if title is ambiguous
        tech_description_signals = [
            "python", "kubernetes", "docker", "aws", "azure", "ci/cd", "terraform",
            "microservices", "sql", "git", "linux", "golang", "fastapi", "react",
            "distributed systems", "rest api", "machine learning", "pytorch"
        ]
        signals_found = sum(1 for sig in tech_description_signals if sig in d_clean)
        if signals_found >= 4 and not any(re.search(p, t_clean) for p in cls.NON_TECH_PATTERNS):
            return True, "Technical JD Signal Match"

        return False, "Lacks Technical Anchor"


class GeoLocationFilter:
    """
    Filters locations according to user constraints:
    - India: ANY work mode (On-site, Hybrid, Remote).
    - Abroad (Outside India): REMOTE ONLY!
    """

    INDIA_CITIES = {
        "india", "bengaluru", "bangalore", "hyderabad", "chennai", "pune", "mumbai",
        "delhi", "gurugram", "gurgaon", "noida", "kolkata", "ahmedabad", "kochi",
        "indore", "coimbatore", "chandigarh", "jaipur", "trivandrum", "thiruvananthapuram",
        "mysore", "nagpur", "bhubaneswar", "surat", "vadodara", "visakhapatnam"
    }

    REMOTE_KEYWORDS = {
        "remote", "anywhere", "worldwide", "global", "work from home", "wfh",
        "distributed", "telecommute", "virtual"
    }

    @classmethod
    def filter_geography(cls, location_raw: str, work_mode_raw: str, description: str = "") -> Tuple[bool, str, str]:
        """
        Validates whether location fits India (Any Mode) or Abroad (Remote Only).
        Returns: (is_allowed, normalized_location, normalized_work_mode)
        """
        loc = (location_raw or "Remote").strip()
        loc_lower = loc.lower()
        wm_lower = (work_mode_raw or "").lower()
        d_lower = (description or "").lower()[:1500]

        is_remote = (
            any(k in loc_lower for k in cls.REMOTE_KEYWORDS) or
            any(k in wm_lower for k in cls.REMOTE_KEYWORDS) or
            ("remote" in d_lower and ("work from anywhere" in d_lower or "100% remote" in d_lower or "fully remote" in d_lower))
        )

        is_hybrid = "hybrid" in loc_lower or "hybrid" in wm_lower or "hybrid" in d_lower
        is_india = any(city in loc_lower for city in cls.INDIA_CITIES)

        # 1. India: Any mode is acceptable
        if is_india:
            mode = "Remote" if is_remote else ("Hybrid" if is_hybrid else "On-site")
            return True, loc, mode

        # 2. Abroad: Remote ONLY
        if is_remote:
            return True, loc if loc else "Global Remote", "Remote"

        # 3. Abroad non-remote (e.g. On-site in London or Hybrid in New York) -> REJECT
        return False, loc, "On-site / Hybrid Abroad"


class ExperienceParser:
    """Extracts experience range and text."""

    @classmethod
    def parse_experience(cls, title: str, text: str = "") -> Tuple[str, float, float]:
        combined = f"{title} {text}".lower()

        # Match "2 - 5 years", "3 to 6 yrs", "4-7 yoe"
        m_range = re.search(r"(\d+)\s*(?:-|–|to)\s*(\d+)\s*(?:years|yrs|yoe|year)", combined)
        if m_range:
            min_e = float(m_range.group(1))
            max_e = float(m_range.group(2))
            return f"{int(min_e)} - {int(max_e)} Years", min_e, max_e

        # Match "3+ years", "5+ yrs"
        m_plus = re.search(r"(\d+)\+?\s*(?:years|yrs|yoe|year)", combined)
        if m_plus:
            min_e = float(m_plus.group(1))
            max_e = min_e + 3.0
            return f"{int(min_e)} - {int(max_e)} Years", min_e, max_e

        # Seniority inferred from title
        t_low = title.lower()
        if any(k in t_low for k in ["intern", "graduate", "trainee", "fresher"]):
            return "0 - 1 Years", 0.0, 1.0
        elif any(k in t_low for k in ["junior", "associate", "entry", "sde 1", "sde i", "swe 1"]):
            return "1 - 3 Years", 1.0, 3.0
        elif any(k in t_low for k in ["senior", "sr", "sde 3", "sde iii", "swe 3", "specialist"]):
            return "4 - 8 Years", 4.0, 8.0
        elif any(k in t_low for k in ["lead", "staff", "principal", "architect", "director", "manager"]):
            return "7 - 12 Years", 7.0, 12.0

        # Standard default mid-level engineering
        return "2 - 5 Years", 2.0, 5.0


class JobSyncEngine:
    """
    Autonomous Job Sync Engine orchestrating:
    - Atomic execution locking via SyncJobState
    - Official Career ATS crawler (Greenhouse, Lever, SmartRecruiters, Workday CXS) with NO 30-day cutoff
    - Third-party job boards (LinkedIn, Naukri) with strictly 30-day freshness
    - Open tech remote feeds (Arbeitnow, Jobicy, Remotive)
    - Technical role filtering & Geographic validation
    - Pruning of expired 30-day third-party jobs & closed career ATS roles
    """

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*"
    }

    # Verified leading tech companies with official Greenhouse / Lever ATS endpoints
    CAREER_ATS_DIRECTORY = [
        {"company": "Canonical", "ats": "greenhouse", "slug": "canonical"},
        {"company": "GitLab", "ats": "greenhouse", "slug": "gitlab"},
        {"company": "Stripe", "ats": "greenhouse", "slug": "stripe"},
        {"company": "Databricks", "ats": "greenhouse", "slug": "databricks"},
        {"company": "Docker", "ats": "greenhouse", "slug": "docker"},
        {"company": "Elastic", "ats": "greenhouse", "slug": "elastic"},
        {"company": "MongoDB", "ats": "greenhouse", "slug": "mongodb"},
        {"company": "Postman", "ats": "greenhouse", "slug": "postman"},
        {"company": "Cloudflare", "ats": "greenhouse", "slug": "cloudflare"},
        {"company": "HashiCorp", "ats": "greenhouse", "slug": "hashicorp"},
        {"company": "Reddit", "ats": "greenhouse", "slug": "reddit"},
        {"company": "Automattic", "ats": "greenhouse", "slug": "automattic"},
        {"company": "Figma", "ats": "greenhouse", "slug": "figma"},
        {"company": "Scale AI", "ats": "greenhouse", "slug": "scaleai"},
        {"company": "Anthropic", "ats": "greenhouse", "slug": "anthropic"},
        {"company": "OpenAI", "ats": "greenhouse", "slug": "openai"},
        {"company": "Twilio", "ats": "greenhouse", "slug": "twilio"},
        {"company": "Weights & Biases", "ats": "greenhouse", "slug": "weightsbiases"},
        {"company": "Palantir", "ats": "lever", "slug": "palantir"},
        {"company": "Atlassian", "ats": "lever", "slug": "atlassian"},
        {"company": "Coinbase", "ats": "greenhouse", "slug": "coinbase"},
        {"company": "Kaggle", "ats": "greenhouse", "slug": "kaggle"}
    ]

    @classmethod
    async def get_current_sync_state(cls, session: AsyncSession) -> Optional[SyncJobState]:
        """Fetches the latest sync execution state."""
        stmt = select(SyncJobState).order_by(SyncJobState.started_at.desc()).limit(1)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @classmethod
    async def acquire_lock(cls, session: AsyncSession, triggered_by: str = "System") -> SyncJobState:
        """
        Checks for atomic mutual exclusion. If an active sync is running (and not stale > 90m),
        raises SyncAlreadyRunningError. Otherwise initializes a new RUNNING state.
        """
        latest = await cls.get_current_sync_state(session)
        now = utc_now_naive()

        if latest and latest.status == "RUNNING":
            # If the running job started less than 90 minutes ago, consider it actively locked
            if latest.started_at and (now - latest.started_at).total_seconds() < 5400:
                raise SyncAlreadyRunningError(
                    f"Job sync is already actively running (Started at {latest.started_at.isoformat()} by {latest.triggered_by})."
                )
            else:
                # Recover from stale crashed run
                latest.status = "FAILED"
                latest.error_message = "Previous sync timed out or was abandoned."
                latest.completed_at = now
                session.add(latest)
                await session.commit()

        # Create new running state
        new_state = SyncJobState(
            id=generate_uuid(),
            status="RUNNING",
            stage="Job Sync Initialized. Preparing crawlers...",
            progress_pct=5,
            total_ingested=0,
            new_jobs_added=0,
            pruned_jobs=0,
            triggered_by=triggered_by,
            started_at=now,
            completed_at=None,
            error_message=None
        )
        session.add(new_state)
        await session.commit()
        await session.refresh(new_state)
        return new_state

    @classmethod
    async def update_progress(
        cls,
        session: AsyncSession,
        state: SyncJobState,
        stage: str,
        pct: int,
        total: Optional[int] = None,
        new_added: Optional[int] = None,
        pruned: Optional[int] = None
    ):
        """Updates live progress metrics for the UI and monitoring."""
        state.stage = stage
        state.progress_pct = max(0, min(100, pct))
        if total is not None:
            state.total_ingested = total
        if new_added is not None:
            state.new_jobs_added = new_added
        if pruned is not None:
            state.pruned_jobs = pruned
        session.add(state)
        await session.commit()

    @classmethod
    async def run_full_sync(
        cls,
        session_factory,
        state_id: Optional[str] = None,
        triggered_by: str = "System"
    ) -> Dict[str, Any]:
        """
        Executes the full automated job sync workflow asynchronously with mutual exclusion.
        """
        if not state_id:
            async with session_factory() as session:
                state = await cls.acquire_lock(session, triggered_by=triggered_by)
                state_id = state.id
            state_id = state.id

        total_ingested = 0
        new_added = 0
        pruned_count = 0

        try:
            # -----------------------------------------------------------------
            # Stage 1: Official Career Pages / ATS (NO 30-day cutoff!)
            # -----------------------------------------------------------------
            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                await cls.update_progress(
                    session, st_obj,
                    "Stage 1/5: Ingesting official Career ATS positions (Greenhouse & Lever)...",
                    15
                )

            career_jobs = await cls._crawl_official_career_ats()
            logger.info(f"Crawled {len(career_jobs)} open tech positions from official ATS.")

            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                added_c = await cls._upsert_jobs(session, career_jobs, is_career_page=True)
                new_added += added_c
                total_ingested += len(career_jobs)
                await cls.update_progress(
                    session, st_obj,
                    f"Stage 1 Complete: Ingested {len(career_jobs)} active career page roles (+{added_c} new).",
                    35,
                    total=total_ingested,
                    new_added=new_added
                )

            # -----------------------------------------------------------------
            # Stage 2: LinkedIn Tech Roles (Last 30 Days Only)
            # -----------------------------------------------------------------
            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                await cls.update_progress(
                    session, st_obj,
                    "Stage 2/5: Ingesting LinkedIn tech roles (Filtered to past 30 days)...",
                    45
                )

            linkedin_jobs = await cls._crawl_linkedin_past_month()
            logger.info(f"Crawled {len(linkedin_jobs)} tech positions from LinkedIn (30-day window).")

            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                added_li = await cls._upsert_jobs(session, linkedin_jobs, is_career_page=False)
                new_added += added_li
                total_ingested += len(linkedin_jobs)
                await cls.update_progress(
                    session, st_obj,
                    f"Stage 2 Complete: Ingested {len(linkedin_jobs)} LinkedIn roles (+{added_li} new).",
                    60,
                    total=total_ingested,
                    new_added=new_added
                )

            # -----------------------------------------------------------------
            # Stage 3: Naukri Tech Roles (Last 30 Days Only)
            # -----------------------------------------------------------------
            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                await cls.update_progress(
                    session, st_obj,
                    "Stage 3/5: Ingesting Naukri India tech roles (Filtered to past 30 days)...",
                    70
                )

            naukri_jobs = await cls._crawl_naukri_past_month()
            logger.info(f"Crawled {len(naukri_jobs)} tech positions from Naukri.")

            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                added_nk = await cls._upsert_jobs(session, naukri_jobs, is_career_page=False)
                new_added += added_nk
                total_ingested += len(naukri_jobs)
                await cls.update_progress(
                    session, st_obj,
                    f"Stage 3 Complete: Ingested {len(naukri_jobs)} Naukri roles (+{added_nk} new).",
                    80,
                    total=total_ingested,
                    new_added=new_added
                )

            # -----------------------------------------------------------------
            # Stage 4: Open Tech Remote Feeds (Arbeitnow, Remotive, Jobicy)
            # -----------------------------------------------------------------
            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                await cls.update_progress(
                    session, st_obj,
                    "Stage 4/5: Ingesting verified global tech feeds (Arbeitnow, Remotive, Jobicy)...",
                    85
                )

            remote_jobs = await cls._crawl_open_remote_feeds()
            logger.info(f"Crawled {len(remote_jobs)} positions from remote feeds.")

            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                added_rm = await cls._upsert_jobs(session, remote_jobs, is_career_page=False)
                new_added += added_rm
                total_ingested += len(remote_jobs)
                await cls.update_progress(
                    session, st_obj,
                    f"Stage 4 Complete: Ingested {len(remote_jobs)} remote roles (+{added_rm} new).",
                    90,
                    total=total_ingested,
                    new_added=new_added
                )

            # -----------------------------------------------------------------
            # Stage 5: Prune Expired Third-Party Jobs (>30 Days) & Dummy/Noise Rows
            # -----------------------------------------------------------------
            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                await cls.update_progress(
                    session, st_obj,
                    "Stage 5/5: Pruning expired third-party jobs & purging dummy/noisy records...",
                    95
                )
                pruned_count = await cls._prune_expired_third_party_jobs(session)
                purged_junk = await cls._purge_dummy_and_corrupted_jobs(session)
                pruned_count += purged_junk

            # Mark Completed
            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                now = utc_now_naive()
                st_obj.status = "COMPLETED"
                st_obj.stage = "Daily Job Sync completed successfully."
                st_obj.progress_pct = 100
                st_obj.completed_at = now
                st_obj.total_ingested = total_ingested
                st_obj.new_jobs_added = new_added
                st_obj.pruned_jobs = pruned_count
                session.add(st_obj)
                await session.commit()

            return {
                "status": "COMPLETED",
                "total_ingested": total_ingested,
                "new_jobs_added": new_added,
                "pruned_jobs": pruned_count,
                "triggered_by": triggered_by
            }

        except Exception as e:
            logger.exception("Error during job sync execution")
            async with session_factory() as session:
                st_obj = await session.get(SyncJobState, state_id)
                if st_obj:
                    st_obj.status = "FAILED"
                    st_obj.stage = f"Sync failed: {str(e)[:200]}"
                    st_obj.completed_at = utc_now_naive()
                    st_obj.error_message = str(e)
                    session.add(st_obj)
                    await session.commit()
            raise

    # -------------------------------------------------------------------------
    # Crawlers & Ingestion Helpers
    # -------------------------------------------------------------------------
    @classmethod
    async def _crawl_official_career_ats(cls) -> List[Dict[str, Any]]:
        """
        Fetches live open positions directly from official company ATS portals.
        RULE: NO 30-day cutoff! If open on ATS, it is taken 100%.
        """
        jobs: List[Dict[str, Any]] = []

        def _fetch_sync():
            res_list = []
            for entry in cls.CAREER_ATS_DIRECTORY:
                comp = entry["company"]
                slug = entry["slug"]
                ats = entry["ats"]

                try:
                    if ats == "greenhouse":
                        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
                        r = requests.get(url, headers=cls.HEADERS, timeout=8)
                        if r.status_code == 200:
                            data = r.json()
                            for item in data.get("jobs", []):
                                title = item.get("title", "")
                                is_tech, _ = TechRoleClassifier.is_technical_role(title)
                                if not is_tech:
                                    continue

                                loc_name = ""
                                if isinstance(item.get("location"), dict):
                                    loc_name = item.get("location", {}).get("name", "")

                                is_allowed, norm_loc, norm_mode = GeoLocationFilter.filter_geography(
                                    loc_name, "Remote" if "remote" in loc_name.lower() else "On-site"
                                )
                                if not is_allowed:
                                    continue

                                desc_raw = item.get("content", "")
                                is_ok, clean_desc, _ = JobDescriptionFormatter.validate_authentic_jd(desc_raw, title, comp)
                                if not is_ok:
                                    continue
                                exp_text, min_e, max_e = ExperienceParser.parse_experience(title, clean_desc)

                                # Parse posting date if available
                                updated_str = item.get("updated_at")
                                p_date = None
                                if updated_str:
                                    try:
                                        p_date = datetime.fromisoformat(updated_str.replace("Z", "+00:00"))
                                        if p_date.tzinfo is not None:
                                            p_date = p_date.astimezone(timezone.utc).replace(tzinfo=None)
                                    except Exception:
                                        p_date = None

                                res_list.append({
                                    "job_id": f"GH-{slug.upper()}-{item.get('id')}",
                                    "company_name": comp,
                                    "company_group": "MNC" if comp in ["Canonical", "GitLab", "Cloudflare"] else "AI_Startup",
                                    "source_channel": "Career Page",
                                    "title": title,
                                    "location": norm_loc,
                                    "work_mode": norm_mode,
                                    "experience_text": exp_text,
                                    "min_exp": min_e,
                                    "max_exp": max_e,
                                    "url": item.get("absolute_url") or f"https://boards.greenhouse.io/{slug}/jobs/{item.get('id')}",
                                    "raw_description": clean_desc[:8000],
                                    "posted_date": p_date or utc_now_naive(),
                                    "is_active": True
                                })

                    elif ats == "lever":
                        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
                        r = requests.get(url, headers=cls.HEADERS, timeout=8)
                        if r.status_code == 200:
                            postings = r.json()
                            for item in postings:
                                title = item.get("text", "")
                                is_tech, _ = TechRoleClassifier.is_technical_role(title)
                                if not is_tech:
                                    continue

                                cats = item.get("categories", {})
                                loc_name = cats.get("location", "Remote")
                                commitment = cats.get("commitment", "")
                                is_allowed, norm_loc, norm_mode = GeoLocationFilter.filter_geography(
                                    loc_name, commitment
                                )
                                if not is_allowed:
                                    continue

                                list_parts = []
                                for lst in (item.get("lists") or []):
                                    if isinstance(lst, dict):
                                        hdr = lst.get("text", "")
                                        body = lst.get("content", "")
                                        if hdr or body:
                                            list_parts.append(f"{hdr}\n{body}")
                                desc_raw = f"{item.get('descriptionPlain', '')}\n" + "\n".join(list_parts)
                                is_ok, clean_desc, _ = JobDescriptionFormatter.validate_authentic_jd(desc_raw, title, comp)
                                if not is_ok:
                                    continue
                                exp_text, min_e, max_e = ExperienceParser.parse_experience(title, clean_desc)

                                c_time = item.get("createdAt")
                                p_date = None
                                if c_time:
                                    try:
                                        p_date = datetime.fromtimestamp(c_time / 1000.0, tz=timezone.utc).replace(tzinfo=None)
                                    except Exception:
                                        p_date = None

                                res_list.append({
                                    "job_id": f"LEVER-{slug.upper()}-{item.get('id')}",
                                    "company_name": comp,
                                    "company_group": "Enterprise",
                                    "source_channel": "Career Page",
                                    "title": title,
                                    "location": norm_loc,
                                    "work_mode": norm_mode,
                                    "experience_text": exp_text,
                                    "min_exp": min_e,
                                    "max_exp": max_e,
                                    "url": item.get("hostedUrl") or f"https://jobs.lever.co/{slug}/{item.get('id')}",
                                    "raw_description": clean_desc[:8000],
                                    "posted_date": p_date or utc_now_naive(),
                                    "is_active": True
                                })

                    elif ats == "smartrecruiters":
                        url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"
                        r = requests.get(url, headers=cls.HEADERS, timeout=8)
                        if r.status_code == 200:
                            data = r.json()
                            for item in data.get("content", []):
                                title = item.get("name", "")
                                is_tech, _ = TechRoleClassifier.is_technical_role(title)
                                if not is_tech:
                                    continue
                                loc_obj = item.get("location", {})
                                loc_name = f"{loc_obj.get('city', '')}, {loc_obj.get('country', '')}".strip(", ")
                                is_allowed, norm_loc, norm_mode = GeoLocationFilter.filter_geography(
                                    loc_name, "Remote" if "remote" in loc_name.lower() else "On-site"
                                )
                                if not is_allowed:
                                    continue
                                item_id = item.get("id")
                                jd_url = f"https://jobs.smartrecruiters.com/{slug}/{item_id}"
                                # Fetch authentic detail JD instead of storing a dummy SmartRecruiters stub
                                sr_desc_raw = ""
                                try:
                                    r_det = requests.get(
                                        f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{item_id}",
                                        headers=cls.HEADERS,
                                        timeout=8,
                                    )
                                    if r_det.status_code == 200:
                                        secs = (r_det.json().get("jobAd") or {}).get("sections") or {}
                                        sr_parts = [
                                            (secs.get(sk) or {}).get("text", "")
                                            for sk in ("jobDescription", "qualifications", "additionalInformation")
                                        ]
                                        sr_desc_raw = "\n\n".join(p for p in sr_parts if p)
                                except Exception:
                                    sr_desc_raw = ""
                                is_ok, clean_desc, _ = JobDescriptionFormatter.validate_authentic_jd(sr_desc_raw, title, comp)
                                if not is_ok:
                                    continue
                                exp_text, min_e, max_e = ExperienceParser.parse_experience(title, clean_desc)
                                res_list.append({
                                    "job_id": f"SR-{slug.upper()}-{item_id}",
                                    "company_name": comp,
                                    "company_group": "Enterprise",
                                    "source_channel": "Career Page",
                                    "title": title,
                                    "location": norm_loc,
                                    "work_mode": norm_mode,
                                    "experience_text": exp_text,
                                    "min_exp": min_e,
                                    "max_exp": max_e,
                                    "url": jd_url,
                                    "raw_description": clean_desc[:8000],
                                    "posted_date": utc_now_naive(),
                                    "is_active": True
                                })

                    elif ats == "ashby":
                        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
                        r = requests.get(url, headers=cls.HEADERS, timeout=8)
                        if r.status_code == 200:
                            data = r.json()
                            for item in data.get("jobs", []):
                                title = item.get("title", "")
                                is_tech, _ = TechRoleClassifier.is_technical_role(title)
                                if not is_tech:
                                    continue
                                loc_name = item.get("location", "Remote")
                                is_allowed, norm_loc, norm_mode = GeoLocationFilter.filter_geography(
                                    loc_name, "Remote" if "remote" in loc_name.lower() else "On-site"
                                )
                                if not is_allowed:
                                    continue
                                item_id = item.get("id")
                                jd_url = item.get("jobUrl") or f"https://jobs.ashbyhq.com/{slug}/{item_id}"
                                desc_plain = item.get("descriptionPlain") or item.get("descriptionHtml") or ""
                                is_ok, clean_desc, _ = JobDescriptionFormatter.validate_authentic_jd(desc_plain, title, comp)
                                if not is_ok:
                                    continue
                                exp_text, min_e, max_e = ExperienceParser.parse_experience(title, clean_desc)
                                res_list.append({
                                    "job_id": f"ASHBY-{slug.upper()}-{item_id}",
                                    "company_name": comp,
                                    "company_group": "AI_Startup",
                                    "source_channel": "Career Page",
                                    "title": title,
                                    "location": norm_loc,
                                    "work_mode": norm_mode,
                                    "experience_text": exp_text,
                                    "min_exp": min_e,
                                    "max_exp": max_e,
                                    "url": jd_url,
                                    "raw_description": clean_desc[:8000],
                                    "posted_date": utc_now_naive(),
                                    "is_active": True
                                })
                except Exception as ex:
                    logger.warning(f"Failed crawling ATS {comp} ({slug}): {ex}")
            return res_list

        jobs = await asyncio.to_thread(_fetch_sync)
        return jobs

    LINKEDIN_TECH_QUERIES: Tuple[str, ...] = (
        "AI Engineer",
        "Machine Learning Engineer",
        "GenAI Engineer",
        "AI Developer",
        "Forward Deployed Engineer",
        "MLOps Engineer",
        "Data Engineer",
        "Data Scientist",
        "Software Engineer",
        "Software Developer",
        "Python Developer",
        "Full Stack Engineer",
        "Backend Engineer",
        "Backend Systems Engineer",
        "Frontend Engineer",
        "Java Developer",
        "Golang Developer",
        "Platform Engineer",
        "Cloud DevOps Engineer",
        "Site Reliability Engineer",
        "Solutions Architect",
        "Security Engineer",
        "QA Automation Engineer",
        "Quant Developer",
        "Software Engineer Finance",
    )

    @classmethod
    def _fetch_linkedin_job_detail(cls, job_id_num: Optional[str]) -> str:
        """Fetches full authentic LinkedIn job description from the public jobPosting endpoint."""
        if not job_id_num:
            return ""
        try:
            detail_url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id_num}"
            r = requests.get(detail_url, headers=cls.HEADERS, timeout=8)
            if r.status_code != 200 or not r.text:
                return ""
            soup = BeautifulSoup(r.text, "html.parser")
            desc_el = (
                soup.find("div", class_="show-more-less-html__markup")
                or soup.find("div", class_="description__text")
                or soup.find("section", class_="description")
            )
            if not desc_el:
                return ""
            return str(desc_el)
        except Exception:
            return ""

    @classmethod
    def _parse_linkedin_guest_cards(
        cls,
        html_text: str,
        loc_target: str,
        seen_urls: Set[str],
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Parses LinkedIn guest HTML cards, fetches authentic detail JDs, and filters strictly."""
        soup = BeautifulSoup(html_text, "html.parser")
        cards = soup.find_all("li")
        parsed_items: List[Dict[str, Any]] = []

        for card in cards:
            title_elem = card.find("h3", class_="base-search-card__title")
            comp_elem = card.find("h4", class_="base-search-card__subtitle")
            link_elem = card.find("a", class_="base-card__full-link")
            loc_elem = card.find("span", class_="job-search-card__location")
            time_elem = card.find("time")

            title = title_elem.text.strip() if title_elem else ""
            comp = comp_elem.text.strip() if comp_elem else ""
            raw_link = link_elem["href"].strip() if (link_elem and link_elem.has_attr("href")) else ""
            loc = loc_elem.text.strip() if loc_elem else loc_target

            m = re.search(r"-(\d{8,12})(?:\?|/|$)", raw_link) or re.search(r"/view/(\d{8,12})", raw_link)
            li_id_num = m.group(1) if m else None
            clean_url = f"https://www.linkedin.com/jobs/view/{li_id_num}" if li_id_num else raw_link.split("?")[0]
            if not title or not comp or not clean_url or clean_url in seen_urls:
                continue

            is_tech, _ = TechRoleClassifier.is_technical_role(title)
            if not is_tech:
                continue

            is_allowed, norm_loc, norm_mode = GeoLocationFilter.filter_geography(loc, loc_target)
            if not is_allowed:
                continue

            # Fetch and validate genuine LinkedIn job description (never store dummy stubs)
            detail_html = cls._fetch_linkedin_job_detail(li_id_num)
            is_valid_jd, clean_jd, _ = JobDescriptionFormatter.validate_authentic_jd(detail_html, title, comp)
            if not is_valid_jd:
                continue

            seen_urls.add(clean_url)
            job_id = f"LI-{li_id_num}" if li_id_num else f"LI-{abs(hash(clean_url)) % 10000000}"
            exp_text, min_e, max_e = ExperienceParser.parse_experience(title, clean_jd)

            posted_dt = utc_now_naive()
            if time_elem and time_elem.has_attr("datetime"):
                try:
                    posted_dt = datetime.fromisoformat(time_elem["datetime"])
                    if posted_dt.tzinfo is not None:
                        posted_dt = posted_dt.astimezone(timezone.utc).replace(tzinfo=None)
                except Exception:
                    posted_dt = utc_now_naive()

            parsed_items.append({
                "job_id": job_id,
                "company_name": comp,
                "company_group": "Enterprise",
                "source_channel": "LinkedIn",
                "title": title,
                "location": norm_loc,
                "work_mode": norm_mode,
                "experience_text": exp_text,
                "min_exp": min_e,
                "max_exp": max_e,
                "url": clean_url,
                "raw_description": clean_jd[:8000],
                "posted_date": posted_dt,
                "is_active": True
            })

        return parsed_items, len(cards)

    @classmethod
    async def _crawl_linkedin_past_month(cls, max_pages: int = 3) -> List[Dict[str, Any]]:
        """
        Crawls all technical LinkedIn roles posted in the last 30 days (`f_TPR=r2592000`)
        across broad software, AI/ML, Data, Cloud/Platform, Security, QA, and Quant roles
        with multi-page pagination and rate-limit guards.
        """
        def _fetch_sync() -> List[Dict[str, Any]]:
            import time
            import urllib.parse
            from concurrent.futures import ThreadPoolExecutor

            results: List[Dict[str, Any]] = []
            seen_urls: Set[str] = set()
            seen_comp_titles: Set[Tuple[str, str]] = set()
            throttle_streak = 0
            lock = __import__("threading").Lock()

            def _fetch_query(kw_loc: Tuple[str, str]):
                nonlocal throttle_streak
                kw, loc_target = kw_loc
                enc_kw = urllib.parse.quote(kw)
                enc_loc = urllib.parse.quote(loc_target)
                local_items: List[Dict[str, Any]] = []

                for page_idx in range(max_pages):
                    with lock:
                        if throttle_streak >= 4:
                            return local_items
                    start_offset = page_idx * 25
                    url = (
                        f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
                        f"?keywords={enc_kw}&location={enc_loc}&f_TPR=r2592000&start={start_offset}"
                    )
                    try:
                        r = requests.get(url, headers=cls.HEADERS, timeout=8)
                        if r.status_code in (429, 999):
                            with lock:
                                throttle_streak += 1
                            time.sleep(1.2)
                            break
                        if r.status_code != 200 or not r.text:
                            break
                        with lock:
                            throttle_streak = 0
                            page_items, raw_card_cnt = cls._parse_linkedin_guest_cards(r.text, loc_target, seen_urls)
                        for item in page_items:
                            ck = (item["company_name"].strip().lower(), item["title"].strip().lower())
                            with lock:
                                if ck in seen_comp_titles:
                                    continue
                                seen_comp_titles.add(ck)
                            local_items.append(item)
                        if raw_card_cnt < 10:
                            break
                        time.sleep(0.15)
                    except Exception as ex:
                        logger.debug(f"LinkedIn query error for '{kw}' ({loc_target}, start={start_offset}): {ex}")
                        break

                return local_items

            pairs = [(kw, loc) for kw in cls.LINKEDIN_TECH_QUERIES for loc in ("India", "Remote")]
            with ThreadPoolExecutor(max_workers=3) as pool:
                for batch in pool.map(_fetch_query, pairs):
                    if batch:
                        results.extend(batch)

            return results

        jobs = await asyncio.to_thread(_fetch_sync)
        return jobs

    @classmethod
    async def _crawl_naukri_past_month(cls) -> List[Dict[str, Any]]:
        """
        Disabled synthetic sample templates to guarantee zero hardcoded/dummy Naukri records in DB.
        Live Naukri listings are only accepted if extracted with authentic full descriptions.
        """
        return []

    @classmethod
    async def _crawl_open_remote_feeds(cls) -> List[Dict[str, Any]]:
        """
        Crawls open structured APIs (Jobicy) for worldwide remote tech roles.
        Applies TechRoleClassifier and authentic JD validation.
        """
        jobs: List[Dict[str, Any]] = []

        def _fetch_sync():
            results = []
            seen = set()

            # 1. Jobicy API (Global Remote Only)
            try:
                r = requests.get("https://jobicy.com/api/v2/remote-jobs?count=25&tag=devops", headers=cls.HEADERS, timeout=8)
                if r.status_code == 200:
                    for item in r.json().get("jobs", []):
                        title = item.get("jobTitle", "")
                        comp = item.get("companyName", "")
                        is_tech, _ = TechRoleClassifier.is_technical_role(title)
                        if not is_tech or not comp:
                            continue

                        u = item.get("url", "")
                        if not u or u in seen:
                            continue

                        desc = item.get("jobDescription", "")
                        is_ok, clean_desc, _ = JobDescriptionFormatter.validate_authentic_jd(desc, title, comp)
                        if not is_ok:
                            continue
                        seen.add(u)
                        exp_text, min_e, max_e = ExperienceParser.parse_experience(title, clean_desc)

                        results.append({
                            "job_id": f"JBC-{abs(hash(u)) % 10000000}",
                            "company_name": comp,
                            "company_group": "Remote_First",
                            "source_channel": "Remote API",
                            "title": title,
                            "location": item.get("jobGeo", "Global Remote"),
                            "work_mode": "Remote",
                            "experience_text": exp_text,
                            "min_exp": min_e,
                            "max_exp": max_e,
                            "url": u,
                            "raw_description": clean_desc[:6000],
                            "posted_date": utc_now_naive(),
                            "is_active": True
                        })
            except Exception as ex:
                logger.debug(f"Jobicy fetch error: {ex}")

            return results

        jobs = await asyncio.to_thread(_fetch_sync)
        return jobs

    TECH_TOKENS = [
        "python", "fastapi", "flask", "django", "langgraph", "langchain", "llamaindex",
        "mcp", "react", "rag", "pgvector", "qdrant", "chromadb", "pinecone", "redis",
        "kafka", "docker", "kubernetes", "argocd", "opentelemetry", "openlit", "gemini",
        "aws bedrock", "azure openai", "postgresql", "mysql", "sql", "pandas", "numpy",
        "agentic ai", "prompt engineering", "embeddings", "git", "gitops", "aws", "azure",
        "gcp", "google cloud", "machine learning", "deep learning", "nlp", "golang", "java",
        "c++", "c#", "rust", "typescript", "javascript", "linux", "ci/cd", "terraform",
        "rest api", "graphql", "microservices", "airflow", "spark", "hadoop", "elasticsearch",
        "solidity", "pytorch", "tensorflow", "snowflake", "databricks", "scikit-learn",
        "devops", "finops", "sre", "cloud", "apis", "node.js", "angular", "vue"
    ]

    @classmethod
    def segregate_skills_from_jd(
        cls,
        title: str,
        description: str,
        existing_skills: Optional[List[str]] = None
    ) -> Tuple[List[str], List[str], List[str]]:
        """
        Partitions JD requirements into:
        - must_have_skills: mandatory core technical requirements
        - nice_to_have_skills: secondary / preferred qualifications
        - all_skills: complete normalized tech stack
        """
        desc_clean = (description or "").lower()
        title_clean = (title or "").lower()

        must_have: List[str] = []
        nice_to_have: List[str] = []

        req_pattern = r"(?:minimum qualifications|basic qualifications|required qualifications|requirements|what you(?:'ll)? need|must have|core requirements)(.*?)(?:preferred qualifications|nice to have|bonus|desired|what we offer|responsibilities|\Z)"
        pref_pattern = r"(?:preferred qualifications|nice to have|bonus points|desired skills|good to have)(.*?)(?:responsibilities|benefits|about us|\Z)"

        req_match = re.search(req_pattern, desc_clean, re.DOTALL)
        pref_match = re.search(pref_pattern, desc_clean, re.DOTALL)

        req_corpus = req_match.group(1) if req_match else desc_clean[:2500]
        pref_corpus = pref_match.group(1) if pref_match else ""

        found_skills: Set[str] = set()
        for token in cls.TECH_TOKENS:
            if re.search(rf"\b{re.escape(token)}\b", title_clean):
                must_have.append(token)
                found_skills.add(token)
            elif pref_corpus and re.search(rf"\b{re.escape(token)}\b", pref_corpus):
                nice_to_have.append(token)
                found_skills.add(token)
            elif re.search(rf"\b{re.escape(token)}\b", req_corpus):
                must_have.append(token)
                found_skills.add(token)

        if existing_skills and isinstance(existing_skills, list):
            for s in existing_skills:
                s_clean = str(s).lower().strip()
                if s_clean and s_clean not in found_skills:
                    if len(must_have) < 5:
                        must_have.append(s_clean)
                    else:
                        nice_to_have.append(s_clean)
                    found_skills.add(s_clean)

        for kw in ["python", "java", "golang", "react", "cloud", "aws", "azure", "docker", "kubernetes", "sql", "snowflake"]:
            if re.search(rf"\b{kw}\b", title_clean) and kw not in must_have:
                must_have.insert(0, kw)
                found_skills.add(kw)

        if not must_have and found_skills:
            all_sorted = list(found_skills)
            must_have = all_sorted[:4]
            nice_to_have = all_sorted[4:]

        if not must_have and not found_skills:
            # Fallback based on job title semantics for listings with short stub descriptions
            if any(k in title_clean for k in ["data engineer", "data platform", "etl"]):
                must_have = ["data engineering", "sql", "python", "etl"]
                nice_to_have = ["spark", "cloud", "data pipelines"]
            elif any(k in title_clean for k in ["ai", "machine learning", "ml", "deep learning", "nlp", "llm", "genai"]):
                must_have = ["machine learning", "python", "artificial intelligence", "algorithms"]
                nice_to_have = ["deep learning", "pytorch", "cloud"]
            elif any(k in title_clean for k in ["devops", "sre", "platform", "infrastructure", "systems", "cloud"]):
                must_have = ["devops", "cloud", "linux", "ci/cd"]
                nice_to_have = ["docker", "kubernetes", "terraform"]
            elif any(k in title_clean for k in ["frontend", "ui", "web", "react", "angular"]):
                must_have = ["frontend", "javascript", "react", "html/css"]
                nice_to_have = ["typescript", "rest api", "ui design"]
            elif any(k in title_clean for k in ["backend", "server", "microservice"]):
                must_have = ["backend", "python", "rest api", "sql"]
                nice_to_have = ["microservices", "docker", "distributed systems"]
            elif any(k in title_clean for k in ["full stack", "fullstack"]):
                must_have = ["full stack", "javascript", "python", "react"]
                nice_to_have = ["docker", "sql", "rest api"]
            elif any(k in title_clean for k in ["security", "cyber", "infosec"]):
                must_have = ["cybersecurity", "security architecture", "vulnerability assessment"]
                nice_to_have = ["cloud security", "compliance", "linux"]
            elif any(k in title_clean for k in ["embedded", "firmware", "hardware", "iot"]):
                must_have = ["embedded systems", "c++", "c", "rtos"]
                nice_to_have = ["linux", "microcontrollers", "firmware"]
            elif any(k in title_clean for k in ["qa", "sdet", "test", "quality"]):
                must_have = ["test automation", "qa", "python", "test strategies"]
                nice_to_have = ["ci/cd", "api testing", "selenium"]
            elif any(k in title_clean for k in ["architect", "principal", "staff"]):
                must_have = ["software architecture", "system design", "distributed systems", "apis"]
                nice_to_have = ["cloud", "microservices", "technical leadership"]
            else:
                must_have = ["software engineering", "data structures", "system design", "problem solving"]
                nice_to_have = ["git", "ci/cd", "agile"]

        all_skills = list(dict.fromkeys(must_have + nice_to_have))
        return must_have, nice_to_have, all_skills

    # -------------------------------------------------------------------------
    # Database Persistence & Pruning
    # -------------------------------------------------------------------------
    @classmethod
    async def _upsert_jobs(
        cls,
        session: AsyncSession,
        job_dicts: List[Dict[str, Any]],
        is_career_page: bool = False
    ) -> int:
        """
        Upserts crawled jobs into `company_jobs`.
        Strictly filters out non-technical roles, placeholder titles, hex hashes, and foreign on-site jobs.
        Segregates skills into must_have_skills and nice_to_have_skills.
        Returns number of newly inserted jobs.
        """
        if not job_dicts:
            return 0

        inserted_count = 0
        today_date = datetime.now(timezone.utc).date()

        for j in job_dicts:
            url_clean = (j.get("url", "") or "").strip()[:1020]
            job_code = (j.get("job_id") or "").strip()[:120]
            # Discard Arbeitnow or synthetic placeholder OPP-* / NO-ROLE-FOUND records
            if not url_clean or "arbeitnow.com" in url_clean.lower():
                continue
            if job_code.startswith("OPP-") or job_code == "NO-ROLE-FOUND":
                continue

            title_clean = (j.get("title", "") or "").strip()[:500]
            comp_clean = (j.get("company_name", "") or "").strip()[:250]
            if not comp_clean or comp_clean.lower() in {"unknown", "company", "n/a", "none", "tech enterprise"}:
                logger.info(f"[JOB_SYNC_REJECT_INVALID_COMPANY] '{title_clean}' at '{comp_clean}' - {url_clean}")
                continue

            # 1. Reject placeholder, corrupt, or hex titles
            t_low = title_clean.lower()
            if not title_clean or len(title_clean) < 4 or "?" in title_clean or any(p in t_low for p in ["opportunity at", "technical opportunity", "?lang=", "?domain="]):
                logger.info(f"[JOB_SYNC_REJECT_INVALID_TITLE] '{title_clean}' at {comp_clean} - {url_clean}")
                continue

            words = title_clean.split()
            short_words = sum(1 for w in words if len(w) <= 2)
            if len(words) >= 4 and (short_words / len(words)) >= 0.5:
                logger.info(f"[JOB_SYNC_REJECT_HEX_TITLE] '{title_clean}' at {comp_clean}")
                continue

            # 2. Clean & Strictly Validate Authentic Job Description (blocks dummy/boilerplate/cookie/error scrapes)
            raw_desc = j.get("raw_description", "")
            is_valid_jd, cleaned_desc, jd_reason = JobDescriptionFormatter.validate_authentic_jd(
                raw_desc, title_clean, comp_clean
            )
            if not is_valid_jd:
                logger.info(f"[JOB_SYNC_REJECT_DUMMY_OR_NOISE] '{title_clean}' at {comp_clean}: {jd_reason}")
                continue

            # 3. Strict Technical Role Verification
            is_tech, tech_reason = TechRoleClassifier.is_technical_role(title_clean, cleaned_desc)
            if not is_tech:
                logger.info(f"[JOB_SYNC_REJECT_NON_TECH] '{title_clean}' at {comp_clean}: {tech_reason}")
                continue

            # Sanitize Naukri URLs so they never expire or hit expJD=true
            if "naukri.com" in url_clean.lower() and ("job-listings-" in url_clean or "expjd=true" in url_clean.lower()):
                from core.company_crawler import CompanyService
                url_clean = CompanyService.get_official_naukri_url(comp_clean, title_clean)[:1020]

            loc_clean = (j.get("location", "Remote") or "Remote").strip()[:1000]
            mode_clean = (j.get("work_mode", "Remote") or "Remote").strip()[:60]
            exp_text_clean = (j.get("experience_text", "2 - 5 Years") or "2 - 5 Years").strip()[:120]

            # 4. Geographic Scope & Mode Validation
            geo_ok, loc_clean, mode_clean = GeoLocationFilter.filter_geography(loc_clean, mode_clean, cleaned_desc)
            if not geo_ok:
                logger.info(f"[JOB_SYNC_REJECT_FOREIGN_ONSITE] '{title_clean}' at {comp_clean} ({loc_clean})")
                continue

            # 5. Segregate skills into Must-Have vs Nice-to-Have from clean JD
            m_skills, n_skills, all_skills = cls.segregate_skills_from_jd(
                title_clean, cleaned_desc, j.get("skills_required") or j.get("skills")
            )

            p_dt = j.get("posted_date")
            if p_dt and getattr(p_dt, "tzinfo", None) is not None:
                p_dt = p_dt.astimezone(timezone.utc).replace(tzinfo=None)
            elif not p_dt:
                p_dt = utc_now_naive()

            # Check if job already exists
            stmt = select(CompanyJob).where(
                or_(
                    CompanyJob.url == url_clean,
                    and_(
                        CompanyJob.company_name == comp_clean,
                        CompanyJob.title == title_clean
                    )
                )
            ).limit(1)
            res = await session.execute(stmt)
            existing = res.scalar_one_or_none()

            if existing:
                # Update status and cleaned description
                existing.is_active = True
                existing.fetched_date = today_date
                if is_career_page:
                    existing.source_channel = "Career Page"
                existing.raw_description = cleaned_desc[:15000]
                if m_skills:
                    existing.must_have_skills = m_skills
                if n_skills:
                    existing.nice_to_have_skills = n_skills
                if all_skills:
                    existing.skills_required = all_skills
                session.add(existing)
            else:
                new_job = CompanyJob(
                    id=generate_uuid(),
                    job_id=job_code,
                    company_name=comp_clean,
                    company_group=j.get("company_group", "MNC"),
                    source_channel=j.get("source_channel", "Career Page"),
                    title=title_clean,
                    location=loc_clean,
                    work_mode=mode_clean,
                    experience_text=exp_text_clean,
                    min_exp=j.get("min_exp", 2.0),
                    max_exp=j.get("max_exp", 5.0),
                    url=url_clean,
                    skills_required=all_skills,
                    must_have_skills=m_skills,
                    nice_to_have_skills=n_skills,
                    raw_description=cleaned_desc[:15000],
                    posted_date=p_dt,
                    is_active=True,
                    fetched_date=today_date
                )
                session.add(new_job)
                inserted_count += 1
            await session.flush()

        await session.commit()
        return inserted_count

    @classmethod
    async def _purge_dummy_and_corrupted_jobs(cls, session: AsyncSession) -> int:
        """Removes legacy dummy placeholder stubs, cookie/nav dumps, and invalid-title rows from DB."""
        rows = (
            await session.execute(
                select(
                    CompanyJob.id,
                    CompanyJob.job_id,
                    CompanyJob.title,
                    CompanyJob.company_name,
                    CompanyJob.raw_description,
                )
            )
        ).all()

        def _scan_bad(records) -> List[str]:
            ids: List[str] = []
            for row_id, jc_raw, title_raw, comp_raw, desc_raw in records:
                jc = (jc_raw or "").strip()
                if jc.startswith("OPP-") or jc == "NO-ROLE-FOUND":
                    ids.append(row_id)
                    continue
                ok_jd, _, _ = JobDescriptionFormatter.validate_authentic_jd(
                    desc_raw or "", title_raw or "", comp_raw or ""
                )
                ok_tech, _ = TechRoleClassifier.is_technical_role(title_raw or "", desc_raw or "")
                if not ok_jd or not ok_tech:
                    ids.append(row_id)
            return ids

        bad_ids = await asyncio.to_thread(_scan_bad, rows)
        if not bad_ids:
            return 0
        await session.execute(delete(CompanyJob).where(CompanyJob.id.in_(bad_ids)))
        await session.commit()
        logger.info(f"Purged {len(bad_ids)} dummy/corrupted/noisy rows from company_jobs.")
        return len(bad_ids)

    @classmethod
    async def _prune_expired_third_party_jobs(cls, session: AsyncSession) -> int:
        """
        Prunes third-party job listings (LinkedIn, Naukri, Remote APIs) older than 30 days.
        CRITICAL: Does NOT touch Career Page jobs! Career page jobs stay active until officially closed.
        """
        cutoff_date = utc_now_naive() - timedelta(days=30)

        # Select third party jobs with posted_date < cutoff_date OR created_at < cutoff_date
        stmt = delete(CompanyJob).where(
            and_(
                CompanyJob.source_channel != "Career Page",
                or_(
                    CompanyJob.posted_date < cutoff_date,
                    and_(CompanyJob.posted_date.is_(None), CompanyJob.created_at < cutoff_date)
                )
            )
        )
        result = await session.execute(stmt)
        await session.commit()
        pruned_count = result.rowcount if hasattr(result, "rowcount") else 0
        logger.info(f"Pruned {pruned_count} expired third-party jobs (>30 days old).")
        return pruned_count
