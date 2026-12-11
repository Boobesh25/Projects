"""Shared Vertex AI configuration, credential loading, and client helpers."""

import json
import os
from functools import lru_cache
import structlog
from google import genai
from google.auth import default as google_auth_default, load_credentials_from_file
from google.oauth2 import service_account

from src.config.settings import settings

logger = structlog.get_logger(__name__)

CLOUD_PLATFORM_SCOPE = ["https://www.googleapis.com/auth/cloud-platform"]


def normalize_vertex_model(model_name: str) -> str:
    """Strip Google AI Studio 'models/' prefix if present for Vertex AI model IDs."""
    clean = (model_name or "").strip()
    if clean.startswith("models/"):
        return clean[len("models/"):]
    return clean


@lru_cache(maxsize=1)
def get_vertex_credentials():
    """Load GCP credentials from inline JSON, credential file, or ADC."""
    sa_json = settings.google_service_account_json.strip()
    if sa_json:
        info = json.loads(sa_json)
        return service_account.Credentials.from_service_account_info(
            info, scopes=CLOUD_PLATFORM_SCOPE
        )

    creds_path = (
        settings.google_application_credentials.strip()
        or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    )
    if creds_path:
        creds, _ = load_credentials_from_file(creds_path, scopes=CLOUD_PLATFORM_SCOPE)
        return creds

    return None


def _get_express_api_key() -> str:
    """Return optional Vertex AI Express Mode API key when no GCP project is set."""
    return (settings.vertex_api_key or settings.gemini_api_key).strip()


def is_vertex_configured() -> tuple[bool, str]:
    """
    Verify that Vertex AI configuration is present (without making network calls).
    Returns (is_configured, error_detail).
    """
    project = settings.google_cloud_project.strip()
    if project:
        sa_json = settings.google_service_account_json.strip()
        if sa_json:
            try:
                json.loads(sa_json)
            except json.JSONDecodeError:
                return False, "GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON."
            return True, ""

        creds_path = (
            settings.google_application_credentials.strip()
            or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        )
        if creds_path and not os.path.exists(creds_path):
            return False, f"GOOGLE_APPLICATION_CREDENTIALS file not found: {creds_path}"

        # When neither inline JSON nor file path is set, check ADC availability
        if not creds_path:
            try:
                google_auth_default(scopes=CLOUD_PLATFORM_SCOPE)
            except Exception as e:
                return False, (
                    "Vertex AI GCP credentials not found. Set GOOGLE_APPLICATION_CREDENTIALS, "
                    f"GOOGLE_SERVICE_ACCOUNT_JSON, or run `gcloud auth application-default login` ({e})."
                )
        return True, ""

    if _get_express_api_key():
        return True, ""

    return False, (
        "Vertex AI is not configured. Set `GOOGLE_CLOUD_PROJECT` (with GCP credentials / ADC) "
        "or `VERTEX_API_KEY` in `.env`."
    )


def _prepare_project_env() -> None:
    """Ensure ambient API key env vars don't conflict with Vertex AI project/location mode."""
    for key_var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if key_var in os.environ:
            os.environ.pop(key_var, None)


def get_vertex_client() -> genai.Client:
    """Build a google-genai Client targeting Vertex AI."""
    project = settings.google_cloud_project.strip()
    if project:
        _prepare_project_env()
        location = settings.google_cloud_location.strip() or "us-central1"
        return genai.Client(
            vertexai=True,
            project=project,
            location=location,
            credentials=get_vertex_credentials(),
        )

    express_key = _get_express_api_key()
    if express_key:
        return genai.Client(
            vertexai=True,
            api_key=express_key,
        )

    raise ValueError(
        "Vertex AI is not configured. Set GOOGLE_CLOUD_PROJECT or VERTEX_API_KEY in .env."
    )


def get_vertex_llm_kwargs() -> dict:
    """Return mutually-exclusive Vertex AI auth kwargs for ChatGoogleGenerativeAI."""
    project = settings.google_cloud_project.strip()
    if project:
        _prepare_project_env()
        return {
            "vertexai": True,
            "project": project,
            "location": settings.google_cloud_location.strip() or "us-central1",
            "credentials": get_vertex_credentials(),
        }

    express_key = _get_express_api_key()
    if express_key:
        return {
            "vertexai": True,
            "api_key": express_key,
        }

    raise ValueError(
        "Vertex AI is not configured. Set GOOGLE_CLOUD_PROJECT or VERTEX_API_KEY in .env."
    )
