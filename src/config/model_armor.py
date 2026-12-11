"""Google Cloud Model Armor client for input prompt guardrail screening."""

import asyncio
from dataclasses import dataclass, field
from functools import lru_cache
import structlog
from google.api_core.client_options import ClientOptions
from google.cloud import modelarmor_v1

from src.config.settings import settings
from src.config.vertex import get_vertex_credentials

logger = structlog.get_logger(__name__)


@dataclass
class GuardrailResult:
    """Result of screening a user prompt through Model Armor."""

    allowed: bool
    checked: bool = True
    matched_filters: list[str] = field(default_factory=list)
    message: str = ""
    error: str = ""


def _is_model_armor_active() -> bool:
    """Return True when Model Armor is enabled with a project and template configured."""
    return bool(
        settings.model_armor_enabled
        and settings.google_cloud_project.strip()
        and settings.model_armor_template_id.strip()
    )


@lru_cache(maxsize=4)
def _get_client(location: str) -> modelarmor_v1.ModelArmorClient:
    """Build a cached regional Model Armor client sharing Vertex AI credentials."""
    endpoint = f"modelarmor.{location}.rep.googleapis.com"
    return modelarmor_v1.ModelArmorClient(
        credentials=get_vertex_credentials(),
        client_options=ClientOptions(api_endpoint=endpoint),
    )


def _extract_matched_filters(sanitization_result) -> list[str]:
    """Collect names of Model Armor filters that returned MATCH_FOUND."""
    matched: list[str] = []
    filter_results = getattr(sanitization_result, "filter_results", None) or {}
    for filter_name, filter_result in filter_results.items():
        # Each FilterResult is a oneof wrapper (pi_and_jailbreak_filter_result, rai_filter_result, etc.)
        for field_name in (
            "pi_and_jailbreak_filter_result",
            "malicious_uri_filter_result",
            "rai_filter_result",
            "sdp_filter_result",
            "csam_filter_result",
            "virus_scan_filter_result",
        ):
            sub = getattr(filter_result, field_name, None)
            if sub is not None and getattr(sub, "match_state", None) == modelarmor_v1.FilterMatchState.MATCH_FOUND:
                matched.append(filter_name)
                break
    return matched


def _sanitize_sync(prompt_text: str) -> GuardrailResult:
    """Synchronously evaluate a user prompt against the configured Model Armor template."""
    project = settings.google_cloud_project.strip()
    location = settings.model_armor_location.strip() or settings.google_cloud_location.strip() or "us-central1"
    template_id = settings.model_armor_template_id.strip()
    template_name = f"projects/{project}/locations/{location}/templates/{template_id}"

    client = _get_client(location)
    request = modelarmor_v1.SanitizeUserPromptRequest(
        name=template_name,
        user_prompt_data=modelarmor_v1.DataItem(text=prompt_text),
    )
    response = client.sanitize_user_prompt(request=request)
    result = response.sanitization_result

    if result.filter_match_state == modelarmor_v1.FilterMatchState.MATCH_FOUND:
        matched = _extract_matched_filters(result)
        logger.warning(
            "model_armor_prompt_blocked",
            template=template_id,
            location=location,
            matched_filters=matched,
        )
        return GuardrailResult(
            allowed=False,
            checked=True,
            matched_filters=matched,
            message=(
                "🛡️ **Request Blocked by Input Guardrail**\n\n"
                "Your message triggered our security policy (prompt injection, jailbreak, or unsafe content check) "
                "and was not sent to the assistant. Please rephrase your question and try again."
            ),
        )

    return GuardrailResult(allowed=True, checked=True)


async def check_input_guardrail(prompt_text: str) -> GuardrailResult:
    """Screen a raw user prompt with Google Cloud Model Armor without blocking the event loop."""
    if not _is_model_armor_active():
        return GuardrailResult(allowed=True, checked=False)

    clean_text = (prompt_text or "").strip()
    if not clean_text:
        return GuardrailResult(allowed=True, checked=False)

    try:
        return await asyncio.to_thread(_sanitize_sync, clean_text)
    except Exception as e:
        logger.error("model_armor_check_failed", error=str(e))
        if settings.model_armor_fail_open:
            return GuardrailResult(allowed=True, checked=False, error=str(e))
        return GuardrailResult(
            allowed=False,
            checked=False,
            error=str(e),
            message=(
                "### 🔐 Security Guardrail Unavailable\n\n"
                "Unable to verify this prompt with Google Cloud Model Armor. "
                "Ensure your GCP identity has `roles/modelarmor.user` on project "
                f"`{settings.google_cloud_project}` and template `{settings.model_armor_template_id}`."
            ),
        )
