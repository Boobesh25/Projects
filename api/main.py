"""
FastAPI Backend Application
===========================
Provides REST endpoints for:
1. Google OAuth & Session Management
2. User API Key Configuration
3. Base Document Upload & YAML Profile Compiler
4. Daily Company Ingestion (MNCs, AI Startups, Remote-First) - 100+ Companies
5. Live Profile-to-JD Match Analyser (including companies with 0 openings)
"""

import os
import sys
import uuid
import asyncio
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from typing import List, Optional, Dict, Any, Tuple

# Ensure project root and core directories are on sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_root_dir = os.path.dirname(_current_dir)
if _root_dir not in sys.path:
    sys.path.insert(0, _root_dir)
_core_dir = os.path.join(_root_dir, "core")
if _core_dir not in sys.path:
    sys.path.insert(0, _core_dir)

from fastapi import FastAPI, UploadFile, File, Form, Depends, HTTPException, Query, Header, Request, status
from fastapi.responses import StreamingResponse, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete, func

try:
    from core.db_models import User, CandidateProfile, CompanyJob, AnalysisJobResult, SyncJobState, utc_now_naive
    from core.db_engine import init_db, get_db_session, get_session_factory
    from core.auth_service import create_access_token, verify_google_id_token, get_current_user_payload, verify_access_token, security
    from core.cv_analyzer import DocumentProfileAnalyzer
    from core.company_crawler import CompanyService
    from core.job_sync_service import JobSyncEngine, SyncAlreadyRunningError
except ImportError:
    from db_models import User, CandidateProfile, CompanyJob, AnalysisJobResult, SyncJobState, utc_now_naive
    from db_engine import init_db, get_db_session, get_session_factory
    from auth_service import create_access_token, verify_google_id_token, get_current_user_payload, verify_access_token, security
    from cv_analyzer import DocumentProfileAnalyzer
    from company_crawler import CompanyService
    from job_sync_service import JobSyncEngine, SyncAlreadyRunningError

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield

app = FastAPI(
    title="JobRadar Platform API - Career Intelligence & Matcher",
    version="1.0.0",
    lifespan=lifespan
)

@app.get("/health")
@app.get("/api/health")
async def health_check():
    """Healthcheck endpoint for Docker containers and cloud probes."""
    return {
        "status": "healthy",
        "service": "JobRadar API",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=4)


def _serialize_fast_json(payload: Dict[str, Any], use_gzip: bool) -> Tuple[bytes, bool]:
    import json
    import gzip
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")
    if use_gzip and len(raw) >= 1024:
        return gzip.compress(raw, compresslevel=3), True
    return raw, False


async def _fast_json_response(payload: Dict[str, Any], request: Optional[Request] = None) -> Response:
    """Offloads JSON encoding + gzip compression off the event loop and skips recursive jsonable_encoder."""
    ae = (request.headers.get("accept-encoding", "") if request else "").lower()
    use_gzip = "gzip" in ae
    body_bytes, compressed = await asyncio.to_thread(_serialize_fast_json, payload, use_gzip)
    headers = {"Content-Encoding": "gzip"} if compressed else {}
    return Response(content=body_bytes, media_type="application/json", headers=headers)

# -----------------------------------------------------------------------------
# Request & Response Schemas
# -----------------------------------------------------------------------------
class GoogleAuthRequest(BaseModel):
    id_token: str

class DevLoginRequest(BaseModel):
    email: str
    name: Optional[str] = None

class AddUserRequest(BaseModel):
    email: str
    name: Optional[str] = "Authorized Candidate"

class AuthResponse(BaseModel):
    user_id: str
    email: str
    display_name: str
    avatar_url: Optional[str] = None
    token: str
    is_onboarded: bool

class ApiKeyRequest(BaseModel):
    api_key: str
    llm_endpoint: Optional[str] = "https://generativelanguage.googleapis.com/v1beta/openai/"
    provider: Optional[str] = "gemini"

class SaveProfileRequest(BaseModel):
    profile_yaml: str
    candidate_name: str
    professional_title: str
    experience_years: float = 3.0
    verified_skills: List[str]
    api_key: Optional[str] = None
    source_filename: Optional[str] = None

class RunAnalysisRequest(BaseModel):
    selected_companies: Optional[List[str]] = None
    selected_group: Optional[str] = "All"
    selected_channel: Optional[str] = "All"
    force: bool = False

class AddCompanyRequest(BaseModel):
    company_name: str
    company_group: Optional[str] = "MNC"
    career_url: Optional[str] = None

# -----------------------------------------------------------------------------
# Auth Endpoints
# -----------------------------------------------------------------------------
@app.post("/api/auth/google", response_model=AuthResponse)
async def google_login(req: GoogleAuthRequest, session: AsyncSession = Depends(get_db_session)):
    """Verifies Google ID token and returns session token."""
    g_info = await verify_google_id_token(req.id_token)
    email = g_info["email"]
    name = g_info["name"]

    stmt = select(User).where(User.email == email)
    res = await session.execute(stmt)
    user = res.scalar_one_or_none()

    if not user:
        user = User(
            id=g_info["google_id"],
            email=email,
            display_name=name,
            avatar_url=g_info.get("picture"),
            auth_provider="google"
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    p_stmt = select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    p_res = await session.execute(p_stmt)
    has_profile = p_res.scalar_one_or_none() is not None

    token = create_access_token(user.id, user.email, user.display_name)
    return AuthResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        token=token,
        is_onboarded=has_profile
    )

@app.post("/api/auth/dev-login", response_model=AuthResponse)
async def dev_login(req: DevLoginRequest, session: AsyncSession = Depends(get_db_session)):
    """
    Login endpoint: Strictly requires email to exist in PostgreSQL database.
    No self-registration. Only boobesh2509@gmail.com can authorize additional emails.
    """
    clean_email = (req.email or "").strip().lower()
    if not clean_email:
        raise HTTPException(status_code=400, detail="Please enter an email address.")

    stmt = select(User).where(func.lower(User.email) == clean_email)
    res = await session.execute(stmt)
    user = res.scalar_one_or_none()

    if not user:
        # Superadmin bootstrap if database was just initialized
        if clean_email == "boobesh2509@gmail.com":
            user = User(
                email="boobesh2509@gmail.com",
                display_name=req.name or "Boobesh S",
                auth_provider="superadmin"
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
        else:
            raise HTTPException(
                status_code=403,
                detail="Access Denied: Account is not authorized. Please contact your system administrator for access."
            )

    p_stmt = select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    p_res = await session.execute(p_stmt)
    has_profile = p_res.scalar_one_or_none() is not None

    token = create_access_token(user.id, user.email, user.display_name)
    return AuthResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        token=token,
        is_onboarded=has_profile
    )


@app.get("/api/auth/session", response_model=AuthResponse)
async def get_auth_session(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session: AsyncSession = Depends(get_db_session)
):
    """Restores active user session from a valid Bearer JWT without requiring re-login."""
    token_str = credentials.credentials
    payload = verify_access_token(token_str)
    user_id = payload.get("sub")
    user = await session.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=401, detail="User session no longer active.")
    has_profile = (await session.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))) is not None
    return AuthResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        token=token_str,
        is_onboarded=has_profile
    )

# -----------------------------------------------------------------------------
# Admin & User Access Control Endpoints (boobesh2509@gmail.com only)
# -----------------------------------------------------------------------------
@app.get("/api/admin/users")
async def list_authorized_users(
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Only boobesh2509@gmail.com can list all authorized users."""
    caller_email = (user_payload.get("email") or "").strip().lower()
    if caller_email != "boobesh2509@gmail.com":
        raise HTTPException(status_code=403, detail="Forbidden: Administrative privileges required.")

    stmt = select(User).order_by(User.created_at.asc())
    res = await session.execute(stmt)
    users = res.scalars().all()

    return [
        {
            "id": u.id,
            "email": u.email,
            "display_name": u.display_name,
            "auth_provider": u.auth_provider,
            "is_superadmin": (u.email.lower() == "boobesh2509@gmail.com"),
            "created_at": str(u.created_at) if u.created_at else "N/A"
        }
        for u in users
    ]

@app.post("/api/admin/users")
async def add_authorized_user(
    req: AddUserRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Only boobesh2509@gmail.com can authorize new users."""
    caller_email = (user_payload.get("email") or "").strip().lower()
    if caller_email != "boobesh2509@gmail.com":
        raise HTTPException(status_code=403, detail="Forbidden: Administrative privileges required.")

    new_email = (req.email or "").strip().lower()
    if not new_email or "@" not in new_email:
        raise HTTPException(status_code=400, detail="Please provide a valid email address.")

    stmt = select(User).where(func.lower(User.email) == new_email)
    existing = (await session.execute(stmt)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail=f"User '{new_email}' is already authorized in PostgreSQL database.")

    new_user = User(
        email=new_email,
        display_name=req.name or new_email.split("@")[0].title(),
        auth_provider="authorized_by_boobesh"
    )
    session.add(new_user)
    await session.commit()
    await session.refresh(new_user)

    return {"message": f"User '{new_email}' has been successfully authorized.", "email": new_email}

@app.delete("/api/admin/users/{target_email}")
async def revoke_authorized_user(
    target_email: str,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Only boobesh2509@gmail.com can revoke user access."""
    caller_email = (user_payload.get("email") or "").strip().lower()
    if caller_email != "boobesh2509@gmail.com":
        raise HTTPException(status_code=403, detail="Forbidden: Administrative privileges required.")

    clean_target = (target_email or "").strip().lower()
    if clean_target == "boobesh2509@gmail.com":
        raise HTTPException(status_code=400, detail="Cannot revoke superadmin account.")

    stmt = select(User).where(func.lower(User.email) == clean_target)
    user = (await session.execute(stmt)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    await session.delete(user)
    await session.commit()

    return {"message": f"Access revoked for '{clean_target}'."}

# -----------------------------------------------------------------------------
# Onboarding & Profile Endpoints
# -----------------------------------------------------------------------------
def _mask_secret_key(raw_key: Optional[str]) -> str:
    """Returns a strict masked key preview without exposing raw credentials."""
    clean = (raw_key or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "••••••••"
    return f"{clean[:4]}••••••••{clean[-4:]}"


def _resolve_provider_label(raw_key: Optional[str], endpoint: Optional[str]) -> str:
    clean_k = (raw_key or "").strip()
    ep_low = (endpoint or "").lower()
    if not clean_k:
        return "Built-in Deterministic Engine"
    if clean_k.startswith("gsk_") or "groq" in ep_low:
        return "Groq"
    return "Google Gemini"


@app.get("/api/user/api-key")
async def get_user_api_key_status(
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Returns whether user has an API key saved, the active provider, and a masked preview."""
    user_id = user_payload["sub"]
    user = await session.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    raw_k = (user.api_key or "").strip()
    return {
        "has_api_key": bool(raw_k),
        "provider": _resolve_provider_label(raw_k, user.llm_endpoint),
        "masked_api_key": _mask_secret_key(raw_k),
        "llm_endpoint": user.llm_endpoint or "https://generativelanguage.googleapis.com/v1beta/openai/",
    }


@app.delete("/api/user/api-key")
async def clear_user_api_key(
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Clears stored external API key so user falls back to built-in engine."""
    user_id = user_payload["sub"]
    user = await session.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.api_key = None
    await session.commit()
    return {"message": "Saved API key cleared.", "has_api_key": False}


@app.post("/api/user/api-key")
async def set_user_api_key(
    req: ApiKeyRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Save Gemini / LLM API Key."""
    user_id = user_payload["sub"]
    stmt = select(User).where(User.id == user_id)
    res = await session.execute(stmt)
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.api_key = req.api_key
    user.llm_endpoint = req.llm_endpoint
    await session.commit()
    return {"message": "API key successfully configured."}

@app.post("/api/profile/upload")
async def upload_and_analyze_document(
    file: UploadFile = File(...),
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Upload base CV/doc -> parse text -> generate candidate YAML profile."""
    content = await file.read()
    raw_text = DocumentProfileAnalyzer.extract_text(content, file.filename)
    if not raw_text.strip():
        raise HTTPException(status_code=400, detail="Could not extract text from document.")

    user_id = user_payload["sub"]
    stmt = select(User).where(User.id == user_id)
    res = await session.execute(stmt)
    user = res.scalar_one_or_none()
    api_key = user.api_key if user else None

    yaml_str, skills, profile_dict = DocumentProfileAnalyzer.generate_yaml_profile(
        raw_text=raw_text,
        user_name=user_payload.get("name", "Candidate"),
        api_key=api_key
    )

    candidate_meta = profile_dict.get("candidate", {})
    return {
        "filename": file.filename,
        "candidate_name": candidate_meta.get("name", user_payload.get("name", "Candidate")),
        "professional_title": candidate_meta.get("professional_title", "Software Engineer"),
        "experience_years": float(candidate_meta.get("experience_years", 3.0)),
        "verified_skills": skills,
        "profile_yaml": yaml_str
    }

@app.post("/api/user/validate-key")
async def validate_api_key(req: ApiKeyRequest):
    """Validates an API key live against Google AI Studio or Groq."""
    from core.ai_role_generator import AIRoleGenerator
    prov = getattr(req, "provider", None) or ("groq" if (req.api_key or "").startswith("gsk_") or "groq" in (req.llm_endpoint or "").lower() else "gemini")
    is_valid, msg = AIRoleGenerator.validate_llm_key(prov, req.api_key)
    return {"valid": is_valid, "message": msg}

@app.get("/api/profile/ai-roles")
async def get_ai_roles(
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Infers direct roles and cross-domain roles using candidate's verified profile and user's isolated API key."""
    user_id = user_payload["sub"]
    cand = await session.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate profile not found.")
    user = await session.scalar(select(User).where(User.id == user_id))
    user_key = user.api_key if user else None
    user_endpoint = user.llm_endpoint if user else None
    provider = "groq" if (user_key and user_key.startswith("gsk_")) or (user_endpoint and "groq" in (user_endpoint or "").lower()) else "gemini"

    import yaml
    from core.ai_role_generator import AIRoleGenerator
    p_dict = yaml.safe_load(cand.profile_yaml) or {}
    p_dict["verified_skills"] = cand.verified_skills or []
    roles_info = AIRoleGenerator.generate_roles(p_dict, api_key=user_key, provider=provider, endpoint=user_endpoint)
    return roles_info

@app.post("/api/profile/save")
async def save_profile(
    req: SaveProfileRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Confirm and onboard candidate profile into PostgreSQL."""
    user_id = user_payload["sub"]

    # Persist user's personal API key if provided
    if req.api_key and req.api_key.strip():
        stmt_u = select(User).where(User.id == user_id)
        res_u = await session.execute(stmt_u)
        user = res_u.scalar_one_or_none()
        if user:
            user.api_key = req.api_key.strip()

    stmt = select(CandidateProfile).where(CandidateProfile.user_id == user_id)
    res = await session.execute(stmt)
    profile = res.scalar_one_or_none()

    if not profile:
        profile = CandidateProfile(
            user_id=user_id,
            candidate_name=req.candidate_name,
            professional_title=req.professional_title,
            experience_years=req.experience_years,
            verified_skills=req.verified_skills,
            profile_yaml=req.profile_yaml,
            source_filename=req.source_filename or "Uploaded Profile Document"
        )
        session.add(profile)
    else:
        profile.candidate_name = req.candidate_name
        profile.professional_title = req.professional_title
        profile.experience_years = req.experience_years
        profile.verified_skills = req.verified_skills
        profile.profile_yaml = req.profile_yaml
        if req.source_filename:
            profile.source_filename = req.source_filename

    await session.execute(delete(AnalysisJobResult).where(AnalysisJobResult.user_id == user_id))
    await session.commit()
    _invalidate_user_eval_cache(user_id)
    return {"message": "User onboarded successfully!", "is_onboarded": True}

@app.post("/api/profile/reset")
async def reset_profile(
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Deletes existing candidate profile so the user can start onboarding fresh."""
    user_id = user_payload["sub"]
    stmt = delete(CandidateProfile).where(CandidateProfile.user_id == user_id)
    await session.execute(stmt)
    await session.execute(delete(AnalysisJobResult).where(AnalysisJobResult.user_id == user_id))
    await session.commit()
    _invalidate_user_eval_cache(user_id)
    return {"message": "Profile reset. Ready for fresh onboarding.", "is_onboarded": False}

@app.get("/api/profile")
async def get_my_profile(
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Retrieve candidate's active profile."""
    user_id = user_payload["sub"]
    stmt = select(CandidateProfile).where(CandidateProfile.user_id == user_id)
    res = await session.execute(stmt)
    profile = res.scalar_one_or_none()
    if not profile:
        raise HTTPException(status_code=404, detail="No profile found. Complete onboarding first.")

    user = await session.scalar(select(User).where(User.id == user_id))
    computed_exp = profile.experience_years
    try:
        import yaml
        from core.profile_optimizer import get_candidate_base_markdown
        base_md = get_candidate_base_markdown(user.email if user else "", profile.profile_yaml)
        prof_dict = yaml.safe_load(profile.profile_yaml) or {}
        exp_calc = DocumentProfileAnalyzer.resolve_authentic_experience_years(base_md, prof_dict)
        if exp_calc is not None:
            computed_exp = exp_calc
    except Exception:
        pass

    return {
        "candidate_name": profile.candidate_name,
        "professional_title": profile.professional_title,
        "experience_years": computed_exp,
        "verified_skills": profile.verified_skills,
        "profile_yaml": profile.profile_yaml,
        "source_filename": profile.source_filename or "Onboarded Profile Document",
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None
    }

# -----------------------------------------------------------------------------
# Daily Company Feeds & Analysis Endpoints
# -----------------------------------------------------------------------------
@app.get("/api/companies")
async def get_daily_companies(
    request: Request,
    count: int = Query(5000, ge=10, le=50000),
    refresh: bool = Query(False),
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Loads daily companies into memory/DB when user logs in with zero artificial limits."""
    user_id = user_payload.get("user_id") or user_payload.get("sub")
    cand = await session.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    cand_domain = "Cloud & DevOps"
    if cand:
        from analyzer.matcher import JobMatcher
        cand_domain = JobMatcher.detect_role_domain(cand.professional_title, " ".join(cand.verified_skills))

    jobs = await CompanyService.sync_daily_jobs(
        session,
        target_count=count,
        force_refresh=refresh,
        candidate_domain=cand_domain,
        include_description=False
    )
    groups = sorted(list(set(j.company_group for j in jobs)))
    companies = sorted(list(set(j.company_name for j in jobs)))

    return await _fast_json_response({
        "total_jobs": len(jobs),
        "available_groups": ["All"] + groups,
        "available_companies": companies,
        "available_channels": ["All", "Career Page", "LinkedIn", "Naukri"],
        "jobs": [
            {
                "id": j.id,
                "job_id": j.job_id,
                "company_name": j.company_name,
                "company_group": j.company_group,
                "source_channel": getattr(j, "source_channel", "Career Page") or CompanyService.get_channel_from_url(j.url),
                "title": j.title,
                "location": j.location,
                "work_mode": j.work_mode,
                "experience_text": j.experience_text,
                "url": j.url,
                "job_apply_url": j.url,
                "skills_required": j.skills_required
            }
            for j in jobs
        ]
    }, request)

@app.post("/api/companies/add")
async def add_custom_company(
    req: AddCompanyRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Allows dynamically registering ANY company to database without limits."""
    name_clean = req.company_name.strip()
    if not name_clean:
        raise HTTPException(status_code=400, detail="Company name cannot be empty.")

    stmt = select(CompanyJob).where(func.lower(CompanyJob.company_name) == name_clean.lower())
    res = await session.execute(stmt)
    existing = res.scalars().first()
    if existing:
        return {
            "status": "already_exists",
            "message": f"'{existing.company_name}' is already monitored in database.",
            "company_name": existing.company_name,
            "url": existing.url
        }

    career_url = req.career_url.strip() if req.career_url else CompanyService.get_official_career_url(name_clean)
    today = datetime.now(timezone.utc).date()

    new_job = CompanyJob(
        job_id="NO-ROLE-FOUND",
        company_name=name_clean,
        company_group=req.company_group or "MNC",
        source_channel="Career Page",
        title=f"Openings at {name_clean}",
        location="India / Global",
        work_mode="Unspecified",
        experience_text="N/A",
        min_exp=0.0,
        max_exp=0.0,
        url=career_url,
        skills_required=[],
        raw_description=f"Monitored across Career Page, LinkedIn & Naukri for active requisitions at {name_clean}.",
        fetched_date=today
    )
    session.add(new_job)
    await session.commit()
    await session.refresh(new_job)

    return {
        "status": "created",
        "message": f"Successfully registered '{name_clean}' to database.",
        "company_name": new_job.company_name,
        "url": new_job.url,
        "id": new_job.id
    }

_BACKGROUND_ANALYSIS_STATE: Dict[str, Dict[str, Any]] = {}
_BACKGROUND_ANALYSIS_TASKS: Dict[str, asyncio.Task] = {}
_USER_EVAL_META_CACHE: Dict[str, Dict[str, Any]] = {}


def _eval_cache_path(user_id: str) -> str:
    """Returns a persistent per-user cache file path isolated by DB backend."""
    import hashlib
    safe_uid = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in str(user_id))
    db_tag = hashlib.sha1(os.getenv("DATABASE_URL", "default").encode("utf-8")).hexdigest()[:8]
    cache_dir = os.path.join(_root_dir, "data", "analysis_cache")
    os.makedirs(cache_dir, exist_ok=True)
    return os.path.join(cache_dir, f"{safe_uid}_{db_tag}.json")


EVAL_CACHE_SCHEMA_VERSION = "v4_compact_gz"


def _eval_cache_gz_path(user_id: str) -> str:
    return _eval_cache_path(user_id) + ".gz"


def _eval_meta_path(user_id: str) -> str:
    base = _eval_cache_path(user_id)
    return base[:-5] + ".meta.json" if base.endswith(".json") else base + ".meta.json"


def _write_bytes_atomic(path: str, raw: bytes):
    import tempfile
    parent_dir = os.path.dirname(path)
    os.makedirs(parent_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp_cache_", dir=parent_dir)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        os.replace(tmp_path, path)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        raise


def _extract_meta_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "cache_version": data.get("cache_version"),
        "evaluated_at": data.get("evaluated_at"),
        "evaluated_date": data.get("evaluated_date"),
        "evaluated_db_job_ids": data.get("evaluated_db_job_ids") or [],
        "active_jobs_at_eval": data.get("active_jobs_at_eval", 0),
        "summary_counts": data.get("summary_counts") or {},
    }


def _rebuild_buckets_from_all_results(res_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Rebuilds exact/action/cross/divergent bucket lists by reference from all_results."""
    all_res = res_dict.get("all_results") or []
    if (
        res_dict.get("exact_matches") is not None
        and res_dict.get("action_needed") is not None
        and res_dict.get("cross_domain") is not None
        and res_dict.get("divergent") is not None
    ):
        return res_dict
    exact_matches, action_needed, cross_domain, divergent, no_openings = [], [], [], [], []
    for it in all_res:
        cat = it.get("match_category", "")
        score = float(it.get("ats_score") or it.get("match_score") or 0)
        if it.get("is_cross_domain") or cat == "Cross-Domain Opportunity":
            cross_domain.append(it)
        elif cat == "Exact Match" or score >= 75.0:
            exact_matches.append(it)
        elif cat == "Action Needed" or score >= 60.0:
            action_needed.append(it)
        else:
            divergent.append(it)
    return {
        "total_analyzed": res_dict.get("total_analyzed", len(all_res)),
        "exact_matches_count": res_dict.get("exact_matches_count", len(exact_matches)),
        "action_needed_count": res_dict.get("action_needed_count", len(action_needed)),
        "cross_domain_count": res_dict.get("cross_domain_count", len(cross_domain)),
        "divergent_count": res_dict.get("divergent_count", len(divergent)),
        "no_openings_count": res_dict.get("no_openings_count", len(no_openings)),
        "exact_matches": exact_matches,
        "action_needed": action_needed,
        "cross_domain": cross_domain,
        "divergent": divergent,
        "no_openings": res_dict.get("no_openings") or no_openings,
        "all_results": all_res,
    }


def _extract_eval_meta_prefix(path: str) -> Optional[Dict[str, Any]]:
    """Fast header-only extraction for large legacy JSON cache files without loading results."""
    import json
    if not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            head = f.read(524288)
        marker = b'"results"'
        idx = head.find(marker)
        if idx <= 0:
            return None
        prefix_txt = head[:idx].decode("utf-8", errors="ignore").rstrip(" ,\t\r\n") + "}"
        meta = json.loads(prefix_txt)
        if isinstance(meta, dict) and meta.get("cache_version") == EVAL_CACHE_SCHEMA_VERSION and meta.get("evaluated_at"):
            return meta
    except Exception:
        pass
    return None


def _save_user_eval_cache(user_id: str, analysis_dict: Dict[str, Any], active_db_count: Optional[int] = None):
    import json
    import gzip
    now_dt = utc_now_naive()
    all_res = analysis_dict.get("all_results") or []
    eval_db_ids = [str(it["db_job_id"]) for it in all_res if it.get("db_job_id")]
    summary_counts = {
        "total_analyzed": int(analysis_dict.get("total_analyzed", len(all_res))),
        "exact_matches_count": int(analysis_dict.get("exact_matches_count", 0)),
        "action_needed_count": int(analysis_dict.get("action_needed_count", 0)),
        "cross_domain_count": int(analysis_dict.get("cross_domain_count", 0)),
        "divergent_count": int(analysis_dict.get("divergent_count", 0)),
        "no_openings_count": int(analysis_dict.get("no_openings_count", 0)),
    }
    meta_payload = {
        "cache_version": EVAL_CACHE_SCHEMA_VERSION,
        "evaluated_at": now_dt.isoformat(),
        "evaluated_date": now_dt.date().isoformat(),
        "evaluated_db_job_ids": eval_db_ids,
        "active_jobs_at_eval": active_db_count if active_db_count is not None else len(eval_db_ids),
        "summary_counts": summary_counts,
    }
    # Store deduplicated all_results only (never duplicate all items into 4 bucket lists on disk)
    compact_results = {
        **summary_counts,
        "no_openings": analysis_dict.get("no_openings") or [],
        "all_results": all_res,
    }
    payload = {
        **meta_payload,
        "results": compact_results,
    }
    _USER_EVAL_META_CACHE[user_id] = meta_payload
    try:
        meta_bytes = json.dumps(meta_payload).encode("utf-8")
        gz_bytes = gzip.compress(json.dumps(payload).encode("utf-8"), compresslevel=3)
        _write_bytes_atomic(_eval_meta_path(user_id), meta_bytes)
        _write_bytes_atomic(_eval_cache_gz_path(user_id), gz_bytes)
        legacy_path = _eval_cache_path(user_id)
        if os.path.exists(legacy_path):
            try:
                os.remove(legacy_path)
            except Exception:
                pass
    except Exception:
        pass


def _load_user_eval_cache(user_id: str, rebuild_buckets: bool = True) -> Optional[Dict[str, Any]]:
    import json
    import gzip
    gz_path = _eval_cache_gz_path(user_id)
    raw_path = _eval_cache_path(user_id)
    data = None
    try:
        if os.path.exists(gz_path):
            with gzip.open(gz_path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        elif os.path.exists(raw_path):
            with open(raw_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        if isinstance(data, dict) and data.get("cache_version") == EVAL_CACHE_SCHEMA_VERSION and data.get("results"):
            meta_dict = _extract_meta_dict(data)
            _USER_EVAL_META_CACHE[user_id] = meta_dict
            meta_path = _eval_meta_path(user_id)
            if not os.path.exists(meta_path):
                try:
                    _write_bytes_atomic(meta_path, json.dumps(meta_dict).encode("utf-8"))
                except Exception:
                    pass
            if rebuild_buckets:
                data["results"] = _rebuild_buckets_from_all_results(data["results"])
            return data
    except Exception:
        pass
    return None


def _load_user_eval_meta(user_id: str) -> Optional[Dict[str, Any]]:
    """Loads lightweight eval metadata (<120KB) without parsing full results."""
    import json
    gz_path = _eval_cache_gz_path(user_id)
    raw_path = _eval_cache_path(user_id)
    has_payload_file = os.path.exists(gz_path) or os.path.exists(raw_path)
    if not has_payload_file:
        _USER_EVAL_META_CACHE.pop(user_id, None)
        return None

    mem_meta = _USER_EVAL_META_CACHE.get(user_id)
    if isinstance(mem_meta, dict) and mem_meta.get("cache_version") == EVAL_CACHE_SCHEMA_VERSION and mem_meta.get("evaluated_at"):
        return mem_meta

    meta_path = _eval_meta_path(user_id)
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            if isinstance(meta, dict) and meta.get("cache_version") == EVAL_CACHE_SCHEMA_VERSION and meta.get("evaluated_at"):
                _USER_EVAL_META_CACHE[user_id] = meta
                return meta
        except Exception:
            pass

    if os.path.exists(raw_path):
        prefix_meta = _extract_eval_meta_prefix(raw_path)
        if prefix_meta:
            _USER_EVAL_META_CACHE[user_id] = prefix_meta
            try:
                _write_bytes_atomic(meta_path, json.dumps(prefix_meta).encode("utf-8"))
            except Exception:
                pass
            return prefix_meta

    full = _load_user_eval_cache(user_id, rebuild_buckets=False)
    return _extract_meta_dict(full) if full else None


async def _load_user_eval_cache_async(user_id: str, rebuild_buckets: bool = True) -> Optional[Dict[str, Any]]:
    return await asyncio.to_thread(_load_user_eval_cache, user_id, rebuild_buckets)


async def _load_user_eval_meta_async(user_id: str) -> Optional[Dict[str, Any]]:
    mem_meta = _USER_EVAL_META_CACHE.get(user_id)
    if isinstance(mem_meta, dict) and mem_meta.get("cache_version") == EVAL_CACHE_SCHEMA_VERSION and mem_meta.get("evaluated_at"):
        return mem_meta
    return await asyncio.to_thread(_load_user_eval_meta, user_id)


async def _save_user_eval_cache_async(user_id: str, analysis_dict: Dict[str, Any], active_db_count: Optional[int] = None):
    await asyncio.to_thread(_save_user_eval_cache, user_id, analysis_dict, active_db_count)


def _invalidate_user_eval_cache(user_id: str):
    _USER_EVAL_META_CACHE.pop(user_id, None)
    for path in (_eval_cache_path(user_id), _eval_cache_gz_path(user_id), _eval_meta_path(user_id)):
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass


def _is_full_all_request(req: RunAnalysisRequest) -> bool:
    return (
        not req.selected_companies
        and (req.selected_group or "All") == "All"
        and (req.selected_channel or "All") == "All"
    )


def _is_evaluated_today(eval_iso: Optional[str]) -> bool:
    if not eval_iso:
        return False
    try:
        ev_dt = datetime.fromisoformat(str(eval_iso).replace("Z", ""))
        age_sec = (utc_now_naive() - ev_dt).total_seconds()
        return 0 <= age_sec < 86400
    except Exception:
        return False


async def _load_user_analysis_context(user_id: str, session: AsyncSession) -> Dict[str, Any]:
    """Loads candidate profile, markdown document, API credentials, and detected domain for analysis."""
    stmt = select(CandidateProfile).where(CandidateProfile.user_id == user_id)
    res = await session.execute(stmt)
    profile = res.scalar_one_or_none()
    if not profile:
        raise HTTPException(status_code=400, detail="Profile not onboarded. Please upload your document first.")

    user = await session.scalar(select(User).where(User.id == user_id))
    user_key = user.api_key if user else None
    user_endpoint = user.llm_endpoint if user else None
    user_email = user.email if user else ""

    try:
        from core.profile_optimizer import get_candidate_base_markdown
    except ImportError:
        from profile_optimizer import get_candidate_base_markdown
    candidate_md = await asyncio.to_thread(get_candidate_base_markdown, user_email, profile.profile_yaml)

    from analyzer.matcher import JobMatcher
    cand_domain = await asyncio.to_thread(
        JobMatcher.detect_role_domain, profile.professional_title, " ".join(profile.verified_skills or [])
    )
    return {
        "profile_yaml": profile.profile_yaml,
        "candidate_markdown": candidate_md,
        "user_email": user_email,
        "user_key": user_key,
        "user_endpoint": user_endpoint,
        "cand_domain": cand_domain,
    }


async def _execute_background_pro_analysis(
    user_id: str,
    task_id: str,
    req: RunAnalysisRequest,
    ctx: Dict[str, Any]
):
    """Runs Pro ATS analysis across all matching jobs asynchronously, updating incremental state."""
    state = _BACKGROUND_ANALYSIS_STATE.get(user_id)
    if not state or state.get("task_id") != task_id:
        return

    def _on_progress(prog: Dict[str, Any]):
        cur = _BACKGROUND_ANALYSIS_STATE.get(user_id)
        if not cur or cur.get("task_id") != task_id:
            return
        total_v = int(prog.get("total", cur.get("total", 0)) or 0)
        comp_v = int(prog.get("completed", cur.get("completed", 0)) or 0)
        pct = int(round((comp_v / total_v) * 100)) if total_v > 0 else 0
        cur["total"] = total_v
        cur["completed"] = comp_v
        cur["progress_pct"] = min(99, pct) if cur.get("status") == "RUNNING" else 100
        cur["stage"] = prog.get("stage", cur.get("stage", "Evaluating..."))
        cur["current_company"] = prog.get("current_company", cur.get("current_company", ""))
        cur["exact_matches_count"] = prog.get("exact_matches_count", cur.get("exact_matches_count", 0))
        cur["action_needed_count"] = prog.get("action_needed_count", cur.get("action_needed_count", 0))
        cur["cross_domain_count"] = prog.get("cross_domain_count", cur.get("cross_domain_count", 0))
        cur["divergent_count"] = prog.get("divergent_count", cur.get("divergent_count", 0))
        cur["no_openings_count"] = prog.get("no_openings_count", cur.get("no_openings_count", 0))
        batch_new = prog.get("new_items") or []
        if batch_new:
            cur["items_stream"].extend(batch_new)

    try:
        session_factory = get_session_factory()
        async with session_factory() as bg_session:
            final_dict = await CompanyService.run_analysis(
                session=bg_session,
                user_id=user_id,
                profile_yaml_str=ctx["profile_yaml"],
                selected_companies=req.selected_companies,
                selected_group=req.selected_group,
                selected_channel=req.selected_channel,
                candidate_domain=ctx["cand_domain"],
                api_key=ctx["user_key"],
                llm_endpoint=ctx["user_endpoint"],
                candidate_markdown=ctx["candidate_markdown"],
                user_email=ctx["user_email"],
                progress_callback=_on_progress,
            )

        if _is_full_all_request(req):
            await _save_user_eval_cache_async(user_id, final_dict)

        cur = _BACKGROUND_ANALYSIS_STATE.get(user_id)
        if cur and cur.get("task_id") == task_id:
            cur["total"] = final_dict.get("total_analyzed", len(cur["items_stream"]))
            cur["completed"] = len(final_dict.get("all_results", cur["items_stream"]))
            cur["stage"] = f"Pro ATS Audit Completed across {cur['completed']} position(s)."
            cur["exact_matches_count"] = final_dict.get("exact_matches_count", 0)
            cur["action_needed_count"] = final_dict.get("action_needed_count", 0)
            cur["cross_domain_count"] = final_dict.get("cross_domain_count", 0)
            cur["divergent_count"] = final_dict.get("divergent_count", 0)
            cur["no_openings_count"] = final_dict.get("no_openings_count", 0)
            cur["progress_pct"] = 100
            cur["status"] = "COMPLETED"

        del final_dict
        import gc
        gc.collect()
    except asyncio.CancelledError:
        cur = _BACKGROUND_ANALYSIS_STATE.get(user_id)
        if cur and cur.get("task_id") == task_id:
            cur["status"] = "CANCELLED"
            cur["stage"] = "Analysis superseded by a newer request."
    except Exception as ex:
        cur = _BACKGROUND_ANALYSIS_STATE.get(user_id)
        if cur and cur.get("task_id") == task_id:
            cur["status"] = "FAILED"
            cur["error"] = str(ex)
            cur["stage"] = f"Analysis error: {ex}"


@app.get("/api/analyze/cached")
async def get_cached_analysis_and_freshness(
    request: Request,
    include_results: bool = Query(True),
    compact: bool = Query(False),
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """
    Returns today's persisted evaluation cache without re-running analysis, plus
    exact counts of any newly synced active jobs added since the last evaluation.
    """
    user_id = user_payload["sub"]
    cur_bg = _BACKGROUND_ANALYSIS_STATE.get(user_id)
    if cur_bg and cur_bg.get("status") == "RUNNING":
        return {
            "status": "RUNNING",
            "has_cached_results": False,
            "evaluated_today": False,
            "last_analyzed_at": None,
            "active_jobs_in_db": cur_bg.get("total", 0),
            "evaluated_jobs_count": cur_bg.get("completed", 0),
            "new_jobs_available": False,
            "new_jobs_count": 0,
            "results": None,
        }
    if cur_bg and cur_bg.get("status") == "COMPLETED" and cur_bg.get("items_stream"):
        cur_bg["items_stream"] = []

    active_rows = (await session.execute(select(CompanyJob.id).where(CompanyJob.is_active == True))).scalars().all()
    active_ids = set(str(r) for r in active_rows)
    active_count = len(active_ids)

    cached = await (_load_user_eval_cache_async(user_id, rebuild_buckets=not compact) if include_results else _load_user_eval_meta_async(user_id))
    if cached and (cached.get("results") or not include_results):
        eval_iso = cached.get("evaluated_at")
        eval_today = _is_evaluated_today(eval_iso)
        eval_ids = set(str(x) for x in (cached.get("evaluated_db_job_ids") or []))
        if eval_ids:
            new_jobs_cnt = len(active_ids - eval_ids)
        else:
            new_jobs_cnt = max(0, active_count - int(cached.get("active_jobs_at_eval", active_count)))

        return await _fast_json_response({
            "status": "COMPLETED",
            "has_cached_results": True,
            "evaluated_today": eval_today,
            "last_analyzed_at": eval_iso,
            "active_jobs_in_db": active_count,
            "evaluated_jobs_count": len(eval_ids) if eval_ids else int(cached.get("active_jobs_at_eval", 0)),
            "new_jobs_available": new_jobs_cnt > 0,
            "new_jobs_count": new_jobs_cnt,
            "results": cached.get("results") if include_results else None,
        }, request)

    # Check PostgreSQL AnalysisJobResult timestamps in case disk cache was not yet saved
    ajr_rows = (
        await session.execute(
            select(AnalysisJobResult.job_id, AnalysisJobResult.analyzed_at)
            .where(AnalysisJobResult.user_id == user_id)
        )
    ).all()
    if ajr_rows:
        eval_ids = {str(r[0]) for r in ajr_rows if r[0]}
        latest_dt = max((r[1] for r in ajr_rows if r[1]), default=None)
        eval_iso = latest_dt.isoformat() if latest_dt else None
        new_jobs_cnt = len(active_ids - eval_ids)
        return {
            "status": "IDLE",
            "has_cached_results": False,
            "evaluated_today": False,
            "last_analyzed_at": eval_iso,
            "active_jobs_in_db": active_count,
            "evaluated_jobs_count": len(eval_ids),
            "new_jobs_available": new_jobs_cnt > 0,
            "new_jobs_count": new_jobs_cnt,
            "results": None,
        }

    return {
        "status": "IDLE",
        "has_cached_results": False,
        "evaluated_today": False,
        "last_analyzed_at": None,
        "active_jobs_in_db": active_count,
        "evaluated_jobs_count": 0,
        "new_jobs_available": False,
        "new_jobs_count": 0,
        "results": None,
    }


@app.post("/api/analyze/start", status_code=status.HTTP_202_ACCEPTED)
async def start_background_analysis(
    req: RunAnalysisRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """
    Non-blocking endpoint: starts Pro ATS evaluation across all selected/available jobs
    in the background and immediately returns a task handle for incremental polling.
    Respects once-a-day cached results unless req.force is True or custom filters are set.
    """
    user_id = user_payload["sub"]
    ctx = await _load_user_analysis_context(user_id, session)

    if not req.force and _is_full_all_request(req):
        cached_meta = await _load_user_eval_meta_async(user_id)
        if cached_meta and _is_evaluated_today(cached_meta.get("evaluated_at")):
            sc = cached_meta.get("summary_counts") or {}
            tot_cached = int(sc.get("total_analyzed", cached_meta.get("active_jobs_at_eval", 0)))
            _BACKGROUND_ANALYSIS_STATE[user_id] = {
                "task_id": "CACHED-TODAY",
                "status": "COMPLETED",
                "stage": "Loaded today's evaluation cache.",
                "current_company": "",
                "total": tot_cached,
                "completed": tot_cached,
                "progress_pct": 100,
                "exact_matches_count": int(sc.get("exact_matches_count", 0)),
                "action_needed_count": int(sc.get("action_needed_count", 0)),
                "cross_domain_count": int(sc.get("cross_domain_count", 0)),
                "divergent_count": int(sc.get("divergent_count", 0)),
                "no_openings_count": int(sc.get("no_openings_count", 0)),
                "items_stream": [],
                "error": None,
            }
            return {
                "task_id": "CACHED-TODAY",
                "status": "COMPLETED",
                "cached": True,
                "stage": "Already evaluated today — serving cached results.",
                "total": tot_cached,
                "completed": tot_cached,
                "progress_pct": 100,
            }

    prior_task = _BACKGROUND_ANALYSIS_TASKS.get(user_id)
    if prior_task and not prior_task.done():
        prior_task.cancel()

    task_id = f"AN-{uuid.uuid4().hex[:8]}"
    _BACKGROUND_ANALYSIS_STATE[user_id] = {
        "task_id": task_id,
        "status": "RUNNING",
        "stage": "Preparing candidate profile & Pro ATS scorecard engine...",
        "current_company": "",
        "total": 0,
        "completed": 0,
        "progress_pct": 0,
        "exact_matches_count": 0,
        "action_needed_count": 0,
        "cross_domain_count": 0,
        "divergent_count": 0,
        "no_openings_count": 0,
        "items_stream": [],
        "error": None,
    }
    _BACKGROUND_ANALYSIS_TASKS[user_id] = asyncio.create_task(
        _execute_background_pro_analysis(user_id, task_id, req, ctx)
    )
    return {
        "task_id": task_id,
        "status": "RUNNING",
        "stage": "Background Pro ATS evaluation started.",
        "total": 0,
        "completed": 0,
        "progress_pct": 0,
    }


@app.get("/api/analyze/status")
async def get_background_analysis_status(
    request: Request,
    since_index: int = Query(0, ge=0),
    user_payload: Dict[str, Any] = Depends(get_current_user_payload)
):
    """
    Returns live progress metrics and only the newly evaluated items from since_index onwards
    so the UI can render results incrementally without freezing or blocking user navigation.
    """
    user_id = user_payload["sub"]
    cur = _BACKGROUND_ANALYSIS_STATE.get(user_id)
    if not cur:
        return {
            "task_id": None,
            "status": "IDLE",
            "stage": "Ready",
            "current_company": "",
            "total": 0,
            "completed": 0,
            "progress_pct": 0,
            "exact_matches_count": 0,
            "action_needed_count": 0,
            "cross_domain_count": 0,
            "divergent_count": 0,
            "no_openings_count": 0,
            "next_index": 0,
            "new_items": [],
            "error": None,
        }

    stream_list = cur.get("items_stream") or []
    safe_idx = min(since_index, len(stream_list))
    new_items = stream_list[safe_idx:]
    return await _fast_json_response({
        "task_id": cur.get("task_id"),
        "status": cur.get("status", "IDLE"),
        "stage": cur.get("stage", ""),
        "current_company": cur.get("current_company", ""),
        "total": cur.get("total", 0),
        "completed": cur.get("completed", 0),
        "progress_pct": cur.get("progress_pct", 0),
        "exact_matches_count": cur.get("exact_matches_count", 0),
        "action_needed_count": cur.get("action_needed_count", 0),
        "cross_domain_count": cur.get("cross_domain_count", 0),
        "divergent_count": cur.get("divergent_count", 0),
        "no_openings_count": cur.get("no_openings_count", 0),
        "next_index": len(stream_list),
        "new_items": new_items,
        "error": cur.get("error"),
    }, request)


@app.post("/api/analyze")
async def analyze_jobs(
    req: RunAnalysisRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Runs Pro ATS match analysis between candidate's document/YAML profile and selected jobs."""
    user_id = user_payload["sub"]
    ctx = await _load_user_analysis_context(user_id, session)

    analysis_dict = await CompanyService.run_analysis(
        session=session,
        user_id=user_id,
        profile_yaml_str=ctx["profile_yaml"],
        selected_companies=req.selected_companies,
        selected_group=req.selected_group,
        selected_channel=req.selected_channel,
        candidate_domain=ctx["cand_domain"],
        api_key=ctx["user_key"],
        llm_endpoint=ctx["user_endpoint"],
        candidate_markdown=ctx["candidate_markdown"],
        user_email=ctx["user_email"]
    )

    if _is_full_all_request(req):
        await _save_user_eval_cache_async(user_id, analysis_dict)

    return analysis_dict

# -----------------------------------------------------------------------------
# Deep Analysis & Gemini Tailoring Endpoints
# -----------------------------------------------------------------------------
class TailorAnalyzeRequest(BaseModel):
    job_data: Dict[str, Any]
    user_feedback: Optional[str] = None
    api_key: Optional[str] = None

class TailorCompileRequest(BaseModel):
    role_title: str
    company_name: str
    portal: str
    markdown_text: Optional[str] = None
    tailored_summary: Optional[str] = ""
    tailored_skills: Optional[List[str]] = []
    experience_bullets: Optional[List[str]] = []
    save_to_drive: bool = False

class PromptEditRequest(BaseModel):
    existing_markdown: str
    prompt_directive: str
    job_data: Dict[str, Any]
    api_key: Optional[str] = None

class TailorChatMessage(BaseModel):
    role: str
    content: str

class TailorChatRequest(BaseModel):
    message: str
    history: Optional[List[TailorChatMessage]] = []
    job_data: Dict[str, Any]
    existing_markdown: str
    api_key: Optional[str] = None

class DriveUploadRequest(BaseModel):
    markdown_text: str
    role_title: str
    company_name: str
    portal: str

@app.get("/api/profile/markdown")
async def get_my_profile_markdown(
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Retrieves the candidate's authentic base Markdown document."""
    user_id = user_payload["sub"]
    cand = await session.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    user = await session.scalar(select(User).where(User.id == user_id))
    if not cand:
        raise HTTPException(status_code=404, detail="No profile found. Complete onboarding first.")

    from profile_optimizer import get_candidate_base_markdown
    base_md = get_candidate_base_markdown(
        user_email=user.email if user else "",
        profile_yaml=cand.profile_yaml
    )
    return {"markdown": base_md}

@app.post("/api/tailor/prompt-edit")
async def tailor_prompt_edit(
    req: PromptEditRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Takes existing candidate markdown and modifies/enriches it with Gemini or Groq based on user prompt."""
    user_id = user_payload["sub"]
    user = await session.scalar(select(User).where(User.id == user_id))
    effective_key = req.api_key or (user.api_key if user else None)
    if not effective_key:
        raise HTTPException(status_code=400, detail="API Key required (Google Gemini or Groq). Configure your personal key in settings or onboarding.")

    from profile_optimizer import prompt_enhance_document_with_gemini
    updated_md = prompt_enhance_document_with_gemini(
        existing_md=req.existing_markdown,
        prompt_directive=req.prompt_directive,
        job_data=req.job_data,
        api_key=effective_key,
        endpoint=user.llm_endpoint if user else None
    )
    return {"updated_markdown": updated_md}

@app.post("/api/tailor/analyze")
async def tailor_analyze(
    req: TailorAnalyzeRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Generates tailored profile content and detects framing opportunities with Gemini or Groq."""
    user_id = user_payload["sub"]
    cand = await session.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate profile not found.")

    user = await session.scalar(select(User).where(User.id == user_id))
    effective_api_key = req.api_key or (user.api_key if user else None)
    if not effective_api_key:
        raise HTTPException(status_code=400, detail="API Key required (Google Gemini or Groq). Configure your personal key in settings or onboarding.")

    import yaml
    from profile_optimizer import generate_tailored_profile_with_gemini, detect_skill_equivalences
    cand_dict = yaml.safe_load(cand.profile_yaml) or {}
    cand_dict["verified_skills"] = cand.verified_skills or []

    tailored_result = generate_tailored_profile_with_gemini(
        candidate_profile=cand_dict,
        job_data=req.job_data,
        user_feedback=req.user_feedback,
        api_key=effective_api_key,
        endpoint=user.llm_endpoint if user else None
    )

    target_skills = req.job_data.get("skills_required") or req.job_data.get("tech_stack") or []
    matched, framing, missing = detect_skill_equivalences(set(cand.verified_skills or []), target_skills)

    return {
        "tailored_data": tailored_result,
        "framing_opportunities": framing,
        "matched_skills": matched,
        "missing_skills": missing,
        "effective_key_present": bool(effective_api_key and effective_api_key.strip())
    }

@app.post("/api/tailor/compile")
async def tailor_compile(
    req: TailorCompileRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Compiles ATS-compliant PDF and saves to Google Drive backup."""
    user_id = user_payload["sub"]
    cand = await session.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    user = await session.scalar(select(User).where(User.id == user_id))

    cand_name = cand.candidate_name if cand else (user.display_name if user else "Candidate")
    contact_info = {
        "email": user.email if user else "candidate@domain.com",
        "phone": "+91 9876543210",
        "location": getattr(cand, "location", "India") or "India"
    }

    import base64
    from profile_optimizer import compile_tailored_pdf, compile_markdown_to_pdf, save_to_cloud_backup, sanitize_filename

    if req.markdown_text and req.markdown_text.strip():
        pdf_bytes = compile_markdown_to_pdf(
            md_text=req.markdown_text,
            role_title=req.role_title,
            company_name=req.company_name,
            portal=req.portal
        )
    else:
        from profile_optimizer import get_candidate_base_markdown
        base_md = get_candidate_base_markdown(user.email if user else "", cand.profile_yaml if cand else "")
        pdf_bytes = compile_markdown_to_pdf(
            md_text=base_md,
            role_title=req.role_title,
            company_name=req.company_name,
            portal=req.portal
        )

    filename = sanitize_filename(req.role_title, req.company_name, req.portal)
    drive_meta = None
    if req.save_to_drive:
        drive_meta = save_to_cloud_backup(pdf_bytes, req.role_title, req.company_name, req.portal)

    return {
        "filename": filename,
        "pdf_base64": base64.b64encode(pdf_bytes).decode("utf-8"),
        "drive_meta": drive_meta
    }

@app.post("/api/tailor/chat")
async def tailor_chat(
    req: TailorChatRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """
    Server-side Streaming Conversational Agent for Deep JD Analysis & Document Tailoring.
    Provides ATS match score guidance, answers JD questions, and performs authentic document updates.
    """
    user_id = user_payload["sub"]
    user = await session.scalar(select(User).where(User.id == user_id))
    effective_key = req.api_key or (user.api_key if user else None)
    user_endpoint = user.llm_endpoint if user else None

    try:
        from core.chat_agent_service import generate_chat_stream
    except ImportError:
        from chat_agent_service import generate_chat_stream
    hist_dicts = [{"role": h.role, "content": h.content} for h in (req.history or [])]

    async def stream_generator():
        async for chunk in generate_chat_stream(
            message=req.message,
            history=hist_dicts,
            job_data=req.job_data,
            existing_markdown=req.existing_markdown,
            api_key=effective_key,
            endpoint=user_endpoint
        ):
            yield chunk

    return StreamingResponse(stream_generator(), media_type="text/plain; charset=utf-8")


# -----------------------------------------------------------------------------
# Manual Pro ATS Check Endpoints (Document + Manual JD)
# -----------------------------------------------------------------------------
class ProATSEvalRequest(BaseModel):
    candidate_markdown: Optional[str] = ""
    jd_text: str
    role_title: Optional[str] = ""
    company_name: Optional[str] = ""
    api_key: Optional[str] = None
    parsed_jd_override: Optional[Dict[str, Any]] = None


class ATSFeedbackItem(BaseModel):
    id: str
    category: str
    section: Optional[str] = ""
    title: Optional[str] = ""
    excerpt: Optional[str] = ""
    question_for_user: Optional[str] = ""
    user_feedback: Optional[str] = ""
    action: Optional[str] = "apply"


class ATSReworkRequest(BaseModel):
    candidate_markdown: str
    jd_text: str
    role_title: Optional[str] = ""
    company_name: Optional[str] = ""
    feedback_items: List[ATSFeedbackItem]
    api_key: Optional[str] = None
    parsed_jd_override: Optional[Dict[str, Any]] = None


async def _resolve_pro_ats_context(
    candidate_markdown: Optional[str],
    jd_text: str,
    api_key_override: Optional[str],
    user_payload: Dict[str, Any],
    session: AsyncSession
) -> Dict[str, Any]:
    """Shared context loader for Pro ATS evaluation and interactive rework routes."""
    if not jd_text or len(jd_text.strip()) < 30:
        raise HTTPException(status_code=400, detail="Please provide a complete Job Description (at least 30 characters).")

    user_id = user_payload["sub"]
    user = await session.scalar(select(User).where(User.id == user_id))
    cand = await session.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user_id))

    doc_md = (candidate_markdown or "").strip()
    if not doc_md and cand:
        try:
            from core.profile_optimizer import get_candidate_base_markdown
        except ImportError:
            from profile_optimizer import get_candidate_base_markdown
        doc_md = get_candidate_base_markdown(user.email if user else "", cand.profile_yaml)

    if not doc_md or len(doc_md) < 40:
        raise HTTPException(status_code=400, detail="Please upload a candidate document or complete profile onboarding first.")

    try:
        from core.ats_audit_service import ProATSAuditEngine
    except ImportError:
        from ats_audit_service import ProATSAuditEngine

    return {
        "doc_md": doc_md,
        "cand_yaml": cand.profile_yaml if cand else None,
        "effective_key": api_key_override or (user.api_key if user else None),
        "user_endpoint": user.llm_endpoint if user else None,
        "engine": ProATSAuditEngine,
    }


@app.post("/api/ats/parse-document")
async def ats_parse_document(
    file: UploadFile = File(...),
    user_payload: Dict[str, Any] = Depends(get_current_user_payload)
):
    """Parses an uploaded PDF, DOCX, MD, or TXT document into editable Markdown and ATS structural metrics."""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded document file is empty.")

    try:
        from core.ats_audit_service import ProATSAuditEngine
    except ImportError:
        from ats_audit_service import ProATSAuditEngine

    parsed = ProATSAuditEngine.parse_uploaded_document(content, file.filename or "document.txt")
    if not parsed.get("raw_text") or len(parsed["raw_text"].strip()) < 40:
        raise HTTPException(status_code=422, detail="Could not extract readable text from the uploaded file.")
    return parsed


@app.post("/api/ats/pro-evaluate-stream")
async def ats_pro_evaluate_stream(
    req: ProATSEvalRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """
    Streams live NDJSON audit steps and runs a full real-world Pro ATS + AI evaluation
    for any manual document + manual JD combination.
    """
    ctx = await _resolve_pro_ats_context(
        req.candidate_markdown, req.jd_text, req.api_key, user_payload, session
    )
    return StreamingResponse(
        ctx["engine"].stream_pro_ats_evaluation(
            candidate_markdown=ctx["doc_md"],
            jd_text=req.jd_text,
            role_title=req.role_title or "",
            company_name=req.company_name or "",
            candidate_profile_yaml=ctx["cand_yaml"],
            api_key=ctx["effective_key"],
            endpoint=ctx["user_endpoint"],
            parsed_jd_override=req.parsed_jd_override,
        ),
        media_type="application/x-ndjson"
    )


@app.post("/api/ats/rework-stream")
async def ats_rework_stream(
    req: ATSReworkRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """
    Streams live NDJSON rework progress, applies user feedback to targeted findings,
    and returns updated markdown + recalculated ATS score & delta breakdown.
    """
    if not req.feedback_items:
        raise HTTPException(status_code=400, detail="Select at least one ATS finding with feedback to apply.")

    ctx = await _resolve_pro_ats_context(
        req.candidate_markdown, req.jd_text, req.api_key, user_payload, session
    )
    items_payload = [item.model_dump() for item in req.feedback_items]
    return StreamingResponse(
        ctx["engine"].stream_rework_step(
            candidate_markdown=ctx["doc_md"],
            jd_text=req.jd_text,
            feedback_items=items_payload,
            role_title=req.role_title or "",
            company_name=req.company_name or "",
            candidate_profile_yaml=ctx["cand_yaml"],
            api_key=ctx["effective_key"],
            endpoint=ctx["user_endpoint"],
            parsed_jd_override=req.parsed_jd_override,
        ),
        media_type="application/x-ndjson"
    )


@app.post("/api/ats/rework")
async def ats_rework_sync(
    req: ATSReworkRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """Non-streaming endpoint for applying user feedback to ATS findings and returning updated score."""
    if not req.feedback_items:
        raise HTTPException(status_code=400, detail="Select at least one ATS finding with feedback to apply.")

    ctx = await _resolve_pro_ats_context(
        req.candidate_markdown, req.jd_text, req.api_key, user_payload, session
    )
    items_payload = [item.model_dump() for item in req.feedback_items]
    return ctx["engine"].rework_document_for_feedback(
        candidate_markdown=ctx["doc_md"],
        jd_text=req.jd_text,
        feedback_items=items_payload,
        role_title=req.role_title or "",
        company_name=req.company_name or "",
        candidate_profile_yaml=ctx["cand_yaml"],
        api_key=ctx["effective_key"],
        endpoint=ctx["user_endpoint"],
        parsed_jd_override=req.parsed_jd_override,
    )

@app.post("/api/tailor/drive-upload")
async def tailor_drive_upload(
    req: DriveUploadRequest,
    user_payload: Dict[str, Any] = Depends(get_current_user_payload),
    session: AsyncSession = Depends(get_db_session)
):
    """
    Server-side Google Drive sync: Compiles PDF on the server, uploads to the
    'JobRadar Career Documents' folder in Google Drive, and returns drive metadata.
    """
    try:
        from core.profile_optimizer import compile_markdown_to_pdf, save_to_cloud_backup
    except ImportError:
        from profile_optimizer import compile_markdown_to_pdf, save_to_cloud_backup
    
    pdf_bytes = compile_markdown_to_pdf(
        md_text=req.markdown_text,
        role_title=req.role_title,
        company_name=req.company_name,
        portal=req.portal
    )
    
    meta = save_to_cloud_backup(
        pdf_bytes=pdf_bytes,
        role_title=req.role_title,
        company_name=req.company_name,
        portal=req.portal
    )
    return meta

# -----------------------------------------------------------------------------
# Autonomous Job Sync Engine Endpoints (Option A Auth & Mutual Exclusion)
# -----------------------------------------------------------------------------
JOB_SYNC_SECRET = os.getenv("JOB_SYNC_SECRET", "jobradar_sync_secret_dev_2026")

async def verify_sync_authorization(
    x_sync_secret: Optional[str] = Header(None, alias="X-Sync-Secret"),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
) -> str:
    """
    Validates sync trigger authorization via:
    1. X-Sync-Secret header (e.g. from GitHub Actions)
    2. Admin user Bearer JWT token (boobesh2509@gmail.com)
    Returns: trigger identity string
    """
    if x_sync_secret and x_sync_secret.strip() == JOB_SYNC_SECRET.strip():
        return "GitHub Actions"

    if credentials and credentials.credentials:
        try:
            payload = verify_access_token(credentials.credentials)
            email = payload.get("email", "")
            if email == "boobesh2509@gmail.com":
                return f"Admin UI ({email})"
        except Exception:
            pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unauthorized. A valid X-Sync-Secret header or Admin authentication token is required."
    )

@app.post("/api/jobs/sync", status_code=status.HTTP_202_ACCEPTED)
async def trigger_job_sync(
    triggered_by: str = Depends(verify_sync_authorization),
    session: AsyncSession = Depends(get_db_session)
):
    """
    Initiates asynchronous multi-source job ingestion engine with atomic mutual-exclusion locking.
    Can be triggered via:
    - GitHub Actions schedule (X-Sync-Secret header)
    - Admin UI (boobesh2509@gmail.com)
    Returns 202 Accepted immediately without waiting.
    If a sync is already running, returns 409 Conflict.
    """
    try:
        lock_state = await JobSyncEngine.acquire_lock(session, triggered_by=triggered_by)
        state_id = lock_state.id
    except SyncAlreadyRunningError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e)
        )

    # Launch background task non-blocking
    session_factory = get_session_factory()
    asyncio.create_task(JobSyncEngine.run_full_sync(session_factory, state_id=state_id, triggered_by=triggered_by))

    return {
        "status": "RUNNING",
        "message": f"Job sync initiated asynchronously by {triggered_by}.",
        "triggered_by": triggered_by,
        "initiated_at": lock_state.started_at.isoformat() if lock_state.started_at else utc_now_naive().isoformat()
    }

@app.get("/api/jobs/sync/status")
async def get_job_sync_status(
    session: AsyncSession = Depends(get_db_session)
):
    """
    Returns live execution status, current progress percentage, active stage, and ingestion metrics.
    """
    latest = await JobSyncEngine.get_current_sync_state(session)

    # Query total active jobs currently stored in database
    active_jobs_count = await session.scalar(
        select(func.count()).select_from(CompanyJob).where(CompanyJob.is_active == True)
    ) or 0

    if not latest:
        return {
            "status": "IDLE",
            "stage": "System Ready",
            "progress_pct": 0,
            "total_ingested": 0,
            "new_jobs_added": 0,
            "pruned_jobs": 0,
            "triggered_by": None,
            "started_at": None,
            "completed_at": None,
            "elapsed_seconds": 0,
            "error_message": None,
            "active_jobs_in_db": active_jobs_count
        }

    now = utc_now_naive()
    elapsed = 0
    if latest.started_at:
        end_time = latest.completed_at if latest.completed_at else now
        elapsed = max(0, int((end_time - latest.started_at).total_seconds()))

    return {
        "status": latest.status,
        "stage": latest.stage,
        "progress_pct": latest.progress_pct,
        "total_ingested": latest.total_ingested,
        "new_jobs_added": latest.new_jobs_added,
        "pruned_jobs": latest.pruned_jobs,
        "triggered_by": latest.triggered_by,
        "started_at": latest.started_at.isoformat() if latest.started_at else None,
        "completed_at": latest.completed_at.isoformat() if latest.completed_at else None,
        "elapsed_seconds": elapsed,
        "error_message": latest.error_message,
        "active_jobs_in_db": active_jobs_count
    }

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT_API", "8000"))
    uvicorn.run("api.main:app", host="0.0.0.0", port=port, reload=True)
