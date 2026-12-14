"""Choose Jira Affects version labels from dropdown options via LLM."""

from __future__ import annotations

import json
import logging
import re
from typing import Callable

log = logging.getLogger(__name__)

JSON_OUTPUT_RULES = (
    "JSON formatting rules:\n"
    "- Return valid JSON only, with no extra text before or after the JSON object.\n"
    "- Use double quotes for every JSON key and every string value.\n"
    "- Do not use single quotes to delimit JSON keys or JSON string values.\n"
    "- If you need quote characters inside a string value, prefer single quotes inside the value so the outer JSON stays valid.\n"
    "- Use JSON booleans true/false and null, not Python True/False/None.\n"
    "- Do not return Python dict syntax.\n"
    "- Do not wrap the JSON in markdown fences.\n"
    "- Never use asterisks for bold formatting (e.g. **word**). Use plain text only.\n"
)


def affects_version_menu_matches_course(
    raw_options: list[dict],
    course_code: str,
) -> bool:
    """True when every visible option is a result for this Course Code.

    Opening Affects versions paints an unrelated first page. The course list
    arrives only after the SKU search returns, and every row of that list
    contains the code.
    """
    code = (course_code or "").strip().upper()
    if not code:
        return False
    texts = [(item.get("text") or "").strip() for item in raw_options or []]
    texts = [text for text in texts if text]
    if not texts:
        return False
    return all(code in text.upper() for text in texts)


_AFFECTS_PLATFORM_VERSION = re.compile(
    r"(?:RHEL|RHOCP|OCP|RH\d+-RHEL)(\d+)\.(\d+)",
    re.IGNORECASE,
)
_AFFECTS_EN_BUILD = re.compile(r"-en-(\d+)-", re.IGNORECASE)
_AFFECTS_DATE_SUFFIX = re.compile(r"-(\d{8})$")


def affects_version_sort_key(label: str) -> tuple[int, int, int, int, str]:
    """Order Jira Affects version labels newest-first by platform, en-N, and date."""
    text = (label or "").strip()
    major, minor, en_build, date_int = 0, 0, 0, 0
    platform = _AFFECTS_PLATFORM_VERSION.search(text)
    if platform:
        major = int(platform.group(1))
        minor = int(platform.group(2))
    en_match = _AFFECTS_EN_BUILD.search(text)
    if en_match:
        en_build = int(en_match.group(1))
    date_match = _AFFECTS_DATE_SUFFIX.search(text)
    if date_match:
        date_int = int(date_match.group(1))
    return (major, minor, en_build, date_int, text)


def _platform_version_in_label(platform_version: str, label: str) -> bool:
    platform = (platform_version or "").strip()
    if not platform or not label:
        return False
    parts = platform.split(".", 1)
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        needle = f"{parts[0]}.{parts[1]}"
    else:
        needle = platform
    return needle.lower() in label.lower()


def choose_latest_released_affects_version(labels: list[str]) -> str | None:
    """Pick the newest Released label using platform, en-N, and date tokens."""
    cleaned = [(label or "").strip() for label in labels if (label or "").strip()]
    if not cleaned:
        return None
    return max(cleaned, key=affects_version_sort_key)


def choose_prefer_platform_affects_version(
    labels: list[str],
    platform_version: str,
) -> str | None:
    """Prefer labels that match the platform course version, else newest Released."""
    cleaned = [(label or "").strip() for label in labels if (label or "").strip()]
    if not cleaned:
        return None
    matching = [
        label for label in cleaned if _platform_version_in_label(platform_version, label)
    ]
    pool = matching if matching else cleaned
    return max(pool, key=affects_version_sort_key)


def filter_released_version_names_from_api(
    version_records: list[dict],
    course_code: str,
) -> list[str]:
    """Released, non-archived PTL version names for this course (REST API rows)."""
    if not course_code:
        return []
    code = course_code.strip().upper()
    labels: list[str] = []
    seen: set[str] = set()
    for record in version_records or []:
        name = (record.get("name") or "").strip()
        if not name or code not in name.upper():
            continue
        if not record.get("released"):
            continue
        if record.get("archived"):
            continue
        if name not in seen:
            seen.add(name)
            labels.append(name)
    return labels


def filter_released_affects_version_options(
    raw_options: list[dict],
    course_code: str,
) -> list[str]:
    """Keep Released dropdown rows for this Course Code; drop Unreleased / NEXT."""
    if not course_code:
        return []
    code = course_code.strip().upper()
    labels: list[str] = []
    seen: set[str] = set()
    for item in raw_options:
        text = (item.get("text") or "").strip()
        if not text or code not in text.upper():
            continue
        group = (item.get("group") or "").strip().lower()
        if "unreleased" in group:
            continue
        if text not in seen:
            seen.add(text)
            labels.append(text)
    return labels


def _format_options_block(options: list[str]) -> str:
    return "\n".join(f"{idx + 1}. {label}" for idx, label in enumerate(options))


def build_latest_released_prompt(course_code: str, options: list[str]) -> str:
    return f"""You choose the Affects version for a Jira Defect.

Course Code: {course_code.upper()}
These strings are the Released rows from the Jira "Affects versions" dropdown (exact labels):
{_format_options_block(options)}

Rules:
- Pick the newest / latest shipped production release among these options only.
- Labels vary by course (OCP vs RHOCP, en-N, date suffixes). Use semantic version and date cues; do not invent a label not in the list.
- Ignore any Unreleased or NEXT labels (they are not in this list).

Return JSON only:
{{"affects_version": "<exact string copied from the list>", "reason": "<short explanation>"}}
{JSON_OUTPUT_RULES}"""


def build_prefer_platform_prompt(
    course_code: str,
    platform_version: str,
    options: list[str],
) -> str:
    platform = (platform_version or "").strip()
    return f"""You choose the Affects version for a Jira Defect.

Course Code: {course_code.upper()}
Platform Course Version from the link check: {platform or "(unknown)"}
These strings are the Released rows from the Jira "Affects versions" dropdown (exact labels):
{_format_options_block(options)}

Rules:
- If one option clearly corresponds to platform version {platform or "above"}, pick that exact label.
- Otherwise pick the newest / latest shipped production release among these options.
- Do not invent a label not in the list.

Return JSON only:
{{"affects_version": "<exact string copied from the list>", "reason": "<short explanation>"}}
{JSON_OUTPUT_RULES}"""


def parse_affects_version_choice(response: str, allowed: list[str]) -> str | None:
    if not response or not allowed:
        return None
    allowed_set = set(allowed)
    text = response.strip()
    text = re.sub(r"```json\s*", "", text)
    text = re.sub(r"```\s*$", "", text).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        log.debug("Affects version LLM response was not valid JSON: %s", response[:500])
        return None
    choice = data.get("affects_version")
    if not isinstance(choice, str):
        return None
    choice = choice.strip()
    if choice in allowed_set:
        return choice
    for label in allowed:
        if label.strip() == choice:
            return label
    log.debug(
        "Affects version LLM picked %r which is not in allowed options: %s",
        choice,
        allowed,
    )
    return None


def pick_affects_version(
    released_options: list[str],
    *,
    mode: str = "latest_released",
    platform_version: str | None = None,
    ask_llm: Callable[[str], str] | None = None,
    course_code: str = "",
) -> str | None:
    """Choose a Released label deterministically; LLM is only a fallback."""
    if not released_options:
        return None
    if mode == "prefer_platform":
        chosen = choose_prefer_platform_affects_version(
            released_options, platform_version or ""
        )
    else:
        chosen = choose_latest_released_affects_version(released_options)
    if chosen:
        return chosen
    if ask_llm is None:
        return None
    return pick_affects_version_with_llm(
        ask_llm, mode, course_code, released_options, platform_version=platform_version
    )


def pick_affects_version_with_llm(
    ask_llm: Callable[[str], str],
    mode: str,
    course_code: str,
    released_options: list[str],
    *,
    platform_version: str | None = None,
) -> str | None:
    if not released_options:
        return None
    if mode == "prefer_platform":
        prompt = build_prefer_platform_prompt(
            course_code, platform_version or "", released_options
        )
    else:
        prompt = build_latest_released_prompt(course_code, released_options)
    response = ask_llm(prompt)
    if not response:
        log.debug("Empty LLM response when choosing Affects version for %s", course_code)
        return None
    return parse_affects_version_choice(response, released_options)


def standalone_ask_llm(prompt: str) -> str:
    """Run the configured LLM without starting a browser session."""
    from .snow_ai_processor import SnowAIProcessor

    return SnowAIProcessor.ask_llm_standalone(prompt)
