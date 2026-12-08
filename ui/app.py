"""
JobRadar Enterprise Console - Career Intelligence Portal
=========================================================
Aesthetic: Modern Enterprise Dark Cloud Console (High Density)
- Dark Slate Cloud Palette (#131722, #181D29, #1B202E, #222838, #333B4F)
- Top App Bar with Project Selector, Search Bar & Avatar 'S'
- Compact Sidebar with Active Highlight (#24324D / #8AB4F8)
- Candidate Profile & Email Docked at the Bottom of the Sidebar
- Dense Material Data Tables for Job Matches & Recommendations
- Zero Bloat, Fast Rerender, Professional Enterprise UX
"""

import os
import sys
import json
import time
import re
import html
from typing import Dict, Any, List, Optional

# Ensure project root and core directories are on sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_root_dir = os.path.dirname(_current_dir)
if _root_dir not in sys.path:
    sys.path.insert(0, _root_dir)
_core_dir = os.path.join(_root_dir, "core")
if _core_dir not in sys.path:
    sys.path.insert(0, _core_dir)

import requests
import streamlit as st
import streamlit.components.v1 as components
import yaml

try:
    from core.company_crawler import CompanyService
    from core.ai_role_generator import AIRoleGenerator
    from core.pdf_report_generator import build_pdf_report
    from core.profile_optimizer import (
        sanitize_filename,
        compile_tailored_pdf,
        save_to_cloud_backup,
        compile_markdown_to_pdf,
        markdown_to_live_preview_html,
        get_candidate_base_markdown,
        prompt_enhance_document_with_gemini,
        clean_markdown_links
    )
except ImportError:
    from company_crawler import CompanyService
    from ai_role_generator import AIRoleGenerator
    from pdf_report_generator import build_pdf_report
    from profile_optimizer import (
        sanitize_filename,
        compile_tailored_pdf,
        save_to_cloud_backup,
        compile_markdown_to_pdf,
        markdown_to_live_preview_html,
        get_candidate_base_markdown,
        prompt_enhance_document_with_gemini,
        clean_markdown_links
    )

# Backend URL (configurable via session state, Streamlit Secrets, environment variable, or in-UI input)
if "api_base_url" not in st.session_state:
    env_api = os.getenv("API_BASE_URL")
    if not env_api:
        try:
            env_api = st.secrets.get("API_BASE_URL", "")
        except Exception:
            env_api = ""
    st.session_state.api_base_url = env_api.strip() if env_api else "http://localhost:8000"

API_BASE = st.session_state.api_base_url

# Page Config
st.set_page_config(
    page_title="JobRadar Console | Career Intelligence",
    page_icon=None,
    layout="wide",
    initial_sidebar_state="expanded"
)

def render_html(html_str: str):
    """
    Renders pure HTML in Streamlit safely.
    Strips leading and trailing whitespace from each line before joining,
    ensuring that Markdown parsers NEVER treat indented lines as code blocks (<pre><code>).
    """
    clean_html = "".join(line.strip() for line in html_str.strip().split("\n") if line.strip())
    st.markdown(clean_html, unsafe_allow_html=True)

def resolve_career_url(item: Optional[Dict[str, Any]], company_name: str) -> str:
    """
    Guarantees official direct requisition URL.
    Never returns third-party boards (Arbeitnow, Jobicy) as a Career Page.
    Never returns expired Naukri links.
    """
    if item:
        raw_url = item.get("job_apply_url") or item.get("url") or ""
        if raw_url and "google.com" not in raw_url:
            raw_low = raw_url.lower()
            if any(b in raw_low for b in ["arbeitnow.com", "jobicy.com", "remotive.com", "remoteok.com"]):
                return CompanyService.get_official_career_url(company_name)
            if "naukri.com" in raw_low and ("expjd=true" in raw_low or "job-listings-" in raw_low):
                title = item.get("title", "")
                return CompanyService.get_official_naukri_url(company_name, title)
            return raw_url
    return CompanyService.get_official_career_url(company_name)

def _normalize_source_channel(channel: Optional[str], url: str = "") -> str:
    """Normalizes granular ATS/feed channel names into Career Page, LinkedIn, or Naukri."""
    raw = (channel or "").strip()
    if not raw and url:
        raw = CompanyService.get_channel_from_url(url) or ""
    low = raw.lower()
    if "linkedin" in low:
        return "LinkedIn"
    if "naukri" in low:
        return "Naukri"
    return "Career Page"


def get_source_pill_html(channel: Optional[str]) -> str:
    """Renders a styled badge indicating the originating source channel."""
    norm = _normalize_source_channel(channel)
    if norm == "LinkedIn":
        return '<span class="source-pill-linkedin">LinkedIn</span>'
    elif norm == "Naukri":
        return '<span class="source-pill-naukri">Naukri</span>'
    else:
        return '<span class="source-pill-career">Career Page</span>'

# -----------------------------------------------------------------------------
# Enterprise Dark Theme CSS (High Density & Compact Size)
# -----------------------------------------------------------------------------
CONSOLE_THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Roboto:wght@300;400;500;700&family=Google+Sans:wght@400;500;700&family=JetBrains+Mono:wght@400;500&display=swap');

/* Global Reset for High-Density Console */
html, body, [class*="css"] {
    font-family: 'Roboto', -apple-system, BlinkMacSystemFont, sans-serif !important;
    font-size: 13px !important;
    color: #E8EAED !important;
}

/* Backgrounds */
.stApp {
    background-color: #1B202E !important;
}

/* Main Container Padding Reduction */
.block-container {
    padding-top: 4.2rem !important;
    padding-bottom: 2rem !important;
    padding-left: 1.5rem !important;
    padding-right: 1.5rem !important;
    max-width: 100% !important;
}

@media screen and (max-width: 768px) {
    .block-container {
        padding-top: 3.8rem !important;
        padding-bottom: 1.5rem !important;
        padding-left: 0.8rem !important;
        padding-right: 0.8rem !important;
    }
}

/* Header Container retaining native Sidebar Controls */
header[data-testid="stHeader"] {
    background-color: #161B26 !important;
    border-bottom: 1px solid #282D3B !important;
    height: 50px !important;
    min-height: 50px !important;
    z-index: 100000 !important;
    display: flex !important;
    align-items: center !important;
    padding: 0 12px !important;
    overflow: visible !important;
}

/* Header Brand Title */
header[data-testid="stHeader"]::after {
    content: "JobRadar Console";
    font-family: 'Google Sans', 'Roboto', sans-serif;
    font-size: 15px;
    font-weight: 600;
    color: #E8EAED;
    margin-left: 10px;
    display: inline-block;
}

/* Keep Toolbar active so native Sidebar Toggle is fully interactive */
div[data-testid="stToolbar"] {
    display: flex !important;
    visibility: visible !important;
    align-items: center !important;
    height: 100% !important;
}

/* Hide Streamlit dev menu & deploy buttons only, keep sidebar controls */
#MainMenu,
div[data-testid="stToolbarActions"],
div[data-testid="stDecoration"],
footer {
    display: none !important;
}

/* Crisp compact top-right status indicator during active actions */
div[data-testid="stStatusWidget"] {
    background: #1E2738 !important;
    border: 1px solid #3B82F6 !important;
    border-radius: 6px !important;
    padding: 2px 10px !important;
    color: #8AB4F8 !important;
    font-size: 11.5px !important;
}

@keyframes jrSpin {
    0% { transform: rotate(0deg); }
    100% { transform: rotate(360deg); }
}

.jr-btn-spinner {
    display: inline-block;
    width: 13px;
    height: 13px;
    border: 2px solid rgba(255, 255, 255, 0.35);
    border-top-color: #FFFFFF;
    border-radius: 50%;
    animation: jrSpin 0.65s linear infinite;
    margin-right: 7px;
    vertical-align: middle;
    flex-shrink: 0;
}

button.jr-btn-active,
[data-testid="stRadio"] label.jr-btn-active {
    filter: brightness(0.92) !important;
}

/* Eliminate screen-wide blur / opacity fade when widgets update on rerun */
[data-stale="true"],
[data-stale="true"] *,
.stApp [data-stale="true"],
[data-testid="stAppViewContainer"],
[data-testid="stAppViewContainer"] *,
[data-testid="stAppViewBlockContainer"],
[data-testid="stVerticalBlock"],
.element-container {
    opacity: 1 !important;
    filter: none !important;
    -webkit-filter: none !important;
    transition: none !important;
}

/* Sharp visible inline spinner & live status container */
div[data-testid="stSpinner"] > div {
    background: #1E2738 !important;
    border: 1px solid #2D3B55 !important;
    border-radius: 6px !important;
    padding: 8px 14px !important;
    color: #8AB4F8 !important;
}

/* Custom Enterprise Chat Console UI (Remove default Streamlit orange robot look & giant H3 headings) */
[data-testid="stHeaderActionElements"],
.stMarkdown a[href^="#"] svg {
    display: none !important;
}

[data-testid="stChatMessage"] {
    background: #141B29 !important;
    border: 1px solid #253047 !important;
    border-radius: 10px !important;
    padding: 12px 14px !important;
    margin-bottom: 8px !important;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.18) !important;
}

[data-testid="stChatMessage"] h1,
[data-testid="stChatMessage"] h2,
[data-testid="stChatMessage"] h3,
.stTabs [data-testid="stMarkdownContainer"] h1,
.stTabs [data-testid="stMarkdownContainer"] h2,
.stTabs [data-testid="stMarkdownContainer"] h3 {
    font-size: 13.5px !important;
    line-height: 1.35 !important;
    font-weight: 600 !important;
    color: #8AB4F8 !important;
    margin: 8px 0 4px 0 !important;
    padding: 0 !important;
}

[data-testid="stChatMessage"] h4,
.stTabs [data-testid="stMarkdownContainer"] h4 {
    font-size: 12.5px !important;
    line-height: 1.35 !important;
    font-weight: 600 !important;
    color: #81C995 !important;
    margin: 6px 0 3px 0 !important;
}

[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li {
    font-size: 12.5px !important;
    line-height: 1.5 !important;
    color: #DCE1E8 !important;
}

[data-testid="stChatMessage"] blockquote {
    border-left: 3px solid #3B82F6 !important;
    background: rgba(59, 130, 246, 0.08) !important;
    padding: 6px 10px !important;
    margin: 4px 0 8px 0 !important;
    border-radius: 4px !important;
    font-size: 11.5px !important;
    color: #93C5FD !important;
}

[data-testid="stChatMessageAvatarAssistant"],
[data-testid="stChatMessageAvatarUser"] {
    width: 28px !important;
    height: 28px !important;
    min-width: 28px !important;
    border-radius: 6px !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    font-size: 10px !important;
    font-weight: 700 !important;
    letter-spacing: 0.04em !important;
}

[data-testid="stChatMessageAvatarAssistant"] {
    background: linear-gradient(135deg, #1E3A8A, #2563EB) !important;
    color: #FFFFFF !important;
    border: 1px solid rgba(147, 197, 253, 0.35) !important;
}
[data-testid="stChatMessageAvatarAssistant"] svg {
    display: none !important;
}
[data-testid="stChatMessageAvatarAssistant"]::after {
    content: "ATS";
}

[data-testid="stChatMessageAvatarUser"] {
    background: linear-gradient(135deg, #0F766E, #0D9488) !important;
    color: #FFFFFF !important;
    border: 1px solid rgba(94, 234, 212, 0.35) !important;
}
[data-testid="stChatMessageAvatarUser"] svg {
    display: none !important;
}
[data-testid="stChatMessageAvatarUser"]::after {
    content: "YOU";
}

/* Custom sleek tabs & inputs */
.stTabs [data-baseweb="tab-list"] {
    gap: 6px !important;
    background: #141A26 !important;
    padding: 4px !important;
    border-radius: 8px !important;
    border: 1px solid #253047 !important;
}
.stTabs [data-baseweb="tab"] {
    border-radius: 6px !important;
    padding: 6px 12px !important;
    font-size: 12px !important;
    font-weight: 500 !important;
    color: #9AA0A6 !important;
}
.stTabs [aria-selected="true"] {
    background: #24324D !important;
    color: #8AB4F8 !important;
}

section[data-testid="stFileUploaderDropzone"] {
    background: #141A26 !important;
    border: 1px dashed #334155 !important;
    border-radius: 8px !important;
    padding: 10px !important;
}

/* Native Sidebar Expand/Collapse Controls - Always Touch-Friendly & Visible */
[data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {
    display: inline-flex !important;
    visibility: visible !important;
    align-items: center !important;
    justify-content: center !important;
    z-index: 100001 !important;
    pointer-events: auto !important;
}

[data-testid="stExpandSidebarButton"] button,
[data-testid="stSidebarCollapsedControl"] button,
[data-testid="collapsedControl"] button {
    background: #1A73E8 !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 6px !important;
    width: 36px !important;
    height: 36px !important;
    min-width: 36px !important;
    min-height: 36px !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    cursor: pointer !important;
    box-shadow: 0 2px 4px rgba(0,0,0,0.3) !important;
}

[data-testid="stExpandSidebarButton"] button:hover,
[data-testid="stSidebarCollapsedControl"] button:hover {
    background: #1765CC !important;
    color: #FFFFFF !important;
}

/* Console Sidebar Styling */
section[data-testid="stSidebar"] {
    background-color: #161B26 !important;
    border-right: 1px solid #282D3B !important;
}
section[data-testid="stSidebar"] > div {
    padding-top: 0.8rem !important;
    padding-bottom: 0.8rem !important;
    padding-left: 0.8rem !important;
    padding-right: 0.8rem !important;
}

/* Console Nav Header in Sidebar */
.console-side-brand {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 8px 10px 14px 10px;
    border-bottom: 1px solid #282D3B;
    margin-bottom: 12px;
}
.console-brand-icon {
    font-size: 1.3rem;
}
.console-brand-title {
    font-family: 'Google Sans', 'Roboto', sans-serif !important;
    font-size: 15px !important;
    font-weight: 600 !important;
    color: #E8EAED;
    letter-spacing: -0.01em;
}

/* Sidebar Radio Menu: Transform into Compact Console Menu Items */
div[data-testid="stRadio"] > div {
    display: flex;
    flex-direction: column;
    gap: 2px;
}
div[data-testid="stRadio"] label {
    background: transparent !important;
    border: 1px solid transparent !important;
    border-radius: 4px !important;
    padding: 7px 12px !important;
    margin: 0 !important;
    cursor: pointer !important;
    color: #BDC1C6 !important;
    font-size: 13px !important;
    font-weight: 400 !important;
    transition: background-color 0.15s ease, color 0.15s ease;
    display: flex !important;
    align-items: center !important;
}
div[data-testid="stRadio"] label:hover {
    background: rgba(255, 255, 255, 0.04) !important;
    color: #E8EAED !important;
}
/* Active Nav Item: Pill Highlight */
div[data-testid="stRadio"] label[data-checked="true"],
div[data-testid="stRadio"] input:checked + div {
    background: #24324D !important;
    border: 1px solid rgba(138, 180, 248, 0.25) !important;
    color: #8AB4F8 !important;
    font-weight: 500 !important;
}
/* Hide the small circle radio input element */
div[data-testid="stRadio"] label > div:first-child {
    display: none !important;
}

/* Docked User Profile Widget at Bottom of Sidebar */
.console-sidebar-user-dock {
    margin-top: 24px;
    padding: 12px;
    background: #1B202E;
    border: 1px solid #2D3345;
    border-radius: 8px;
    display: flex;
    align-items: center;
    gap: 10px;
}
.user-avatar-circle {
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: #8430CE;
    color: #FFFFFF;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 600;
    font-size: 13px;
    flex-shrink: 0;
}
.user-meta-name {
    font-weight: 500;
    color: #E8EAED;
    font-size: 12.5px;
    line-height: 1.2;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.user-meta-email {
    font-size: 11px;
    color: #9AA0A6;
    line-height: 1.2;
    margin-top: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.user-status-indicator {
    font-size: 10.5px;
    color: #81C995;
    margin-top: 3px;
    display: flex;
    align-items: center;
    gap: 4px;
}

/* Top App Bar (Spanning Top of Main Window) */
.console-top-bar {
    background: #161B26;
    border: 1px solid #282D3B;
    border-radius: 6px;
    height: 44px;
    padding: 0 14px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 16px;
}
.console-top-left {
    display: flex;
    align-items: center;
    gap: 12px;
}
.console-hamburger-btn {
    background: transparent;
    border: 1px solid #282D3B;
    border-radius: 4px;
    padding: 4px 6px;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: #BDC1C6;
    transition: all 0.15s ease;
}
.console-hamburger-btn:hover {
    background: #202534;
    border-color: #8AB4F8;
    color: #FFFFFF;
}
.console-logo-title {
    font-family: 'Google Sans', 'Roboto', sans-serif;
    font-size: 15px;
    font-weight: 600;
    color: #E8EAED;
    letter-spacing: -0.01em;
}
.console-project-pill {
    background: #202534;
    border: 1px solid #363D4E;
    border-radius: 14px;
    padding: 3px 10px;
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 11.5px;
    color: #BDC1C6;
}
.project-dot {
    width: 7px;
    height: 7px;
    background: #81C995;
    border-radius: 50%;
    display: inline-block;
}
.console-top-right {
    display: flex;
    align-items: center;
    gap: 14px;
}
.console-sys-status {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 11.5px;
    color: #9AA0A6;
    background: #202534;
    border: 1px solid #2D3345;
    border-radius: 14px;
    padding: 3px 10px;
}
.console-user-dock-top {
    display: flex;
    align-items: center;
    gap: 8px;
}
.console-top-avatar {
    width: 26px;
    height: 26px;
    border-radius: 50%;
    background: #1A73E8;
    color: #FFFFFF;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 11.5px;
    font-weight: 600;
}
.console-user-email-top {
    font-size: 12px;
    color: #BDC1C6;
    font-weight: 400;
}

/* Breadcrumbs & Sub-Header */
.console-sub-header {
    margin-bottom: 16px;
}
.console-breadcrumb {
    font-size: 11.5px;
    color: #9AA0A6;
    margin-bottom: 4px;
}
.console-breadcrumb a {
    color: #8AB4F8;
    text-decoration: none;
}
.console-page-title-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid #2B3141;
    padding-bottom: 12px;
    margin-bottom: 12px;
}
.console-title {
    font-family: 'Google Sans', 'Roboto', sans-serif;
    font-size: 19px;
    font-weight: 500;
    color: #E8EAED;
    letter-spacing: -0.01em;
}
.console-desc-text {
    font-size: 12.5px;
    color: #9AA0A6;
    margin-top: 2px;
}
.console-desc-text a {
    color: #8AB4F8;
    text-decoration: none;
}
.console-desc-text a:hover {
    text-decoration: underline;
}

/* Action Buttons */
.stButton > button {
    border-radius: 4px !important;
    font-size: 12.5px !important;
    font-weight: 500 !important;
    padding: 5px 14px !important;
    min-height: 32px !important;
    transition: all 0.15s ease !important;
}
.stButton > button[kind="primary"] {
    background: #1A73E8 !important;
    color: #FFFFFF !important;
    border: 1px solid transparent !important;
}
.stButton > button[kind="primary"]:hover {
    background: #1B66C9 !important;
    box-shadow: 0 1px 3px rgba(0,0,0,0.3) !important;
}
.stButton > button[kind="secondary"] {
    background: #202534 !important;
    color: #BDC1C6 !important;
    border: 1px solid #363D4E !important;
}
.stButton > button[kind="secondary"]:hover {
    background: #272D3E !important;
    color: #E8EAED !important;
    border-color: #4B5569 !important;
}

/* Material Data Table Containers */
.console-table-container {
    background: #202534;
    border: 1px solid #2D3345;
    border-radius: 4px;
    margin-bottom: 20px;
    overflow-x: auto;
}
.console-table-header {
    padding: 10px 14px;
    border-bottom: 1px solid #2D3345;
    display: flex;
    align-items: center;
    justify-content: space-between;
}
.console-table-title {
    font-size: 14px;
    font-weight: 500;
    color: #E8EAED;
    display: flex;
    align-items: center;
    gap: 8px;
}
.console-table-counter {
    background: #293043;
    padding: 2px 7px;
    border-radius: 10px;
    font-size: 11px;
    color: #8AB4F8;
    font-weight: 500;
}

/* Dense Material Table Rows */
.console-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
    text-align: left;
}
.console-table th {
    background: #1A1F2C;
    color: #9AA0A6;
    font-weight: 500;
    font-size: 11.5px;
    padding: 8px 12px;
    border-bottom: 1px solid #2D3345;
    text-transform: uppercase;
    letter-spacing: 0.03em;
}
.console-table td {
    padding: 9px 12px;
    border-bottom: 1px solid #262B3B;
    color: #E8EAED;
    vertical-align: middle;
}
.console-table tr:hover td {
    background-color: #242A3A;
}

/* Status Badges with Pure CSS Dots */
.status-pill-green {
    background: rgba(129, 201, 149, 0.12);
    color: #81C995;
    border: 1px solid rgba(129, 201, 149, 0.3);
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
}
.status-pill-green::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #81C995;
    margin-right: 5px;
}
.status-pill-yellow {
    background: rgba(253, 214, 99, 0.12);
    color: #FDD663;
    border: 1px solid rgba(253, 214, 99, 0.3);
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
}
.status-pill-yellow::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #FDD663;
    margin-right: 5px;
}
.status-pill-red {
    background: rgba(242, 139, 130, 0.12);
    color: #F28B82;
    border: 1px solid rgba(242, 139, 130, 0.3);
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
}
.status-pill-red::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #F28B82;
    margin-right: 5px;
}
.status-pill-purple {
    background: rgba(168, 85, 247, 0.12);
    color: #C084FC;
    border: 1px solid rgba(168, 85, 247, 0.3);
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
}
.status-pill-purple::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #C084FC;
    margin-right: 5px;
}
.status-pill-gray {
    background: rgba(154, 160, 166, 0.12);
    color: #9AA0A6;
    border: 1px solid rgba(154, 160, 166, 0.3);
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 11px;
    display: inline-flex;
    align-items: center;
}
.status-pill-gray::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #9AA0A6;
    margin-right: 5px;
}

/* Source Channel Badges */
.source-pill-career {
    background: rgba(66, 133, 244, 0.12);
    color: #8AB4F8;
    border: 1px solid rgba(66, 133, 244, 0.3);
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
    white-space: nowrap;
}
.source-pill-career::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #8AB4F8;
    margin-right: 5px;
}
.source-pill-linkedin {
    background: rgba(10, 102, 194, 0.16);
    color: #70B5F9;
    border: 1px solid rgba(10, 102, 194, 0.4);
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
    white-space: nowrap;
}
.source-pill-linkedin::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #0A66C2;
    margin-right: 5px;
}
.source-pill-naukri {
    background: rgba(255, 122, 0, 0.14);
    color: #FF9E67;
    border: 1px solid rgba(255, 122, 0, 0.35);
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 500;
    display: inline-flex;
    align-items: center;
    white-space: nowrap;
}
.source-pill-naukri::before {
    content: "";
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #FF7A00;
    margin-right: 5px;
}

/* Skill Chips */
.chip-green {
    background: rgba(129, 201, 149, 0.1);
    color: #81C995;
    border: 1px solid rgba(129, 201, 149, 0.2);
    padding: 1px 6px;
    border-radius: 3px;
    font-size: 11px;
    font-family: 'JetBrains Mono', monospace;
    margin-right: 4px;
    margin-bottom: 2px;
    display: inline-block;
}
.chip-red {
    background: rgba(242, 139, 130, 0.1);
    color: #F28B82;
    border: 1px solid rgba(242, 139, 130, 0.2);
    padding: 1px 6px;
    border-radius: 3px;
    font-size: 11px;
    font-family: 'JetBrains Mono', monospace;
    margin-right: 4px;
    margin-bottom: 2px;
    display: inline-block;
}
.chip-purple {
    background: rgba(168, 85, 247, 0.1);
    color: #C084FC;
    border: 1px solid rgba(168, 85, 247, 0.2);
    padding: 1px 6px;
    border-radius: 3px;
    font-size: 11px;
    font-family: 'JetBrains Mono', monospace;
    margin-right: 4px;
    margin-bottom: 2px;
    display: inline-block;
}

/* Metric KPI Mini Cards */
.console-metric-box {
    background: #202534;
    border: 1px solid #2D3345;
    border-radius: 4px;
    padding: 10px 14px;
}
.console-metric-val {
    font-size: 20px;
    font-weight: 600;
    color: #E8EAED;
}
.console-metric-lbl {
    font-size: 11px;
    color: #9AA0A6;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-top: 2px;
}

/* Career Job ID Pill Badge */
.job-id-pill {
    background: rgba(26, 115, 232, 0.12);
    color: #8AB4F8 !important;
    border: 1px solid rgba(138, 180, 248, 0.35);
    padding: 3px 8px;
    border-radius: 4px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    font-weight: 600;
    text-decoration: none !important;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    white-space: nowrap;
    transition: all 0.15s ease;
}
.job-id-pill:hover {
    background: rgba(26, 115, 232, 0.25);
    border-color: #8AB4F8;
    color: #FFFFFF !important;
    text-decoration: underline !important;
}

/* Direct Job Apply Button */
.btn-direct-apply {
    background: #1A73E8;
    color: #FFFFFF !important;
    padding: 5px 12px;
    border-radius: 4px;
    font-size: 11.5px;
    font-weight: 500;
    text-decoration: none !important;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    white-space: nowrap;
    border: 1px solid #1A73E8;
    transition: all 0.15s ease;
}
.btn-direct-apply:hover {
    background: #1B66C9;
    border-color: #1B66C9;
    color: #FFFFFF !important;
}

/* Deep Analyse & Optimize Button */
.btn-deep-tailor {
    background: #1E3A8A;
    color: #FFFFFF !important;
    padding: 5px 11px;
    border-radius: 4px;
    font-size: 11.5px;
    font-weight: 500;
    text-decoration: none !important;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    white-space: nowrap;
    border: 1px solid #3B82F6;
    margin-left: 6px;
    transition: all 0.15s ease;
}
.btn-deep-tailor:hover {
    background: #2563EB;
    border-color: #60A5FA;
    color: #FFFFFF !important;
}

/* Framing Opportunity Callout Card */
.framing-card {
    background: rgba(30, 58, 138, 0.2);
    border: 1px solid #3B82F6;
    border-radius: 6px;
    padding: 14px 18px;
    margin-bottom: 16px;
}
.framing-badge {
    background: #2563EB;
    color: #FFFFFF;
    font-size: 10.5px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 3px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    display: inline-block;
    margin-bottom: 6px;
}
.framing-item {
    background: #202534;
    border: 1px solid #2D3345;
    border-radius: 4px;
    padding: 10px 14px;
    margin-top: 8px;
}

/* Streamlit Inputs Dark Material styling */
div[data-baseweb="select"] > div {
    background-color: #202534 !important;
    border-color: #363D4E !important;
    border-radius: 4px !important;
    font-size: 13px !important;
    color: #E8EAED !important;
}
div[data-baseweb="input"] > div {
    background-color: #202534 !important;
    border-color: #363D4E !important;
    border-radius: 4px !important;
    font-size: 13px !important;
    color: #E8EAED !important;
}

/* ATS Document Paper Preview Sheet (Live Render) */
.ats-preview-sheet {
    background: #FFFFFF !important;
    color: #0F172A !important;
    border-radius: 4px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.45);
    padding: 30px 34px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 11.5px;
    line-height: 1.5;
    border: 1px solid #CBD5E1;
    max-height: 850px;
    overflow-y: auto;
}
.ats-preview-header-bar {
    background: #EFF6FF;
    border: 1px solid #BFDBFE;
    border-radius: 3px;
    padding: 5px 8px;
    text-align: center;
    font-size: 9.5px;
    font-weight: 700;
    color: #1D4ED8;
    letter-spacing: 0.05em;
    margin-bottom: 14px;
}
.ats-name {
    font-size: 18px;
    font-weight: 700;
    color: #0F172A;
    text-align: center;
    margin: 0 0 3px 0;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}
.ats-contact-line {
    font-size: 10px;
    color: #475569;
    text-align: center;
    margin-bottom: 8px;
}
.ats-hr {
    border: none;
    border-top: 1px solid #CBD5E1;
    margin: 8px 0;
}
.ats-section-title {
    font-size: 11px;
    font-weight: 700;
    color: #1E3A8A;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-top: 12px;
    margin-bottom: 4px;
    border-bottom: 1px solid #CBD5E1;
    padding-bottom: 2px;
}
.ats-job-header {
    display: flex;
    justify-content: space-between;
    font-size: 11px;
    font-weight: 700;
    color: #0F172A;
    margin-top: 7px;
    margin-bottom: 2px;
}
.ats-bullet {
    display: flex;
    align-items: flex-start;
    margin-bottom: 3.5px;
    font-size: 10.8px;
    color: #334155;
    line-height: 1.45;
}
.ats-bullet-dot {
    margin-right: 6px;
    color: #1E3A8A;
    font-size: 9px;
    line-height: 1.5;
}
.ats-body-p {
    font-size: 10.8px;
    color: #334155;
    margin: 3px 0 6px 0;
    line-height: 1.45;
}

/* =========================================================================
   Mobile Viewport Responsive Alignment & Controls (< 768px)
   ========================================================================= */
@media screen and (max-width: 768px) {
    /* Mobile main container margins & padding */
    .block-container {
        padding-top: 0.5rem !important;
        padding-bottom: 2rem !important;
        padding-left: 0.6rem !important;
        padding-right: 0.6rem !important;
        max-width: 100% !important;
    }

    /* Top App Bar on Mobile */
    .console-top-bar {
        height: auto !important;
        min-height: 44px !important;
        padding: 6px 10px !important;
        flex-wrap: wrap !important;
        gap: 6px !important;
        margin-bottom: 12px !important;
    }
    .console-project-pill {
        display: none !important;
    }
    .console-user-email-top {
        display: none !important;
    }
    .console-logo-title {
        font-size: 14px !important;
    }
    .console-hamburger-btn {
        width: 36px !important;
        height: 36px !important;
        min-width: 36px !important;
        min-height: 36px !important;
    }

    /* Streamlit Columns responsive stacking on Mobile */
    [data-testid="column"] {
        width: 100% !important;
        flex: 1 1 100% !important;
        min-width: 100% !important;
        margin-bottom: 6px !important;
    }

    /* Metric Boxes Grid on Mobile (2 per row instead of 6 squished columns) */
    [data-testid="stHorizontalBlock"]:has(.console-metric-box) {
        display: grid !important;
        grid-template-columns: repeat(2, 1fr) !important;
        gap: 6px !important;
    }
    [data-testid="stHorizontalBlock"]:has(.console-metric-box) > div {
        width: 100% !important;
        min-width: 0 !important;
    }
    .console-metric-box {
        padding: 8px 10px !important;
        margin-bottom: 4px !important;
    }
    .console-metric-val {
        font-size: 1.2rem !important;
    }
    .console-metric-lbl {
        font-size: 10px !important;
    }

    /* Responsive Data Tables with smooth horizontal touch-scrolling */
    .console-table-wrap,
    .console-table-container,
    .job-table-wrap,
    table {
        display: block !important;
        width: 100% !important;
        overflow-x: auto !important;
        -webkit-overflow-scrolling: touch !important;
    }

    /* Action buttons: full-width and touch-friendly */
    .stButton > button {
        width: 100% !important;
        min-height: 40px !important;
        font-size: 13px !important;
    }

    /* Mobile Sidebar overlay */
    section[data-testid="stSidebar"] {
        width: 85vw !important;
        max-width: 320px !important;
        box-shadow: 4px 0 20px rgba(0,0,0,0.7) !important;
    }

    /* Page title & subheader */
    .console-title {
        font-size: 16px !important;
    }
    .console-page-title-row {
        flex-direction: column !important;
        align-items: flex-start !important;
        gap: 6px !important;
    }
    .console-desc-text {
        font-size: 11.5px !important;
    }
}

/* In-Column Table Filters Compact Alignment */
div[data-testid="column"] div[data-testid="stTextInput"] input,
div[data-testid="column"] div[data-testid="stSelectbox"] div[data-baseweb="select"] {
    background-color: #151A26 !important;
    border: 1px solid #28354E !important;
    border-radius: 4px !important;
    font-size: 11.5px !important;
    color: #E8EAED !important;
    height: 32px !important;
    min-height: 32px !important;
}
div[data-testid="column"] div[data-testid="stTextInput"] input:focus,
div[data-testid="column"] div[data-testid="stSelectbox"] div[data-baseweb="select"]:focus-within {
    border-color: #4285F4 !important;
    box-shadow: 0 0 0 1px #4285F4 !important;
}
div[data-testid="column"] div[data-testid="stTextInput"],
div[data-testid="column"] div[data-testid="stSelectbox"] {
    margin-bottom: 3px !important;
}

/* 3/4 Screen Modal for Job Details & Complete JD */
.jd-modal-overlay {
    position: fixed;
    top: 0;
    left: 0;
    width: 100vw;
    height: 100vh;
    background: rgba(10, 14, 22, 0.85);
    backdrop-filter: blur(6px);
    z-index: 9999999;
    display: none;
    align-items: center;
    justify-content: center;
    padding: 24px;
    box-sizing: border-box;
}
.jd-modal-overlay:target {
    display: flex !important;
}
.jd-modal-backdrop {
    position: absolute;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    z-index: 1;
    cursor: default;
}
.jd-modal-box {
    position: relative;
    z-index: 2;
    width: 75vw !important;
    max-width: 75vw !important;
    max-height: 85vh !important;
    background: #171C28 !important;
    border: 1px solid #28354E !important;
    border-radius: 8px !important;
    padding: 24px 28px !important;
    overflow-y: auto !important;
    box-shadow: 0 16px 50px rgba(0, 0, 0, 0.85) !important;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    gap: 14px;
}
@media screen and (max-width: 900px) {
    .jd-modal-box {
        width: 94vw !important;
        max-width: 94vw !important;
        padding: 16px !important;
    }
}
.jd-modal-header {
    border-bottom: 1px solid #28354E;
    padding-bottom: 12px;
}
.jd-modal-close {
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid #374151;
    color: #E8EAED !important;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 15px;
    font-weight: 700;
    text-decoration: none !important;
    transition: all 0.2s ease;
    cursor: pointer;
    flex-shrink: 0;
}
.jd-modal-close:hover {
    background: #DC2626;
    border-color: #EF4444;
    color: #FFFFFF !important;
    transform: scale(1.1);
}
.role-info-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: rgba(66, 133, 244, 0.16);
    color: #8AB4F8 !important;
    border: 1px solid rgba(138, 180, 248, 0.35);
    font-size: 11px;
    font-weight: 700;
    text-decoration: none !important;
    margin-left: 6px;
    transition: all 0.15s ease;
    vertical-align: middle;
    cursor: pointer;
    flex-shrink: 0;
}
.role-info-icon:hover {
    background: #1A73E8;
    color: #FFFFFF !important;
    border-color: #8AB4F8;
    transform: scale(1.15);
}
.jd-meta-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 10px;
    background: rgba(255, 255, 255, 0.02);
    border: 1px solid #28354E;
    border-radius: 6px;
    padding: 12px 16px;
}
@media screen and (max-width: 768px) {
    .jd-meta-grid {
        grid-template-columns: repeat(2, 1fr);
    }
}
.jd-meta-item {
    display: flex;
    flex-direction: column;
    gap: 2px;
}
.jd-meta-label {
    font-size: 10px;
    color: #9AA0A6;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}
.jd-meta-value {
    font-size: 12.5px;
    font-weight: 500;
    color: #E8EAED;
}
.jd-raw-text {
    white-space: pre-wrap;
    font-family: 'Roboto', sans-serif;
    font-size: 12px;
    line-height: 1.6;
    color: #D1D5DB;
    background: #111622;
    border: 1px solid #232B3E;
    border-radius: 6px;
    padding: 16px 20px;
    max-height: 380px;
    overflow-y: auto;
}
</style>
"""
render_html(CONSOLE_THEME_CSS)

# -----------------------------------------------------------------------------
# Session State Initialization
# -----------------------------------------------------------------------------
DEFAULT_USER_EMAIL = os.getenv("DEFAULT_USER_EMAIL", "")
if not DEFAULT_USER_EMAIL:
    try:
        DEFAULT_USER_EMAIL = st.secrets.get("DEFAULT_USER_EMAIL", "")
    except Exception:
        DEFAULT_USER_EMAIL = ""

if "token" not in st.session_state:
    st.session_state.token = None
if "user_info" not in st.session_state:
    st.session_state.user_info = None
if "is_onboarded" not in st.session_state:
    st.session_state.is_onboarded = False
if "daily_jobs" not in st.session_state:
    st.session_state.daily_jobs = []
if "daily_groups" not in st.session_state:
    st.session_state.daily_groups = ["All"]
if "daily_companies" not in st.session_state:
    st.session_state.daily_companies = []
if "analysis_results" not in st.session_state:
    st.session_state.analysis_results = None

if "token" not in st.session_state:
    st.session_state.token = None
if "user_info" not in st.session_state:
    st.session_state.user_info = None
if "is_onboarded" not in st.session_state:
    st.session_state.is_onboarded = False

def get_auth_headers():
    return {"Authorization": f"Bearer {st.session_state.token}"} if st.session_state.token else {}

def load_daily_companies(target_count: int = 5000, force_refresh: bool = False):
    try:
        url = f"{API_BASE}/api/companies?count={target_count}"
        if force_refresh:
            url += "&refresh=true"
        r = requests.get(url, headers=get_auth_headers(), timeout=60)
        if r.status_code == 200:
            data = r.json()
            st.session_state.daily_jobs = data.get("jobs", [])
            st.session_state.daily_groups = data.get("available_groups", ["All"])
            st.session_state.daily_companies = data.get("available_companies", [])
            st.session_state.daily_channels = data.get("available_channels", ["All", "Career Page", "LinkedIn", "Naukri"])
            st.session_state.companies_load_error = None
        else:
            st.session_state.companies_load_error = f"API {r.status_code}: {r.text[:200]}"
    except Exception as ex:
        st.session_state.companies_load_error = str(ex)

def stream_agent_chat_response(payload: Dict[str, Any]):
    """
    Streams conversational responses from /api/tailor/chat while holding back
    tag prefixes cleanly so <<<UPDATED_DOCUMENT>>> updates session state silently.
    """
    r = requests.post(f"{API_BASE}/api/tailor/chat", json=payload, headers=get_auth_headers(), stream=True, timeout=60)
    if r.status_code != 200:
        yield f"Server Error: {r.text}"
        return

    doc_tag = "<<<UPDATED_DOCUMENT>>>"
    end_tag = "<<<END_UPDATED_DOCUMENT>>>"
    tail_hold = len(doc_tag)
    buf = ""
    emitted_len = 0
    in_doc = False
    doc_buf = ""

    for chunk in r.iter_content(chunk_size=128, decode_unicode=True):
        if not chunk:
            continue
        if in_doc:
            doc_buf += chunk
            continue

        buf += chunk
        if doc_tag in buf:
            in_doc = True
            pre_doc, post_doc = buf.split(doc_tag, 1)
            if len(pre_doc) > emitted_len:
                yield pre_doc[emitted_len:]
                emitted_len = len(pre_doc)
            doc_buf = post_doc
        else:
            safe_end = max(emitted_len, len(buf) - tail_hold)
            if safe_end > emitted_len:
                yield buf[emitted_len:safe_end]
                emitted_len = safe_end

    if not in_doc and len(buf) > emitted_len:
        yield buf[emitted_len:]

    if in_doc and doc_buf:
        new_doc = doc_buf.split(end_tag)[0].strip()
        if new_doc:
            st.session_state["_pending_new_doc"] = new_doc


# -----------------------------------------------------------------------------
# Component: Deep Analysis & Document Tailoring Workbench (Split-Screen Mode)
# -----------------------------------------------------------------------------
def render_deep_analysis_tab(user_email: str, user_name: str):
    st.markdown("<div style='font-size: 15px; font-weight: 500; color: #E8EAED; margin-bottom: 2px;'>Document Tailoring & Split-Screen Live Editor</div>", unsafe_allow_html=True)
    st.markdown("<div style='font-size: 12px; color: #9AA0A6; margin-bottom: 14px;'>Interactive side-by-side workbench: modify your authentic existing document with AI prompting and direct editing on the left, while watching the live ATS document preview update in real-time on the right.</div>", unsafe_allow_html=True)

    # 1. Collect analyzed jobs (including any Manual ATS Pro Analyzer targets)
    selected_jid = st.session_state.get("selected_tailor_job_id")
    manual_jobs = st.session_state.get("manual_ats_jobs", [])
    res = st.session_state.analysis_results
    if not res and not (selected_jid and str(selected_jid).startswith("MAN-")):
        try:
            with st.spinner("Evaluating profile against active requisitions..."):
                r = requests.post(f"{API_BASE}/api/analyze", json={"selected_group": "All"}, headers=get_auth_headers(), timeout=90)
                if r.status_code == 200:
                    st.session_state.analysis_results = r.json()
                    res = st.session_state.analysis_results
        except Exception:
            pass

    all_jobs = list(manual_jobs)
    if res:
        all_jobs.extend(res.get("exact_matches", []) + res.get("action_needed", []) + res.get("cross_domain", []) + res.get("divergent", []))
    if not all_jobs and st.session_state.daily_jobs:
        all_jobs = [j for j in st.session_state.daily_jobs if j.get("job_id") != "NO-ROLE-FOUND"]

    # Determine default selected job
    if selected_jid and not any(j.get("job_id") == selected_jid for j in all_jobs):
        matched_in_daily = [j for j in (st.session_state.daily_jobs or []) if j.get("job_id") == selected_jid]
        if matched_in_daily:
            all_jobs = matched_in_daily + all_jobs
        else:
            try:
                r_comp = requests.get(f"{API_BASE}/api/companies?count=5000", headers=get_auth_headers(), timeout=30)
                if r_comp.status_code == 200:
                    d_jobs = r_comp.json().get("jobs", [])
                    st.session_state.daily_jobs = d_jobs
                    matched = [j for j in d_jobs if j.get("job_id") == selected_jid]
                    if matched:
                        all_jobs = matched + all_jobs
            except Exception:
                pass

    if not all_jobs:
        st.warning("No analyzed jobs available. Please go to 'Results & Recommendations' or 'Analyse Companies' and run an analysis first.")
        return

    default_idx = 0
    job_options = []
    for idx, j in enumerate(all_jobs):
        jid = j.get("job_id", f"JOB-{idx}")
        label = f"[{j.get('match_score', 0)}%] {j.get('company_name')} — {j.get('title')} (#{jid})"
        job_options.append((label, j))
        if selected_jid and jid == selected_jid:
            default_idx = idx

    selected_tuple = st.selectbox(
        "Target Requisition for Document Tailoring",
        options=job_options,
        index=default_idx,
        format_func=lambda x: x[0],
        help="Select any target role from your matches to tailor your existing document."
    )
    selected_job = selected_tuple[1]
    j_id = selected_job.get("job_id", "N/A")
    st.session_state.selected_tailor_job_id = j_id

    # Target Job Context Card
    j_title = selected_job.get("title", "Target Position")
    j_comp = selected_job.get("company_name", "Target Company")
    j_group = selected_job.get("company_group", "MNC")
    j_chan = selected_job.get("source_channel") or CompanyService.get_channel_from_url(selected_job.get("job_apply_url", ""))
    j_score = selected_job.get("match_score", 0.0)
    j_loc = selected_job.get("location", "Global")
    j_mode = selected_job.get("work_mode", "Remote")
    j_exp = selected_job.get("experience_asked", "N/A")
    j_url = selected_job.get("job_apply_url") or selected_job.get("url") or "#"

    score_color = "#81C995" if j_score >= 75 else ("#FDD663" if j_score >= 60 else "#F28B82")
    source_pill = get_source_pill_html(j_chan)

    job_card_html = f"""
    <div style="background: #202534; border: 1px solid #2D3345; border-radius: 6px; padding: 12px 16px; margin-bottom: 14px;">
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
            <div>
                <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 2px;">
                    {source_pill}
                    <span class="status-pill-gray">{j_group}</span>
                    <span style="font-size: 11px; color: #9AA0A6;">#{j_id}</span>
                    <span style="font-size: 11px; color: #9AA0A6;">• {j_loc} • {j_mode} • Exp: {j_exp}</span>
                </div>
                <div style="font-size: 14.5px; font-weight: 600; color: #FFFFFF;">
                    {j_title} &nbsp;<span style="color: #8AB4F8; font-weight: 500;">@ {j_comp}</span>
                </div>
            </div>
            <div style="display: flex; align-items: center; gap: 14px;">
                <div style="text-align: right;">
                    <span style="font-size: 10px; color: #9AA0A6; text-transform: uppercase;">Alignment</span>
                    <div style="font-size: 19px; font-weight: 700; color: {score_color}; line-height: 1;">{j_score}%</div>
                </div>
                <a href="{j_url}" target="_blank" class="btn-direct-apply" style="font-size: 11px;" title="Direct Requisition Link #{j_id}">
                    View Requisition #{j_id} ↗
                </a>
            </div>
        </div>
    </div>
    """
    render_html(job_card_html)

    # Load candidate's authentic base document into session state for this job
    doc_state_key = f"active_doc_md_{j_id}"
    cur_doc = st.session_state.get(doc_state_key, "")
    if not cur_doc or "Targeted Focus (" in cur_doc or "(tel:" in cur_doc or "[+" in cur_doc:
        base_md = ""
        try:
            r = requests.get(f"{API_BASE}/api/profile/markdown", headers=get_auth_headers(), timeout=15)
            if r.status_code == 200:
                base_md = r.json().get("markdown", "")
        except Exception:
            pass
        if not base_md:
            base_md = get_candidate_base_markdown(user_email, "")
        st.session_state[doc_state_key] = clean_markdown_links(base_md)

    # Fetch framing analysis to guide user
    cache_key = f"tailor_analysis_{j_id}"
    if cache_key not in st.session_state:
        try:
            r = requests.post(
                f"{API_BASE}/api/tailor/analyze",
                json={"job_data": selected_job, "api_key": st.session_state.get("user_gemini_key")},
                headers=get_auth_headers(),
                timeout=15
            )
            if r.status_code == 200:
                st.session_state[cache_key] = r.json()
        except Exception:
            pass

    analysis_data = st.session_state.get(cache_key, {})
    framing_opps = analysis_data.get("framing_opportunities", [])

    # Top Gemini Key & Framing Hints Bar
    with st.expander("Gemini 2.0 Flash Configuration & Framing Advice", expanded=bool(framing_opps)):
        col_k1, col_k2 = st.columns([3, 1])
        with col_k1:
            entered_key = st.text_input(
                "Gemini API Key",
                value=st.session_state.get("user_gemini_key", ""),
                type="password",
                placeholder="Paste Gemini API Key (starts with AIza...)",
                key=f"api_key_input_{j_id}"
            )
        with col_k2:
            st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)
            if st.button("Save API Key", use_container_width=True, type="secondary", key=f"save_k_{j_id}"):
                if entered_key.strip():
                    try:
                        r = requests.post(f"{API_BASE}/api/user/api-key", json={"api_key": entered_key.strip()}, headers=get_auth_headers(), timeout=15)
                        if r.status_code == 200:
                            st.session_state.user_gemini_key = entered_key.strip()
                            st.success("Gemini API Key saved.")
                    except Exception as e:
                        st.error(f"Error: {e}")

        if framing_opps:
            opp_text = " • ".join([f"<b>{f['candidate_skill']}</b> ➔ expose as <b>{f['jd_skill']}</b>" for f in framing_opps])
            render_html(f"""
            <div style="background: rgba(30, 58, 138, 0.25); border: 1px solid #3B82F6; border-radius: 4px; padding: 10px 14px; margin-top: 8px;">
                <span class="framing-badge">Semantic Framing Opportunities</span>
                <div style="font-size: 11.5px; color: #E8EAED; margin-top: 4px;">{opp_text}</div>
                <div style="font-size: 11px; color: #9AA0A6; margin-top: 2px;">Your profile already has verified competency in these areas. Use the prompt box below or click 'Auto-Apply Framing Synonyms' to update your document wording.</div>
            </div>
            """)

    # -------------------------------------------------------------------------
    # SPLIT SCREEN LAYOUT: Left Editor & Prompting | Right Live View Preview
    # -------------------------------------------------------------------------
    col_editor, col_preview = st.columns([1.06, 1.14], gap="large")

    sanitized_portal = (j_chan or "Career_Page").replace(" ", "_")
    sanitized_filename = sanitize_filename(j_title, j_comp, sanitized_portal)

    with col_editor:
        st.markdown("<div style='font-size: 13.5px; font-weight: 500; color: #8AB4F8; margin-bottom: 2px;'>Document Intelligence & Conversational ATS Agent</div>", unsafe_allow_html=True)
        st.markdown(f"<div style='font-size: 11px; color: #9AA0A6; margin-bottom: 8px;'>Interactive AI assistant for <b>{j_title}</b> at <b>{j_comp}</b>. Ask questions, request ATS suggestions, or instruct document edits.</div>", unsafe_allow_html=True)

        # 1. Action Toolbar: Download PDF, Save to Drive, Reset
        col_act1, col_act2, col_act3 = st.columns([1.1, 1.3, 0.8])
        with col_act1:
            if st.button("Download Tailored PDF", type="primary", use_container_width=True, key=f"dl_pdf_btn_{j_id}"):
                with st.spinner("Compiling ATS PDF..."):
                    try:
                        pdf_bytes = compile_markdown_to_pdf(
                            md_text=st.session_state.get(doc_state_key, ""),
                            role_title=j_title,
                            company_name=j_comp,
                            portal=sanitized_portal
                        )
                        st.download_button(
                            label=f"Click to Save {sanitized_filename}",
                            data=pdf_bytes,
                            file_name=sanitized_filename,
                            mime="application/pdf",
                            type="primary",
                            use_container_width=True,
                            key=f"dl_actual_pdf_{j_id}"
                        )
                    except Exception as e:
                        st.error(f"PDF Error: {e}")

        with col_act2:
            if st.button("Save to Google Drive Backup", type="secondary", use_container_width=True, key=f"gdrive_save_btn_{j_id}"):
                with st.spinner("Syncing to Google Drive via Server API..."):
                    try:
                        r = requests.post(
                            f"{API_BASE}/api/tailor/drive-upload",
                            json={
                                "markdown_text": st.session_state.get(doc_state_key, ""),
                                "role_title": j_title,
                                "company_name": j_comp,
                                "portal": sanitized_portal
                            },
                            headers=get_auth_headers(),
                            timeout=45
                        )
                        if r.status_code == 200:
                            meta = r.json()
                            st.session_state[f"last_gdrive_meta_{j_id}"] = meta
                            st.rerun()
                        else:
                            st.error(f"Server upload error: {r.text}")
                    except Exception as e:
                        st.error(f"Google Drive Save Error: {e}")

        with col_act3:
            if st.button("Reset Document", type="secondary", use_container_width=True, key=f"reset_doc_{j_id}"):
                base_md = get_candidate_base_markdown(user_email, "")
                st.session_state[doc_state_key] = clean_markdown_links(base_md)
                st.info("Reset to authentic base document.")
                st.rerun()

        # Google Drive status card if upload was initiated
        meta = st.session_state.get(f"last_gdrive_meta_{j_id}")
        if meta:
            if meta.get("drive_status") == "success":
                st.success(f"Synced directly to Google Drive folder '{meta.get('drive_folder_name')}'!")
                f_url = meta.get("drive_file_url") or "#"
                d_url = meta.get("drive_folder_url") or "#"
                st.markdown(f"""
                <div style="background: rgba(30, 58, 138, 0.25); border: 1px solid #3B82F6; border-radius: 6px; padding: 10px 14px; margin-top: 6px; margin-bottom: 10px;">
                    <div style="font-size: 12.5px; font-weight: 600; color: #8AB4F8; margin-bottom: 4px;">Google Drive Cloud Document Ready</div>
                    <div style="font-size: 11px; color: #E8EAED; margin-bottom: 8px;">
                        Folder: <b>{meta.get('drive_folder_name')}</b><br>
                        File: <code>{meta.get('filename')}</code>
                    </div>
                    <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                        <a href="{f_url}" target="_blank" class="btn-direct-apply" style="font-size: 11px; text-decoration: none;">
                            View File in Drive ↗
                        </a>
                        <a href="{d_url}" target="_blank" class="btn-direct-apply" style="font-size: 11px; background: #334155; text-decoration: none;">
                            Open Drive Folder ↗
                        </a>
                    </div>
                </div>
                """, unsafe_allow_html=True)
            elif meta.get("drive_status") == "needs_auth":
                st.warning("Google Drive authentication required for direct cloud synchronization.")

        # 2. Strategic Prompts Pills
        st.markdown("<div style='font-size: 11px; font-weight: 500; color: #9AA0A6; margin-top: 8px; margin-bottom: 4px;'>Quick Strategy Actions:</div>", unsafe_allow_html=True)
        qcol1, qcol2 = st.columns(2)
        with qcol1:
            btn_ats = st.button("Improve ATS Score Strategy", key=f"q_ats_{j_id}", use_container_width=True)
            btn_syn = st.button("Apply Framing Synonyms", key=f"q_syn_{j_id}", use_container_width=True)
        with qcol2:
            btn_gap = st.button("Show Missing Technical Skills", key=f"q_gap_{j_id}", use_container_width=True)
            btn_sum = st.button(f"Tune Summary for {j_comp}", key=f"q_sum_{j_id}", use_container_width=True)

        # 3. Chat History Container
        chat_key = f"chat_history_{j_id}"
        if chat_key not in st.session_state or not st.session_state[chat_key]:
            matched_str = ", ".join(analysis_data.get("matched_skills", [])[:6]) or "Python, FastAPI, RAG"
            missing_str = ", ".join(analysis_data.get("missing_skills", [])[:5]) or "None detected"
            welcome_content = (
                f"Hello! I am your **JobRadar Career & ATS Optimization Agent** for **{j_title}** at **{j_comp}** ({j_chan}).\n\n"
                f"### Requisition Match & ATS Diagnosis\n"
                f"- **Alignment Score**: **{j_score}%**\n"
                f"- **Verified Passing Keywords**: `{matched_str}`\n"
                f"- **High-Impact Missing Keywords**: `{missing_str}`\n\n"
                f"### How I Can Help You\n"
                f"1. **ATS Score Strategy**: Ask me how to maximize your score and what corporate ATS parsers look for.\n"
                f"2. **Keyword Optimization**: Tell me *'Add ChromaDB to technical skills'* or *'Include Docker'*, and I will place it under **Core Technical Skills**.\n"
                f"3. **Company Alignment**: I can tailor your summary or highlight Corent Technology achievements for {j_comp}.\n\n"
                f"Ask me any question below, or click one of the quick strategy prompts!"
            )
            st.session_state[chat_key] = [
                {"role": "assistant", "content": welcome_content}
            ]

        chat_container = st.container(height=340)
        with chat_container:
            for msg in st.session_state[chat_key]:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

        # 4. Chat Input & Real-Time Streaming
        user_prompt = st.chat_input("Ask about this JD, request ATS advice, or instruct edits (e.g. 'Add ChromaDB')...", key=f"chat_in_{j_id}")
        
        action_prompt = None
        if btn_ats:
            action_prompt = "How can I improve my ATS score for this role?"
        elif btn_gap:
            action_prompt = "What skills are missing in my profile for this requisition?"
        elif btn_syn:
            action_prompt = "Apply framing synonyms to improve ATS keyword matching."
        elif btn_sum:
            action_prompt = f"Tune my professional summary for {j_comp}."

        prompt_to_run = user_prompt or action_prompt
        if prompt_to_run:
            st.session_state[chat_key].append({"role": "user", "content": prompt_to_run})
            with chat_container:
                with st.chat_message("user"):
                    st.markdown(prompt_to_run)
                
                with st.chat_message("assistant"):
                    payload = {
                        "message": prompt_to_run,
                        "history": [{"role": m["role"], "content": m["content"]} for m in st.session_state[chat_key][:-1]],
                        "job_data": selected_job,
                        "existing_markdown": st.session_state.get(doc_state_key, ""),
                        "api_key": st.session_state.get("user_gemini_key")
                    }

                    reply_text = st.write_stream(stream_agent_chat_response(payload))
                    st.session_state[chat_key].append({"role": "assistant", "content": reply_text})
                    
                    if "_pending_new_doc" in st.session_state:
                        st.session_state[doc_state_key] = clean_markdown_links(st.session_state.pop("_pending_new_doc"))
                        st.rerun()

        # 5. Hidden-by-default Manual Markdown Editor
        st.markdown("<div style='margin-top: 10px;'></div>", unsafe_allow_html=True)
        show_manual = st.checkbox("Manual Edit (Show Markdown Source)", value=False, key=f"manual_edit_{j_id}")
        if show_manual:
            st.markdown("<div style='font-size: 11px; color: #9AA0A6; margin-bottom: 2px;'><b>Markdown Source Editor</b> (Direct manual edits reflect in live preview immediately):</div>", unsafe_allow_html=True)
            cur_md = st.session_state.get(doc_state_key, "")
            direct_text = st.text_area("Markdown Source", value=cur_md, height=360, key=f"manual_text_{j_id}", label_visibility="collapsed")
            if direct_text != cur_md:
                st.session_state[doc_state_key] = direct_text
                st.rerun()

    with col_preview:
        live_header_html = """
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
            <div>
                <span style="font-size: 13.5px; font-weight: 500; color: #81C995;">Live ATS Document Preview</span>
                <span style="font-size: 11px; color: #9AA0A6; margin-left: 6px;">(Real-Time Render)</span>
            </div>
            <span class="status-pill-green" style="font-size: 10px;">Live Sync Active</span>
        </div>
        """
        render_html(live_header_html)

        active_md = st.session_state.get(doc_state_key, "")
        preview_html = markdown_to_live_preview_html(
            md_text=active_md,
            role_title=j_title,
            company_name=j_comp,
            portal=sanitized_portal
        )
        render_html(preview_html)

def _validate_llm_key_live(provider: str, api_key: str) -> tuple:
    """Validates key via backend /api/user/validate-key first (fresh container), reloading local module if offline."""
    active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
    clean_k = (api_key or "").strip()
    try:
        r_val = requests.post(
            f"{active_api}/api/user/validate-key",
            json={"api_key": clean_k, "provider": (provider or "").lower()},
            timeout=20,
        )
        if r_val.status_code == 200:
            data = r_val.json()
            return bool(data.get("valid")), str(data.get("message", ""))
    except Exception:
        pass
    import importlib
    import core.ai_role_generator as _arg_mod
    importlib.reload(_arg_mod)
    return _arg_mod.AIRoleGenerator.validate_llm_key(provider, clean_k)


# -----------------------------------------------------------------------------
# Auth / Sign-In View (JobRadar Console Style)
# -----------------------------------------------------------------------------
def render_login():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<br><br>", unsafe_allow_html=True)
        login_header = """
        <div style="text-align: center; margin-bottom: 20px;">
            <div style="display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; background: #1A73E8; border-radius: 6px; margin-bottom: 12px; font-weight: 700; color: #FFFFFF; font-size: 16px; letter-spacing: 0.05em;">
                JR
            </div>
            <div style="font-family: 'Google Sans', sans-serif; font-size: 1.6rem; font-weight: 600; color: #E8EAED;">
                JobRadar Console
            </div>
            <div style="font-size: 12.5px; color: #9AA0A6; margin-top: 4px;">
                Authorized Account Sign In
            </div>
        </div>
        """
        render_html(login_header)

        with st.container(border=True):
            st.markdown("<div style='font-weight: 500; font-size: 14px; margin-bottom: 4px;'>Account Sign In</div>", unsafe_allow_html=True)
            st.markdown("<div style='font-size: 12px; color: #9AA0A6; margin-bottom: 14px;'>Enter your authorized account email and details to access the console.</div>", unsafe_allow_html=True)
            
            with st.form("signin_form"):
                email = st.text_input("Account Email", value="", placeholder="name@example.com")
                admin_name = st.text_input("Full Name (Optional)", value="", placeholder="Enter your full name")
                submitted = st.form_submit_button("Sign In to Console", use_container_width=True, type="primary")
                if submitted:
                    clean_email = (email or "").strip().lower()
                    clean_name = (admin_name or "").strip()
                    if not clean_email:
                        st.error("Please enter your account email.")
                    else:
                        active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
                        try:
                            payload = {"email": clean_email}
                            if clean_name:
                                payload["name"] = clean_name
                            r = None
                            last_conn_err = None
                            for attempt in range(2):
                                try:
                                    r = requests.post(f"{active_api}/api/auth/dev-login", json=payload, timeout=20)
                                    break
                                except requests.exceptions.RequestException as req_err:
                                    last_conn_err = req_err
                                    if attempt == 0:
                                        time.sleep(0.8)
                            if r is None:
                                raise last_conn_err
                            if r.status_code == 200:
                                data = r.json()
                                st.session_state.token = data["token"]
                                st.session_state.user_info = data
                                st.session_state.is_onboarded = data["is_onboarded"]
                                st.session_state.logged_out = False
                                st.session_state["_sync_auth_cookie"] = True
                                st.session_state.onboard_yaml = None
                                st.session_state.onboard_meta = None
                                st.session_state.reupload_yaml = None
                                st.session_state.reupload_meta = None
                                st.session_state.analysis_results = None
                                st.session_state.last_uploaded_doc_name = None
                                st.session_state.last_reuploaded_doc_name = None
                                st.rerun()
                            elif r.status_code == 403:
                                st.error("Access Denied: Account is not authorized. Please contact your system administrator for access.")
                            else:
                                st.error(f"Sign-in failed ({r.status_code}): {r.text}")
                        except Exception as e:
                            st.error(f"Cannot connect to API service: {e}")

def _rebuild_analysis_buckets(all_results: List[Dict[str, Any]], total_override: Optional[int] = None) -> Dict[str, Any]:
    """Rebuilds sorted score-bracket buckets from incremental or completed Pro ATS results."""
    exact_matches, action_needed, cross_domain, divergent, no_openings = [], [], [], [], []
    for it in all_results:
        cat = it.get("match_category", "")
        if it.get("is_cross_domain") or cat == "Cross-Domain Opportunity":
            cross_domain.append(it)
        elif cat == "Exact Match" or float(it.get("ats_score") or it.get("match_score") or 0) >= 75.0:
            exact_matches.append(it)
        elif cat == "Action Needed" or float(it.get("ats_score") or it.get("match_score") or 0) >= 60.0:
            action_needed.append(it)
        else:
            divergent.append(it)

    for bucket in (exact_matches, action_needed, cross_domain, divergent):
        bucket.sort(key=lambda x: float(x.get("ats_score") or x.get("match_score") or 0), reverse=True)

    sorted_all = sorted(all_results, key=lambda x: float(x.get("ats_score") or x.get("match_score") or 0), reverse=True)
    return {
        "total_analyzed": total_override if total_override is not None else len(all_results),
        "exact_matches_count": len(exact_matches),
        "action_needed_count": len(action_needed),
        "cross_domain_count": len(cross_domain),
        "divergent_count": len(divergent),
        "no_openings_count": len(no_openings),
        "exact_matches": exact_matches,
        "action_needed": action_needed,
        "cross_domain": cross_domain,
        "divergent": divergent,
        "no_openings": no_openings,
        "all_results": sorted_all,
    }


def _load_cached_analysis_state(include_results: bool = True) -> Dict[str, Any]:
    """Queries /api/analyze/cached for today's cached evaluation & newly synced jobs delta."""
    active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
    try:
        req_params = {"include_results": "true" if include_results else "false"}
        if include_results:
            req_params["compact"] = "true"
        r = requests.get(
            f"{active_api}/api/analyze/cached",
            params=req_params,
            headers=get_auth_headers(),
            timeout=45 if include_results else 25,
        )
        st.session_state["analysis_cache_checked_at"] = time.time()
        if r.status_code != 200:
            return st.session_state.get("analysis_cache_meta", {})
        data = r.json()
        meta = {
            "status": data.get("status", "IDLE"),
            "has_cached_results": bool(data.get("has_cached_results")),
            "evaluated_today": bool(data.get("evaluated_today")),
            "last_analyzed_at": data.get("last_analyzed_at"),
            "active_jobs_in_db": data.get("active_jobs_in_db", 0),
            "evaluated_jobs_count": data.get("evaluated_jobs_count", 0),
            "new_jobs_available": bool(data.get("new_jobs_available")),
            "new_jobs_count": int(data.get("new_jobs_count", 0) or 0),
        }
        st.session_state["analysis_cache_meta"] = meta
        if include_results and data.get("has_cached_results") and isinstance(data.get("results"), dict):
            raw_res = data["results"]
            if "exact_matches" not in raw_res and "all_results" in raw_res:
                st.session_state.analysis_results = _rebuild_analysis_buckets(
                    raw_res.get("all_results") or [],
                    total_override=raw_res.get("total_analyzed"),
                )
            else:
                st.session_state.analysis_results = raw_res
            st.session_state["bg_analysis_running"] = False
            st.session_state["bg_analysis_error"] = None
        if meta["status"] == "RUNNING":
            _poll_background_analysis_once()
        return meta
    except Exception:
        return st.session_state.get("analysis_cache_meta", {})


def _init_bg_running_state(meta: Dict[str, Any], navigate_to_results: bool) -> None:
    """Initializes Streamlit session state for an active background analysis run."""
    st.session_state["bg_analysis_running"] = True
    st.session_state["bg_analysis_task_id"] = meta.get("task_id")
    st.session_state["bg_analysis_since"] = 0
    st.session_state["bg_analysis_stream_items"] = []
    st.session_state["bg_analysis_stage"] = meta.get("stage", "Starting Pro ATS audit in background...")
    st.session_state["bg_analysis_total"] = meta.get("total", 0)
    st.session_state["bg_analysis_completed"] = meta.get("completed", 0)
    st.session_state["bg_analysis_pct"] = meta.get("progress_pct", 0)
    st.session_state["bg_analysis_error"] = None
    st.session_state.analysis_results = _rebuild_analysis_buckets([], total_override=0)
    if navigate_to_results:
        st.session_state.nav_selection = "Results & Recommendations"


def _start_background_analysis_job(
    payload: Dict[str, Any],
    navigate_to_results: bool = True,
    force: bool = False,
) -> bool:
    """Dispatches non-blocking /api/analyze/start (respecting daily cache unless force=True)."""
    active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
    req_payload = dict(payload or {})
    if "force" not in req_payload:
        req_payload["force"] = bool(force)
    headers = get_auth_headers()
    try:
        r = None
        for attempt in range(2):
            try:
                r = requests.post(
                    f"{active_api}/api/analyze/start",
                    json=req_payload,
                    headers=headers,
                    timeout=35,
                )
                break
            except requests.exceptions.Timeout:
                # Check whether backend actually accepted and began running the task
                try:
                    chk = requests.get(
                        f"{active_api}/api/analyze/status",
                        params={"since_index": 0},
                        headers=headers,
                        timeout=20,
                    )
                    if chk.status_code == 200:
                        chk_data = chk.json()
                        if str(chk_data.get("status", "")).upper() == "RUNNING":
                            _init_bg_running_state(chk_data, navigate_to_results)
                            return True
                except Exception:
                    pass
                if attempt == 1:
                    raise

        if r is not None and r.status_code in (200, 202):
            meta = r.json()
            if meta.get("cached") or str(meta.get("status", "")).upper() == "COMPLETED":
                st.session_state["bg_analysis_running"] = False
                st.session_state["bg_analysis_error"] = None
                _load_cached_analysis_state(include_results=True)
                if navigate_to_results:
                    st.session_state.nav_selection = "Results & Recommendations"
                return True
            _init_bg_running_state(meta, navigate_to_results)
            return True
        if r is not None and r.status_code == 404:
            # Fallback to synchronous endpoint only if older backend lacks /start
            r_sync = requests.post(f"{active_api}/api/analyze", json=req_payload, headers=headers, timeout=90)
            if r_sync.status_code == 200:
                st.session_state.analysis_results = r_sync.json()
                st.session_state["bg_analysis_running"] = False
                if navigate_to_results:
                    st.session_state.nav_selection = "Results & Recommendations"
                return True
        if r is not None:
            st.error(f"Analysis start error ({r.status_code}): {r.text}")
        return False
    except Exception as ex:
        st.error(f"Could not start background analysis: {ex}")
        return False


def _poll_background_analysis_once() -> bool:
    """Fetches newly evaluated Pro ATS items from /api/analyze/status incrementally."""
    active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
    since_idx = int(st.session_state.get("bg_analysis_since", 0) or 0)
    try:
        r = requests.get(
            f"{active_api}/api/analyze/status",
            params={"since_index": since_idx},
            headers=get_auth_headers(),
            timeout=25,
        )
        if r.status_code != 200:
            return False
        st_data = r.json()
        status_str = st_data.get("status", "IDLE")
        st.session_state["bg_analysis_stage"] = st_data.get("stage", "")
        st.session_state["bg_analysis_total"] = st_data.get("total", 0)
        st.session_state["bg_analysis_completed"] = st_data.get("completed", 0)
        st.session_state["bg_analysis_pct"] = st_data.get("progress_pct", 0)
        st.session_state["bg_analysis_error"] = st_data.get("error")

        new_items = st_data.get("new_items") or []
        stream_acc = list(st.session_state.get("bg_analysis_stream_items") or [])
        if new_items:
            stream_acc.extend(new_items)
            st.session_state["bg_analysis_stream_items"] = stream_acc
        st.session_state["bg_analysis_since"] = st_data.get("next_index", len(stream_acc))

        if stream_acc or status_str == "COMPLETED":
            tot = st_data.get("total") or len(stream_acc)
            st.session_state.analysis_results = _rebuild_analysis_buckets(stream_acc, total_override=tot if status_str == "COMPLETED" else len(stream_acc))

        if status_str in ("COMPLETED", "FAILED", "CANCELLED", "IDLE"):
            was_running = bool(st.session_state.get("bg_analysis_running"))
            st.session_state["bg_analysis_running"] = False
            if was_running and status_str == "COMPLETED":
                st.session_state["analysis_cache_checked_at"] = 0
                _load_cached_analysis_state(include_results=False)
            return was_running
        st.session_state["bg_analysis_running"] = True
        return True
    except Exception:
        return False


def _preload_manual_ats_from_job(item: Dict[str, Any]):
    """Seeds Manual ATS Pro Analyzer state from any evaluated table row so user can rework immediately."""
    if not item:
        return
    jid = item.get("job_id") or "manual"
    st.session_state["manual_ats_role_in"] = item.get("title", "")
    st.session_state["manual_ats_comp_in"] = item.get("company_name", "")
    st.session_state["manual_ats_jd_text"] = item.get("raw_description") or item.get("raw_markdown") or ""
    st.session_state.pop("manual_ats_role_widget", None)
    st.session_state.pop("manual_ats_comp_widget", None)
    st.session_state.pop("manual_ats_jd_widget", None)

    pro_rep = item.get("pro_ats_report")
    if pro_rep:
        full_rep = dict(pro_rep)
        full_rep["parsed_job_data"] = {
            "job_id": jid,
            "title": item.get("title", "Target Role"),
            "company_name": item.get("company_name", "Target Company"),
            "location": item.get("location", "Not Specified"),
            "work_mode": item.get("work_mode", "Hybrid / Remote"),
            "experience_asked": item.get("experience_asked", "N/A"),
            "min_exp": item.get("min_exp"),
            "max_exp": item.get("max_exp"),
            "must_have_skills": item.get("must_have_skills") or (pro_rep.get("parsed_job_data") or {}).get("must_have_skills") or [],
            "nice_to_have_skills": item.get("nice_to_have_skills") or (pro_rep.get("parsed_job_data") or {}).get("nice_to_have_skills") or [],
            "skills_required": item.get("skills_required", []),
            "source_channel": item.get("source_channel", "Career Page"),
            "url": item.get("job_apply_url") or item.get("url") or "",
            "raw_description": item.get("raw_description") or item.get("raw_markdown") or "",
            "match_score": pro_rep.get("overall_score", item.get("ats_score", 0)),
        }
        st.session_state["manual_ats_report"] = full_rep
        st.session_state["manual_ats_baseline_score"] = full_rep["overall_score"]
        st.session_state["manual_ats_score_history"] = [{
            "step": 0,
            "label": "Initial ATS Scan",
            "score_before": full_rep["overall_score"],
            "score": full_rep["overall_score"],
            "delta": 0.0,
            "changes": [f"Loaded from {item.get('company_name')} evaluation ({len(full_rep.get('findings', []))} findings)."],
            "engine": full_rep.get("audit_engine", "Pro ATS Engine"),
        }]
        st.session_state["manual_ats_resolved_ids"] = []
        st.session_state["manual_ats_skipped_ids"] = []
        mj_list = [j for j in st.session_state.get("manual_ats_jobs", []) if j.get("job_id") != jid]
        mj_list.insert(0, dict(full_rep["parsed_job_data"]))
        st.session_state["manual_ats_jobs"] = mj_list
    else:
        st.session_state.pop("manual_ats_report", None)
        st.session_state.pop("manual_ats_score_history", None)
        st.session_state.pop("manual_ats_baseline_score", None)


# -----------------------------------------------------------------------------
# Main Application Console (High-Density JobRadar Console)
# -----------------------------------------------------------------------------
def _sync_browser_auth_cookie(token_val: Optional[str]):
    """Persists or clears the active JWT in browser cookie so deep links/refreshes do not force re-login."""
    import urllib.parse
    if token_val:
        enc = urllib.parse.quote(str(token_val), safe="")
        js_stmt = f'pDoc.cookie = "jr_auth_token={enc}; path=/; max-age=86400; SameSite=Lax";'
    else:
        js_stmt = 'pDoc.cookie = "jr_auth_token=; path=/; max-age=0; SameSite=Lax";'
    components.html(
        f"""
        <!-- cookie:{time.time_ns()} -->
        <script>
        (function() {{
            const pDoc = window.parent && window.parent.document;
            if (pDoc) {{ {js_stmt} }}
        }})();
        </script>
        """,
        height=0,
        width=0,
    )


def _reset_manual_ats_job_fields():
    """Resets job-specific Manual ATS Pro inputs while keeping the user's loaded candidate document."""
    for k in (
        "manual_ats_role_in",
        "manual_ats_comp_in",
        "manual_ats_jd_text",
        "manual_ats_role_widget",
        "manual_ats_comp_widget",
        "manual_ats_jd_widget",
        "manual_ats_report",
        "manual_ats_score_history",
        "manual_ats_baseline_score",
        "manual_ats_resolved_ids",
        "manual_ats_skipped_ids",
        "manual_ats_pdf_ready",
        "_loaded_ats_qid",
        "manual_ats_last_jd_file",
    ):
        st.session_state.pop(k, None)


def render_main_dashboard():
    if st.session_state.pop("_sync_auth_cookie", False) and st.session_state.get("token"):
        _sync_browser_auth_cookie(st.session_state.token)

    # Automatically load active job catalog once per session without forcing redundant refreshes
    if not st.session_state.daily_jobs:
        load_daily_companies(target_count=5000, force_refresh=False)

    u_info = st.session_state.user_info or {}
    user_name = u_info.get("display_name", "Candidate")
    user_email = u_info.get("email", "")
    current_uid = u_info.get("id") or user_email
    first_letter = user_name[0].upper() if user_name else "U"

    # Check deep-link query parameters
    if "nav" in st.query_params:
        target_nav = str(st.query_params.get("nav", "")).replace("+", " ")
        valid_navs = [
            "Manual ATS Pro Analyzer",
            "Analyse Companies",
            "Results & Recommendations",
            "Deep Analysis & Tailoring",
            "Candidate Profile",
            "Settings & Re-upload",
            "Monitored Companies",
            "Job Sync Engine"
        ]
        for v in valid_navs:
            if (
                v.lower() == target_nav.lower()
                or ("manual" in target_nav.lower() and "manual" in v.lower())
                or ("deep" in target_nav.lower() and "tailor" in v.lower())
                or ("sync" in target_nav.lower() and "sync" in v.lower())
            ):
                st.session_state.nav_selection = v
                break
    if "job_id" in st.query_params:
        st.session_state.selected_tailor_job_id = st.query_params.get("job_id")
    if "ats_job_id" in st.query_params:
        target_ats_jid = str(st.query_params.get("ats_job_id") or "")
        if target_ats_jid:
            if not st.session_state.get("analysis_results"):
                _poll_background_analysis_once()
            pool_items = (st.session_state.get("analysis_results") or {}).get("all_results", []) + (st.session_state.get("daily_jobs") or [])
            for it in pool_items:
                if str(it.get("job_id", "")) == target_ats_jid:
                    _preload_manual_ats_from_job(it)
                    st.session_state["_loaded_ats_qid"] = target_ats_jid
                    st.session_state["_skip_fresh_ats_reset"] = True
                    st.session_state.nav_selection = "Manual ATS Pro Analyzer"
                    break
            try:
                st.query_params.clear()
            except Exception:
                pass

    # Enforce strict user session isolation
    if st.session_state.get("active_user_uid") != current_uid:
        st.session_state.active_user_uid = current_uid
        st.session_state.analysis_results = None
        st.session_state["bg_analysis_running"] = False
        st.session_state["bg_analysis_since"] = 0
        st.session_state["bg_analysis_stream_items"] = []
        st.session_state.onboard_yaml = None
        st.session_state.onboard_meta = None
        st.session_state.reupload_yaml = None
        st.session_state.reupload_meta = None
        st.session_state.last_uploaded_doc_name = None
        st.session_state.last_reuploaded_doc_name = None

    # Synchronize onboarding verification and candidate domain with backend
    if "target_keyword" not in st.session_state:
        st.session_state.target_keyword = "cloud devops"

    try:
        r_prof_chk = requests.get(f"{API_BASE}/api/profile", headers=get_auth_headers(), timeout=15)
        if r_prof_chk.status_code == 200:
            st.session_state.is_onboarded = True
            p_data = r_prof_chk.json()
            cand_title = (p_data.get("professional_title") or "").lower()
            cand_skills = " ".join(p_data.get("verified_skills") or []).lower()
            if any(k in cand_title or k in cand_skills for k in ["cloud", "devops", "aws", "azure", "kubernetes", "terraform"]):
                st.session_state.target_keyword = "cloud devops"
            elif any(k in cand_title or k in cand_skills for k in ["ai", "genai", "llm", "langchain", "machine learning"]):
                st.session_state.target_keyword = "python genai"
            elif any(k in cand_title or k in cand_skills for k in ["data engineer", "spark", "hadoop", "etl"]):
                st.session_state.target_keyword = "data engineer"
    except Exception:
        pass

    # -------------------------------------------------------------------------
    # LEFT SIDEBAR: Authentic Console Navigation
    # -------------------------------------------------------------------------
    sidebar_brand_html = """
    <div class="console-side-brand">
        <div style="display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 22px; background: #1A73E8; border-radius: 4px; font-weight: 700; color: #FFFFFF; font-size: 11px;">
            JR
        </div>
        <span class="console-brand-title">JobRadar</span>
    </div>
    <div style="font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: #9AA0A6; font-weight: 500; margin: 0 0 8px 8px;">
        Career Intelligence & Radar
    </div>
    """
    with st.sidebar:
        render_html(sidebar_brand_html)

    # Enforce mandatory onboarding: Lock navigation until document is uploaded and profile is saved
    if not st.session_state.is_onboarded:
        sidebar_gate_html = """
        <div style="background: rgba(234, 67, 53, 0.08); border: 1px solid rgba(234, 67, 53, 0.3); border-radius: 4px; padding: 10px; margin: 0 0 12px 0;">
            <div style="color: #F28B82; font-weight: 500; font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em;">Profile Setup Required</div>
            <div style="color: #BDC1C6; font-size: 11px; margin-top: 4px; line-height: 1.3;">Upload your document to complete candidate profile setup. Other console tabs remain locked until your profile is active.</div>
        </div>
        """
        with st.sidebar:
            render_html(sidebar_gate_html)
        menu_options = ["Candidate Profile Setup (Mandatory)"]
        st.session_state.nav_selection = menu_options[0]
    else:
        menu_options = [
            "Analyse Companies",
            "Results & Recommendations",
            "Manual ATS Pro Analyzer",
            "Deep Analysis & Tailoring",
            "Candidate Profile",
            "Settings & Re-upload",
            "Monitored Companies"
        ]
        # Admin menu item restricted exclusively to system administrator
        if (user_email or "").strip().lower() == "boobesh2509@gmail.com":
            menu_options.append("Job Sync Engine")

        if "nav_selection" not in st.session_state or st.session_state.nav_selection not in menu_options:
            st.session_state.nav_selection = menu_options[0]

    current_nav_idx = menu_options.index(st.session_state.nav_selection) if st.session_state.nav_selection in menu_options else 0
    raw_selection = st.sidebar.radio(
        "Navigation Menu",
        options=menu_options,
        index=current_nav_idx,
        label_visibility="collapsed"
    )
    prev_nav = st.session_state.get("_prev_nav_selection")
    skip_ats_reset = st.session_state.pop("_skip_fresh_ats_reset", False)
    st.session_state.nav_selection = raw_selection
    selected_menu = raw_selection.strip()
    if (
        selected_menu == "Manual ATS Pro Analyzer"
        and prev_nav is not None
        and prev_nav != "Manual ATS Pro Analyzer"
        and not skip_ats_reset
    ):
        # Opened cleanly from side panel: reset job-specific JD/report while preserving loaded resume/document
        _reset_manual_ats_job_fields()
    st.session_state["_prev_nav_selection"] = selected_menu

    st.sidebar.markdown("<br>", unsafe_allow_html=True)

    # Secondary action in sidebar: Live Sync
    if st.sidebar.button("Sync 2,000+ Feeds", use_container_width=True, type="secondary"):
        with st.sidebar:
            with st.spinner("Syncing all companies from live feeds..."):
                load_daily_companies(target_count=5000, force_refresh=True)
                st.session_state["analysis_cache_checked_at"] = 0
                _load_cached_analysis_state(include_results=False)
                st.success(f"Synced {len(st.session_state.daily_jobs)} jobs across {len(st.session_state.daily_companies)} companies!")
                time.sleep(1)
                st.rerun()

    # DOCKED CANDIDATE PROFILE AT THE BOTTOM OF THE SIDEBAR
    user_dock_html = f"""
    <div style="margin-top: 140px;"></div>
    <div class="console-sidebar-user-dock">
        <div class="user-avatar-circle">{first_letter}</div>
        <div style="overflow: hidden; width: 150px;">
            <div class="user-meta-name" title="{user_name}">{user_name}</div>
            <div class="user-meta-email" title="{user_email}">{user_email}</div>
            <div class="user-status-indicator">
                <span class="project-dot"></span> Active
            </div>
        </div>
    </div>
    """
    with st.sidebar:
        render_html(user_dock_html)

    if st.sidebar.button("Sign out", use_container_width=True, type="secondary"):
        st.session_state.logged_out = True
        st.session_state["_clear_auth_cookie"] = True
        st.session_state.token = None
        st.session_state.user_info = None
        st.session_state.is_onboarded = False
        try:
            st.query_params.clear()
        except Exception:
            pass
        st.session_state.analysis_results = None
        st.session_state.onboard_yaml = None
        st.session_state.onboard_meta = None
        st.session_state.reupload_yaml = None
        st.session_state.reupload_meta = None
        st.session_state.last_uploaded_doc_name = None
        st.session_state.last_reuploaded_doc_name = None
        st.rerun()

    # -------------------------------------------------------------------------
    # BREADCRUMB & SUB-HEADER
    # -------------------------------------------------------------------------
    page_clean_title = selected_menu
    sub_header_html = f"""
    <div class="console-sub-header">
        <div class="console-breadcrumb">
            <a href="#">JobRadar Console</a> &nbsp;&gt;&nbsp; <span style="color: #E8EAED;">{page_clean_title}</span>
        </div>
        <div class="console-page-title-row">
            <div>
                <div class="console-title">{page_clean_title}</div>
                <div class="console-desc-text">
                    Candidate Profile Matcher & Automated Career Discovery. <a href="#" target="_blank">Learn more ↗</a>
                </div>
            </div>
        </div>
    </div>
    """
    render_html(sub_header_html)

    # Compact non-blocking background analysis indicator across non-Results tabs
    if st.session_state.get("bg_analysis_running") and "Results & Recommendations" not in selected_menu:
        _poll_background_analysis_once()
        if st.session_state.get("bg_analysis_running"):
            bg_c1, bg_c2 = st.columns([4.2, 1.0])
            with bg_c1:
                comp_n = st.session_state.get("bg_analysis_completed", 0)
                tot_n = st.session_state.get("bg_analysis_total", 0)
                pct_n = st.session_state.get("bg_analysis_pct", 0)
                stage_n = html.escape(str(st.session_state.get("bg_analysis_stage", "Running Pro ATS audit in background...")))
                render_html(f"""
                <div style="background:#141B29;border:1px solid #2D3E5E;border-left:4px solid #3B82F6;border-radius:6px;padding:8px 14px;margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
                    <div style="font-size:12px;color:#E8EAED;">
                        <b style="color:#8AB4F8;">Background Pro ATS Audit Active</b> ({comp_n}/{tot_n} evaluated · {pct_n}%): {stage_n}
                    </div>
                </div>
                """)
            with bg_c2:
                if st.button("View Live Results", use_container_width=True, key="bg_jump_results"):
                    st.session_state.nav_selection = "Results & Recommendations"
                    st.rerun()

    # -------------------------------------------------------------------------
    # MANDATORY ONBOARDING: Strict Document Upload Gate
    # -------------------------------------------------------------------------
    if not st.session_state.is_onboarded:
        st.markdown("<div style='font-weight: 500; font-size: 16px; margin-bottom: 4px; color: #E8EAED;'>Mandatory Candidate Profile Setup</div>", unsafe_allow_html=True)
        st.markdown(f"<div style='font-size: 12.5px; color: #9AA0A6; margin-bottom: 18px;'>Welcome to JobRadar Console, <b style='color: #8AB4F8;'>{user_name}</b>! Document upload is mandatory. You must upload your base candidate document (PDF, DOCX, TXT) to compile your verified YAML profile ground truth before accessing company analysis or job tracking.</div>", unsafe_allow_html=True)

        with st.container(border=True):
            st.markdown("<div style='font-size: 13.5px; font-weight: 500; color: #E8EAED; margin-bottom: 6px;'>1. Upload Candidate Document</div>", unsafe_allow_html=True)
            st.caption("Upload your latest CV or technical profile document to automatically extract your skills, title, and experience.")
            
            doc_file = st.file_uploader("Choose Candidate Document (PDF, DOCX, TXT, MD, YAML)", type=["pdf", "docx", "txt", "md", "yaml", "yml"], key="mandatory_onboarding_doc")
            if doc_file:
                if st.session_state.get("last_uploaded_doc_name") != doc_file.name:
                    st.session_state.onboard_yaml = None
                    st.session_state.onboard_meta = None
                    st.session_state.last_uploaded_doc_name = doc_file.name
            if doc_file and st.button("Extract Skills & Compile Candidate Profile", type="primary"):
                with st.spinner("Extracting text and compiling candidate YAML schema..."):
                    try:
                        active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
                        files = {"file": (doc_file.name, doc_file.getvalue(), doc_file.type)}
                        r = requests.post(f"{active_api}/api/profile/upload", files=files, headers=get_auth_headers(), timeout=30)
                        if r.status_code == 200:
                            data = r.json()
                            st.session_state.onboard_yaml = data["profile_yaml"]
                            st.session_state.onboard_meta = data
                            st.success(f"Successfully extracted {len(data.get('verified_skills', []))} verified skills!")
                        else:
                            st.error(f"Extraction failed: {r.text}")
                    except Exception as e:
                        st.error(f"Error connecting to extraction service: {e}")

            if "onboard_yaml" in st.session_state and st.session_state.onboard_yaml:
                meta = st.session_state.onboard_meta
                st.markdown("<hr style='border-color: #282D3B; margin: 18px 0;'>", unsafe_allow_html=True)
                
                # -------------------------------------------------------------
                # 2. MANDATORY PERSONAL CLOUD AI API KEY CONFIGURATION
                # -------------------------------------------------------------
                st.markdown("<div style='font-size: 13.5px; font-weight: 500; color: #E8EAED; margin-bottom: 4px;'>2. Configure Personal Cloud AI API Key (Mandatory)</div>", unsafe_allow_html=True)
                st.markdown("<div style='font-size: 12px; color: #9AA0A6; margin-bottom: 12px;'>Select your cloud AI provider (Google Gemini or Groq). Keys are private, user-isolated, and strictly never shared. Used to power AI direct/cross-domain role generation, deep match analysis, and authentic profile tailoring.</div>", unsafe_allow_html=True)

                ob_prov_col, ob_key_col, ob_btn_col = st.columns([1.3, 2.5, 1])
                with ob_prov_col:
                    onboard_provider = st.selectbox("Cloud Provider", ["Google Gemini", "Groq"], index=0, key="onboard_provider_select")
                with ob_key_col:
                    if onboard_provider == "Google Gemini":
                        key_ph = "Enter Gemini API key (any format)"
                        prov_help = "Get your free key from Google AI Studio (aistudio.google.com/app/apikey)"
                    else:
                        key_ph = "gsk_... or enter Groq API key"
                        prov_help = "Get your key from Groq Console (console.groq.com/keys)"
                    user_llm_key = st.text_input(f"{onboard_provider} API Key", type="password", value=st.session_state.get("user_api_key", st.session_state.get("gemini_api_key", "")), placeholder=key_ph, key="onboard_llm_key_input", help=prov_help)
                with ob_btn_col:
                    st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                    test_key_btn = st.button("Validate Key", type="secondary", use_container_width=True)

                parsed_preview = {}
                try:
                    parsed_preview = yaml.safe_load(st.session_state.onboard_yaml) or {}
                except Exception:
                    pass

                if test_key_btn or (user_llm_key and not st.session_state.get("gemini_key_validated")):
                    if user_llm_key and user_llm_key.strip():
                        with st.spinner(f"Validating key live with {onboard_provider}..."):
                            is_valid, v_msg = _validate_llm_key_live(onboard_provider, user_llm_key.strip())
                            if is_valid:
                                st.session_state.gemini_key_validated = True
                                st.session_state.gemini_api_key = user_llm_key.strip()
                                st.session_state.user_api_key = user_llm_key.strip()
                                st.session_state.llm_provider = onboard_provider
                                st.session_state.llm_endpoint = "https://api.groq.com/openai/v1" if onboard_provider == "Groq" else "https://generativelanguage.googleapis.com/v1beta/openai/"
                                st.session_state.ai_roles_info = AIRoleGenerator.generate_roles(
                                    parsed_preview,
                                    api_key=user_llm_key.strip(),
                                    provider=onboard_provider,
                                    endpoint=st.session_state.llm_endpoint
                                )
                                st.success(f"{v_msg}")
                            else:
                                st.session_state.gemini_key_validated = False
                                st.error(f"{v_msg}")
                    elif test_key_btn:
                        st.warning(f"Please enter your {onboard_provider} API key.")

                # Render AI Inferred Career Profile once key is validated
                if st.session_state.get("gemini_key_validated") and "ai_roles_info" in st.session_state:
                    ai_info = st.session_state.ai_roles_info
                    p_domain = ai_info.get("primary_domain", "Engineering")
                    d_roles = ai_info.get("direct_roles", [])
                    x_roles = ai_info.get("cross_roles", [])

                    st.markdown("<div style='background: #182030; border: 1px solid #2D3D5E; border-radius: 6px; padding: 14px; margin: 12px 0;'>", unsafe_allow_html=True)
                    st.markdown(f"<div style='font-size: 13px; font-weight: 600; color: #8AB4F8; margin-bottom: 6px;'>AI Inferred Primary Domain: <span style='color: #FFFFFF;'>{p_domain}</span></div>", unsafe_allow_html=True)

                    st.markdown("<div style='font-size: 11.5px; font-weight: 600; color: #81C995; margin-top: 8px;'>AI DIRECT TARGET ROLES (Core Qualifying):</div>", unsafe_allow_html=True)
                    d_chips = " ".join([f"<span class='chip-green' title='{r.get('fit_reason', '')}'>{r.get('title')}</span>" for r in d_roles])
                    st.markdown(f"<div style='margin-bottom: 8px;'>{d_chips}</div>", unsafe_allow_html=True)

                    st.markdown("<div style='font-size: 11.5px; font-weight: 600; color: #FDD663; margin-top: 8px;'>AI CROSS-DOMAIN ROLES (Adjacent Opportunities):</div>", unsafe_allow_html=True)
                    x_chips = " ".join([f"<span class='chip-yellow' title='{r.get('fit_reason', '')}'>{r.get('title')}</span>" for r in x_roles])
                    st.markdown(f"<div style='margin-bottom: 4px;'>{x_chips}</div>", unsafe_allow_html=True)
                    st.markdown("</div>", unsafe_allow_html=True)

                st.markdown("<hr style='border-color: #282D3B; margin: 18px 0;'>", unsafe_allow_html=True)
                st.markdown("<div style='font-size: 13.5px; font-weight: 500; color: #E8EAED; margin-bottom: 6px;'>3. Review Extracted Candidate Profile (All Sections)</div>", unsafe_allow_html=True)

                exp_list = parsed_preview.get("experience", [])
                proj_list = parsed_preview.get("projects", [])
                edu_list = parsed_preview.get("education", [])
                skills_list = meta.get("verified_skills", [])

                col_n1, col_n2 = st.columns(2)
                with col_n1:
                    c_name_input = st.text_input("Candidate Display Name", value=meta.get("candidate_name", user_name), key="onboard_name")
                with col_n2:
                    c_title_input = st.text_input("Professional Title", value=meta.get("professional_title", "AI Engineer"), key="onboard_title")

                # Section Tabs for comprehensive visibility
                tab_skills, tab_exp, tab_proj, tab_edu, tab_yaml = st.tabs([
                    f"Skills ({len(skills_list)})",
                    f"Experience ({len(exp_list)})",
                    f"Projects ({len(proj_list)})",
                    f"Education ({len(edu_list)})",
                    "Raw YAML Truth"
                ])

                with tab_skills:
                    skill_chips = "".join([f'<span class="chip-green">{s}</span>' for s in skills_list])
                    st.markdown(f"<div style='font-size: 11.5px; color: #9AA0A6; margin: 6px 0 8px 0;'>VERIFIED EXTRACTED SKILLS ({len(skills_list)}):</div>", unsafe_allow_html=True)
                    st.markdown(f"<div style='margin-bottom: 12px;'>{skill_chips}</div>", unsafe_allow_html=True)

                with tab_exp:
                    if exp_list:
                        for exp_item in exp_list:
                            c_role = exp_item.get("role", "Engineer")
                            c_comp = exp_item.get("company", "Company")
                            c_per = exp_item.get("period", {})
                            c_per_str = c_per.get("display", "") if isinstance(c_per, dict) else str(c_per)
                            st.markdown(f"**{c_role}** @ **{c_comp}** *({c_per_str})*")
                            for b in exp_item.get("bullets", []):
                                st.markdown(f"- {b}")
                            st.markdown("---")
                    else:
                        st.info("No employment experience found in document.")

                with tab_proj:
                    if proj_list:
                        for proj_item in proj_list:
                            p_name = proj_item.get("name", "Project")
                            p_stack = proj_item.get("tech_stack", "")
                            st.markdown(f"**{p_name}**" + (f" *({p_stack})*" if p_stack else ""))
                            if proj_item.get("repo"):
                                st.markdown(f"Repository: {proj_item.get('repo')}")
                            for b in proj_item.get("bullets", []):
                                st.markdown(f"- {b}")
                            st.markdown("---")
                    else:
                        st.info("No projects section found in document.")

                with tab_edu:
                    if edu_list:
                        for edu_item in edu_list:
                            deg = edu_item.get("degree", "Degree")
                            inst = edu_item.get("institution", "University")
                            yr = edu_item.get("period") or edu_item.get("year", "")
                            st.markdown(f"**{deg}** — {inst} *({yr})*")
                            if edu_item.get("relevance"):
                                st.caption(edu_item.get("relevance"))
                    else:
                        st.info("No education section found in document.")

                with tab_yaml:
                    revised_yaml = st.text_area("Review Extracted YAML Profile Ground Truth", value=st.session_state.onboard_yaml, height=260)
                
                if st.button("Confirm & Activate Profile", type="primary"):
                    if not st.session_state.get("gemini_key_validated"):
                        st.error("Mandatory: Please enter and validate your personal Cloud AI API key (Google Gemini or Groq) in Step 2 above before activating your profile.")
                    else:
                        try:
                            active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
                            payload = {
                                "candidate_name": c_name_input or meta.get("candidate_name", user_name),
                                "professional_title": c_title_input or meta.get("professional_title", "AI Engineer"),
                                "experience_years": meta.get("experience_years", 3.0),
                                "verified_skills": skills_list,
                                "profile_yaml": revised_yaml if 'revised_yaml' in locals() else st.session_state.onboard_yaml,
                                "api_key": st.session_state.get("gemini_api_key", ""),
                                "source_filename": meta.get("filename") or st.session_state.get("last_uploaded_doc_name") or "Uploaded Profile Document",
                            }
                            r_save = requests.post(f"{active_api}/api/profile/save", json=payload, headers=get_auth_headers(), timeout=10)
                            if r_save.status_code == 200:
                                try:
                                    requests.post(
                                        f"{active_api}/api/user/api-key",
                                        json={
                                            "api_key": st.session_state.get("gemini_api_key", ""),
                                            "llm_endpoint": st.session_state.get("llm_endpoint", "https://generativelanguage.googleapis.com/v1beta/openai/"),
                                            "provider": st.session_state.get("llm_provider", "Google Gemini").lower()
                                        },
                                        headers=get_auth_headers(),
                                        timeout=5
                                    )
                                except Exception:
                                    pass
                                st.session_state.is_onboarded = True
                                st.session_state.onboard_yaml = None
                                st.session_state.onboard_meta = None
                                st.session_state.nav_selection = "Analyse Companies"
                                st.success("Candidate Profile activated successfully! Unlocking full console access...")
                                time.sleep(1)
                                st.rerun()
                            else:
                                st.error(f"Failed to save profile: {r_save.text}")
                        except Exception as e:
                            st.error(f"Error saving profile: {e}")

        # Stop execution here so un-onboarded users CANNOT see or access other tabs
        return

    # -------------------------------------------------------------------------
    # TAB 1: ANALYSE COMPANIES (Scope Selector & Resilient Career Links)
    # -------------------------------------------------------------------------
    if "Analyse Companies" in selected_menu:
        # Action Toolbar
        t_col1, t_col2, t_col3, t_col4 = st.columns([2, 1.2, 1.2, 3])
        with t_col1:
            start_btn = st.button("Start Profile Analysis", type="primary", use_container_width=True)
        with t_col2:
            sync_btn = st.button("Sync Live Feeds", type="secondary", use_container_width=True)
        with t_col3:
            reset_sel_btn = st.button("Clear Filters", type="secondary", use_container_width=True)

        if sync_btn:
            with st.spinner("Syncing all live companies..."):
                load_daily_companies(target_count=5000, force_refresh=True)
                st.success("Refreshed catalog across all employers!")
                time.sleep(1)
                st.rerun()

        st.markdown("<br>", unsafe_allow_html=True)

        # ---------------------------------------------------------------------
        # AI Profile Target Roles & Domain Showcase
        # ---------------------------------------------------------------------
        if "ai_roles_info" in st.session_state and st.session_state.ai_roles_info:
            ai_r = st.session_state.ai_roles_info
            p_dom = ai_r.get("primary_domain", "Engineering")
            d_list = ai_r.get("direct_roles", [])
            x_list = ai_r.get("cross_roles", [])
            d_pills = " ".join([f"<span class='chip-green' title='{r.get('fit_reason', '')}'>{r.get('title')}</span>" for r in d_list])
            x_pills = " ".join([f"<span class='chip-yellow' title='{r.get('fit_reason', '')}'>{r.get('title')}</span>" for r in x_list])

            st.markdown(f"""
            <div style="background: #182030; border: 1px solid #283754; border-radius: 6px; padding: 12px 16px; margin: 8px 0 16px 0;">
                <div style="font-size: 13px; font-weight: 600; color: #8AB4F8; margin-bottom: 6px;">
                    AI Inferred Target Domain: <span style="color: #FFFFFF;">{p_dom}</span>
                </div>
                <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; margin-bottom: 6px;">
                    <b style="color: #81C995;">Direct Target Roles:</b> {d_pills}
                </div>
                <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px;">
                    <b style="color: #FDD663;">Cross-Domain Targets:</b> {x_pills}
                </div>
            </div>
            """, unsafe_allow_html=True)

        # ---------------------------------------------------------------------
        # Instant On-Demand Evaluation for ANY Company (Global Scope)
        # ---------------------------------------------------------------------
        st.markdown("""
        <div style="background: #1B2232; border: 1px solid #28354E; border-radius: 6px; padding: 12px 16px; margin-bottom: 14px;">
            <div style="font-size: 13.5px; font-weight: 600; color: #E8EAED;">Instant On-Demand Evaluation for ANY Company</div>
            <div style="font-size: 11.5px; color: #9AA0A6; margin-bottom: 8px;">Enter ANY company name (Startup, MNC, Mid-market). Evaluates lively on-demand with direct official Career Portal, LinkedIn (latest), and Naukri links against your profile.</div>
        </div>
        """, unsafe_allow_html=True)
        od_col1, od_col2 = st.columns([3, 1.2])
        with od_col1:
            od_input_comp = st.text_input("Company Name to Evaluate", placeholder="e.g. Datadog, Anthropic, CrowdStrike, BHEL, Zoho, Stripe, Snowflake...", key="quick_od_comp_name", label_visibility="collapsed")
        with od_col2:
            od_eval_btn = st.button("Evaluate On-Demand", type="primary", use_container_width=True)

        if od_eval_btn and od_input_comp and od_input_comp.strip():
            payload = {
                "selected_companies": [od_input_comp.strip()],
                "selected_group": "All",
                "selected_channel": "All"
            }
            if _start_background_analysis_job(payload, navigate_to_results=True):
                st.rerun()

        # Compact Filter Bar with Sector & Channel
        f_col1, f_col2, f_col3 = st.columns([1, 1, 2])
        with f_col1:
            selected_grp = st.selectbox(
                "Filter by Market Sector",
                options=st.session_state.daily_groups,
                index=0,
                help="Filter companies by enterprise group (MNC, AI_Startup, Remote_First, or All)"
            )

        with f_col2:
            selected_chan = st.selectbox(
                "Filter by Source Channel",
                options=["All Channels", "Career Page", "LinkedIn", "Naukri"],
                index=0,
                help="Filter requisitions by platform (Direct Career ATS, LinkedIn, or Naukri)"
            )

        with f_col3:
            if selected_grp == "All":
                available_comps = st.session_state.daily_companies
            else:
                available_comps = sorted(list(set(
                    j.get("company_name", "") for j in st.session_state.daily_jobs if j.get("company_group") == selected_grp
                )))

            # If channel selected, further restrict company candidates
            if selected_chan != "All Channels":
                chan_comps = set(
                    j.get("company_name", "") for j in st.session_state.daily_jobs
                    if _normalize_source_channel(j.get("source_channel"), j.get("url", "")) == selected_chan
                )
                available_comps = [c for c in available_comps if c in chan_comps] or available_comps

            # Compact multi-select with placeholder
            selected_comps = st.multiselect(
                "Select Specific Companies (Leave blank to evaluate ALL in sector)",
                options=available_comps,
                default=[] if not reset_sel_btn else [],
                placeholder="All companies in this sector will be evaluated..."
            )

        target_pool = selected_comps if selected_comps else available_comps
        eval_count = len(target_pool)

        # Compact Scope Information Pill
        total_real_synced_count = sum(1 for j in st.session_state.daily_jobs if not (j.get("job_id") or "").startswith("OPP-") and j.get("job_id") != "NO-ROLE-FOUND")
        scope_pill_html = f"""
        <div style="background: #202534; border: 1px solid #2D3345; border-radius: 4px; padding: 8px 14px; margin: 12px 0 16px 0; display: flex; align-items: center; justify-content: space-between;">
            <div style="display: flex; align-items: center; gap: 8px; font-size: 12.5px;">
                <span>Target Evaluation: <b style="color: #8AB4F8;">{eval_count} Companies</b> (<b style="color: #81C995;">{total_real_synced_count:,} Live Synced Positions</b> | {selected_grp} Sector | {selected_chan}) against verified YAML profile.</span>
            </div>
            <span style="font-size: 11.5px; color: #9AA0A6;">Cross-platform search enabled across Career Pages, LinkedIn & Naukri.</span>
        </div>
        """
        render_html(scope_pill_html)

        # Trigger Non-Blocking Background Pro ATS Analysis
        if start_btn:
            payload = {
                "selected_companies": selected_comps if selected_comps else None,
                "selected_group": selected_grp,
                "selected_channel": selected_chan if selected_chan != "All Channels" else "All"
            }
            if _start_background_analysis_job(payload, navigate_to_results=True):
                st.rerun()

        # Smart fuzzy and alias search
        def match_company_query(query: str, target: str) -> bool:
            q = query.strip().lower()
            t = target.strip().lower()
            if not q:
                return True
            if q in t:
                return True
            # Alias and spelling variants (e.g. laren & turbo, l&t, ltts -> Larsen & Toubro)
            alias_clusters = [
                {"larsen", "toubro", "l&t", "ltts", "laren", "turbo"},
                {"tcs", "tata consultancy"},
                {"hcl", "hcltech"},
                {"ibm", "international business machines"},
                {"ge", "general electric"},
                {"palo alto", "panw"},
                {"bel", "bharat electronics"},
                {"hal", "hindustan aeronautics"}
            ]
            for cluster in alias_clusters:
                if any(k in q for k in cluster) and any(k in t for k in cluster):
                    return True
            # Token match
            q_words = [w for w in re.findall(r"[a-z0-9]+", q) if len(w) >= 3 and w not in ["and", "the", "for", "ltd", "inc"]]
            if any(w in t for w in q_words):
                return True
            return False

        # Precompute set of employers with real synced positions
        synced_comp_names = set(
            j.get("company_name") for j in st.session_state.daily_jobs
            if not (j.get("job_id") or "").startswith("OPP-") and j.get("job_id") != "NO-ROLE-FOUND"
        )

        # In-Column Filters for Scope Employers Table (Zero standalone filters above the table)
        ac_c1, ac_c2, ac_c3, ac_c4, ac_c5, ac_c6 = st.columns([0.4, 2.8, 1.4, 1.8, 1.8, 1.4])
        with ac_c1:
            st.markdown("<div style='height: 38px;'></div>", unsafe_allow_html=True)
        with ac_c2:
            f_ac_comp = st.text_input("Filter Company", "", placeholder="Filter Company...", label_visibility="collapsed", key="ac_f_comp")
        with ac_c3:
            f_ac_sec = st.selectbox("Filter Sector", ["All", "MNC", "AI_Startup", "Remote_First"], index=0, label_visibility="collapsed", key="ac_f_sec")
        with ac_c4:
            f_ac_chan = st.selectbox("Filter Channel", ["All", "Career Page", "LinkedIn", "Naukri"], index=0, label_visibility="collapsed", key="ac_f_chan")
        with ac_c5:
            f_ac_open = st.selectbox("Filter Openings", ["All", "Live Synced Roles", "Directory Monitored"], index=0, label_visibility="collapsed", key="ac_f_open")
        with ac_c6:
            display_limit_sel = st.selectbox("Show Rows", ["All", 25, 50, 100, 250, 500], index=0, label_visibility="collapsed", key="ac_f_limit")

        # Apply Column Filters simultaneously
        filtered_pool = target_pool
        if f_ac_comp.strip():
            filtered_pool = [c for c in filtered_pool if match_company_query(f_ac_comp, c)]

        if f_ac_sec != "All":
            filtered_pool = [
                c for c in filtered_pool
                if any(j.get("company_group") == f_ac_sec for j in st.session_state.daily_jobs if j.get("company_name") == c)
            ]

        if f_ac_chan != "All":
            filtered_pool = [
                c for c in filtered_pool
                if any(
                    _normalize_source_channel(j.get("source_channel"), j.get("url", "")) == f_ac_chan
                    for j in st.session_state.daily_jobs if j.get("company_name") == c
                )
            ]

        if f_ac_open == "Live Synced Roles":
            filtered_pool = [c for c in filtered_pool if c in synced_comp_names]
        elif f_ac_open == "Directory Monitored":
            filtered_pool = [c for c in filtered_pool if c not in synced_comp_names]

        # Dynamic On-Demand Company Ingestion if not found
        if f_ac_comp and not filtered_pool:
            st.info(f"No pre-configured company directly matches '{f_ac_comp}'. You can add and monitor it right now without limits.")
            add_c1, add_c2 = st.columns([3, 1])
            with add_c1:
                custom_comp_name = st.text_input("Company Name to Monitor", value=f_ac_comp.title(), key="new_custom_company_input")
            with add_c2:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                if st.button("Add & Monitor", type="primary", use_container_width=True):
                    with st.spinner(f"Registering '{custom_comp_name}' across Career Pages, LinkedIn & Naukri..."):
                        try:
                            r_add = requests.post(f"{API_BASE}/api/companies/add", json={"company_name": custom_comp_name}, headers=get_auth_headers(), timeout=15)
                            if r_add.status_code == 200:
                                st.success(f"Successfully registered '{custom_comp_name}'! Refreshing...")
                                load_daily_companies(target_count=5000, force_refresh=True)
                                time.sleep(1)
                                st.rerun()
                            else:
                                st.error(f"Failed to add: {r_add.text}")
                        except Exception as e:
                            st.error(f"Error: {e}")

        # Quick Add Any Employer expander for complete flexibility
        with st.expander("Register Custom Employer to Scope (No limits)"):
            c_add_c1, c_add_c2, c_add_c3 = st.columns([2.5, 1.2, 1])
            with c_add_c1:
                manual_cname = st.text_input("Employer Name (e.g. Larsen & Toubro, CrowdStrike, BHEL...)", key="manual_comp_name_exp")
            with c_add_c2:
                manual_cgrp = st.selectbox("Sector", ["MNC", "AI_Startup", "Remote_First"], index=0, key="manual_comp_grp_exp")
            with c_add_c3:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                if st.button("Add Employer", type="secondary", use_container_width=True):
                    if manual_cname.strip():
                        with st.spinner(f"Registering '{manual_cname.strip()}'..."):
                            try:
                                r_add = requests.post(f"{API_BASE}/api/companies/add", json={"company_name": manual_cname.strip(), "company_group": manual_cgrp}, headers=get_auth_headers(), timeout=15)
                                if r_add.status_code == 200:
                                    st.success(f"Added '{manual_cname.strip()}'! Refreshing...")
                                    load_daily_companies(target_count=5000, force_refresh=True)
                                    time.sleep(1)
                                    st.rerun()
                                else:
                                    st.error(f"Could not add: {r_add.text}")
                            except Exception as e:
                                st.error(f"Error: {e}")

        # Sort companies: employers with newly synced live positions appear FIRST!
        sorted_pool = sorted(
            filtered_pool,
            key=lambda c: (0 if c in synced_comp_names else 1, c.lower())
        )
        limit_count = len(sorted_pool) if display_limit_sel == "All" else int(display_limit_sel)
        viewing_pool = sorted_pool[:limit_count]

        # Render preview table of target companies
        preview_rows = []
        for c_name in viewing_pool:
            matched_jobs = [j for j in st.session_state.daily_jobs if j.get("company_name") == c_name]
            real_jobs = [j for j in matched_jobs if not (j.get("job_id") or "").startswith("OPP-") and j.get("job_id") != "NO-ROLE-FOUND"]
            has_real_job = len(real_jobs) > 0
            job_cnt = len(real_jobs) if has_real_job else len(matched_jobs)
            grp = matched_jobs[0].get("company_group", "Enterprise") if matched_jobs else "Enterprise"
            career_url = resolve_career_url(matched_jobs[0] if matched_jobs else None, c_name)

            # Compute channel badges for available roles
            channels_present = set()
            for mj in (real_jobs if has_real_job else matched_jobs):
                ch = mj.get("source_channel") or CompanyService.get_channel_from_url(mj.get("url", ""))
                channels_present.add(ch)
            if not channels_present:
                channel_pills = '<span class="status-pill-gray">Careers Portal</span>'
            else:
                channel_pills = " ".join([get_source_pill_html(c) for c in sorted(list(channels_present))])

            if has_real_job:
                # Direct links for up to 3 live requisitions
                badges = []
                for j in real_jobs[:3]:
                    jid = j.get("job_id", "REQ")
                    jurl = j.get("url") or career_url
                    jurl_low = jurl.lower()
                    if "arbeitnow.com" in jurl_low or "jobicy.com" in jurl_low:
                        jurl = career_url
                    elif "naukri.com" in jurl_low and ("job-listings-" in jurl_low or "expjd=true" in jurl_low):
                        jurl = CompanyService.get_official_naukri_url(c_name, j.get("title", ""))
                    ch = j.get("source_channel") or CompanyService.get_channel_from_url(jurl)
                    jtitle = (j.get("title") or "").replace('"', '&quot;')
                    badges.append(f'<a href="{jurl}" target="_blank" class="job-id-pill" title="{ch}: {jtitle} (#{jid})">#{jid} ↗</a>')
                id_badge = " ".join(badges)
                openings_cell = f'<b style="color: #81C995;">{len(real_jobs)} live positions</b>'
            else:
                id_badge = f'<a href="{career_url}" target="_blank" class="job-id-pill" title="Official Careers Portal">Career Portal ↗</a>'
                openings_cell = '<span style="color: #9AA0A6;">Directory Monitored</span>'

            preview_rows.append(f"""
            <tr>
                <td style="width: 30px;"><input type="checkbox" checked disabled></td>
                <td><b style="color: #8AB4F8;">{c_name}</b>{" <span class='chip-green' style='font-size: 10px; padding: 1px 5px;'>Live Synced</span>" if has_real_job else ""}</td>
                <td><span class="status-pill-gray">{grp}</span></td>
                <td>{channel_pills}</td>
                <td>{openings_cell}</td>
                <td>{id_badge}</td>
            </tr>
            """)

        full_preview_table = f"""
        <div class="console-table-container">
            <div class="console-table-header">
                <div class="console-table-title">
                    <span>Scope Employers ({len(filtered_pool)} Matching — {len(synced_comp_names)} with Live Synced Roles)</span>
                </div>
                <div style="font-size: 11.5px; color: #9AA0A6;">
                    Showing {len(viewing_pool)} of {len(filtered_pool)} companies (employers with live synced requisitions displayed first)
                </div>
            </div>
            <table class="console-table">
                <thead>
                    <tr>
                        <th style="width: 30px;">[x]</th>
                        <th>Company Name</th>
                        <th>Market Sector</th>
                        <th>Channels Monitored</th>
                        <th>Active Openings</th>
                        <th>Direct Requisition Link</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(preview_rows)}
                </tbody>
            </table>
        </div>
        """
        render_html(full_preview_table)

    # -------------------------------------------------------------------------
    # TAB 2: RESULTS & RECOMMENDATIONS (Non-Blocking Live Streaming Tables)
    # -------------------------------------------------------------------------
    elif "Results & Recommendations" in selected_menu:
        # Load cached daily evaluation first; run at most once per 24h unless Re-evaluate is clicked
        if not st.session_state.analysis_results and not st.session_state.get("bg_analysis_running"):
            cache_info = _load_cached_analysis_state(include_results=True)
            if (
                not st.session_state.analysis_results
                and not st.session_state.get("bg_analysis_running")
                and not cache_info.get("evaluated_today")
            ):
                _start_background_analysis_job({"selected_group": "All"}, navigate_to_results=False, force=False)
        elif (
            st.session_state.analysis_results
            and not st.session_state.get("bg_analysis_running")
            and (time.time() - float(st.session_state.get("analysis_cache_checked_at") or 0)) > 30
        ):
            _load_cached_analysis_state(include_results=False)

        live_interval = 2.5 if st.session_state.get("bg_analysis_running") else None

        @st.fragment(run_every=live_interval)
        def _render_live_results_section():
            if st.session_state.get("bg_analysis_running"):
                finished_now = _poll_background_analysis_once()
                if not st.session_state.get("bg_analysis_running") and finished_now:
                    st.rerun()

            res = st.session_state.analysis_results
            is_running = bool(st.session_state.get("bg_analysis_running"))

            if is_running:
                comp_n = st.session_state.get("bg_analysis_completed", 0)
                tot_n = st.session_state.get("bg_analysis_total", 0)
                pct_n = st.session_state.get("bg_analysis_pct", 0)
                stage_n = html.escape(str(st.session_state.get("bg_analysis_stage", "Running Pro ATS evaluation in background...")))
                render_html(f"""
                <div style="background:#141B29;border:1px solid #2D3E5E;border-left:4px solid #3B82F6;border-radius:6px;padding:12px 16px;margin-bottom:14px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
                        <div style="font-size:13px;font-weight:600;color:#8AB4F8;">
                            Live Background Pro ATS Evaluation Running — Reviewing Results as They Complete
                        </div>
                        <div style="font-size:12px;color:#81C995;font-weight:600;">{comp_n} / {tot_n} Evaluated ({pct_n}%)</div>
                    </div>
                    <div style="width:100%;height:6px;background:#1F293D;border-radius:4px;overflow:hidden;margin-bottom:6px;">
                        <div style="width:{max(4, pct_n)}%;height:100%;background:#3B82F6;border-radius:4px;"></div>
                    </div>
                    <div style="font-size:11.5px;color:#9AA0A6;">{stage_n} · You can inspect completed cards below or switch to any other section freely.</div>
                </div>
                """)
            elif st.session_state.get("bg_analysis_error"):
                st.error(f"Background analysis error: {st.session_state.get('bg_analysis_error')}")

            if not res:
                empty_panel = """
                <div style="background: #202534; border: 1px solid #2D3345; border-radius: 4px; padding: 24px; text-align: center;">
                    <div style="font-size: 14px; font-weight: 500; color: #E8EAED;">No Active Analysis Job Found</div>
                    <div style="font-size: 12px; color: #9AA0A6; margin-top: 4px; margin-bottom: 16px;">
                        Select target companies in 'Analyse Companies' and run the analysis to view Pro ATS scores, granular gaps, and recommendations.
                    </div>
                </div>
                """
                render_html(empty_panel)
                if st.button("Start Analysis for All Companies", type="primary"):
                    if _start_background_analysis_job({"selected_group": "All"}, navigate_to_results=False):
                        st.rerun()
                return

            # Action Toolbar with Re-evaluate Profile Action
            hdr_c1, hdr_c2 = st.columns([4, 1.2])
            with hdr_c1:
                st.markdown("""
                <div style="font-size: 13.5px; font-weight: 600; color: #E8EAED;">Evaluated Tech Requisitions against Verified Profile (Pro ATS Engine)</div>
                <div style="font-size: 11.5px; color: #9AA0A6; margin-top: 1px;">
                    Multi-channel candidate matching with 6-dimension Pro ATS Audit & Knockout Gates. Click the info icon (i) on any row for full Pro ATS breakdown.
                </div>
                """, unsafe_allow_html=True)
            with hdr_c2:
                if st.button("Re-evaluate Profile", use_container_width=True, type="primary"):
                    if _start_background_analysis_job({"selected_group": "All"}, navigate_to_results=False, force=True):
                        st.rerun()

            cache_meta = st.session_state.get("analysis_cache_meta") or {}
            if not is_running and cache_meta.get("new_jobs_available") and int(cache_meta.get("new_jobs_count", 0) or 0) > 0:
                new_cnt = int(cache_meta.get("new_jobs_count", 0))
                st.info(f"Re-evaluate: {new_cnt} new synced job(s) are available since your last evaluation. Click 'Re-evaluate Profile' to evaluate the newly added jobs.")

            # Metric Bar
            m1, m2, m3, m4, m5, m6 = st.columns(6)
            with m1:
                render_html(f"""
                <div class="console-metric-box">
                    <div class="console-metric-val">{res['total_analyzed']}</div>
                    <div class="console-metric-lbl">Total Evaluated</div>
                </div>
                """)
            with m2:
                render_html(f"""
                <div class="console-metric-box" style="border-left: 3px solid #81C995;">
                    <div class="console-metric-val" style="color: #81C995;">{res['exact_matches_count']}</div>
                    <div class="console-metric-lbl">Exact Matches (&ge;75%)</div>
                </div>
                """)
            with m3:
                render_html(f"""
                <div class="console-metric-box" style="border-left: 3px solid #FDD663;">
                    <div class="console-metric-val" style="color: #FDD663;">{res['action_needed_count']}</div>
                    <div class="console-metric-lbl">Action Needed (60-74%)</div>
                </div>
                """)
            with m4:
                render_html(f"""
                <div class="console-metric-box" style="border-left: 3px solid #C084FC;">
                    <div class="console-metric-val" style="color: #C084FC;">{res.get('cross_domain_count', len(res.get('cross_domain', [])))}</div>
                    <div class="console-metric-lbl">Cross-Domain Overlap</div>
                </div>
                """)
            with m5:
                render_html(f"""
                <div class="console-metric-box" style="border-left: 3px solid #F28B82;">
                    <div class="console-metric-val" style="color: #F28B82;">{res['divergent_count']}</div>
                    <div class="console-metric-lbl">Role Divergent (&lt;50%)</div>
                </div>
                """)
            with m6:
                render_html(f"""
                <div class="console-metric-box" style="border-left: 3px solid #9AA0A6;">
                    <div class="console-metric-val" style="color: #9AA0A6;">{res.get('no_openings_count', 0)}</div>
                    <div class="console-metric-lbl">0 Openings Found</div>
                </div>
                """)

            # Channel Distribution Summary Pill
            career_cnt = sum(1 for i in res.get("all_results", []) if _normalize_source_channel(i.get("source_channel"), i.get("job_apply_url", "")) == "Career Page")
            li_cnt = sum(1 for i in res.get("all_results", []) if _normalize_source_channel(i.get("source_channel"), i.get("job_apply_url", "")) == "LinkedIn")
            nk_cnt = sum(1 for i in res.get("all_results", []) if _normalize_source_channel(i.get("source_channel"), i.get("job_apply_url", "")) == "Naukri")

            channel_summary_html = f"""
            <div style="background: #181D2A; border: 1px solid #282D3D; border-radius: 4px; padding: 7px 14px; margin: 10px 0 16px 0; display: flex; align-items: center; justify-content: space-between;">
                <div style="display: flex; align-items: center; gap: 14px; font-size: 12px;">
                    <span style="color: #9AA0A6; font-weight: 500;">Discovered Openings by Channel:</span>
                    <span><span class="source-pill-career">Career Page</span> <b style="color: #8AB4F8; margin-left: 4px;">{career_cnt} roles</b></span>
                    <span><span class="source-pill-linkedin">LinkedIn</span> <b style="color: #70B5F9; margin-left: 4px;">{li_cnt} roles</b></span>
                    <span><span class="source-pill-naukri">Naukri</span> <b style="color: #FF9E67; margin-left: 4px;">{nk_cnt} roles</b></span>
                </div>
                <span style="font-size: 11px; color: #9AA0A6;">Direct platform requisitions with exact Job IDs</span>
            </div>
            """
            render_html(channel_summary_html)

            # Export to PDF Panel with Interactive Filters
            with st.expander("Export Evaluation Report to PDF (Customizable Criteria)", expanded=False):
                st.markdown("<div style='font-size: 12.5px; color: #9AA0A6; margin-bottom: 8px;'>Select categories and source channels to include in your exported PDF dossier:</div>", unsafe_allow_html=True)
                exp_col1, exp_col2 = st.columns(2)
                with exp_col1:
                    st.markdown("<b style='font-size: 12px; color: #E8EAED;'>Include Categories:</b>", unsafe_allow_html=True)
                    pdf_inc_exact = st.checkbox("Exact Matches (>=75%)", value=True, key="pdf_chk_exact")
                    pdf_inc_action = st.checkbox("Action Needed (60%-74%)", value=True, key="pdf_chk_action")
                    pdf_inc_cross = st.checkbox("Cross-Domain Opportunities (Adjacent Disciplines)", value=True, key="pdf_chk_cross")
                    pdf_inc_div = st.checkbox("Role Divergent (<50%)", value=False, key="pdf_chk_div")
                    pdf_inc_noop = st.checkbox("Monitored 0 Openings Employers", value=False, key="pdf_chk_noop")

                with exp_col2:
                    st.markdown("<b style='font-size: 12px; color: #E8EAED;'>Include Source Channels:</b>", unsafe_allow_html=True)
                    pdf_inc_career = st.checkbox("Career Page Openings", value=True, key="pdf_chk_career")
                    pdf_inc_li = st.checkbox("LinkedIn Openings", value=True, key="pdf_chk_li")
                    pdf_inc_nk = st.checkbox("Naukri Openings", value=True, key="pdf_chk_nk")

                # Build the filtered list for PDF
                pdf_selected_cats = []
                pdf_pool = []
                if pdf_inc_exact:
                    pdf_selected_cats.append("Exact Matches")
                    pdf_pool.extend(res.get("exact_matches", []))
                if pdf_inc_action:
                    pdf_selected_cats.append("Action Needed")
                    pdf_pool.extend(res.get("action_needed", []))
                if pdf_inc_cross:
                    pdf_selected_cats.append("Cross-Domain")
                    pdf_pool.extend(res.get("cross_domain", []))
                if pdf_inc_div:
                    pdf_selected_cats.append("Role Divergent")
                    pdf_pool.extend(res.get("divergent", []))
                if pdf_inc_noop:
                    pdf_selected_cats.append("0 Openings Monitored")
                    pdf_pool.extend(res.get("no_openings", []))

                pdf_selected_chans = []
                if pdf_inc_career:
                    pdf_selected_chans.append("Career Page")
                if pdf_inc_li:
                    pdf_selected_chans.append("LinkedIn")
                if pdf_inc_nk:
                    pdf_selected_chans.append("Naukri")

                # Filter pdf_pool by channel
                pdf_final_items = [
                    item for item in pdf_pool
                    if _normalize_source_channel(item.get("source_channel"), item.get("job_apply_url", "")) in pdf_selected_chans
                ]

                # Candidate info for header
                cand_name = "Candidate"
                cand_title = "Software Engineer"
                cand_exp = 3.0
                try:
                    r_p = requests.get(f"{API_BASE}/api/profile", headers=get_auth_headers(), timeout=15)
                    if r_p.status_code == 200:
                        p_data = r_p.json()
                        cand_name = p_data.get("candidate_name", "Candidate")
                        cand_title = p_data.get("professional_title", "Software Engineer")
                        cand_exp = float(p_data.get("experience_years", 3.0))
                except Exception:
                    pass

                pdf_metrics = {
                    "exact_matches_count": res.get("exact_matches_count", len(res.get("exact_matches", []))),
                    "action_needed_count": res.get("action_needed_count", len(res.get("action_needed", []))),
                    "cross_domain_count": res.get("cross_domain_count", len(res.get("cross_domain", []))),
                    "divergent_count": res.get("divergent_count", len(res.get("divergent", []))),
                    "no_openings_count": res.get("no_openings_count", len(res.get("no_openings", []))),
                }

                try:
                    pdf_data = build_pdf_report(
                        candidate_name=cand_name,
                        professional_title=cand_title,
                        experience_years=cand_exp,
                        items=pdf_final_items,
                        metrics_summary=pdf_metrics,
                        selected_categories=pdf_selected_cats,
                        selected_channels=pdf_selected_chans
                    )
                    safe_name = re.sub(r'[^a-zA-Z0-9_-]', '_', cand_name)
                    st.download_button(
                        label=f"Download PDF Report ({len(pdf_final_items)} Roles)",
                        data=pdf_data,
                        file_name=f"JobRadar_Evaluation_Report_{safe_name}.pdf",
                        mime="application/pdf",
                        type="primary"
                    )
                except Exception as pdf_err:
                    st.error(f"Error compiling PDF: {pdf_err}")

            # In-Column Filters for Results Tables (Zero bulky standalone filters above table)
            rf_c1, rf_c2, rf_c3, rf_c4, rf_c5, rf_c6, rf_c7 = st.columns([1.8, 2.2, 1.2, 1.2, 1.1, 1.6, 1.0])
            with rf_c1:
                res_f_comp = st.text_input("Filter Company", "", placeholder="Filter Company...", label_visibility="collapsed", key="rf_comp")
            with rf_c2:
                res_f_title = st.text_input("Filter Title", "", placeholder="Filter Role Title...", label_visibility="collapsed", key="rf_title")
            with rf_c3:
                res_f_chan = st.selectbox("Filter Channel", ["All", "Career Page", "LinkedIn", "Naukri"], index=0, label_visibility="collapsed", key="rf_chan")
            with rf_c4:
                res_f_sec = st.selectbox("Filter Sector", ["All", "MNC", "AI_Startup", "Remote_First"], index=0, label_visibility="collapsed", key="rf_sec")
            with rf_c5:
                res_f_mode = st.selectbox("Filter Work Mode", ["All", "Hybrid", "Remote", "On-site"], index=0, label_visibility="collapsed", key="rf_mode")
            with rf_c6:
                res_f_skill = st.text_input("Filter Skill/ID", "", placeholder="Filter Skills or ID...", label_visibility="collapsed", key="rf_skill")
            with rf_c7:
                if st.button("Reset", use_container_width=True, key="rf_reset"):
                    st.session_state["rf_comp"] = ""
                    st.session_state["rf_title"] = ""
                    st.session_state["rf_chan"] = "All"
                    st.session_state["rf_sec"] = "All"
                    st.session_state["rf_mode"] = "All"
                    st.session_state["rf_skill"] = ""
                    st.rerun()

            def filter_result_items(items):
                if not items:
                    return []
                out = items
                if res_f_comp.strip():
                    q_c = res_f_comp.strip().lower()
                    out = [i for i in out if q_c in (i.get("company_name") or "").lower()]
                if res_f_title.strip():
                    q_t = res_f_title.strip().lower()
                    out = [i for i in out if q_t in (i.get("title") or "").lower()]
                if res_f_chan != "All":
                    out = [i for i in out if _normalize_source_channel(i.get("source_channel"), i.get("job_apply_url", "")) == res_f_chan]
                if res_f_sec != "All":
                    out = [i for i in out if i.get("company_group") == res_f_sec]
                if res_f_mode != "All":
                    out = [i for i in out if res_f_mode.lower() in (i.get("work_mode") or "").lower()]
                if res_f_skill.strip():
                    q_s = res_f_skill.strip().lower()
                    out = [
                        i for i in out if (
                            any(q_s in s.lower() for s in (i.get("matched_skills") or [])) or
                            any(q_s in s.lower() for s in (i.get("lag_skills") or [])) or
                            any(q_s in s.lower() for s in (i.get("skills_required") or [])) or
                            q_s in (i.get("job_id") or "").lower()
                        )
                    ]
                return out

            exact_items = filter_result_items(res.get("exact_matches", []))
            action_items = filter_result_items(res.get("action_needed", []))
            cross_items = filter_result_items(res.get("cross_domain", []))
            divergent_items = filter_result_items(res.get("divergent", []))
            no_op_items = filter_result_items(res.get("no_openings", []))

            # 1. Exact Matches Table (>= 75%)
            render_console_matches_table(
                title="Exact Matches (>= 75% Score) — Direct Requisitions",
                subtitle="Roles with verified high skill overlap and compatible experience. Recommended for immediate application.",
                items=exact_items,
                pill_class="status-pill-green",
                status_label="Exact Match"
            )

            # 2. Action Needed Table (60% - 74%)
            render_console_matches_table(
                title="Action Needed Before Applying (60% - 74% Score)",
                subtitle="High alignment with minor skill gaps. Address missing skills in tailoring tips before applying.",
                items=action_items,
                pill_class="status-pill-yellow",
                status_label="Action Needed"
            )

            # 3. Cross-Domain Opportunities Table (Adjacent Disciplines)
            render_console_matches_table(
                title="Cross-Domain Opportunities (Adjacent Disciplines)",
                subtitle="Roles outside your primary specialization matching your tooling/infrastructure stack (e.g. Docker, Microservices, Cloud). Requires discipline transition.",
                items=cross_items,
                pill_class="status-pill-purple",
                status_label="Cross-Domain Match"
            )

            # 4. Role Divergent Table (< 50%)
            render_console_matches_table(
                title="Role Matches Title, but Technical Stack Divergent (< 50% Score)",
                subtitle="Title contains AI/Engineer keywords, but technical requirements diverge (e.g. C++, CUDA kernel development, Swift iOS).",
                items=divergent_items,
                pill_class="status-pill-red",
                status_label="Divergent"
            )

            # 5. Companies with 0 Openings (Collapsible Expander)
            with st.expander(f"Monitored Companies with 0 Active Requisitions ({len(no_op_items)} Tracked Employers - Click to view)", expanded=False):
                render_no_openings_table(
                    title="Monitored Companies with 0 Current AI/Python Openings",
                    subtitle="These companies were checked during this run, but currently have 0 active GenAI / Python requisitions. Monitored on daily cron.",
                    items=no_op_items
                )

        _render_live_results_section()

    # -------------------------------------------------------------------------
    # TAB: DEEP ANALYSIS & TAILORING WORKBENCH
    # -------------------------------------------------------------------------
    elif "Deep Analysis & Tailoring" in selected_menu:
        render_deep_analysis_tab(user_email, user_name)

    # -------------------------------------------------------------------------
    # TAB 3: CANDIDATE PROFILE (YAML Ground Truth)
    # -------------------------------------------------------------------------
    elif "Candidate Profile" in selected_menu:
        try:
            r = requests.get(f"{API_BASE}/api/profile", headers=get_auth_headers(), timeout=15)
            if r.status_code == 200:
                p_data = r.json()
                
                skill_chips = "".join([f'<span class="chip-green">{s}</span>' for s in p_data['verified_skills']])
                profile_card_html = f"""
                <div class="console-table-container" style="padding: 16px 20px;">
                    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px;">
                        <div>
                            <div style="font-size: 16px; font-weight: 500; color: #E8EAED;">{p_data['candidate_name']}</div>
                            <div style="font-size: 12px; color: #9AA0A6; margin-top: 2px;">{p_data['professional_title']} • {p_data['experience_years']} Years Experience</div>
                        </div>
                        <span class="status-pill-green">Verified YAML Truth</span>
                    </div>
                    <div style="font-size: 11.5px; color: #9AA0A6; margin-bottom: 8px;">VERIFIED EXTRACTED SKILLS ({len(p_data['verified_skills'])}):</div>
                    <div>
                        {skill_chips}
                    </div>
                </div>
                """
                render_html(profile_card_html)

                st.markdown("<div style='font-size: 13px; font-weight: 500; margin-bottom: 6px;'>Stored YAML Schema (PostgreSQL):</div>", unsafe_allow_html=True)
                st.code(p_data["profile_yaml"], language="yaml")
            else:
                st.info("No candidate profile found. Please upload your document in 'Settings & Re-upload'.")
        except Exception as e:
            st.error(f"API Error: {e}")

    # -------------------------------------------------------------------------
    # TAB 4: SETTINGS & RE-UPLOAD
    # -------------------------------------------------------------------------
    elif "Settings & Re-upload" in selected_menu:
        st.markdown("<div style='font-weight: 500; font-size: 14px; margin-bottom: 4px;'>1. Cloud AI Provider & API Key Configuration</div>", unsafe_allow_html=True)
        st.caption("Configure Google Gemini or Groq to power deep role discovery, profile tailoring, and match reasoning. Saved keys are always hidden & masked.")

        saved_key_info: Dict[str, Any] = {}
        try:
            r_kstat = requests.get(f"{API_BASE}/api/user/api-key", headers=get_auth_headers(), timeout=8)
            if r_kstat.status_code == 200:
                saved_key_info = r_kstat.json()
        except Exception:
            pass

        has_saved_key = bool(saved_key_info.get("has_api_key"))
        saved_prov = saved_key_info.get("provider", "Built-in Deterministic Engine")
        saved_masked = saved_key_info.get("masked_api_key", "")
        saved_ep = saved_key_info.get("llm_endpoint", "")

        if has_saved_key:
            render_html(f"""
            <div style="background:#141B29;border:1px solid #253047;border-left:4px solid #81C995;border-radius:6px;padding:10px 14px;margin-bottom:12px;">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                    <div style="font-size:12.5px;color:#E8EAED;">
                        <span class="status-pill-green" style="margin-right:8px;">API Key Configured</span>
                        Provider: <b style="color:#8AB4F8;">{html.escape(str(saved_prov))}</b> &nbsp;|&nbsp;
                        Key: <code style="background:#0F141F;color:#81C995;padding:2px 6px;border-radius:4px;">{html.escape(str(saved_masked))}</code>
                    </div>
                    <div style="font-size:11px;color:#9AA0A6;">{html.escape(str(saved_ep))}</div>
                </div>
            </div>
            """)
        else:
            render_html("""
            <div style="background:#141B29;border:1px solid #253047;border-left:4px solid #FDD663;border-radius:6px;padding:9px 14px;margin-bottom:12px;font-size:12px;color:#BDC1C6;">
                No cloud API key saved in your account — currently using the Built-in Deterministic Engine.
            </div>
            """)

        default_prov_idx = 1 if saved_prov == "Groq" else 0
        prov_col, key_col, end_col = st.columns([1.2, 2.2, 1.8])
        with prov_col:
            set_provider = st.selectbox("Cloud AI Provider", ["Google Gemini", "Groq"], index=default_prov_idx, key="settings_prov_select")
        with key_col:
            if has_saved_key:
                def_key_ph = f"Already configured ({saved_masked}) — enter new key only to replace"
            else:
                def_key_ph = "Enter Gemini API key (any format)" if set_provider == "Google Gemini" else "gsk_... or enter Groq API key"
            g_key = st.text_input(f"{set_provider} API Key (Hidden)", type="password", value="", placeholder=def_key_ph, key="settings_key_input")
        with end_col:
            def_endpoint = "https://generativelanguage.googleapis.com/v1beta/openai/" if set_provider == "Google Gemini" else "https://api.groq.com/openai/v1"
            endpoint = st.text_input("Endpoint URL", value=def_endpoint, key="settings_endpoint_input")

        btn_k1, btn_k2 = st.columns([1.5, 1.0])
        with btn_k1:
            save_key_clicked = st.button("Test & Save New API Key" if has_saved_key else "Test & Save API Configuration", type="primary", use_container_width=True)
        with btn_k2:
            clear_key_clicked = st.button("Clear Saved API Key", type="secondary", use_container_width=True, disabled=(not has_saved_key))

        if clear_key_clicked and has_saved_key:
            try:
                r_del = requests.delete(f"{API_BASE}/api/user/api-key", headers=get_auth_headers(), timeout=8)
                if r_del.status_code == 200:
                    st.session_state.pop("gemini_api_key", None)
                    st.session_state.pop("user_api_key", None)
                    st.session_state["gemini_key_validated"] = False
                    st.success("Saved API key removed.")
                    st.rerun()
            except Exception as ex:
                st.error(f"Could not clear API key: {ex}")

        if save_key_clicked:
            if g_key and g_key.strip():
                with st.spinner(f"Testing key live with {set_provider}..."):
                    is_valid, v_msg = _validate_llm_key_live(set_provider, g_key.strip())
                    if is_valid:
                        try:
                            r = requests.post(
                                f"{API_BASE}/api/user/api-key",
                                json={"api_key": g_key.strip(), "llm_endpoint": endpoint, "provider": set_provider.lower()},
                                headers=get_auth_headers(),
                                timeout=8
                            )
                            if r.status_code == 200:
                                st.session_state.gemini_api_key = g_key.strip()
                                st.session_state.gemini_key_validated = True
                                st.session_state.llm_endpoint = endpoint
                                st.session_state.llm_provider = set_provider
                                st.session_state.pop("settings_key_input", None)
                                st.success(f"{v_msg} Saved successfully in PostgreSQL!")
                                st.rerun()
                            else:
                                st.error(f"Error saving to database: {r.text}")
                        except Exception as e:
                            st.error(f"Error: {e}")
                    else:
                        st.error(f"Validation failed: {v_msg}")
            elif has_saved_key:
                st.info(f"Keeping existing configured {saved_prov} API key ({saved_masked}).")
            else:
                st.info("Using built-in deterministic extraction engine.")

        st.markdown("<hr style='border-color: #282D3B; margin: 20px 0;'>", unsafe_allow_html=True)

        st.markdown("<div style='font-weight: 500; font-size: 14px; margin-bottom: 4px;'>2. Base Candidate Document & YAML Profile Ground Truth</div>", unsafe_allow_html=True)
        st.caption("View your active uploaded document status below, or upload a new PDF, DOCX, MD, or TXT file to replace and recompile.")

        existing_prof: Dict[str, Any] = {}
        try:
            r_curp = requests.get(f"{API_BASE}/api/profile", headers=get_auth_headers(), timeout=8)
            if r_curp.status_code == 200:
                existing_prof = r_curp.json()
        except Exception:
            pass

        if existing_prof:
            src_name = html.escape(str(existing_prof.get("source_filename") or "Onboarded Profile Document"))
            cand_n = html.escape(str(existing_prof.get("candidate_name") or "Candidate"))
            cand_r = html.escape(str(existing_prof.get("professional_title") or "Engineer"))
            cand_exp_v = existing_prof.get("experience_years", 3.0)
            sk_cnt = len(existing_prof.get("verified_skills") or [])
            upd_raw = str(existing_prof.get("updated_at") or "")[:19].replace("T", " ")
            upd_badge = f" &nbsp;|&nbsp; Updated: <b>{html.escape(upd_raw)} UTC</b>" if upd_raw else ""
            render_html(f"""
            <div style="background:#141B29;border:1px solid #253047;border-left:4px solid #8AB4F8;border-radius:6px;padding:10px 14px;margin-bottom:12px;">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                    <div style="font-size:12.5px;color:#E8EAED;">
                        <span class="status-pill-green" style="margin-right:8px;">Document Already Uploaded</span>
                        <b>{cand_n}</b> ({cand_r} · {cand_exp_v} yrs) &nbsp;|&nbsp;
                        Source: <b style="color:#8AB4F8;">{src_name}</b> &nbsp;|&nbsp;
                        Skills Indexed: <b>{sk_cnt}</b>{upd_badge}
                    </div>
                </div>
            </div>
            """)
            with st.expander("Preview Currently Stored Profile YAML", expanded=False):
                st.code(existing_prof.get("profile_yaml", ""), language="yaml")

        new_doc = st.file_uploader("Upload Replacement Document (PDF / DOCX / TXT / MD / YAML)", type=["pdf", "docx", "txt", "md", "yaml", "yml"], key="reupload_doc_uploader")
        if new_doc:
            if st.session_state.get("last_reuploaded_doc_name") != new_doc.name:
                st.session_state.reupload_yaml = None
                st.session_state.reupload_meta = None
                st.session_state.last_reuploaded_doc_name = new_doc.name
        if new_doc and st.button("Extract Text & Recompile YAML", type="primary"):
            with st.spinner("Extracting text and compiling fresh YAML schema..."):
                try:
                    active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
                    files = {"file": (new_doc.name, new_doc.getvalue(), new_doc.type)}
                    r = requests.post(f"{active_api}/api/profile/upload", files=files, headers=get_auth_headers(), timeout=30)
                    if r.status_code == 200:
                        data = r.json()
                        st.session_state.reupload_yaml = data["profile_yaml"]
                        st.session_state.reupload_meta = data
                        st.success(f"Successfully extracted {len(data['verified_skills'])} verified skills across all sections!")
                    else:
                        st.error(f"Extraction failed: {r.text}")
                except Exception as e:
                    st.error(f"Error: {e}")

        if "reupload_yaml" in st.session_state and st.session_state.reupload_yaml:
            meta = st.session_state.reupload_meta
            re_parsed = {}
            try:
                re_parsed = yaml.safe_load(st.session_state.reupload_yaml) or {}
            except Exception:
                pass

            re_exp = re_parsed.get("experience", [])
            re_proj = re_parsed.get("projects", [])
            re_edu = re_parsed.get("education", [])
            re_skills = meta.get("verified_skills", [])

            t_sk, t_ex, t_pr, t_ed, t_ym = st.tabs([
                f"Skills ({len(re_skills)})",
                f"Experience ({len(re_exp)})",
                f"Projects ({len(re_proj)})",
                f"Education ({len(re_edu)})",
                "Review YAML"
            ])

            with t_sk:
                chips = "".join([f'<span class="chip-green">{s}</span>' for s in re_skills])
                st.markdown(f"<div style='margin-bottom: 12px;'>{chips}</div>", unsafe_allow_html=True)

            with t_ex:
                for exp_item in re_exp:
                    st.markdown(f"**{exp_item.get('role')}** @ **{exp_item.get('company')}**")
                    for b in exp_item.get("bullets", []):
                        st.markdown(f"- {b}")
                    st.markdown("---")

            with t_pr:
                for pr in re_proj:
                    st.markdown(f"**{pr.get('name')}**" + (f" *({pr.get('tech_stack')})*" if pr.get('tech_stack') else ""))
                    for b in pr.get("bullets", []):
                        st.markdown(f"- {b}")
                    st.markdown("---")

            with t_ed:
                for ed in re_edu:
                    st.markdown(f"**{ed.get('degree')}** — {ed.get('institution')} *({ed.get('period') or ed.get('year')})*")

            with t_ym:
                revised_yaml = st.text_area("Review Extracted YAML Profile", value=st.session_state.reupload_yaml, height=240)

            if st.button("Confirm & Save to PostgreSQL", type="primary"):
                try:
                    active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
                    payload = {
                        "candidate_name": meta["candidate_name"],
                        "professional_title": meta["professional_title"],
                        "experience_years": meta["experience_years"],
                        "verified_skills": meta["verified_skills"],
                        "profile_yaml": revised_yaml if 'revised_yaml' in locals() else st.session_state.reupload_yaml,
                        "source_filename": meta.get("filename") or st.session_state.get("last_reuploaded_doc_name") or "Re-uploaded Profile Document",
                    }
                    r = requests.post(f"{active_api}/api/profile/save", json=payload, headers=get_auth_headers(), timeout=10)
                    if r.status_code == 200:
                        st.success("Candidate Profile updated successfully in database!")
                        st.session_state.reupload_yaml = None
                        time.sleep(1)
                        st.rerun()
                except Exception as e:
                    st.error(f"Error saving: {e}")

        st.markdown("<hr style='border-color: #282D3B; margin: 20px 0;'>", unsafe_allow_html=True)

        st.markdown("<div style='font-weight: 500; font-size: 14px; margin-bottom: 4px;'>3. Reset Profile</div>", unsafe_allow_html=True)
        st.caption("Wipe the active profile to re-trigger the initial upload sequence.")
        if st.button("Reset Candidate Profile", type="secondary"):
            try:
                r = requests.post(f"{API_BASE}/api/profile/reset", headers=get_auth_headers(), timeout=5)
                if r.status_code == 200:
                    st.session_state.is_onboarded = False
                    st.session_state.analysis_results = None
                    st.warning("Profile reset successfully.")
                    time.sleep(1)
                    st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")

        # ---------------------------------------------------------------------
        # 4. User Access Management (Visible only to boobesh2509@gmail.com)
        # ---------------------------------------------------------------------
        if (user_email or "").strip().lower() == "boobesh2509@gmail.com":
            st.markdown("<hr style='border-color: #282D3B; margin: 20px 0;'>", unsafe_allow_html=True)
            st.markdown("<div style='font-weight: 500; font-size: 14px; margin-bottom: 4px;'>4. User Access Management (Administrator Only)</div>", unsafe_allow_html=True)
            st.caption("Manage authorized enterprise users. Only accounts explicitly authorized below can sign in.")

            with st.expander("Authorize New User Email", expanded=False):
                with st.form("admin_add_user_form"):
                    col_u1, col_u2 = st.columns(2)
                    with col_u1:
                        new_u_email = st.text_input("New User Email", placeholder="colleague@domain.com")
                    with col_u2:
                        new_u_name = st.text_input("Display Name", placeholder="Colleague Name")
                    btn_add = st.form_submit_button("Authorize User Email", type="primary")
                    if btn_add:
                        clean_add = (new_u_email or "").strip().lower()
                        if clean_add and "@" in clean_add:
                            try:
                                r_add = requests.post(
                                    f"{API_BASE}/api/admin/users",
                                    json={"email": clean_add, "name": new_u_name or clean_add.split("@")[0].title()},
                                    headers=get_auth_headers(),
                                    timeout=6
                                )
                                if r_add.status_code == 200:
                                    st.success(f"User '{clean_add}' has been authorized successfully.")
                                    time.sleep(1)
                                    st.rerun()
                                else:
                                    err_msg = r_add.text
                                    try:
                                        err_msg = r_add.json().get("detail", err_msg)
                                    except Exception:
                                        pass
                                    st.error(f"Failed to authorize: {err_msg}")
                            except Exception as e:
                                st.error(f"API Error: {e}")
                        else:
                            st.warning("Please provide a valid email address.")

            # Display Authorized Users Table
            try:
                r_users = requests.get(f"{API_BASE}/api/admin/users", headers=get_auth_headers(), timeout=6)
                if r_users.status_code == 200:
                    user_list = r_users.json()
                    st.markdown(f"<div style='font-size: 12.5px; color: #BDC1C6; margin: 12px 0 6px 0; font-weight: 500;'>Authorized Accounts ({len(user_list)}):</div>", unsafe_allow_html=True)
                    
                    user_rows_html = []
                    for u in user_list:
                        u_mail = u.get("email", "")
                        u_disp = u.get("display_name", "")
                        is_super = u.get("is_superadmin", False)
                        role_pill = '<span class="status-pill-green">Superadmin</span>' if is_super else '<span class="status-pill-blue">Authorized</span>'
                        created_str = (u.get("created_at") or "N/A")[:19]
                        user_rows_html.append(f"""
                        <tr>
                            <td><b style="color: #E8EAED;">{u_mail}</b></td>
                            <td>{u_disp}</td>
                            <td>{role_pill}</td>
                            <td>{created_str}</td>
                        </tr>
                        """)

                    u_table = f"""
                    <table class="console-table" style="margin-bottom: 14px;">
                        <thead>
                            <tr>
                                <th>Account Email</th>
                                <th>Display Name</th>
                                <th>Role</th>
                                <th>Authorized Date</th>
                            </tr>
                        </thead>
                        <tbody>
                            {''.join(user_rows_html)}
                        </tbody>
                    </table>
                    """
                    render_html(u_table)

                    # Revoke controls for non-superadmin accounts
                    non_super_emails = [u.get("email") for u in user_list if not u.get("is_superadmin")]
                    if non_super_emails:
                        with st.form("revoke_user_form"):
                            st.markdown("<div style='font-size: 12px; color: #9AA0A6;'>Revoke Access for Account:</div>", unsafe_allow_html=True)
                            c_del1, c_del2 = st.columns([3, 1])
                            with c_del1:
                                target_del = st.selectbox("Select Account", options=non_super_emails, label_visibility="collapsed")
                            with c_del2:
                                btn_del = st.form_submit_button("Revoke Access", type="secondary")
                            if btn_del and target_del:
                                try:
                                    r_del = requests.delete(f"{API_BASE}/api/admin/users/{target_del}", headers=get_auth_headers(), timeout=6)
                                    if r_del.status_code == 200:
                                        st.success(f"Access revoked for '{target_del}'.")
                                        time.sleep(1)
                                        st.rerun()
                                    else:
                                        st.error(f"Revocation failed: {r_del.text}")
                                except Exception as e:
                                    st.error(f"API Error: {e}")
                else:
                    st.error(f"Cannot load users: {r_users.text}")
            except Exception as e:
                st.error(f"API connection failed: {e}")

    # -------------------------------------------------------------------------
    # TAB 5: MONITORED COMPANIES DIRECTORY (2,000+)
    # -------------------------------------------------------------------------
    elif "Monitored Companies" in selected_menu:
        # Search & Display Filter
        dir_c1, dir_c2 = st.columns([3, 1])
        with dir_c1:
            dir_search = st.text_input("Filter Monitored Employers...", "", placeholder="Type company name e.g. OpenAI, Microsoft, Stripe...")
        with dir_c2:
            dir_limit_sel = st.selectbox("Display Limit", [50, 100, 250, "All"], index=1)

        all_jobs_pool = st.session_state.daily_jobs
        if dir_search:
            all_jobs_pool = [j for j in all_jobs_pool if dir_search.lower() in j.get('company_name', '').lower()]

        dir_limit_val = len(all_jobs_pool) if dir_limit_sel == "All" else int(dir_limit_sel)
        viewing_jobs = all_jobs_pool[:dir_limit_val]

        all_rows = []
        for job in viewing_jobs:
            c_name = job.get('company_name', 'Company')
            job_title = job.get('title', 'Role')
            grp = job.get('company_group', 'Enterprise')
            loc = job.get('location', 'Global')
            mode = job.get('work_mode', 'Remote')
            apply_link = resolve_career_url(job, c_name)
            ch = job.get('source_channel') or CompanyService.get_channel_from_url(apply_link)
            source_pill = get_source_pill_html(ch)
            all_rows.append(f"""
            <tr>
                <td style="width: 30px;"><input type="checkbox"></td>
                <td><b style="color: #8AB4F8;">{c_name}</b></td>
                <td><span class="status-pill-gray">{grp}</span></td>
                <td>{source_pill}</td>
                <td>{job_title}</td>
                <td>{loc} ({mode})</td>
                <td><a href="{apply_link}" target="_blank" style="color: #8AB4F8; text-decoration: none;">{ch} Requisition ↗</a></td>
            </tr>
            """)

        full_monitored_table = f"""
        <div class="console-table-container">
            <div class="console-table-header">
                <div class="console-table-title">
                    <span>Global Tracked Employers Registry ({len(all_jobs_pool)} Matching)</span>
                </div>
                <div style="font-size: 11.5px; color: #9AA0A6;">
                    Showing {len(viewing_jobs)} of {len(all_jobs_pool)} total monitored employers across MNCs, AI Startups & Remote SaaS
                </div>
            </div>
            <table class="console-table">
                <thead>
                    <tr>
                        <th style="width: 30px;">[ ]</th>
                        <th>Company Name</th>
                        <th>Sector</th>
                        <th>Channel</th>
                        <th>Representative Role</th>
                        <th>Location / Mode</th>
                        <th>Platform Requisition Link</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(all_rows)}
                </tbody>
            </table>
        </div>
        """
        render_html(full_monitored_table)

    # -------------------------------------------------------------------------
    # TAB 6: JOB SYNC ENGINE (Admin Only: boobesh2509@gmail.com)
    # -------------------------------------------------------------------------
    elif "Job Sync Engine" in selected_menu:
        render_job_sync_engine_tab(user_email)

    # -------------------------------------------------------------------------
    # TAB 7: MANUAL ATS PRO ANALYZER (Manual Document + Manual JD + Chat + Tailor)
    # -------------------------------------------------------------------------
    elif "Manual ATS Pro Analyzer" in selected_menu:
        render_manual_ats_pro_tab(user_email, user_name)


# -----------------------------------------------------------------------------
# Component: Manual Pro ATS Analyzer, Interactive Chat & Tailor Connector
# -----------------------------------------------------------------------------
def _run_manual_ats_rework_items(feedback_items: List[Dict[str, Any]], parsed_jd: Dict[str, Any], action_label: str = "Applying Feedback"):
    """Streams /api/ats/rework-stream, updates document + recalculated score, and appends progression history."""
    if not feedback_items:
        st.info("No actionable feedback items selected.")
        return
    m_jid = parsed_jd.get("job_id", "manual")
    with st.status(f"{action_label}...", expanded=True) as rw_stat:
        try:
            payload = {
                "candidate_markdown": st.session_state.get("manual_ats_doc_md", ""),
                "jd_text": st.session_state.get("manual_ats_jd_text", ""),
                "role_title": parsed_jd.get("title", ""),
                "company_name": parsed_jd.get("company_name", ""),
                "feedback_items": feedback_items,
                "api_key": st.session_state.get("user_gemini_key"),
                "parsed_jd_override": parsed_jd,
            }
            r_rw = requests.post(
                f"{API_BASE}/api/ats/rework-stream",
                json=payload,
                headers=get_auth_headers(),
                stream=True,
                timeout=90,
            )
            if r_rw.status_code != 200:
                rw_stat.update(label=f"Rework failed ({r_rw.status_code})", state="error")
                st.error(r_rw.text)
                return

            rework_res = None
            for raw_line in r_rw.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                try:
                    ev = json.loads(raw_line)
                except Exception:
                    continue
                if ev.get("type") == "status":
                    step_lbl = ev.get("step", "Reworking")
                    detail_txt = ev.get("detail", "")
                    rw_stat.update(label=f"{step_lbl}...", state="running")
                    st.write(f"**{step_lbl}**: {detail_txt}")
                elif ev.get("type") == "result":
                    rework_res = ev.get("rework")

            if rework_res:
                updated_md = clean_markdown_links(rework_res.get("updated_markdown", ""))
                st.session_state["manual_ats_doc_md"] = updated_md
                st.session_state.pop("manual_ats_doc_editor", None)
                st.session_state[f"active_doc_md_{m_jid}"] = updated_md
                st.session_state["manual_ats_report"] = rework_res["report"]
                st.session_state.pop("manual_ats_pdf_ready", None)

                resolved = set(st.session_state.get("manual_ats_resolved_ids") or [])
                for f_item in feedback_items:
                    if (f_item.get("action") or "apply").lower() != "skip":
                        resolved.add(f_item["id"])
                st.session_state["manual_ats_resolved_ids"] = list(resolved)

                history = list(st.session_state.get("manual_ats_score_history") or [])
                if len(history) == 1 and rework_res.get("score_before") is not None:
                    sb = float(rework_res["score_before"])
                    if abs(float(history[0].get("score", sb)) - sb) > 0.05:
                        history[0]["score_before"] = sb
                        history[0]["score"] = sb
                        st.session_state["manual_ats_baseline_score"] = sb
                history.append({
                    "step": len(history),
                    "label": action_label,
                    "score_before": rework_res.get("score_before"),
                    "score": rework_res.get("score_after"),
                    "delta": rework_res.get("score_delta", 0.0),
                    "changes": rework_res.get("changes_made") or ["Applied targeted rework"],
                    "engine": rework_res.get("engine_used", "Surgical ATS Editor"),
                })
                st.session_state["manual_ats_score_history"] = history
                delta_v = rework_res.get("score_delta", 0.0)
                rw_stat.update(
                    label=f"Updated Score: {rework_res.get('score_after')}% ({'+' if delta_v >= 0 else ''}{delta_v}%)",
                    state="complete",
                    expanded=False,
                )
                st.rerun()
        except Exception as ex:
            rw_stat.update(label="Rework error", state="error")
            st.error(f"Error applying feedback: {ex}")


def render_manual_ats_pro_tab(user_email: str, user_name: str):
    """
    Dedicated Real-World Enterprise ATS Check & Multi-Perspective AI Analyzer.
    Allows uploading any candidate document (or using onboarded profile) + pasting
    any manual JD, running an exhaustive 6-dimension + AI audit with live progress,
    discussing findings in an interactive Pro ATS Chat, and seamlessly opening the
    Document Tailor Workbench to alter & save the document.
    """
    st.markdown("""
    <div style="margin-bottom: 14px;">
        <div style="font-size: 16px; font-weight: 600; color: #E8EAED;">Manual Pro ATS Analyzer & Interactive Coach</div>
        <div style="font-size: 12px; color: #9AA0A6; margin-top: 2px;">
            Upload any candidate document and paste any Job Description manually to run a real-world enterprise ATS simulation (Knockout Gates, Must-Have Keywords, STAR Impact, Parseability, and Multi-Perspective AI Audit), discuss gaps in live chat, and alter & save directly in the Tailor Workbench.
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Ensure state containers exist
    if "manual_ats_doc_md" not in st.session_state:
        base_md = ""
        try:
            r_md = requests.get(f"{API_BASE}/api/profile/markdown", headers=get_auth_headers(), timeout=5)
            if r_md.status_code == 200:
                base_md = r_md.json().get("markdown", "")
        except Exception:
            pass
        if not base_md:
            base_md = get_candidate_base_markdown(user_email, "")
        st.session_state["manual_ats_doc_md"] = clean_markdown_links(base_md)

    if "manual_ats_jobs" not in st.session_state:
        st.session_state["manual_ats_jobs"] = []

    # -------------------------------------------------------------------------
    # 1. SIDE-BY-SIDE INPUTS: Candidate Document | Manual JD
    # -------------------------------------------------------------------------
    in_col1, in_col2 = st.columns([1.0, 1.1], gap="large")

    with in_col1:
        st.markdown("<div style='font-size: 13px; font-weight: 600; color: #8AB4F8; margin-bottom: 6px;'>1. Candidate Document Input</div>", unsafe_allow_html=True)
        doc_source = st.radio(
            "Document Source",
            ["Upload Custom Document (PDF / DOCX / MD / TXT)", "Use Onboarded Profile Document"],
            index=1 if st.session_state.get("manual_ats_doc_md") else 0,
            horizontal=True,
            key="manual_ats_doc_src"
        )

        if doc_source.startswith("Upload"):
            up_doc = st.file_uploader(
                "Upload Candidate Document",
                type=["pdf", "docx", "md", "txt"],
                key="manual_ats_doc_uploader",
                label_visibility="collapsed"
            )
            if up_doc is not None and st.session_state.get("manual_ats_last_file") != f"{up_doc.name}_{up_doc.size}":
                with st.status(f"Parsing uploaded document '{up_doc.name}'...", expanded=True) as p_stat:
                    st.write("Extracting layout, contact headers, section boundaries & bullet points...")
                    try:
                        r_up = requests.post(
                            f"{API_BASE}/api/ats/parse-document",
                            files={"file": (up_doc.name, up_doc.getvalue(), up_doc.type or "application/octet-stream")},
                            headers=get_auth_headers(),
                            timeout=30
                        )
                        if r_up.status_code == 200:
                            parsed_doc = r_up.json()
                            st.session_state["manual_ats_doc_md"] = parsed_doc.get("markdown", "")
                            st.session_state.pop("manual_ats_doc_editor", None)
                            st.session_state["manual_ats_doc_metrics"] = parsed_doc.get("metrics", {})
                            st.session_state["manual_ats_last_file"] = f"{up_doc.name}_{up_doc.size}"
                            st.write(f"Parsed {parsed_doc.get('metrics', {}).get('word_count', 0)} words & {parsed_doc.get('metrics', {}).get('total_bullets', 0)} bullet points.")
                            p_stat.update(label=f"Loaded '{up_doc.name}' cleanly!", state="complete", expanded=False)
                        else:
                            p_stat.update(label=f"Document parse failed ({r_up.status_code})", state="error")
                            st.error(r_up.text)
                    except Exception as ex:
                        p_stat.update(label="Upload error", state="error")
                        st.error(str(ex))
        else:
            if st.button("Reload Fresh Onboarded Base Document", key="reload_base_manual_ats", type="secondary"):
                with st.spinner("Loading onboarded document from profile..."):
                    try:
                        r_md = requests.get(f"{API_BASE}/api/profile/markdown", headers=get_auth_headers(), timeout=5)
                        if r_md.status_code == 200:
                            st.session_state["manual_ats_doc_md"] = clean_markdown_links(r_md.json().get("markdown", ""))
                            st.session_state.pop("manual_ats_doc_editor", None)
                            st.success("Reloaded onboarded base document.")
                    except Exception as ex:
                        st.error(f"Could not reload profile document: {ex}")

        doc_md_val = st.text_area(
            "Candidate Document Content (Editable Markdown)",
            value=st.session_state.get("manual_ats_doc_md", ""),
            height=260,
            key="manual_ats_doc_editor"
        )
        if doc_md_val != st.session_state.get("manual_ats_doc_md", ""):
            st.session_state["manual_ats_doc_md"] = doc_md_val

        doc_m = st.session_state.get("manual_ats_doc_metrics")
        word_c = len(re.findall(r"\b\w+\b", doc_md_val or ""))
        st.caption(f"Document Length: {word_c} words" + (f" | Bullets: {doc_m.get('total_bullets', 0)} ({doc_m.get('quantification_pct', 0)}% quantified)" if doc_m else ""))

    with in_col2:
        st.markdown("<div style='font-size: 13px; font-weight: 600; color: #8AB4F8; margin-bottom: 6px;'>2. Manual Job Description (JD) Input</div>", unsafe_allow_html=True)
        j_r1, j_r2 = st.columns(2)
        with j_r1:
            manual_role_in = st.text_input(
                "Target Role Title (Optional - auto-detected if empty)",
                value=st.session_state.get("manual_ats_role_in", ""),
                placeholder="e.g. Senior GenAI / Cloud Architect",
                key="manual_ats_role_widget"
            )
            st.session_state["manual_ats_role_in"] = manual_role_in
        with j_r2:
            manual_comp_in = st.text_input(
                "Target Company Name (Optional)",
                value=st.session_state.get("manual_ats_comp_in", ""),
                placeholder="e.g. Google / Databricks / Target Corp",
                key="manual_ats_comp_widget"
            )
            st.session_state["manual_ats_comp_in"] = manual_comp_in

        up_jd_file = st.file_uploader(
            "Or upload JD file (.txt / .md / .pdf)",
            type=["txt", "md", "pdf", "docx"],
            key="manual_ats_jd_uploader"
        )
        if up_jd_file is not None and st.session_state.get("manual_ats_last_jd_file") != f"{up_jd_file.name}_{up_jd_file.size}":
            try:
                r_jdup = requests.post(
                    f"{API_BASE}/api/ats/parse-document",
                    files={"file": (up_jd_file.name, up_jd_file.getvalue(), up_jd_file.type or "application/octet-stream")},
                    headers=get_auth_headers(),
                    timeout=30
                )
                if r_jdup.status_code == 200:
                    st.session_state["manual_ats_jd_text"] = r_jdup.json().get("raw_text", "")
                    st.session_state.pop("manual_ats_jd_widget", None)
                    st.session_state["manual_ats_last_jd_file"] = f"{up_jd_file.name}_{up_jd_file.size}"
            except Exception:
                pass

        manual_jd_val = st.text_area(
            "Paste Complete Job Description (Responsibilities, Requirements, Preferred Skills)",
            value=st.session_state.get("manual_ats_jd_text", ""),
            height=210,
            placeholder="Paste full JD text here... (minimum 30 characters)",
            key="manual_ats_jd_widget"
        )
        st.session_state["manual_ats_jd_text"] = manual_jd_val

    # -------------------------------------------------------------------------
    # 2. TRIGGER REAL-WORLD PRO ATS EVALUATION WITH LIVE PROGRESS STREAMING
    # -------------------------------------------------------------------------
    run_col1, run_col2 = st.columns([1.4, 2.6])
    with run_col1:
        run_pro_btn = st.button("Run Real-World Pro ATS Check", type="primary", use_container_width=True, key="run_manual_pro_ats_btn")
    with run_col2:
        st.caption("Analyzes knockout gates, exact vs semantic keyword hits, STAR quantification, ATS parseability, and generates an AI Hiring Manager critique.")

    if run_pro_btn:
        if not (manual_jd_val or "").strip() or len(manual_jd_val.strip()) < 30:
            st.warning("Please paste a valid Job Description (at least 30 characters) before running the ATS check.")
        elif not (doc_md_val or "").strip() or len(doc_md_val.strip()) < 40:
            st.warning("Please provide or upload a valid candidate document before running the ATS check.")
        else:
            with st.status("Initializing Real-World Pro ATS Audit...", expanded=True) as audit_status:
                try:
                    req_payload = {
                        "candidate_markdown": doc_md_val,
                        "jd_text": manual_jd_val,
                        "role_title": manual_role_in,
                        "company_name": manual_comp_in,
                        "api_key": st.session_state.get("user_gemini_key")
                    }
                    r_eval = requests.post(
                        f"{API_BASE}/api/ats/pro-evaluate-stream",
                        json=req_payload,
                        headers=get_auth_headers(),
                        stream=True,
                        timeout=90
                    )
                    if r_eval.status_code != 200:
                        audit_status.update(label=f"ATS Check failed ({r_eval.status_code})", state="error")
                        st.error(r_eval.text)
                    else:
                        final_report = None
                        for raw_line in r_eval.iter_lines(decode_unicode=True):
                            if not raw_line:
                                continue
                            try:
                                ev = json.loads(raw_line)
                            except Exception:
                                continue
                            if ev.get("type") == "status":
                                step_lbl = ev.get("step", "Processing")
                                detail_txt = ev.get("detail", "")
                                audit_status.update(label=f"{step_lbl}...", state="running")
                                st.write(f"**{step_lbl}**: {detail_txt}")
                            elif ev.get("type") == "result":
                                final_report = ev.get("report")

                        if final_report:
                            st.session_state["manual_ats_report"] = final_report
                            st.session_state["manual_ats_baseline_score"] = final_report["overall_score"]
                            st.session_state["manual_ats_score_history"] = [{
                                "step": 0,
                                "label": "Initial ATS Scan",
                                "score_before": final_report["overall_score"],
                                "score": final_report["overall_score"],
                                "delta": 0.0,
                                "changes": [f"Baseline scan: {len(final_report.get('findings', []))} granular findings identified."],
                                "engine": final_report.get("audit_engine", "Pro ATS Engine"),
                            }]
                            st.session_state["manual_ats_resolved_ids"] = []
                            st.session_state["manual_ats_skipped_ids"] = []
                            st.session_state.pop("manual_ats_pdf_ready", None)

                            parsed_job = dict(final_report["parsed_job_data"])
                            parsed_job["ats_report"] = {
                                "overall_score": final_report["overall_score"],
                                "verdict": final_report["verdict"],
                                "dimension_scores": final_report["dimension_scores"],
                                "knockout_checks": final_report["knockout_checks"],
                                "missing_must_haves": final_report["missing_must_haves"],
                                "framing_opportunities": final_report["framing_opportunities"],
                                "parseability_report": final_report["parseability_report"]
                            }
                            # Register in manual_ats_jobs so Tailor Workbench recognizes it immediately
                            mj_list = [j for j in st.session_state.get("manual_ats_jobs", []) if j.get("job_id") != parsed_job["job_id"]]
                            mj_list.insert(0, parsed_job)
                            st.session_state["manual_ats_jobs"] = mj_list
                            st.session_state[f"active_doc_md_{parsed_job['job_id']}"] = clean_markdown_links(doc_md_val)

                            # Seed a crisp opening summary in the Pro ATS Chat (no giant H3 title)
                            m_chat_key = f"manual_ats_chat_{parsed_job['job_id']}"
                            miss_str = ", ".join(f"`{m}`" for m in final_report["missing_must_haves"][:6]) or "None"
                            st.session_state[m_chat_key] = [
                                {
                                    "role": "assistant",
                                    "content": (
                                        f"**Pro ATS Audit Ready · {final_report['overall_score']}% ({final_report['verdict']})**\n\n"
                                        f"Evaluated against **{parsed_job['title']}** @ **{parsed_job['company_name']}** via `{final_report.get('audit_engine', 'Pro ATS Engine')}`.\n\n"
                                        f"- **Exact Keyword Hits**: {len(final_report['matched_keywords'])} verified skills\n"
                                        f"- **Semantic Framing Wins**: {len(final_report['framing_opportunities'])} quick improvements\n"
                                        f"- **Missing Must-Haves**: {miss_str}\n\n"
                                        f"Ask me for any recruiter or hiring manager breakdown, or instruct edits to update your document before saving."
                                    )
                                }
                            ]
                            audit_status.update(label=f"Pro ATS Audit Complete — {final_report['overall_score']}% ({final_report['verdict']})", state="complete", expanded=False)
                except Exception as eval_ex:
                    audit_status.update(label="ATS Check failed", state="error")
                    st.error(f"Error executing ATS check: {eval_ex}")

    # -------------------------------------------------------------------------
    # 3. RENDER PRO ATS REPORT + INTERACTIVE CHAT + TAILOR BRIDGE
    # -------------------------------------------------------------------------
    report = st.session_state.get("manual_ats_report")
    if not report:
        return

    parsed_jd = report["parsed_job_data"]
    m_jid = parsed_jd["job_id"]
    score_val = report["overall_score"]
    score_col = "#81C995" if score_val >= 78 else ("#FDD663" if score_val >= 60 else "#F28B82")

    st.markdown("---")
    # Hero Scorecard + Connect to Document Tailor Workbench
    hero_c1, hero_c2 = st.columns([2.2, 1.1])
    with hero_c1:
        render_html(f"""
        <div style="background: #202534; border: 1px solid #2D3345; border-left: 4px solid {score_col}; border-radius: 6px; padding: 14px 18px;">
            <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;">
                <div>
                    <span style="font-size: 11px; color: #9AA0A6; text-transform: uppercase; letter-spacing: 0.05em;">Real-World Enterprise ATS Verdict ({report.get('audit_engine', 'Pro ATS')})</span>
                    <div style="font-size: 17px; font-weight: 600; color: #FFFFFF; margin-top: 2px;">{parsed_jd['title']} @ <span style="color: #8AB4F8;">{parsed_jd['company_name']}</span></div>
                    <div style="font-size: 12px; color: {score_col}; font-weight: 500; margin-top: 2px;">{report['verdict']} | Required Exp: {parsed_jd.get('experience_asked', 'N/A')}</div>
                </div>
                <div style="text-align: right;">
                    <span style="font-size: 10px; color: #9AA0A6; text-transform: uppercase;">ATS Score</span>
                    <div style="font-size: 28px; font-weight: 700; color: {score_col}; line-height: 1;">{score_val}%</div>
                </div>
            </div>
        </div>
        """)

    with hero_c2:
        st.markdown("<div style='font-size: 11.5px; color: #9AA0A6; margin-bottom: 4px;'>Connect & Alter Document:</div>", unsafe_allow_html=True)
        if st.button("Open in Document Tailor Workbench (Alter & Save)", type="primary", use_container_width=True, key="open_in_tailor_btn"):
            doc_latest = clean_markdown_links(st.session_state.get("manual_ats_doc_md", ""))
            enriched_job = dict(parsed_jd)
            enriched_job["ats_report"] = {
                "overall_score": report["overall_score"],
                "verdict": report["verdict"],
                "dimension_scores": report["dimension_scores"],
                "knockout_checks": report["knockout_checks"],
                "missing_must_haves": report["missing_must_haves"],
                "framing_opportunities": report["framing_opportunities"],
                "parseability_report": report["parseability_report"]
            }
            mj_list = [j for j in st.session_state.get("manual_ats_jobs", []) if j.get("job_id") != m_jid]
            mj_list.insert(0, enriched_job)
            st.session_state["manual_ats_jobs"] = mj_list
            st.session_state[f"active_doc_md_{m_jid}"] = doc_latest
            st.session_state["selected_tailor_job_id"] = m_jid
            st.session_state["nav_selection"] = "Deep Analysis & Tailoring"
            st.rerun()

        save_c1, save_c2 = st.columns(2)
        sanitized_manual_fn = sanitize_filename(parsed_jd["title"], parsed_jd["company_name"], "Manual_ATS")
        with save_c1:
            if st.button("Export Tailored PDF", type="secondary", use_container_width=True, key="manual_export_pdf"):
                with st.spinner("Compiling ATS-compliant PDF..."):
                    try:
                        pdf_bytes = compile_markdown_to_pdf(
                            md_text=st.session_state.get("manual_ats_doc_md", ""),
                            role_title=parsed_jd["title"],
                            company_name=parsed_jd["company_name"],
                            portal="Manual_ATS"
                        )
                        st.session_state["manual_ats_pdf_ready"] = (sanitized_manual_fn, pdf_bytes)
                    except Exception as ex:
                        st.error(f"PDF Error: {ex}")
        with save_c2:
            if st.button("Save to Drive", type="secondary", use_container_width=True, key="manual_save_drive"):
                with st.spinner("Uploading tailored PDF to Google Drive..."):
                    try:
                        r_drv = requests.post(
                            f"{API_BASE}/api/tailor/drive-upload",
                            json={
                                "markdown_text": st.session_state.get("manual_ats_doc_md", ""),
                                "role_title": parsed_jd["title"],
                                "company_name": parsed_jd["company_name"],
                                "portal": "Manual_ATS"
                            },
                            headers=get_auth_headers(),
                            timeout=45
                        )
                        if r_drv.status_code == 200:
                            drv_m = r_drv.json()
                            if drv_m.get("drive_status") == "success":
                                st.success(f"Saved to Google Drive ({drv_m.get('drive_folder_name')})!")
                            else:
                                st.info(f"Drive status: {drv_m.get('drive_status', 'Pending auth')}")
                        else:
                            st.error(r_drv.text)
                    except Exception as ex:
                        st.error(f"Drive Upload Error: {ex}")

        if st.session_state.get("manual_ats_pdf_ready"):
            fn_p, bytes_p = st.session_state["manual_ats_pdf_ready"]
            st.download_button(
                label=f"Download {fn_p}",
                data=bytes_p,
                file_name=fn_p,
                mime="application/pdf",
                use_container_width=True,
                key="manual_dl_pdf_final"
            )

    # Unified 5-Dimension Scorecard Grid + Hard Knockout Gates (Custom Enterprise Cards)
    dim_cards = "<div style='display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 10px; margin: 12px 0 10px 0;'>"
    for d_name, d_val in report["dimension_scores"].items():
        d_col = "#81C995" if d_val >= 75 else ("#FDD663" if d_val >= 55 else "#F28B82")
        bar_w = min(100, max(4, int(round(d_val))))
        dim_cards += (
            f"<div style='background: #141B29; border: 1px solid #253047; border-radius: 8px; padding: 10px 12px;'>"
            f"<div style='display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px;'>"
            f"<span style='font-size: 11px; color: #9AA0A6; font-weight: 500;'>{d_name}</span>"
            f"<span style='font-size: 14px; color: {d_col}; font-weight: 700;'>{d_val}%</span>"
            f"</div>"
            f"<div style='width: 100%; height: 5px; background: #1F293D; border-radius: 3px; overflow: hidden;'>"
            f"<div style='width: {bar_w}%; height: 100%; background: {d_col}; border-radius: 3px;'></div>"
            f"</div>"
            f"</div>"
        )
    dim_cards += "</div>"
    render_html(dim_cards)

    ko_html = "<div style='display: flex; gap: 10px; flex-wrap: wrap; margin: 6px 0 16px 0;'>"
    for g in report.get("knockout_checks", []):
        g_col = "#81C995" if g["status"] == "PASS" else ("#FDD663" if g["status"] == "WARN" else "#F28B82")
        ko_html += (
            f"<div style='background: #141B29; border: 1px solid #253047; border-left: 3px solid {g_col}; border-radius: 6px; padding: 8px 12px; flex: 1; min-width: 220px;'>"
            f"<div style='font-size: 11px; font-weight: 700; color: {g_col};'>{g['gate']} · {g['status']}</div>"
            f"<div style='font-size: 11.5px; color: #BDC1C6; margin-top: 2px;'>{g['detail']}</div>"
            f"</div>"
        )
    ko_html += "</div>"
    render_html(ko_html)

    # -------------------------------------------------------------------------
    # STEP-BY-STEP ATS SCORE PROGRESSION & SECTION HEALTH
    # -------------------------------------------------------------------------
    baseline_score = st.session_state.get("manual_ats_baseline_score", score_val)
    total_gain = round(score_val - baseline_score, 1)
    gain_col = "#81C995" if total_gain > 0 else ("#9AA0A6" if total_gain == 0 else "#F28B82")
    gain_sign = "+" if total_gain >= 0 else ""
    history_steps = st.session_state.get("manual_ats_score_history") or [
        {"step": 0, "label": "Initial ATS Scan", "score": baseline_score, "delta": 0.0, "changes": []}
    ]

    step_pills = ""
    for hs in history_steps:
        hs_delta = hs.get("delta", 0.0)
        d_txt = "" if hs.get("step", 0) == 0 else f" ({'+' if hs_delta >= 0 else ''}{hs_delta}%)"
        p_col = "#81C995" if hs_delta > 0 else ("#8AB4F8" if hs.get("step", 0) == 0 else "#FDD663")
        step_pills += (
            f"<span style='display:inline-flex;align-items:center;gap:4px;background:#1A2233;border:1px solid #2A364F;"
            f"border-left:3px solid {p_col};border-radius:5px;padding:4px 9px;font-size:11px;color:#E8EAED;'>"
            f"<b style='color:{p_col};'>Step {hs.get('step', 0)}</b>: {html.escape(str(hs.get('label', 'Edit')))} "
            f"-> <b>{hs.get('score')}%</b><span style='color:{p_col};font-weight:600;'>{d_txt}</span></span>"
        )

    sec_scores = report.get("section_scores") or {}
    sec_badges = ""
    for s_name, s_val in sec_scores.items():
        s_col = "#81C995" if s_val >= 75 else ("#FDD663" if s_val >= 55 else "#F28B82")
        sec_badges += (
            f"<div style='background:#182030;border:1px solid #253047;border-radius:5px;padding:6px 10px;min-width:140px;flex:1;'>"
            f"<div style='font-size:10px;color:#9AA0A6;'>{html.escape(s_name)}</div>"
            f"<div style='font-size:14px;font-weight:700;color:{s_col};'>{s_val}%</div>"
            f"</div>"
        )

    render_html(f"""
    <div style="background:#141B29;border:1px solid #253047;border-radius:8px;padding:12px 14px;margin-bottom:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
            <div style="font-size:12.5px;font-weight:600;color:#E8EAED;">Live ATS Score Progression & Section Health</div>
            <div style="font-size:12px;color:#BDC1C6;">
                Initial: <b>{baseline_score}%</b> &nbsp;|&nbsp; Current: <b style="color:{score_col};">{score_val}%</b>
                &nbsp;|&nbsp; Net Improvement: <b style="color:{gain_col};">{gain_sign}{total_gain}%</b>
            </div>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;">{step_pills}</div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;">{sec_badges}</div>
    </div>
    """)

    # -------------------------------------------------------------------------
    # WHAT IS ALREADY PRESENT & VERIFIED IN CANDIDATE DOCUMENT
    # -------------------------------------------------------------------------
    already_p = report.get("already_present") or {}
    already_kws = already_p.get("matched_must_haves") or report.get("matched_keywords") or []
    already_pref = already_p.get("matched_preferred") or []
    already_secs = already_p.get("sections_detected") or (report.get("parseability_report") or {}).get("sections_found") or []
    already_contacts = already_p.get("contact_detected") or []
    already_bullets = already_p.get("strong_bullets") or []

    kw_present_pills = " ".join(
        f"<span class='chip-green'>{html.escape(str(k))}</span>" for k in (already_kws + [p for p in already_pref if p not in already_kws])[:20]
    ) or "<span style='color:#9AA0A6;font-size:11.5px;'>Run keyword extraction to view verified terms.</span>"
    sec_present_txt = ", ".join(html.escape(str(s)) for s in already_secs) or "Standard sections detected"
    contact_present_txt = ", ".join(html.escape(str(c)) for c in already_contacts) or "Header parsed"
    bullets_present_html = "".join(
        f"<div style='font-size:11.5px;color:#D2E3FC;background:#0F141F;border:1px solid #22304A;border-radius:4px;padding:5px 9px;margin-top:4px;'>"
        f"<span style='color:#81C995;font-weight:600;'>[{html.escape(str(b.get('section', 'Experience')))}]</span> {html.escape(str(b.get('text', ''))[:190])}</div>"
        for b in already_bullets[:4]
    ) or "<div style='font-size:11.5px;color:#9AA0A6;'>Detected bullets are ready for STAR metric upgrades below.</div>"

    render_html(f"""
    <div style="background:#111927;border:1px solid #253B34;border-left:4px solid #81C995;border-radius:8px;padding:12px 15px;margin-bottom:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
            <div style="font-size:13px;font-weight:600;color:#81C995;">Verified Strengths: What Already Exists in Your Document</div>
            <div style="font-size:11px;color:#9AA0A6;">Tailoring here edits only this session draft · Base uploaded document stays 100% untouched</div>
        </div>
        <div style="font-size:11.5px;color:#BDC1C6;margin-bottom:6px;">
            <b>Parsed Structure:</b> {sec_present_txt} &nbsp;|&nbsp;
            <b>Contacts:</b> {contact_present_txt} &nbsp;|&nbsp;
            <b>Verified Experience:</b> {float(report.get('candidate_exp_years', 0)):.1f} yrs (Req: {html.escape(str(parsed_jd.get('experience_asked', 'N/A')))})
        </div>
        <div style="font-size:11.5px;color:#9AA0A6;margin-bottom:4px;"><b>Matched Skills Already Present ({len(report.get('matched_keywords', []))}):</b></div>
        <div style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:8px;">{kw_present_pills}</div>
        <div style="font-size:11.5px;color:#9AA0A6;"><b>High-Signal Achievements Already in Document (Preserved):</b></div>
        {bullets_present_html}
    </div>
    """)

    # -------------------------------------------------------------------------
    # INTERACTIVE FINDINGS & USER FEEDBACK STUDIO
    # -------------------------------------------------------------------------
    all_findings = report.get("findings") or []
    skipped_ids = set(st.session_state.get("manual_ats_skipped_ids") or [])
    resolved_ids = set(st.session_state.get("manual_ats_resolved_ids") or [])
    open_findings = [f for f in all_findings if f.get("id") not in skipped_ids and f.get("id") not in resolved_ids]

    miss_list = [f for f in open_findings if f.get("category") == "missing_piece"]
    unwanted_list = [f for f in open_findings if f.get("category") == "unwanted"]
    improve_list = [f for f in open_findings if f.get("category") == "improvable"]

    st.markdown("<div style='font-size: 13.5px; font-weight: 600; color: #8AB4F8; margin: 8px 0 4px 0;'>Interactive ATS Diagnostic & Score-Boosting Action Studio</div>", unsafe_allow_html=True)
    st.caption("Every action below is Score-Guarded (never reduces your ATS score and never modifies your base uploaded document). Click a prompt action to send it straight to the Chat Coach, or apply quick wins directly.")

    batch_c1, batch_c2, batch_c3 = st.columns([1.4, 1.4, 1.2])
    with batch_c1:
        apply_filled_btn = st.button(
            f"Apply All Entered Feedback ({len(open_findings)} Open)",
            type="primary",
            use_container_width=True,
            key=f"batch_apply_ats_{m_jid}",
            disabled=(len(open_findings) == 0),
        )
    with batch_c2:
        auto_clean_candidates = [
            f for f in open_findings
            if (
                f.get("category") == "unwanted"
                and str(f.get("suggested_default", "")).strip().lower() not in {"", "remove", "delete", "drop"}
            )
            or str(f.get("id", "")).startswith(("imp-frame", "imp-verb", "imp-repverb"))
        ]
        auto_clean_btn = st.button(
            f"Apply Score-Boosting Quick Wins ({len(auto_clean_candidates)})",
            type="secondary",
            use_container_width=True,
            key=f"auto_clean_ats_{m_jid}",
            disabled=(len(auto_clean_candidates) == 0),
            help="Safely applies phrasing, verb upgrades, and exact JD synonym alignments with strict score-non-regression protection."
        )
    with batch_c3:
        if skipped_ids and st.button(f"Restore {len(skipped_ids)} Skipped Item(s)", use_container_width=True, key=f"restore_skip_{m_jid}"):
            st.session_state["manual_ats_skipped_ids"] = []
            st.rerun()

    if auto_clean_btn and auto_clean_candidates:
        batch_safe = []
        for f in auto_clean_candidates:
            batch_safe.append({
                "id": f["id"],
                "category": f["category"],
                "section": f.get("section", ""),
                "title": f.get("title", ""),
                "excerpt": f.get("excerpt", ""),
                "question_for_user": f.get("question_for_user", ""),
                "user_feedback": f.get("suggested_default") or "Apply score-safe phrasing upgrade without removing keywords",
                "action": "apply",
            })
        _run_manual_ats_rework_items(batch_safe, parsed_jd, action_label="Score-Boosting Quick Wins")

    if apply_filled_btn and open_findings:
        collected_batch = []
        for f in open_findings:
            w_key = f"fb_input_{m_jid}_{f['id']}"
            fb_txt = (st.session_state.get(w_key) or "").strip()
            # Avoid injecting missing keywords if user left feedback blank
            if f.get("category") == "missing_piece" and not fb_txt:
                continue
            if not fb_txt:
                continue
            collected_batch.append({
                "id": f["id"],
                "category": f["category"],
                "section": f.get("section", ""),
                "title": f.get("title", ""),
                "excerpt": f.get("excerpt", ""),
                "question_for_user": f.get("question_for_user", ""),
                "user_feedback": fb_txt,
                "action": "remove" if fb_txt.lower() in {"remove", "delete", "drop"} else "apply",
            })
        if collected_batch:
            _run_manual_ats_rework_items(collected_batch, parsed_jd, action_label=f"Batch Rework ({len(collected_batch)} items)")
        else:
            st.warning("Type your factual feedback or click one of the Chat Prompt actions below.")

    def _render_findings_list(items: List[Dict[str, Any]], empty_msg: str, primary_verb: str):
        if not items:
            st.success(empty_msg)
            return
        for idx, item in enumerate(items):
            fid = item["id"]
            sev = item.get("severity", "Medium")
            sev_col = "#F28B82" if sev == "Critical" else ("#FDD663" if sev == "High" else "#8AB4F8")
            sec_lbl = html.escape(item.get("section", "General"))
            title_lbl = html.escape(item.get("title", "ATS Issue"))
            excerpt_lbl = html.escape(item.get("excerpt", ""))
            reason_lbl = html.escape(item.get("reason", ""))
            rec_lbl = html.escape(item.get("recommendation", ""))
            gain_lbl = html.escape(item.get("estimated_gain", "+1.5%"))

            render_html(f"""
            <div style="background:#141B29;border:1px solid #253047;border-left:3px solid {sev_col};border-radius:7px;padding:10px 14px;margin-top:8px;">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:5px;">
                    <div style="font-size:12.5px;font-weight:600;color:#E8EAED;">
                        <span style="background:rgba(255,255,255,0.06);color:{sev_col};border:1px solid {sev_col};border-radius:4px;padding:1px 6px;font-size:10px;margin-right:6px;">{sev}</span>
                        {title_lbl}
                    </div>
                    <div style="font-size:11px;color:#9AA0A6;">Section: <b style="color:#BDC1C6;">{sec_lbl}</b> &nbsp;|&nbsp; Est. Gain: <b style="color:#81C995;">{gain_lbl}</b></div>
                </div>
                <div style="background:#0F141F;border:1px dashed #2E3B56;border-radius:5px;padding:6px 10px;font-family:monospace;font-size:11.5px;color:#D2E3FC;margin-bottom:5px;">{excerpt_lbl}</div>
                <div style="font-size:11.5px;color:#BDC1C6;"><b>Why it matters:</b> {reason_lbl}</div>
                <div style="font-size:11.5px;color:#81C995;margin-top:2px;"><b>Fix guidance:</b> {rec_lbl}</div>
            </div>
            """)

            # Clickable Prompt-to-Chat actions (Rephrase highlighting X & Y OR Ask User for Production STAR Story)
            cp_c1, cp_c2 = st.columns(2)
            with cp_c1:
                if st.button(
                    "Rephrase Highlighting JD Focus -> Chat",
                    key=f"chat_rephrase_{m_jid}_{fid}",
                    use_container_width=True,
                    help="Prompts Live Pro ATS Chat to rephrase your existing sentence/line highlighting target JD concepts without decreasing ATS score or altering base document."
                ):
                    st.session_state["pending_manual_ats_chat_prompt"] = (
                        item.get("rephrase_prompt")
                        or f"Rephrase this line highlighting target JD keywords cleanly while strictly preserving all facts & score: {item.get('excerpt', '')}"
                    )
                    st.rerun()
            with cp_c2:
                if st.button(
                    "Share Production Issue -> Build STAR Point in Chat",
                    key=f"chat_star_{m_jid}_{fid}",
                    use_container_width=True,
                    help="Asks Chat to interview you about the real production issue, system you owned, and measurable outcome to frame a new STAR bullet."
                ):
                    st.session_state["pending_manual_ats_chat_prompt"] = (
                        item.get("star_gather_prompt")
                        or f"Interview me before editing for '{item.get('title', 'this item')}': ask me what production issue occurred, what system I owned, and what outcome I achieved to build a STAR bullet."
                    )
                    st.rerun()

            fb_col, act_col1, act_col2 = st.columns([3.0, 0.9, 0.55])
            w_key = f"fb_input_{m_jid}_{fid}"
            with fb_col:
                user_fb_val = st.text_input(
                    f"Feedback for {fid}",
                    value=item.get("suggested_default", "") if w_key not in st.session_state else st.session_state[w_key],
                    placeholder=item.get("question_for_user", "Enter factual context or metrics to apply..."),
                    key=w_key,
                    label_visibility="collapsed",
                )
            with act_col1:
                if st.button(primary_verb, key=f"apply_{m_jid}_{fid}", type="primary", use_container_width=True):
                    clean_fb = (user_fb_val or "").strip()
                    if item.get("category") == "missing_piece" and not clean_fb:
                        st.warning("Enter real context above or click one of the Chat Prompt buttons to interview & build a STAR bullet.")
                    else:
                        chosen_fb = clean_fb or item.get("suggested_default") or "Apply score-safe improvement"
                        _run_manual_ats_rework_items(
                            [{
                                "id": fid,
                                "category": item.get("category", ""),
                                "section": item.get("section", ""),
                                "title": item.get("title", ""),
                                "excerpt": item.get("excerpt", ""),
                                "question_for_user": item.get("question_for_user", ""),
                                "user_feedback": chosen_fb,
                                "action": "apply",
                            }],
                            parsed_jd,
                            action_label=f"Rework: {item.get('title', 'ATS Fix')[:38]}",
                        )
            with act_col2:
                if st.button("Skip", key=f"skip_{m_jid}_{fid}", use_container_width=True):
                    sk = set(st.session_state.get("manual_ats_skipped_ids") or [])
                    sk.add(fid)
                    st.session_state["manual_ats_skipped_ids"] = list(sk)
                    st.rerun()

    f_tab1, f_tab2, f_tab3 = st.tabs([
        f"Missing Pieces ({len(miss_list)})",
        f"Unwanted / Fluff ({len(unwanted_list)})",
        f"Parts That Can Be Improved ({len(improve_list)})",
    ])
    with f_tab1:
        _render_findings_list(miss_list, "All missing piece checks resolved or skipped!", "Add & Re-Score")
    with f_tab2:
        _render_findings_list(unwanted_list, "Zero unwanted filler phrases, pronouns, or weak fluff lines remaining!", "Clean & Re-Score")
    with f_tab3:
        _render_findings_list(improve_list, "All bullet STAR impact, verb, and synonym checks resolved!", "Rework & Re-Score")

    st.markdown("---")

    # Split: Detailed Multi-Perspective AI Review + Keywords | Interactive Pro ATS Chat
    rep_col, chat_col = st.columns([1.05, 1.05], gap="large")

    with rep_col:
        st.markdown("<div style='font-size: 13px; font-weight: 600; color: #8AB4F8; margin-bottom: 6px;'>Multi-Perspective Pro ATS & Keyword Report</div>", unsafe_allow_html=True)

        kw_tab1, kw_tab2, kw_tab3 = st.tabs([
            "AI Pro Audit",
            f"Keyword Matrix ({len(report['matched_keywords'])} Hit / {len(report['missing_must_haves'])} Gap)",
            "Parseability & STAR Metrics"
        ])
        with kw_tab1:
            st.markdown(report.get("ai_pro_review_markdown", ""))
        with kw_tab2:
            hit_pills = " ".join(f"<span class='chip-green'>{k}</span>" for k in report["matched_keywords"]) or "<span style='color:#9AA0A6;font-size:12px;'>None detected</span>"
            miss_pills = " ".join(
                f"<span style='display:inline-block;background:rgba(242,139,130,0.12);border:1px solid rgba(242,139,130,0.35);color:#F28B82;border-radius:4px;padding:2px 8px;font-size:11px;margin:2px;'>{k}</span>"
                for k in report["missing_must_haves"]
            ) or "<span class='chip-green'>Zero must-have gaps</span>"
            pref_pills = " ".join(
                f"<span class='chip-yellow'>{k}</span>" for k in (report.get("missing_nice_to_haves") or [])
            ) or "<span style='color:#9AA0A6;font-size:12px;'>None</span>"

            render_html(f"""
            <div style="background:#141B29;border:1px solid #253047;border-radius:8px;padding:12px 14px;margin-bottom:10px;">
                <div style="font-size:11.5px;font-weight:600;color:#81C995;margin-bottom:6px;">Exact Verified Keyword Hits ({len(report['matched_keywords'])})</div>
                <div style="display:flex;flex-wrap:wrap;gap:4px;">{hit_pills}</div>
            </div>
            <div style="background:#141B29;border:1px solid #253047;border-radius:8px;padding:12px 14px;margin-bottom:10px;">
                <div style="font-size:11.5px;font-weight:600;color:#F28B82;margin-bottom:6px;">Missing Must-Have Keywords ({len(report['missing_must_haves'])})</div>
                <div style="display:flex;flex-wrap:wrap;gap:4px;">{miss_pills}</div>
            </div>
            <div style="background:#141B29;border:1px solid #253047;border-radius:8px;padding:12px 14px;">
                <div style="font-size:11.5px;font-weight:600;color:#FDD663;margin-bottom:6px;">Missing Preferred / Bonus Keywords</div>
                <div style="display:flex;flex-wrap:wrap;gap:4px;">{pref_pills}</div>
            </div>
            """)
            if report["framing_opportunities"]:
                st.markdown("<div style='font-size:11.5px;font-weight:600;color:#8AB4F8;margin:8px 0 4px 0;'>Semantic Framing Wins (Already in Your Experience):</div>", unsafe_allow_html=True)
                for f in report["framing_opportunities"]:
                    st.markdown(f"- Candidate `{f['candidate_skill']}` -> Reframe explicitly as **`{f['jd_skill']}`**")
        with kw_tab3:
            pr = report.get("parseability_report", {})
            p_m1, p_m2, p_m3 = st.columns(3)
            p_m1.metric("Word Count", pr.get("word_count", 0))
            p_m2.metric("Quantified Bullets", f"{pr.get('quantification_pct', 0)}%")
            p_m3.metric("Strong Action Verbs", f"{pr.get('action_verb_pct', 0)}%")
            st.markdown("**Detected ATS Sections:** " + (", ".join(pr.get("sections_found", [])) or "None"))
            if pr.get("parseability_issues"):
                st.markdown("**ATS Parser Warnings:**")
                for iss in pr["parseability_issues"]:
                    st.markdown(f"- {iss}")
            else:
                st.success("Zero ATS parseability issues detected.")

    with chat_col:
        st.markdown("<div style='font-size: 13.5px; font-weight: 600; color: #81C995; margin-bottom: 4px;'>Live Pro ATS Interactive Chat & Document Tailor</div>", unsafe_allow_html=True)
        st.caption("Edits only tailor this session's working draft (base uploaded document stays untouched) and are Score-Guarded against ATS drops.")

        qb1, qb2 = st.columns(2)
        with qb1:
            p_btn_why = st.button("Explain Score & Already Present Strengths", key=f"m_ats_why_{m_jid}", use_container_width=True)
            p_btn_syn = st.button("Apply Framing Synonyms", key=f"m_ats_syn_{m_jid}", use_container_width=True)
        with qb2:
            p_btn_miss = st.button("Share Production Story -> STAR Bullet", key=f"m_ats_miss_{m_jid}", use_container_width=True)
            p_btn_star = st.button("Strengthen Summary & Bullets", key=f"m_ats_star_{m_jid}", use_container_width=True)

        m_chat_key = f"manual_ats_chat_{m_jid}"
        if m_chat_key not in st.session_state:
            st.session_state[m_chat_key] = []

        m_chat_box = st.container(height=420)
        with m_chat_box:
            for msg in st.session_state[m_chat_key]:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

        user_m_prompt = st.chat_input(
            f"Ask Pro ATS Coach about {parsed_jd['title']} or instruct edits (e.g. 'Rewrite Corent bullets for Kubernetes')...",
            key=f"m_ats_chat_in_{m_jid}"
        )

        queued_chat_prompt = st.session_state.pop("pending_manual_ats_chat_prompt", None)

        quick_m_prompt = None
        if p_btn_why:
            quick_m_prompt = f"Give me a complete recruiter and hiring manager breakdown of what is already verified in my document vs why I scored {score_val}%, and exact score-boosting fixes."
        elif p_btn_syn:
            quick_m_prompt = "Apply framing synonyms to match the target JD terminology cleanly without decreasing ATS score or fabricating any experience."
        elif p_btn_miss:
            miss_list_txt = ", ".join(report["missing_must_haves"][:5]) or "target system ownership"
            quick_m_prompt = (
                f"Interview me before editing for ({miss_list_txt}): Ask me 3 quick questions about a production issue I resolved, "
                f"what system/tools I owned, and the measurable outcome so we can frame a new STAR-pattern bullet into this tailored draft only."
            )
        elif p_btn_star:
            quick_m_prompt = f"Tune summary for {parsed_jd['company_name']} and rephrase my weakest experience bullets highlighting target JD focus with stronger STAR verbs and preserved metrics."

        active_m_prompt = user_m_prompt or quick_m_prompt or queued_chat_prompt
        if active_m_prompt:
            st.session_state[m_chat_key].append({"role": "user", "content": active_m_prompt})
            with m_chat_box:
                with st.chat_message("user"):
                    st.markdown(active_m_prompt)

                with st.chat_message("assistant"):
                    chat_job_ctx = dict(parsed_jd)
                    chat_job_ctx["ats_report"] = {
                        "overall_score": report["overall_score"],
                        "verdict": report["verdict"],
                        "dimension_scores": report["dimension_scores"],
                        "knockout_checks": report["knockout_checks"],
                        "missing_must_haves": report["missing_must_haves"],
                        "framing_opportunities": report["framing_opportunities"],
                        "parseability_report": report["parseability_report"]
                    }
                    chat_payload = {
                        "message": active_m_prompt,
                        "history": [{"role": m["role"], "content": m["content"]} for m in st.session_state[m_chat_key][:-1]],
                        "job_data": chat_job_ctx,
                        "existing_markdown": st.session_state.get("manual_ats_doc_md", ""),
                        "api_key": st.session_state.get("user_gemini_key")
                    }
                    with st.spinner("Pro ATS Agent analyzing document & streaming response..."):
                        m_reply = st.write_stream(stream_agent_chat_response(chat_payload))
                    st.session_state[m_chat_key].append({"role": "assistant", "content": m_reply})

                    if "_pending_new_doc" in st.session_state:
                        updated_clean = clean_markdown_links(st.session_state.pop("_pending_new_doc"))
                        # Verify score does not decrease before committing chat rewrite to working draft
                        guard_ok = True
                        chk_res = None
                        try:
                            r_chk = requests.post(
                                f"{API_BASE}/api/ats/rework",
                                json={
                                    "candidate_markdown": updated_clean,
                                    "jd_text": st.session_state.get("manual_ats_jd_text", ""),
                                    "role_title": parsed_jd.get("title", ""),
                                    "company_name": parsed_jd.get("company_name", ""),
                                    "feedback_items": [{
                                        "id": f"chat-edit-{int(time.time())}",
                                        "category": "improvable",
                                        "section": "Chat Tailor",
                                        "title": "Chat Edit Score Check",
                                        "excerpt": "",
                                        "user_feedback": "skip",
                                        "action": "skip",
                                    }],
                                    "api_key": st.session_state.get("user_gemini_key"),
                                    "parsed_jd_override": parsed_jd,
                                },
                                headers=get_auth_headers(),
                                timeout=30,
                            )
                            if r_chk.status_code == 200:
                                chk_res = r_chk.json()
                                new_s = float(chk_res.get("score_after", score_val))
                                cur_s = float(score_val)
                                new_kws = len((chk_res.get("report") or {}).get("matched_keywords") or [])
                                cur_kws = len(report.get("matched_keywords") or [])
                                if new_s < cur_s or new_kws < cur_kws:
                                    guard_ok = False
                                    warn_note = f"Score-Guard preserved your **{cur_s}%** tailored draft (the proposed rewrite would have dropped score to **{new_s}%**)."
                                    st.warning(warn_note)
                                    st.session_state[m_chat_key].append({"role": "assistant", "content": warn_note})
                        except Exception:
                            pass

                        if guard_ok:
                            st.session_state["manual_ats_doc_md"] = updated_clean
                            st.session_state.pop("manual_ats_doc_editor", None)
                            st.session_state[f"active_doc_md_{m_jid}"] = updated_clean
                            st.session_state.pop("manual_ats_pdf_ready", None)
                            if chk_res and chk_res.get("report"):
                                new_s = float(chk_res.get("score_after", score_val))
                                cur_s = float(score_val)
                                delta_v = round(new_s - cur_s, 1)
                                st.session_state["manual_ats_report"] = chk_res["report"]
                                history = list(st.session_state.get("manual_ats_score_history") or [])
                                history.append({
                                    "step": len(history),
                                    "label": "AI Chat Tailor Edit",
                                    "score_before": cur_s,
                                    "score": new_s,
                                    "delta": delta_v,
                                    "changes": ["Applied score-guarded improvement via Interactive Chat"],
                                    "engine": "Live Pro ATS Chat",
                                })
                                st.session_state["manual_ats_score_history"] = history
                                st.rerun()
                            else:
                                _run_manual_ats_rework_items(
                                    [{
                                        "id": f"chat-edit-{int(time.time())}",
                                        "category": "improvable",
                                        "section": "Chat Tailor",
                                        "title": "Chat EditApplied",
                                        "excerpt": "",
                                        "user_feedback": "skip",
                                        "action": "skip",
                                    }],
                                    parsed_jd,
                                    action_label="AI Chat Tailor Re-Score",
                                )

    # -------------------------------------------------------------------------
    # FINAL ATS SCORE & TAILORED DOCUMENT DOWNLOAD PANEL
    # -------------------------------------------------------------------------
    st.markdown("---")
    render_html(f"""
    <div style="background:#141B29;border:1px solid #253047;border-top:3px solid {score_col};border-radius:8px;padding:14px 18px;margin-bottom:10px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
            <div>
                <div style="font-size:11px;color:#9AA0A6;text-transform:uppercase;letter-spacing:0.05em;">Final Tailored ATS Readiness Summary</div>
                <div style="font-size:16px;font-weight:700;color:#E8EAED;margin-top:2px;">{html.escape(parsed_jd['title'])} @ {html.escape(parsed_jd['company_name'])}</div>
                <div style="font-size:12px;color:#BDC1C6;margin-top:2px;">
                    Steps Completed: <b>{max(0, len(history_steps) - 1)}</b> &nbsp;|&nbsp;
                    Findings Resolved: <b>{len(resolved_ids)}</b> &nbsp;|&nbsp;
                    Remaining Open: <b>{len(open_findings)}</b>
                </div>
            </div>
            <div style="display:flex;gap:18px;align-items:center;">
                <div style="text-align:right;">
                    <div style="font-size:10px;color:#9AA0A6;">INITIAL SCORE</div>
                    <div style="font-size:20px;font-weight:700;color:#BDC1C6;">{baseline_score}%</div>
                </div>
                <div style="font-size:18px;color:#8AB4F8;">-></div>
                <div style="text-align:right;">
                    <div style="font-size:10px;color:#9AA0A6;">FINAL SCORE</div>
                    <div style="font-size:26px;font-weight:700;color:{score_col};">{score_val}% <span style="font-size:14px;color:{gain_col};">({gain_sign}{total_gain}%)</span></div>
                </div>
            </div>
        </div>
    </div>
    """)

    if len(history_steps) > 1:
        with st.expander("View Complete Step-by-Step Rework & Score Changelog", expanded=False):
            for hs in history_steps:
                d_v = hs.get("delta", 0.0)
                st.markdown(f"**Step {hs.get('step', 0)} — {hs.get('label')}**: `{hs.get('score')}%` (`{'+' if d_v >= 0 else ''}{d_v}%`)")
                for ch in hs.get("changes", []):
                    st.markdown(f"  - {ch}")

    exp_c1, exp_c2, exp_c3 = st.columns(3)
    sanitized_manual_fn = sanitize_filename(parsed_jd["title"], parsed_jd["company_name"], "Manual_ATS")
    md_fn = sanitized_manual_fn.replace(".pdf", ".md") if sanitized_manual_fn.lower().endswith(".pdf") else f"{sanitized_manual_fn}.md"
    final_doc_text = st.session_state.get("manual_ats_doc_md", "")

    with exp_c1:
        try:
            final_pdf_bytes = compile_markdown_to_pdf(
                md_text=final_doc_text,
                role_title=parsed_jd["title"],
                company_name=parsed_jd["company_name"],
                portal="Manual_ATS",
            )
            st.download_button(
                label=f"Download Final PDF ({score_val}% ATS)",
                data=final_pdf_bytes,
                file_name=sanitized_manual_fn,
                mime="application/pdf",
                type="primary",
                use_container_width=True,
                key="manual_final_pdf_dl",
            )
        except Exception as pdf_ex:
            st.error(f"PDF Build Error: {pdf_ex}")

    with exp_c2:
        st.download_button(
            label="Download Final Markdown (.md)",
            data=final_doc_text.encode("utf-8"),
            file_name=md_fn,
            mime="text/markdown",
            use_container_width=True,
            key="manual_final_md_dl",
        )

    with exp_c3:
        if st.button("Recalculate Fresh Full Audit Now", type="secondary", use_container_width=True, key=f"rescan_full_{m_jid}"):
            _run_manual_ats_rework_items(
                [{
                    "id": "rescan-check",
                    "category": "improvable",
                    "section": "Document Structure",
                    "title": "Full Refresh Check",
                    "excerpt": "",
                    "user_feedback": "skip",
                    "action": "skip",
                }],
                parsed_jd,
                action_label="Full Recalculation Scan",
            )

# -----------------------------------------------------------------------------
# Component: Admin Job Sync Engine Module
# -----------------------------------------------------------------------------
def render_job_sync_engine_tab(user_email: str):
    """
    Dedicated Job Sync Engine Console for System Administrator.
    Provides live progress monitoring, mutual exclusion state, manual trigger,
    and ingestion rule matrix.
    """
    if (user_email or "").strip().lower() != "boobesh2509@gmail.com":
        st.error("Access Restricted: This administration module is restricted to authorized system administrators.")
        return

    st.markdown("""
    <div style="margin-bottom: 16px;">
        <div style="font-size: 16px; font-weight: 600; color: #E8EAED;">Autonomous Job Sync Engine & Real-Time Orchestration</div>
        <div style="font-size: 12px; color: #9AA0A6; margin-top: 2px;">
            Multi-channel ingestion across official ATS career pages, LinkedIn (30-day window), Naukri, and remote networks. Enforces mutual-exclusion locking against concurrent executions.
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Query current sync status
    try:
        r_stat = requests.get(f"{API_BASE}/api/jobs/sync/status", headers=get_auth_headers(), timeout=20)
        if r_stat.status_code == 200:
            sync_data = r_stat.json()
        else:
            sync_data = {"status": "UNKNOWN", "stage": f"Error loading status ({r_stat.status_code})"}
    except Exception as ex:
        sync_data = {"status": "UNKNOWN", "stage": f"Connection error: {ex}"}

    cur_status = sync_data.get("status", "IDLE")
    cur_stage = sync_data.get("stage", "System Ready")
    progress_pct = sync_data.get("progress_pct", 0)
    total_ingested = sync_data.get("total_ingested", 0)
    new_jobs_added = sync_data.get("new_jobs_added", 0)
    pruned_jobs = sync_data.get("pruned_jobs", 0)
    triggered_by = sync_data.get("triggered_by") or "System"
    started_at = sync_data.get("started_at") or "N/A"
    completed_at = sync_data.get("completed_at") or "N/A"
    elapsed_seconds = sync_data.get("elapsed_seconds", 0)
    active_jobs_in_db = sync_data.get("active_jobs_in_db", 0)
    error_message = sync_data.get("error_message")

    # -------------------------------------------------------------------------
    # STATE 1: RUNNING (Live Progress Bar & Auto-polling)
    # -------------------------------------------------------------------------
    if cur_status == "RUNNING":
        st.markdown(f"""
        <div style="background: rgba(26, 115, 232, 0.12); border: 1px solid #1A73E8; border-radius: 6px; padding: 14px 18px; margin-bottom: 16px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <span style="font-size: 13.5px; font-weight: 600; color: #8AB4F8; text-transform: uppercase; letter-spacing: 0.04em;">Job Sync In Progress</span>
                <span style="font-size: 12px; background: #1A73E8; color: #FFFFFF; padding: 2px 8px; border-radius: 4px; font-weight: 500;">RUNNING</span>
            </div>
            <div style="font-size: 13px; color: #FFFFFF; font-weight: 500; margin-bottom: 4px;">{cur_stage}</div>
            <div style="font-size: 11.5px; color: #9AA0A6;">
                Triggered By: <b style="color: #E8EAED;">{triggered_by}</b> &nbsp;|&nbsp; Elapsed: <b style="color: #E8EAED;">{elapsed_seconds}s</b> &nbsp;|&nbsp; Ingested in this run: <b style="color: #81C995;">{total_ingested}</b>
            </div>
        </div>
        """, unsafe_allow_html=True)

        st.progress(progress_pct / 100.0, text=f"Sync Progress: {progress_pct}% — {cur_stage}")

        st.markdown("""
        <div style="background: rgba(242, 139, 130, 0.08); border: 1px solid rgba(242, 139, 130, 0.3); border-radius: 6px; padding: 10px 14px; margin-top: 14px; font-size: 12px; color: #F28B82;">
            <b>Execution Locked:</b> A background job sync is currently executing. Double execution is prohibited via mutual exclusion. This page will automatically update as tasks complete.
        </div>
        """, unsafe_allow_html=True)

        # Auto-refresh interval while sync is running
        time.sleep(2)
        st.rerun()

    # -------------------------------------------------------------------------
    # STATE 2: IDLE, COMPLETED, or FAILED
    # -------------------------------------------------------------------------
    else:
        # Status header badge
        badge_color = "#81C995" if cur_status == "COMPLETED" else ("#F28B82" if cur_status == "FAILED" else "#8AB4F8")
        st.markdown(f"""
        <div style="background: #182030; border: 1px solid #283754; border-radius: 6px; padding: 12px 16px; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center;">
            <div>
                <span style="font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: #9AA0A6; font-weight: 600;">Engine Status</span>
                <div style="font-size: 14px; font-weight: 600; color: {badge_color}; margin-top: 2px;">{cur_status}: {cur_stage}</div>
            </div>
            <div style="font-size: 11.5px; color: #9AA0A6; text-align: right;">
                Last Source: <b style="color: #FFFFFF;">{triggered_by}</b><br>
                Completed: <b style="color: #FFFFFF;">{completed_at}</b>
            </div>
        </div>
        """, unsafe_allow_html=True)

        if error_message:
            st.error(f"Previous Sync Error: {error_message}")

        # Metrics Row
        m_col1, m_col2, m_col3, m_col4 = st.columns(4)
        with m_col1:
            st.metric("Active Tech Roles in DB", f"{active_jobs_in_db:,}")
        with m_col2:
            st.metric("Total Ingested (Last Run)", f"{total_ingested:,}", f"+{new_jobs_added} new" if new_jobs_added else None)
        with m_col3:
            st.metric("Pruned Expired (>30d)", f"{pruned_jobs:,}")
        with m_col4:
            st.metric("Sync Duration", f"{elapsed_seconds}s")

        st.markdown("<br>", unsafe_allow_html=True)

        # Trigger Action Card
        st.markdown("""
        <div style="background: #1B2232; border: 1px solid #28354E; border-radius: 6px; padding: 14px 18px; margin-bottom: 16px;">
            <div style="font-size: 13.5px; font-weight: 600; color: #E8EAED;">Manual Ingestion Dispatcher</div>
            <div style="font-size: 12px; color: #9AA0A6; margin-top: 2px; margin-bottom: 12px;">
                Triggers an asynchronous job sync cycle across all configured channels. Automatically locks execution to prevent concurrent conflicts.
            </div>
        </div>
        """, unsafe_allow_html=True)

        if st.button("Trigger Job Ingestion Now", type="primary", use_container_width=False):
            with st.spinner("Submitting background sync request to engine..."):
                try:
                    r_trig = requests.post(f"{API_BASE}/api/jobs/sync", headers=get_auth_headers(), timeout=25)
                    if r_trig.status_code == 202:
                        st.success("Job sync initiated successfully in background!")
                        time.sleep(1)
                        st.rerun()
                    elif r_trig.status_code == 409:
                        st.warning("A job sync is already active. Please wait for completion.")
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.error(f"Failed to initiate sync ({r_trig.status_code}): {r_trig.text}")
                except Exception as ex:
                    st.error(f"Request failed: {ex}")

    # -------------------------------------------------------------------------
    # Ingestion Rules & Data Freshness Matrix
    # -------------------------------------------------------------------------
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("""
    <div style="background: #182030; border: 1px solid #283754; border-radius: 6px; padding: 14px 18px;">
        <div style="font-size: 13.5px; font-weight: 600; color: #8AB4F8; margin-bottom: 8px;">Configured Ingestion Rules & Data Matrix</div>
        <table style="width: 100%; border-collapse: collapse; font-size: 12px; color: #BDC1C6;">
            <thead>
                <tr style="border-bottom: 1px solid #283754; text-align: left; color: #9AA0A6;">
                    <th style="padding: 6px 8px;">Channel</th>
                    <th style="padding: 6px 8px;">Freshness / Retention Rule</th>
                    <th style="padding: 6px 8px;">Role Scope</th>
                    <th style="padding: 6px 8px;">Geographic Constraint</th>
                </tr>
            </thead>
            <tbody>
                <tr style="border-bottom: 1px solid #222B3D;">
                    <td style="padding: 8px; font-weight: 500; color: #FFFFFF;">Official Career ATS (Greenhouse, Lever, etc.)</td>
                    <td style="padding: 8px; color: #81C995;">NO 30-day cutoff. 100% taken as long as listed open on ATS.</td>
                    <td style="padding: 8px;">Technical engineering roles only.</td>
                    <td style="padding: 8px;">India (Any mode) OR Abroad (Remote only).</td>
                </tr>
                <tr style="border-bottom: 1px solid #222B3D;">
                    <td style="padding: 8px; font-weight: 500; color: #FFFFFF;">LinkedIn Jobs (Guest API)</td>
                    <td style="padding: 8px; color: #FDD663;">Filtered to past 30 days (f_TPR=r2592000). Expired pruned.</td>
                    <td style="padding: 8px;">AI Developer, FDE, GenAI, Cloud, Systems, FinTech Tech.</td>
                    <td style="padding: 8px;">India (Any mode) OR Abroad (Remote only).</td>
                </tr>
                <tr style="border-bottom: 1px solid #222B3D;">
                    <td style="padding: 8px; font-weight: 500; color: #FFFFFF;">Naukri IT Portals</td>
                    <td style="padding: 8px; color: #FDD663;">Filtered to past 30 days. Older pruned.</td>
                    <td style="padding: 8px;">Cloud, DevOps, GenAI, Quant, Systems Tech.</td>
                    <td style="padding: 8px;">India (Bengaluru, Hyderabad, Pune, Chennai, etc.).</td>
                </tr>
                <tr>
                    <td style="padding: 8px; font-weight: 500; color: #FFFFFF;">Global Remote APIs (Arbeitnow, Remotive, Jobicy)</td>
                    <td style="padding: 8px; color: #FDD663;">Fresh active feeds only.</td>
                    <td style="padding: 8px;">Full Stack, Backend, Systems, DevOps, AI.</td>
                    <td style="padding: 8px;">Global Remote / Worldwide only.</td>
                </tr>
            </tbody>
        </table>
        <div style="margin-top: 10px; font-size: 11px; color: #9AA0A6;">
            Stored Fields: Company Name, Job Title, Experience (Min/Max Years), Posting Date, Full Description (JD), Verified Apply URL.
        </div>
    </div>
    """, unsafe_allow_html=True)

    # -------------------------------------------------------------------------
    # Explorer: Newly Synced Positions in Database
    # -------------------------------------------------------------------------
    st.markdown("<br>", unsafe_allow_html=True)
    real_synced = [
        j for j in st.session_state.daily_jobs
        if not (j.get("job_id") or "").startswith("OPP-") and j.get("job_id") != "NO-ROLE-FOUND"
    ]

    st.markdown(f"""
    <div style="background: #1B2232; border: 1px solid #28354E; border-radius: 6px; padding: 14px 18px; margin-bottom: 12px;">
        <div style="font-size: 14px; font-weight: 600; color: #E8EAED;">Newly Synced Tech Positions Explorer ({len(real_synced):,} Active Requisitions)</div>
        <div style="font-size: 12px; color: #9AA0A6; margin-top: 2px;">
            Authentic live openings ingested across official ATS portals, LinkedIn (past 30 days), Naukri, and remote networks.
        </div>
    </div>
    """, unsafe_allow_html=True)

    if real_synced:
        # Per-Column Filters (Zero filters above table - every column has its own filter)
        f_c1, f_c2, f_c3, f_c4, f_c5, f_c6, f_c7 = st.columns([1.7, 2.3, 1.2, 1.1, 1.0, 1.5, 0.9])
        with f_c1:
            f_sp_comp = st.text_input("Filter Company", "", placeholder="Filter Company...", label_visibility="collapsed", key="sp_f_comp")
        with f_c2:
            f_sp_title = st.text_input("Filter Title", "", placeholder="Filter Job Title...", label_visibility="collapsed", key="sp_f_title")
        with f_c3:
            f_sp_chan = st.selectbox("Filter Channel", ["All", "Career Page", "LinkedIn", "Naukri"], index=0, label_visibility="collapsed", key="sp_f_chan")
        with f_c4:
            f_sp_exp = st.selectbox("Filter Experience", ["All", "0 - 2 Yrs", "2 - 5 Yrs", "5+ Yrs"], index=0, label_visibility="collapsed", key="sp_f_exp")
        with f_c5:
            f_sp_mode = st.selectbox("Filter Work Mode", ["All", "Remote", "Hybrid", "On-site"], index=0, label_visibility="collapsed", key="sp_f_mode")
        with f_c6:
            f_sp_loc = st.text_input("Filter Location", "", placeholder="Filter Location...", label_visibility="collapsed", key="sp_f_loc")
        with f_c7:
            f_sp_limit = st.selectbox("Show Rows", [50, 100, 250, "All"], index=0, label_visibility="collapsed", key="sp_f_limit")

        # Multi-filter execution across all columns simultaneously
        filtered_pos = real_synced
        if f_sp_comp.strip():
            q_c = f_sp_comp.strip().lower()
            filtered_pos = [j for j in filtered_pos if q_c in (j.get("company_name") or "").lower()]
        if f_sp_title.strip():
            q_t = f_sp_title.strip().lower()
            filtered_pos = [j for j in filtered_pos if q_t in (j.get("title") or "").lower()]
        if f_sp_chan != "All":
            filtered_pos = [j for j in filtered_pos if (j.get("source_channel") or "").lower() == f_sp_chan.lower()]
        if f_sp_exp != "All":
            if "0 - 2" in f_sp_exp:
                filtered_pos = [j for j in filtered_pos if (j.get("min_exp") or 0) <= 2]
            elif "2 - 5" in f_sp_exp:
                filtered_pos = [j for j in filtered_pos if ((j.get("min_exp") or 0) >= 1.5 and (j.get("max_exp") or 5) <= 6) or any(k in (j.get("experience_text") or "") for k in ["2", "3", "4", "5"])]
            elif "5+" in f_sp_exp:
                filtered_pos = [j for j in filtered_pos if (j.get("min_exp") or 0) >= 5 or (j.get("max_exp") or 0) >= 5]
        if f_sp_mode != "All":
            filtered_pos = [j for j in filtered_pos if (j.get("work_mode") or "").lower() == f_sp_mode.lower()]
        if f_sp_loc.strip():
            q_l = f_sp_loc.strip().lower()
            filtered_pos = [j for j in filtered_pos if q_l in (j.get("location") or "").lower()]

        pos_display_count = len(filtered_pos) if f_sp_limit == "All" else int(f_sp_limit)
        pos_display = filtered_pos[:pos_display_count]

        active_filters = sum([
            1 if f_sp_comp.strip() else 0,
            1 if f_sp_title.strip() else 0,
            1 if f_sp_chan != "All" else 0,
            1 if f_sp_exp != "All" else 0,
            1 if f_sp_mode != "All" else 0,
            1 if f_sp_loc.strip() else 0
        ])
        filter_badge = f" — {active_filters} Column Filters Active" if active_filters > 0 else ""

        pos_rows = []
        sync_modals = []
        import html, re
        for j in pos_display:
            cname = j.get("company_name", "Tech Employer")
            title = j.get("title", "Engineering Role")
            chan = j.get("source_channel", "Career Page")
            loc = j.get("location", "Remote")
            wmode = j.get("work_mode", "Remote")
            exp = j.get("experience_text", "2 - 5 Years")
            url = j.get("url") or j.get("job_apply_url") or "#"
            url_low = url.lower()
            if "arbeitnow.com" in url_low or "jobicy.com" in url_low:
                url = CompanyService.get_official_career_url(cname)
            elif "naukri.com" in url_low and ("job-listings-" in url_low or "expjd=true" in url_low):
                url = CompanyService.get_official_naukri_url(cname, title)
            jid = j.get("job_id", "REQ")
            chan_pill = get_source_pill_html(chan)
            clean_jid = re.sub(r'[^a-zA-Z0-9_-]', '_', str(jid))

            from core.jd_formatter import JobDescriptionFormatter
            full_jd_text = JobDescriptionFormatter.get_full_job_description({
                "company_name": cname,
                "title": title,
                "location": loc,
                "work_mode": wmode,
                "experience_text": exp,
                "source_channel": chan,
                "job_id": jid,
                "skills_required": j.get("skills_required") or [],
                "raw_description": j.get("raw_description") or j.get("raw_markdown") or ""
            })
            safe_jd = html.escape(full_jd_text)

            pos_rows.append(f"""
            <tr>
                <td><b style="color: #8AB4F8;">{cname}</b></td>
                <td>
                    <div style="display: flex; align-items: center; justify-content: space-between; gap: 6px;">
                        <span style="color: #FFFFFF; font-weight: 500;">{title}</span>
                        <a href="#sync_modal_{clean_jid}" class="role-info-icon" title="View Full Role Details & Job Description (JD)">ⓘ</a>
                    </div>
                </td>
                <td>{chan_pill}</td>
                <td><span class="status-pill-gray">{exp}</span></td>
                <td>{wmode}</td>
                <td style="color: #9AA0A6; font-size: 11.5px;">{loc}</td>
                <td><a href="{url}" target="_blank" class="job-id-pill" title="Apply via {chan} (#{jid})">#{jid} ↗</a></td>
            </tr>
            """)

            sync_modals.append(f"""
            <div id="sync_modal_{clean_jid}" class="jd-modal-overlay">
                <a href="#close" class="jd-modal-backdrop"></a>
                <div class="jd-modal-box">
                    <div class="jd-modal-header">
                        <div style="display: flex; align-items: flex-start; justify-content: space-between; gap: 14px;">
                            <div>
                                <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                                    <span style="font-size: 18px; font-weight: 700; color: #FFFFFF;">{cname}</span>
                                    <span class="status-pill-gray">{j.get("company_group", "Tech_Enterprise")}</span>
                                    {chan_pill}
                                    <span class="chip-green">Live Synced Role</span>
                                </div>
                                <h2 style="margin: 8px 0 0 0; font-size: 20px; font-weight: 600; color: #8AB4F8;">{title}</h2>
                            </div>
                            <a href="#close" class="jd-modal-close" title="Close Specification">✕</a>
                        </div>
                    </div>

                    <div class="jd-meta-grid">
                        <div class="jd-meta-item"><span class="jd-meta-label">Location</span><span class="jd-meta-value">{loc}</span></div>
                        <div class="jd-meta-item"><span class="jd-meta-label">Work Mode</span><span class="jd-meta-value">{wmode}</span></div>
                        <div class="jd-meta-item"><span class="jd-meta-label">Experience Bracket</span><span class="jd-meta-value">{exp}</span></div>
                        <div class="jd-meta-item"><span class="jd-meta-label">Requisition ID</span><span class="jd-meta-value">#{jid}</span></div>
                        <div class="jd-meta-item"><span class="jd-meta-label">Source Channel</span><span class="jd-meta-value">{chan}</span></div>
                        <div class="jd-meta-item"><span class="jd-meta-label">Status</span><span class="jd-meta-value" style="color: #81C995;">Verified Open Requisition</span></div>
                    </div>

                    <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                        <a href="{url}" target="_blank" class="btn-direct-apply" style="padding: 6px 14px; font-size: 12px;">Apply on Official Portal ↗</a>
                        <a href="?nav=Deep+Analysis+%26+Tailoring&job_id={jid}" target="_self" class="btn-deep-tailor" style="padding: 6px 14px; font-size: 12px;">Deep Analyse & Tailor CV ↗</a>
                        <a href="#close" style="background: rgba(255,255,255,0.06); color: #9AA0A6; border: 1px solid #374151; border-radius: 4px; padding: 6px 14px; font-size: 12px; text-decoration: none; margin-left: auto;">Close Window</a>
                    </div>

                    <div class="jd-content-section">
                        <div style="font-size: 12px; font-weight: 600; color: #9AA0A6; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 0.05em;">Complete Job Description (JD)</div>
                        <div class="jd-raw-text">{safe_jd}</div>
                    </div>
                </div>
            </div>
            """)

        full_synced_table = f"""
        <div class="console-table-container">
            <div class="console-table-header">
                <div class="console-table-title">
                    <span>Live Synced Positions ({len(filtered_pos)} Matching{filter_badge})</span>
                </div>
                <div style="font-size: 11.5px; color: #9AA0A6;">
                    Showing {len(pos_display)} of {len(filtered_pos)} positions in scope
                </div>
            </div>
            <table class="console-table">
                <thead>
                    <tr>
                        <th>Company</th>
                        <th>Job Title</th>
                        <th>Channel</th>
                        <th>Experience</th>
                        <th>Work Mode</th>
                        <th>Location</th>
                        <th>Apply Link</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(pos_rows)}
                </tbody>
            </table>
            {''.join(sync_modals)}
        </div>
        """
        render_html(full_synced_table)
    else:
        st.info("No newly synced positions found in active memory. Click 'Trigger Job Ingestion Now' above to run a sync cycle.")


# -----------------------------------------------------------------------------
# Component: Dense Match Data Table
# -----------------------------------------------------------------------------
def render_console_matches_table(title: str, subtitle: str, items: List[Dict[str, Any]], pill_class: str, status_label: str):
    count = len(items)
    if not items:
        empty_table_html = f"""
        <div class="console-table-container">
            <div class="console-table-header">
                <div class="console-table-title">
                    <span>{title}</span>
                    <span class="console-table-counter">0</span>
                </div>
                <div style="font-size: 11.5px; color: #9AA0A6;">
                    {subtitle}
                </div>
            </div>
            <div style="padding: 20px; color: #9AA0A6; font-size: 12.5px; text-align: center;">
                No roles match the active filter criteria in this score bracket.
            </div>
        </div>
        """
        render_html(empty_table_html)
        return

    table_rows = []
    modals_html = []
    import html, re
    for item in items:
        matched = item.get("matched_skills", [])
        lag = item.get("lag_skills", [])
        matched_chips = "".join([f'<span class="chip-green">{s}</span>' for s in matched[:4]]) if matched else '<span style="color:#64748B;">None</span>'
        lag_chips = "".join([f'<span class="chip-red">{s}</span>' for s in lag[:3]]) if lag else '<span style="color:#64748B;">None</span>'
        
        score_val = item.get("ats_score") or item.get("match_score", 0)
        ats_verdict = item.get("ats_verdict") or ("SHORTLISTED" if score_val >= 75 else ("REVIEWABLE" if score_val >= 60 else "POTENTIAL GAP"))
        knockout_passed = item.get("knockout_passed", True)

        if ats_verdict == "SHORTLISTED":
            verdict_pill = '<span class="status-pill-green" title="ATS Automated Screening: SHORTLISTED for Recruiter Screen">SHORTLISTED</span>'
        elif ats_verdict == "REVIEWABLE":
            verdict_pill = '<span class="status-pill-yellow" title="ATS Automated Screening: REVIEWABLE - Competitive Pool">REVIEWABLE</span>'
        elif ats_verdict == "POTENTIAL GAP":
            verdict_pill = '<span class="status-pill-purple" title="ATS Automated Screening: POTENTIAL GAP - Must-Have / Seniority Delta">POTENTIAL GAP</span>'
        else:
            verdict_pill = '<span class="status-pill-red" title="ATS Automated Screening: KNOCKED OUT by Disqualifier Filter">KNOCKED OUT</span>'

        must_matched = item.get("must_have_matched") or matched
        must_missing = item.get("must_have_missing") or lag
        nice_matched = item.get("nice_to_have_matched") or []
        nice_missing = item.get("nice_to_have_missing") or []

        must_matched_chips = "".join([f'<span class="chip-green">{s}</span>' for s in must_matched[:5]]) if must_matched else '<span style="color:#64748B;">None</span>'
        must_missing_chips = "".join([f'<span class="chip-red">{s}</span>' for s in must_missing[:4]]) if must_missing else ''
        nice_matched_chips = "".join([f'<span class="chip-blue">{s}</span>' for s in nice_matched[:4]]) if nice_matched else ''
        nice_missing_chips = "".join([f'<span class="chip-gray">{s}</span>' for s in nice_missing[:3]]) if nice_missing else ''

        context_score = item.get("context_score", 85.0)
        recency_score = item.get("recency_score", 90.0)
        quant_score = item.get("quantification_score", 85.0)
        must_score = item.get("must_have_score", score_val)
        action_plan = item.get("ats_action_plan") or ([item.get("tailoring_tip")] if item.get("tailoring_tip") else ["Align verified experience to job requirements."])

        apply_url = item.get("job_apply_url") or item.get("url") or "#"
        tip = item.get("tailoring_tip", "")
        role_title = item.get("title", "Role")
        comp_name = item.get("company_name", "Company")
        comp_group = item.get("company_group", "MNC")
        source_channel = item.get("source_channel") or CompanyService.get_channel_from_url(apply_url)
        source_pill = get_source_pill_html(source_channel)
        job_id = item.get("job_id") or f"REQ-{abs(hash(apply_url)) % 100000}"
        loc = item.get("location", "Global")
        exp_asked = item.get("experience_asked", "N/A")
        work_mode = item.get("work_mode", "Remote")
        clean_jid = re.sub(r'[^a-zA-Z0-9_-]', '_', str(job_id))

        import urllib.parse
        career_url = resolve_career_url(item, comp_name)
        google_jobs_hub = f"https://www.google.com/search?q={urllib.parse.quote(comp_name + ' jobs openings')}&ibp=htl;jobs"
        li_url = item.get("linkedin_jobs_url") or CompanyService.get_official_linkedin_url(comp_name, role_title)
        nk_url = item.get("naukri_jobs_url") or CompanyService.get_official_naukri_url(comp_name, role_title)

        # Dynamic score color
        score_color = "#81C995" if score_val >= 75 else ("#FDD663" if score_val >= 60 else "#F28B82")

        from core.jd_formatter import JobDescriptionFormatter
        full_jd_text = JobDescriptionFormatter.get_full_job_description({
            "company_name": comp_name,
            "title": role_title,
            "location": loc,
            "work_mode": work_mode,
            "experience_text": exp_asked,
            "source_channel": source_channel,
            "job_id": job_id,
            "skills_required": item.get("skills_required") or item.get("matched_skills", []),
            "raw_description": item.get("raw_description") or item.get("raw_markdown") or ""
        })
        safe_jd = html.escape(full_jd_text)

        table_rows.append(f"""
        <tr>
            <td style="width: 30px;"><input type="checkbox"></td>
            <td>{source_pill}</td>
            <td>{verdict_pill}</td>
            <td>
                <a href="{career_url}" target="_blank" class="job-id-pill" title="{source_channel} Requisition #{job_id}">
                    #{job_id} ↗
                </a>
            </td>
            <td>
                <div>
                    <b style="color: #FFFFFF; font-size: 13px;">{comp_name}</b>
                </div>
                <div style="font-size: 11px; color: #9AA0A6; margin-top: 2px;">
                    <span class="status-pill-gray">{comp_group}</span> • {loc}
                </div>
            </td>
            <td>
                <div style="display: flex; align-items: center; justify-content: space-between; gap: 6px;">
                    <a href="{career_url}" target="_blank" style="color: #8AB4F8; font-weight: 600; text-decoration: none; font-size: 13px;" title="Open {source_channel} Requisition #{job_id}">
                        {role_title} ↗
                    </a>
                    <a href="#modal_{clean_jid}" class="role-info-icon" title="View Full Role Details & ATS Shortlist Breakdown">ⓘ</a>
                </div>
            </td>
            <td>
                <b style="font-size: 13px; color: {score_color};">{score_val}%</b>
                <div style="font-size: 9.5px; color: #9AA0A6;">ATS Score</div>
            </td>
            <td style="font-size: 11.5px; white-space: nowrap;">{exp_asked}</td>
            <td style="font-size: 11.5px;"><span class="status-pill-gray">{work_mode}</span></td>
            <td style="max-width: 170px;">{matched_chips}</td>
            <td style="max-width: 140px;">{lag_chips}</td>
            <td style="font-size: 11px; color: #CBD5E1; max-width: 200px; line-height: 1.4;">{tip}</td>
            <td style="white-space: nowrap;">
                <div style="display: flex; flex-direction: column; gap: 4px;">
                    <div style="display: flex; flex-wrap: wrap; gap: 4px;">
                        <a href="{career_url}" target="_blank" class="source-pill-career" style="text-decoration: none; padding: 2px 6px; font-size: 10.5px;" title="Official Direct Career Portal">Career Portal ↗</a>
                        <a href="{google_jobs_hub}" target="_blank" style="background: rgba(52, 168, 83, 0.15); color: #81C995; border: 1px solid rgba(52, 168, 83, 0.3); border-radius: 3px; padding: 2px 6px; font-size: 10.5px; text-decoration: none;" title="View ALL live open positions for {comp_name} on one master page">All Positions Hub ↗</a>
                        <a href="{li_url}" target="_blank" class="source-pill-linkedin" style="text-decoration: none; padding: 2px 6px; font-size: 10.5px;" title="LinkedIn Requisitions (Sorted by Date DD)">LinkedIn ↗</a>
                        <a href="{nk_url}" target="_blank" class="source-pill-naukri" style="text-decoration: none; padding: 2px 6px; font-size: 10.5px;" title="Naukri Direct Query">Naukri ↗</a>
                    </div>
                    <a href="?nav=Deep+Analysis+%26+Tailoring&job_id={job_id}" target="_self" class="btn-deep-tailor" style="text-align: center; padding: 2px 6px; font-size: 11px;" title="Deep Analyse & Optimize profile for {role_title}">
                        Tailor Document ↗
                    </a>
                </div>
            </td>
        </tr>
        """)

        pro_rep = item.get("pro_ats_report") or {}
        pro_dims = pro_rep.get("dimension_scores") or {
            "Must-Have Keywords (40%)": must_score,
            "Semantic Role Fit (15%)": context_score,
            "STAR Impact & Metrics (15%)": quant_score,
            "ATS Parseability (10%)": recency_score,
        }
        pro_sec_scores = pro_rep.get("section_scores") or {}
        pro_ko_checks = pro_rep.get("knockout_checks") or []
        pro_findings = pro_rep.get("findings") or []
        pro_verdict_label = html.escape(str(pro_rep.get("verdict") or ats_verdict))
        pro_framing = pro_rep.get("framing_opportunities") or item.get("framing_opportunities") or []

        dim_bars_html = "<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px;margin-bottom:10px;'>"
        for d_lbl, d_v in pro_dims.items():
            d_c = "#81C995" if float(d_v) >= 75 else ("#FDD663" if float(d_v) >= 55 else "#F28B82")
            d_w = min(100, max(4, int(round(float(d_v)))))
            dim_bars_html += (
                f"<div style='background:rgba(255,255,255,0.03);border:1px solid #28354E;border-radius:4px;padding:6px 8px;'>"
                f"<div style='display:flex;justify-content:space-between;font-size:10.5px;margin-bottom:4px;'>"
                f"<span style='color:#9AA0A6;'>{html.escape(str(d_lbl))}</span><b style='color:{d_c};'>{d_v}%</b></div>"
                f"<div style='width:100%;height:4px;background:#1F293D;border-radius:3px;overflow:hidden;'>"
                f"<div style='width:{d_w}%;height:100%;background:{d_c};'></div></div></div>"
            )
        dim_bars_html += "</div>"

        sec_strip_html = ""
        if pro_sec_scores:
            sec_strip_html = "<div style='display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;'>"
            for sn, sv in pro_sec_scores.items():
                sc = "#81C995" if float(sv) >= 75 else ("#FDD663" if float(sv) >= 55 else "#F28B82")
                sec_strip_html += (
                    f"<div style='background:#131A29;border:1px solid #253047;border-radius:4px;padding:4px 8px;flex:1;min-width:110px;'>"
                    f"<div style='font-size:9.5px;color:#9AA0A6;'>{html.escape(str(sn))}</div>"
                    f"<div style='font-size:12.5px;font-weight:700;color:{sc};'>{sv}%</div></div>"
                )
            sec_strip_html += "</div>"

        ko_cards_html = ""
        if pro_ko_checks:
            ko_cards_html = "<div style='display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;'>"
            for kg in pro_ko_checks:
                kc = "#81C995" if kg.get("status") == "PASS" else ("#FDD663" if kg.get("status") == "WARN" else "#F28B82")
                ko_cards_html += (
                    f"<div style='background:#131A29;border:1px solid #253047;border-left:3px solid {kc};border-radius:4px;padding:5px 8px;flex:1;min-width:170px;'>"
                    f"<div style='font-size:10px;font-weight:700;color:{kc};'>{html.escape(str(kg.get('gate', '')))} · {html.escape(str(kg.get('status', '')))}</div>"
                    f"<div style='font-size:10.5px;color:#BDC1C6;'>{html.escape(str(kg.get('detail', '')))}</div></div>"
                )
            ko_cards_html += "</div>"

        def _fmt_cat_findings(cat_key: str, cat_title: str, badge_col: str) -> str:
            cat_items = [f for f in pro_findings if f.get("category") == cat_key]
            if not cat_items:
                return ""
            rows_h = ""
            for fi in cat_items:
                ex_txt = html.escape(str(fi.get("excerpt") or "")[:160])
                excerpt_block = f"<div style='font-family:monospace;font-size:10.5px;color:#93C5FD;margin-top:2px;'>{ex_txt}</div>" if ex_txt else ""
                gain_txt = html.escape(str(fi.get("estimated_gain") or ""))
                gain_badge = f"<span style='color:#81C995;font-size:10px;margin-left:6px;'>({gain_txt})</span>" if gain_txt else ""
                reason_txt = html.escape(str(fi.get("reason") or ""))
                reason_block = f"<div style='color:#9AA0A6;font-size:10.5px;'>{reason_txt}</div>" if reason_txt else ""
                rows_h += (
                    f"<div style='padding:6px 0;border-bottom:1px dashed #243047;font-size:11px;line-height:1.45;'>"
                    f"<b style='color:{badge_col};'>[{html.escape(str(fi.get('severity', 'High')))}]</b> "
                    f"<b style='color:#E8EAED;'>{html.escape(str(fi.get('title', '')))}</b> "
                    f"<span style='color:#9AA0A6;'>({html.escape(str(fi.get('section', '')))})</span>{gain_badge}"
                    f"{excerpt_block}{reason_block}"
                    f"<div style='color:#81C995;font-size:10.5px;margin-top:2px;'>Fix: {html.escape(str(fi.get('recommendation', '')))}</div>"
                    f"</div>"
                )
            return (
                f"<div style='background:#121826;border:1px solid #243047;border-radius:5px;padding:8px 12px;margin-top:8px;'>"
                f"<div style='font-size:11px;font-weight:700;color:{badge_col};text-transform:uppercase;margin-bottom:4px;'>{cat_title} ({len(cat_items)})</div>"
                f"{rows_h}</div>"
            )

        findings_html = (
            _fmt_cat_findings("missing_piece", "Missing Pieces", "#F28B82")
            + _fmt_cat_findings("unwanted", "Unwanted / Fluff", "#FDD663")
            + _fmt_cat_findings("improvable", "Parts That Can Be Improved", "#8AB4F8")
        ) or "<div style='color:#81C995;font-size:11.5px;padding:6px 0;'>Zero unresolved ATS findings detected for this role.</div>"

        # Render Deeper Analysis markdown cleanly into HTML paragraphs/headings/lists
        raw_pro_md = str(pro_rep.get("ai_pro_review_markdown") or "").strip()
        deeper_html_lines: List[str] = []
        if raw_pro_md:
            for r_ln in raw_pro_md.splitlines():
                s_ln = r_ln.strip()
                if not s_ln:
                    continue
                if s_ln.startswith("### "):
                    deeper_html_lines.append(f"<div style='font-size:12px;font-weight:700;color:#8AB4F8;margin-top:8px;margin-bottom:3px;'>{html.escape(s_ln[4:].strip())}</div>")
                elif s_ln.startswith("- "):
                    clean_li = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", html.escape(s_ln[2:].strip()))
                    clean_li = re.sub(r"`([^`]+)`", r"<code>\1</code>", clean_li)
                    deeper_html_lines.append(f"<div style='font-size:11.5px;color:#CBD5E1;margin-left:10px;line-height:1.45;'>• {clean_li}</div>")
                else:
                    clean_p = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", html.escape(s_ln))
                    deeper_html_lines.append(f"<div style='font-size:11.5px;color:#CBD5E1;line-height:1.45;'>{clean_p}</div>")
        deeper_narrative_html = "".join(deeper_html_lines)

        framing_html = ""
        if pro_framing:
            framing_html = "<div style='margin-top:6px;font-size:11px;color:#8AB4F8;'><b>Semantic Framing Wins:</b> " + ", ".join(
                f"{html.escape(str(fr.get('candidate_skill')))} -> <b>{html.escape(str(fr.get('jd_skill')))}</b>" for fr in pro_framing[:5]
            ) + "</div>"
        q_ats_jid = urllib.parse.quote(str(job_id))

        modals_html.append(f"""
        <div id="modal_{clean_jid}" class="jd-modal-overlay">
            <a href="#close" class="jd-modal-backdrop"></a>
            <div class="jd-modal-box">
                <!-- 1. JOB DETAILS FIRST -->
                <div class="jd-modal-header">
                    <div style="display: flex; align-items: flex-start; justify-content: space-between; gap: 14px;">
                        <div>
                            <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                                <span style="font-size: 18px; font-weight: 700; color: #FFFFFF;">{comp_name}</span>
                                <span class="status-pill-gray">{comp_group}</span>
                                {source_pill}
                                {verdict_pill}
                                <span style="font-size: 12px; font-weight: 600; color: {score_color}; background: rgba(255,255,255,0.06); padding: 2px 8px; border-radius: 12px; border: 1px solid {score_color};">{score_val}% Pro ATS Score</span>
                            </div>
                            <h2 style="margin: 8px 0 0 0; font-size: 20px; font-weight: 600; color: #8AB4F8;">{role_title}</h2>
                        </div>
                        <a href="#close" class="jd-modal-close" title="Close Specification">✕</a>
                    </div>
                </div>

                <div class="jd-meta-grid">
                    <div class="jd-meta-item"><span class="jd-meta-label">Location</span><span class="jd-meta-value">{loc}</span></div>
                    <div class="jd-meta-item"><span class="jd-meta-label">Work Mode</span><span class="jd-meta-value">{work_mode}</span></div>
                    <div class="jd-meta-item"><span class="jd-meta-label">Experience Bracket</span><span class="jd-meta-value">{exp_asked}</span></div>
                    <div class="jd-meta-item"><span class="jd-meta-label">Requisition ID</span><span class="jd-meta-value">#{job_id}</span></div>
                    <div class="jd-meta-item"><span class="jd-meta-label">Pro ATS Verdict</span><span class="jd-meta-value">{pro_verdict_label} ({score_val}%)</span></div>
                    <div class="jd-meta-item"><span class="jd-meta-label">Domain</span><span class="jd-meta-value">{item.get('job_domain', 'Engineering')}</span></div>
                </div>

                <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                    <a href="{career_url}" target="_blank" class="btn-direct-apply" style="padding: 6px 14px; font-size: 12px;">Apply on Official Portal ↗</a>
                    <a href="?nav=Manual+ATS+Pro+Analyzer&ats_job_id={q_ats_jid}" target="_self" class="btn-deep-tailor" style="padding: 6px 14px; font-size: 12px; background: #1E3A5F !important; border-color: #3B82F6 !important;">Open in Manual ATS Pro Studio ↗</a>
                    <a href="?nav=Deep+Analysis+%26+Tailoring&job_id={job_id}" target="_self" class="btn-deep-tailor" style="padding: 6px 14px; font-size: 12px;">Deep Analyse & Tailor Profile ↗</a>
                    <a href="{google_jobs_hub}" target="_blank" style="background: #202534; color: #81C995; border: 1px solid rgba(52, 168, 83, 0.3); border-radius: 4px; padding: 6px 14px; font-size: 12px; text-decoration: none;">All Company Positions ↗</a>
                    <a href="#close" style="background: rgba(255,255,255,0.06); color: #9AA0A6; border: 1px solid #374151; border-radius: 4px; padding: 6px 14px; font-size: 12px; text-decoration: none; margin-left: auto;">Close Window</a>
                </div>

                <div class="jd-content-section">
                    <div style="font-size: 12px; font-weight: 600; color: #9AA0A6; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 0.05em;">Complete Job Description (JD)</div>
                    <div class="jd-raw-text">{safe_jd}</div>
                </div>

                <!-- 2. DEEPER ANALYSIS REPORT -->
                <div style="background: #182030; border: 1px solid #283D5E; border-radius: 6px; padding: 14px;">
                    <div style="display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #25334E; padding-bottom: 8px; margin-bottom: 10px;">
                        <div>
                            <span style="font-size: 13px; font-weight: 700; color: #FFFFFF;">Deeper Analysis Report</span>
                            <span style="font-size: 11px; color: {'#81C995' if knockout_passed else '#F28B82'}; margin-left: 8px;">
                                Knockout Gate: <b>{'PASSED' if knockout_passed else 'DISQUALIFIED'}</b>
                            </span>
                        </div>
                        <span style="font-size: 11px; color: #9AA0A6;">6-Dimension Workday / Greenhouse Audit</span>
                    </div>

                    {dim_bars_html}
                    {ko_cards_html}
                    {sec_strip_html}

                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 8px;">
                        <div>
                            <b style="color: #81C995; font-size: 11px; text-transform: uppercase;">Must-Have (Mandatory) Skills:</b>
                            <div style="margin-top: 4px;">{must_matched_chips}</div>
                            {f'<div style="margin-top: 4px;"><b style="color:#F28B82; font-size:10.5px;">Missing Core:</b> {must_missing_chips}</div>' if must_missing else ''}
                        </div>
                        <div>
                            <b style="color: #8AB4F8; font-size: 11px; text-transform: uppercase;">Nice-to-Have (Preferred) Skills:</b>
                            <div style="margin-top: 4px;">{nice_matched_chips or '<span style="color:#64748B;">All covered</span>'}</div>
                            {f'<div style="margin-top: 4px;"><b style="color:#9AA0A6; font-size:10.5px;">Missing Preferred:</b> {nice_missing_chips}</div>' if nice_missing else ''}
                        </div>
                    </div>

                    {framing_html}
                    {f'<div style="background:#121826;border:1px solid #243047;border-radius:5px;padding:10px 12px;margin-top:10px;">{deeper_narrative_html}</div>' if deeper_narrative_html else ''}
                </div>

                <!-- 3. ALL ATS FINDINGS & ACTION PLAN -->
                <div style="background: #141A28; border: 1px solid #28354E; border-radius: 6px; padding: 14px;">
                    <div style="font-size: 13px; font-weight: 700; color: #FFFFFF; border-bottom: 1px solid #25334E; padding-bottom: 6px; margin-bottom: 8px;">
                        All ATS Findings ({len(pro_findings)} Detected) & Priority Fixes
                    </div>
                    {findings_html}
                    <div style="background: rgba(255,255,255,0.02); border: 1px solid #28354E; border-radius: 4px; padding: 8px 10px; margin-top: 10px;">
                        <b style="color: #FDD663; font-size: 11px; text-transform: uppercase;">ATS Action Plan to Guarantee Shortlist:</b>
                        <ul style="margin: 4px 0 0 16px; padding: 0; color: #E8EAED; font-size: 11.5px; line-height: 1.5;">
                            {''.join([f'<li>{html.escape(str(plan))}</li>' for plan in action_plan[:5]])}
                        </ul>
                    </div>
                </div>
            </div>
        </div>
        """)

    full_table = f"""
    <div class="console-table-container">
        <div class="console-table-header">
            <div class="console-table-title">
                <span>{title}</span>
                <span class="console-table-counter">{count}</span>
            </div>
            <div style="font-size: 11.5px; color: #9AA0A6;">
                {subtitle}
            </div>
        </div>
        <table class="console-table">
            <thead>
                <tr>
                    <th style="width: 30px;">[x]</th>
                    <th>Channel</th>
                    <th>Status</th>
                    <th>Career Job ID</th>
                    <th>Company Name</th>
                    <th>Role Title</th>
                    <th>Match</th>
                    <th>Exp Asked</th>
                    <th>Work Mode</th>
                    <th>Matched Skills</th>
                    <th>Missing Skills</th>
                    <th>Tailoring Recommendation</th>
                    <th>Requisition & Optimization Actions</th>
                </tr>
            </thead>
            <tbody>
                {''.join(table_rows)}
            </tbody>
        </table>
        {''.join(modals_html)}
    </div>
    """
    render_html(full_table)

# -----------------------------------------------------------------------------
# Component: 0 Openings Table
# -----------------------------------------------------------------------------
def render_no_openings_table(title: str, subtitle: str, items: List[Dict[str, Any]]):
    count = len(items)
    if not items:
        empty_no_ops = f"""
        <div class="console-table-container">
            <div class="console-table-header">
                <div class="console-table-title">
                    <span>{title}</span>
                    <span class="console-table-counter">0</span>
                </div>
                <div style="font-size: 11.5px; color: #9AA0A6;">
                    {subtitle}
                </div>
            </div>
            <div style="padding: 16px; color: #9AA0A6; font-size: 12px; text-align: center;">
                All selected companies had active requisitions.
            </div>
        </div>
        """
        render_html(empty_no_ops)
        return

    table_rows = []
    import urllib.parse
    for item in items:
        c_name = item.get("company_name", "N/A")
        grp = item.get("company_group", "MNC")
        portal_url = item.get("career_portal_url") or resolve_career_url(item, c_name)
        google_hub = f"https://www.google.com/search?q={urllib.parse.quote(c_name + ' jobs openings')}&ibp=htl;jobs"
        tip = item.get("tailoring_tip", "0 active openings listed in local database.")
        cand_target = st.session_state.get("onboard_meta", {}).get("professional_title", "Engineer")
        li_link = item.get("linkedin_jobs_url") or CompanyService.get_official_linkedin_url(c_name, cand_target)
        nk_link = item.get("naukri_jobs_url") or CompanyService.get_official_naukri_url(c_name, cand_target)

        table_rows.append(f"""
        <tr>
            <td style="width: 30px;"><input type="checkbox"></td>
            <td><b style="color: #BDC1C6;">{c_name}</b></td>
            <td><span class="status-pill-gray">{grp}</span></td>
            <td><span class="status-pill-gray">0 Active Roles</span></td>
            <td style="font-size: 11.5px; color: #9AA0A6;">{tip}</td>
            <td style="white-space: nowrap;">
                <a href="{portal_url}" target="_blank" class="source-pill-career" style="text-decoration: none; margin-right: 4px;">Career Portal ↗</a>
                <a href="{google_hub}" target="_blank" style="background: rgba(52, 168, 83, 0.15); color: #81C995; border: 1px solid rgba(52, 168, 83, 0.3); border-radius: 3px; padding: 2px 6px; font-size: 10.5px; text-decoration: none; margin-right: 4px;" title="View ALL live open positions for {c_name} on one master page">All Positions Hub ↗</a>
                <a href="{li_link}" target="_blank" class="source-pill-linkedin" style="text-decoration: none; margin-right: 4px;">LinkedIn ↗</a>
                <a href="{nk_link}" target="_blank" class="source-pill-naukri" style="text-decoration: none;">Naukri ↗</a>
            </td>
        </tr>
        """)

    full_table = f"""
    <div class="console-table-container">
        <div class="console-table-header">
            <div class="console-table-title">
                <span>{title}</span>
                <span class="console-table-counter">{count}</span>
            </div>
            <div style="font-size: 11.5px; color: #9AA0A6;">
                {subtitle}
            </div>
        </div>
        <table class="console-table">
            <thead>
                <tr>
                    <th style="width: 30px;">[ ]</th>
                    <th>Company Name</th>
                    <th>Sector</th>
                    <th>Status</th>
                    <th>Evaluation Finding</th>
                    <th>Cross-Platform Direct Search Shortcuts</th>
                </tr>
            </thead>
            <tbody>
                {''.join(table_rows)}
            </tbody>
        </table>
    </div>
    """
    render_html(full_table)

def inject_instant_button_spinner():
    """
    Attaches a zero-latency capture-phase click listener on window.parent.document
    so every clicked button, tab, or sidebar item immediately displays an animated
    inline spinner and centered loader until page loading finishes cleanly.
    """
    render_ts = time.time_ns()
    components.html(
        f"""
        <!-- render:{render_ts} -->
        <script>
        (function() {{
            const pWin = window.parent;
            const pDoc = pWin.document;
            if (!pDoc) return;

            let st = pDoc.getElementById("jr-spinner-style");
            if (!st) {{
                st = pDoc.createElement("style");
                st.id = "jr-spinner-style";
                pDoc.head.appendChild(st);
            }}
            st.textContent = `
                @keyframes jrSpinParent {{
                    0% {{ transform: rotate(0deg); }}
                    100% {{ transform: rotate(360deg); }}
                }}
                .jr-btn-spinner {{
                    display: inline-block !important;
                    width: 13px !important;
                    height: 13px !important;
                    border: 2px solid rgba(255, 255, 255, 0.35) !important;
                    border-top-color: #FFFFFF !important;
                    border-radius: 50% !important;
                    animation: jrSpinParent 0.65s linear infinite !important;
                    margin-right: 7px !important;
                    vertical-align: middle !important;
                    flex-shrink: 0 !important;
                }}
                #jr-live-pill {{
                    position: fixed !important;
                    top: 50% !important;
                    left: 50% !important;
                    transform: translate(-50%, -50%) !important;
                    z-index: 100008 !important;
                    display: none;
                    align-items: center !important;
                    justify-content: center !important;
                    gap: 10px !important;
                    background: rgba(20, 27, 41, 0.96) !important;
                    border: 1px solid #3B82F6 !important;
                    color: #E8EAED !important;
                    padding: 12px 22px !important;
                    border-radius: 10px !important;
                    font-size: 13px !important;
                    font-weight: 500 !important;
                    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.55) !important;
                    pointer-events: none !important;
                    max-width: 90vw !important;
                    white-space: nowrap !important;
                }}
            `;

            let pill = pDoc.getElementById("jr-live-pill");
            if (!pill) {{
                pill = pDoc.createElement("div");
                pill.id = "jr-live-pill";
                pill.innerHTML = '<span class="jr-btn-spinner" style="width:16px!important;height:16px!important;margin-right:0!important;border-top-color:#60A5FA!important;"></span><span id="jr-live-pill-txt">Loading...</span>';
                pDoc.body.appendChild(pill);
            }}

            function isAppRunning() {{
                const app = pDoc.querySelector(".stApp");
                const state = app ? app.getAttribute("data-test-script-state") : "";
                if (state === "running") return true;
                if (state === "notRunning") return false;
                const sw = pDoc.querySelector('[data-testid="stStatusWidget"]');
                if (sw) {{
                    const stopBtn = sw.querySelector('button');
                    if (stopBtn && /stop/i.test(stopBtn.innerText || "")) return true;
                }}
                return false;
            }}

            function clearSpinners() {{
                pDoc.querySelectorAll(".jr-btn-spinner-dynamic").forEach(el => el.remove());
                pDoc.querySelectorAll(".jr-btn-active").forEach(el => el.classList.remove("jr-btn-active"));
                const p = pDoc.getElementById("jr-live-pill");
                if (p) p.style.display = "none";
                if (pWin.__jrPollTimer) {{
                    clearInterval(pWin.__jrPollTimer);
                    pWin.__jrPollTimer = null;
                }}
                pWin.__jrSeenRunning = false;
            }}

            // Every completed Python render clears any stale loader from the prior action
            setTimeout(function() {{
                if (!isAppRunning()) clearSpinners();
            }}, 80);

            if (pWin.__jrBtnHooked) return;
            pWin.__jrBtnHooked = true;
            pWin.__jrSeenRunning = false;
            pWin.__jrIdleStreak = 0;

            function attachSpinnerTo(target) {{
                if (!target || target.querySelector(".jr-btn-spinner-dynamic")) return;
                const sp = pDoc.createElement("span");
                sp.className = "jr-btn-spinner jr-btn-spinner-dynamic";
                target.prepend(sp);
                target.classList.add("jr-btn-active");
            }}

            function startWatcher() {{
                if (pWin.__jrPollTimer) clearInterval(pWin.__jrPollTimer);
                pWin.__jrIdleStreak = 0;
                pWin.__jrPollTimer = setInterval(function() {{
                    if (isAppRunning()) {{
                        pWin.__jrSeenRunning = true;
                        pWin.__jrIdleStreak = 0;
                    }} else {{
                        pWin.__jrIdleStreak += 1;
                        if (pWin.__jrSeenRunning || pWin.__jrIdleStreak >= 7) {{
                            clearSpinners();
                        }}
                    }}
                }}, 180);
            }}

            pDoc.addEventListener("click", function(e) {{
                const rawTarget = e.target;
                if (!rawTarget || !rawTarget.closest) return;

                // Match Streamlit buttons, sidebar radio nav items, or tabs
                const btn = rawTarget.closest(
                    'div[data-testid="stButton"] button, ' +
                    'div[data-testid="stFormSubmitButton"] button, ' +
                    'div[data-testid="stRadio"] label, ' +
                    'button[role="tab"]'
                );
                if (!btn) return;
                if (rawTarget.closest('div[data-testid="stDownloadButton"]')) return;

                attachSpinnerTo(btn);
                pWin.__jrSeenRunning = isAppRunning();

                const lbl = (btn.innerText || "").trim().slice(0, 28);
                const p = pDoc.getElementById("jr-live-pill");
                const pTxt = pDoc.getElementById("jr-live-pill-txt");
                if (p && pTxt) {{
                    pTxt.textContent = lbl ? ("Working: " + lbl + "...") : "Loading...";
                    p.style.display = "inline-flex";
                }}

                startWatcher();
            }}, true);

            const observer = new MutationObserver(function() {{
                if (isAppRunning()) {{
                    pWin.__jrSeenRunning = true;
                    pWin.__jrIdleStreak = 0;
                }} else if (pWin.__jrSeenRunning) {{
                    clearSpinners();
                }}
            }});

            const appEl = pDoc.querySelector(".stApp");
            if (appEl) {{
                observer.observe(appEl, {{ attributes: true, attributeFilter: ["data-test-script-state"] }});
            }}
            observer.observe(pDoc.body, {{ childList: true, subtree: true, attributes: true, attributeFilter: ["data-test-script-state"] }});
        }})();
        </script>
        """,
        height=0,
        width=0
    )


# -----------------------------------------------------------------------------
# Main Routing
# -----------------------------------------------------------------------------
def main():
    if st.session_state.pop("_clear_auth_cookie", False):
        _sync_browser_auth_cookie(None)

    if not st.session_state.token and not st.session_state.get("logged_out"):
        try:
            import urllib.parse
            raw_ck = st.context.cookies.get("jr_auth_token", "")
            cookie_tok = urllib.parse.unquote(raw_ck).strip() if raw_ck else ""
        except Exception:
            cookie_tok = ""
        if cookie_tok:
            active_api = st.session_state.get("api_base_url", API_BASE).rstrip("/")
            try:
                r_sess = requests.get(
                    f"{active_api}/api/auth/session",
                    headers={"Authorization": f"Bearer {cookie_tok}"},
                    timeout=20,
                )
                if r_sess.status_code == 200:
                    s_data = r_sess.json()
                    st.session_state.token = s_data["token"]
                    st.session_state.user_info = s_data
                    st.session_state.is_onboarded = s_data["is_onboarded"]
                    st.session_state.logged_out = False
            except Exception:
                pass

    if not st.session_state.token:
        render_login()
    else:
        render_main_dashboard()
    inject_instant_button_spinner()

if __name__ == "__main__":
    main()
