"""ServiceNow Course Content Feedback Issue allowlist and normalization.

Feedback Issue is the Issue dropdown on Course Content Feedback — reporting
taxonomy, not Issue Section (the Guide page the Learner is complaining about).
"""

from __future__ import annotations

import logging

_log = logging.getLogger(__name__)

FEEDBACK_ISSUE_DEFAULT = "Other_ccrses"
FEEDBACK_ISSUE_SELECT_ID = "x_redha_rht_task.issue"
FEEDBACK_ISSUE_G_FORM_FIELD = "issue"

# Exact <option value="..."> strings on the Course Content Issue dropdown.
FEEDBACK_ISSUE_VALUES: tuple[str, ...] = (
    "Course not found_ccrses",
    "Server error_ccrses",
    "Unable to access Coursebook Index/ToC_ccrses",
    "Unable to access Coursebook pages_ccrses",
    "Unable to download VC course ebook_ccrses",
    "Coursebook version issues_ccrses",
    "Coursebook translation issues_ccrses",
    "Coursebook content changed_ccrses",
    "Quiz function issue_ccrses",
    "Image missing/incorrect_ccrses",
    "Video translation issues_ccrses",
    "Video missing/incorrect_ccrses",
    "Video incomplete_ccrses",
    "Video access issues_ccrses",
    "Video performance issues_ccrses",
    "Video Classroom Issues_ccrses",
    "Lab script not working_ccrses",
    "Lab script does not result as expected_ccrses",
    "Lab does not result as expected_ccrses",
    "Lab steps incorrect_ccrses",
    "Lab solutions are incorrect_ccrses",
    FEEDBACK_ISSUE_DEFAULT,
)

_FEEDBACK_ISSUE_VALUE_SET = frozenset(FEEDBACK_ISSUE_VALUES)

_LABEL_BY_VALUE = {v: v.removesuffix("_ccrses") for v in FEEDBACK_ISSUE_VALUES}

_REPLACEABLE = frozenset({
    "",
    "-- none --",
    "none",
    "other",
    "other_ccrses",
})


def feedback_issue_display_label(option_value: str) -> str:
    """Human-readable label for work notes."""
    raw = (option_value or "").strip()
    if not raw:
        return "-- None --"
    return _LABEL_BY_VALUE.get(raw, raw.removesuffix("_ccrses"))


def normalize_feedback_issue(raw: str | None) -> str:
    """Map LLM output to an allowed option value; fall back to Other_ccrses."""
    if not raw or not str(raw).strip():
        return FEEDBACK_ISSUE_DEFAULT
    candidate = str(raw).strip()
    if candidate in _FEEDBACK_ISSUE_VALUE_SET:
        return candidate
    suffixed = f"{candidate}_ccrses" if not candidate.endswith("_ccrses") else candidate
    if suffixed in _FEEDBACK_ISSUE_VALUE_SET:
        return suffixed
    lowered = candidate.lower()
    for value in FEEDBACK_ISSUE_VALUES:
        if _LABEL_BY_VALUE[value].lower() == lowered:
            return value
    _log.warning("Feedback Issue %r not in allowlist; using %s", candidate, FEEDBACK_ISSUE_DEFAULT)
    return FEEDBACK_ISSUE_DEFAULT


def feedback_issue_is_video(option_value: str | None) -> bool:
    """True when the ServiceNow Issue value is video-related."""
    raw = (option_value or "").strip().lower()
    return bool(raw) and raw.startswith("video")


def feedback_issue_is_replaceable(current_value: str | None, current_text: str | None = None) -> bool:
    """Whether automation may change the Issue dropdown (human-specific values are left alone)."""
    raw = current_value if (current_value is not None and str(current_value).strip()) else current_text
    if raw is None:
        return True
    return str(raw).strip().lower() in _REPLACEABLE


def applies_feedback_issue(classification: dict | None) -> bool:
    """True for content / environment / video Feedback. Suggestion and SSH Lab Access skip."""
    c = classification or {}
    if c.get("is_ssh_lab_access_ticket") or c.get("is_suggestion_ticket"):
        return False
    return bool(
        c.get("is_content_issue_ticket")
        or c.get("is_environment_issue_ticket")
        or c.get("is_video_issue_ticket")
    )


def format_feedback_issue_work_note(
    chosen_value: str,
    *,
    current_value: str = "",
    overwritten: bool,
    write_failed: bool = False,
) -> str:
    """One work-note line for the operator. Does not include a trailing newline."""
    chosen_label = feedback_issue_display_label(chosen_value)
    if write_failed:
        return f"Feedback Issue (LLM): {chosen_label} (dropdown update failed)"
    if overwritten:
        return f"Feedback Issue: {chosen_label}"
    current_label = feedback_issue_display_label(current_value)
    return f"Feedback Issue (LLM): {chosen_label} (left unchanged: {current_label})"


def feedback_issue_llm_instruction(*, focus: str) -> str:
    """Prompt block for analysis LLMs. focus: content | environment | video."""
    options_block = "\n".join(f'- "{v}"' for v in FEEDBACK_ISSUE_VALUES)
    focus_hints = {
        "content": (
            "Prefer Coursebook / Quiz / Image labels for guide and course-page problems; "
            "use Lab steps incorrect or Lab solutions are incorrect for wrong instructions in the guide; "
            "use Course not found or Coursebook access labels only when the Learner cannot reach course material."
        ),
        "environment": (
            "Prefer Lab script not working when start/grade/finish scripts fail; "
            "Lab script does not result as expected vs Lab does not result as expected depending on whether the script or manual steps diverge; "
            "Server error for generic platform or 500-style failures in the lab UI."
        ),
        "video": (
            "Map to Video missing/incorrect, Video incomplete, Video access issues, Video performance issues, "
            "Video translation issues, or Video Classroom Issues as appropriate; "
            "videos not yet produced may be Video access issues or Other_ccrses if unclear."
        ),
    }.get(focus, "")
    return f"""
Also set feedback_issue to exactly one option value from this list (copy the value string including the _ccrses suffix):
{options_block}

{focus_hints}
Use {FEEDBACK_ISSUE_DEFAULT!r} only when no other label fits. This is Feedback Issue (ServiceNow Issue dropdown), not Issue Section.
"""
