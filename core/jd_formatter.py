"""
Job Description Formatter & Intelligence Cleaner.
Cleans authentic ATS HTML markup (Greenhouse, Lever, etc.) into clean markdown/text.
Strictly grounded: NEVER fabricates or synthesizes fake job descriptions.
"""

import html
import re
from typing import Dict, Any, Optional, Tuple
from bs4 import BeautifulSoup


class JobDescriptionFormatter:
    """
    Cleans raw HTML descriptions from authentic ATS feeds (Greenhouse/Lever/Workday)
    and validates that only substantive, noise-free Job Descriptions enter PostgreSQL.
    Strictly grounded: NEVER fabricates or synthesizes fake job descriptions.
    """

    DUMMY_JD_SIGNATURES = (
        "active opportunity for",
        "monitored across official career portal",
        "target active opportunity for",
        "sourced from linkedin search query",
        "official open career requisition",
        "official smartrecruiters requisition",
        "active technical requisition posted on linkedin jobs",
        "driving key engineering initiatives",
        "original posting details for",
        "[feed notice]",
    )

    SCRAPE_NOISE_SIGNATURES = (
        "themeoptions",
        "reject all cookies",
        "modify cookie preferences",
        "accept all cookies",
        "we use cookies",
        "cookies necessary for the website",
        "404 not found",
        "page not found",
        "this job is no longer available",
        "no longer accepting applications",
        "attention required! | cloudflare",
        "please verify you are a human",
        "enable javascript to view",
        "access denied",
        "sign in to apply",
        "create an account to view",
        "life at wipro",
    )

    @staticmethod
    def clean_raw_html(raw_text: str) -> str:
        """Decodes HTML entities and normalizes markup into readable markdown/text."""
        if not raw_text:
            return ""

        # Step 1: Decode entities (&lt;p&gt; -> <p>, &amp; -> &)
        text = str(raw_text).replace("\x00", "").replace("\0", "")
        for _ in range(3):
            unescaped = html.unescape(text)
            if unescaped == text:
                break
            text = unescaped

        # Step 2: If HTML markup is present, parse with BeautifulSoup
        for _ in range(2):
            if "<" in text and ">" in text:
                try:
                    soup = BeautifulSoup(text, "html.parser")
                    for noise_tag in soup.find_all(["style", "script", "noscript", "svg", "iframe", "img", "button"]):
                        noise_tag.decompose()
                    for li in soup.find_all("li"):
                        li_txt = li.get_text(" ", strip=True)
                        if li_txt:
                            li.replace_with(f"\n- {li_txt}\n")
                        else:
                            li.decompose()
                    for tag in soup.find_all(["p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "section", "article"]):
                        tag.insert_after("\n\n")

                    text = soup.get_text()
                except Exception:
                    break
            else:
                break

        # Strip multi-line cookie / consent / compliance banners before line pass
        text = re.sub(
            r"We use cookies.*?(?:Accept All Cookies|Modify Cookie Preferences|Close Preferences|Save Preferences)",
            "",
            text,
            flags=re.DOTALL | re.I,
        )
        text = re.sub(r"cookies necessary for the website.*?Save Preferences", "", text, flags=re.DOTALL | re.I)
        text = re.sub(r"By clicking [“\"]Accept All Cookies[”\"].*?Cookie Notice", "", text, flags=re.DOTALL | re.I)

        # Step 3: Normalize whitespace & strip leading/trailing site chrome
        text = text.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
        lines = [line.rstrip() for line in text.split("\n")]

        leading_junk = (
            "we use cookies", "this website uses cookies", "modify cookie", "accept all cookies",
            "reject all cookies", "[skip to main content", "skip to main content", "skip to content",
            "[language", "language", "[view profile", "view profile", "[candidate login", "candidate login",
            "[home", "[careers", "[about us", "[our business", "[investors", "[media", "[community",
            "[sustainability", "[recruitment fraud", "recruitment fraud", "search jobs", "menu",
            "sign in", "back to search",
        )
        footer_junk = (
            "privacy policy", "terms of use", "all rights reserved",
            "copyright ©", "recruitment fraud alert", "powered by workday", "powered by successfactors",
        )

        cleaned_lines = []
        started = False
        for line in lines:
            l_str = line.strip()
            l_low = l_str.lower()
            if not started:
                if any(l_low.startswith(b) for b in leading_junk):
                    continue
                if re.match(r"^\[\!\[.*\]\]\(.*\)", l_str):
                    continue
                if l_low in {"language", "careers", "view profile", "candidate login", "search jobs", "menu"}:
                    continue
                if l_str.startswith("#") or len(l_str) > 25:
                    started = True

            if started:
                if any(l_low.startswith(f) for f in footer_junk):
                    break
                if any(bad in l_low for bad in ("themeoptions", "modify cookie preferences", "reject all cookies")):
                    continue
                cleaned_lines.append(line)

        text_to_norm = "\n".join(cleaned_lines) if cleaned_lines else "\n".join(lines)
        normalized = re.sub(r"\n{3,}", "\n\n", text_to_norm).strip()
        return normalized

    @classmethod
    def validate_authentic_jd(
        cls,
        raw_description: str,
        title: str = "",
        company_name: str = "",
    ) -> Tuple[bool, str, str]:
        """
        Cleans and validates whether a scraped/ingested JD is genuinely useful for storage in DB.
        Rejects dummy placeholder stubs, cookie/nav/error dumps, and link-menu noise.
        Returns: (is_valid, cleaned_description, reason)
        """
        cleaned = cls.clean_raw_html(raw_description or "")
        if not cleaned:
            return False, "", "Empty job description"

        low = cleaned.lower()

        for sig in cls.DUMMY_JD_SIGNATURES:
            if sig in low:
                return False, cleaned, f"Dummy placeholder JD detected ('{sig}')"

        for sig in cls.SCRAPE_NOISE_SIGNATURES:
            if sig in low:
                return False, cleaned, f"Unuseful scraped noise/error banner detected ('{sig}')"

        # Reject nav/link dumps where >=45% of lines are markdown links or standalone 1-2 word menu items
        non_empty = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
        if len(non_empty) >= 6:
            nav_link_lines = sum(
                1 for ln in non_empty
                if re.match(r"^\[[^\]]{1,50}\]\(https?://", ln) or (len(ln.split()) <= 2 and not ln.startswith(("-", "*", "#")))
            )
            if (nav_link_lines / len(non_empty)) >= 0.45:
                return False, cleaned, "High navigation/link menu density"

        alpha_words = re.findall(r"[A-Za-z]{2,}", cleaned)
        has_req_cue = bool(re.search(
            r"\b(?:requirements?|responsibilities|qualifications?|what you(?:'ll)? do|who you are|about the role|must have|tech stack|skills?|experience)\b",
            low,
        ))
        tech_hits = sum(
            1 for kw in (
                "python", "java", "golang", "typescript", "javascript", "react", "fastapi",
                "django", "kubernetes", "docker", "aws", "azure", "gcp", "postgresql", "sql",
                "rag", "llm", "machine learning", "distributed systems", "microservices", "ci/cd", "terraform",
            )
            if kw in low
        )

        # Compact explicit requirement strings (e.g. structured bullet summary) need clear tech/role substance
        if len(cleaned) < 180 or len(alpha_words) < 24:
            if len(cleaned) >= 55 and has_req_cue and tech_hits >= 2 and len(alpha_words) >= 7:
                return True, cleaned, "Compact authentic JD requirements verified"
            return False, cleaned, f"Insufficient substantive JD content ({len(cleaned)} chars, {len(alpha_words)} words)"

        return True, cleaned, "Valid authentic JD"

    @classmethod
    def get_full_job_description(cls, job: Dict[str, Any]) -> str:
        """
        Returns the genuine, authentic Job Description.
        If a full authentic description (> 150 chars) is present, cleans and returns it verbatim.
        If only a short snippet is available, returns the authentic snippet with a clear,
        honest disclosure that the full description was not retrieved from the feed.
        """
        raw_desc = (
            job.get("raw_description")
            or job.get("raw_markdown")
            or job.get("desc")
            or job.get("description")
            or ""
        ).strip()

        cleaned = cls.clean_raw_html(raw_desc)

        # Check if text is a generic catalog placeholder or feed query stub
        is_generic_placeholder = any(
            k in cleaned.lower()
            for k in [
                "active opportunity for",
                "monitored across official career portal",
                "target active opportunity for",
                "sourced from linkedin search query"
            ]
        )

        # If we have an authentic, substantial description from ATS / portal
        if cleaned and len(cleaned) >= 150 and not is_generic_placeholder:
            return cleaned

        # When only a brief snippet exists or full text was not scraped
        comp_name = (job.get("company_name") or job.get("company") or "the employer").strip()
        channel = (job.get("source_channel") or "Job Feed").strip()

        if cleaned and not is_generic_placeholder:
            return (
                f"{cleaned}\n\n"
                f"---\n"
                f"[Feed Notice]: The complete job description body was not retrieved from the {channel} feed. "
                f"Please use 'Apply on Official Portal' to view the full, original posting on {comp_name}'s official site."
            )

        return (
            f"Original posting details for {job.get('title', 'Role')} at {comp_name}.\n\n"
            f"---\n"
            f"[Feed Notice]: Full job specification body was not extracted from the external {channel} feed. "
            f"Please click 'Apply on Official Portal' above to review the complete, authentic requirements directly."
        )
