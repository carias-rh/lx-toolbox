"""Unit tests for Feedback Issue allowlist, overwrite, and work-note helpers."""

from lx_toolbox.core.feedback_issue import (
    FEEDBACK_ISSUE_DEFAULT,
    applies_feedback_issue,
    feedback_issue_display_label,
    feedback_issue_is_replaceable,
    format_feedback_issue_work_note,
    normalize_feedback_issue,
)


class TestNormalizeFeedbackIssue:
    def test_exact_option_value(self):
        assert normalize_feedback_issue("Quiz function issue_ccrses") == "Quiz function issue_ccrses"

    def test_label_without_suffix(self):
        assert normalize_feedback_issue("Quiz function issue") == "Quiz function issue_ccrses"

    def test_other_without_suffix_becomes_canonical(self):
        assert normalize_feedback_issue("Other") == FEEDBACK_ISSUE_DEFAULT

    def test_empty_falls_back_to_other(self):
        assert normalize_feedback_issue("") == FEEDBACK_ISSUE_DEFAULT
        assert normalize_feedback_issue(None) == FEEDBACK_ISSUE_DEFAULT

    def test_unknown_falls_back_to_other(self):
        assert normalize_feedback_issue("not a real label") == FEEDBACK_ISSUE_DEFAULT

    def test_lab_script_label(self):
        assert (
            normalize_feedback_issue("Lab script does not result as expected")
            == "Lab script does not result as expected_ccrses"
        )


class TestFeedbackIssueIsReplaceable:
    def test_empty_and_none(self):
        assert feedback_issue_is_replaceable("")
        assert feedback_issue_is_replaceable(None)
        assert feedback_issue_is_replaceable("-- None --")

    def test_other_variants(self):
        assert feedback_issue_is_replaceable("Other")
        assert feedback_issue_is_replaceable("Other_ccrses")
        assert feedback_issue_is_replaceable("other_ccrses")

    def test_specific_value_is_kept(self):
        assert not feedback_issue_is_replaceable("Lab steps incorrect_ccrses")
        assert not feedback_issue_is_replaceable("Quiz function issue_ccrses")

    def test_value_wins_over_display_text(self):
        assert not feedback_issue_is_replaceable(
            "Lab steps incorrect_ccrses", current_text="Other"
        )


class TestFeedbackIssueIsVideo:
    def test_video_values(self):
        from lx_toolbox.core.feedback_issue import feedback_issue_is_video

        assert feedback_issue_is_video("Video missing/incorrect_ccrses")
        assert feedback_issue_is_video("Video translation issues_ccrses")

    def test_non_video(self):
        from lx_toolbox.core.feedback_issue import feedback_issue_is_video

        assert not feedback_issue_is_video("Quiz function issue_ccrses")
        assert not feedback_issue_is_video("")
        assert not feedback_issue_is_video(None)


class TestAppliesFeedbackIssue:
    def test_content(self):
        assert applies_feedback_issue({"is_content_issue_ticket": True})

    def test_environment(self):
        assert applies_feedback_issue({"is_environment_issue_ticket": True})

    def test_video(self):
        assert applies_feedback_issue({"is_video_issue_ticket": True})

    def test_suggestion_skips(self):
        assert not applies_feedback_issue({
            "is_suggestion_ticket": True,
            "is_content_issue_ticket": False,
        })

    def test_ssh_skips_even_if_other_flags_were_set(self):
        assert not applies_feedback_issue({
            "is_ssh_lab_access_ticket": True,
            "is_environment_issue_ticket": True,
        })

    def test_empty_classification_skips(self):
        assert not applies_feedback_issue({})
        assert not applies_feedback_issue(None)


class TestFormatFeedbackIssueWorkNote:
    def test_overwritten(self):
        assert (
            format_feedback_issue_work_note(
                "Quiz function issue_ccrses", overwritten=True
            )
            == "Feedback Issue: Quiz function issue"
        )

    def test_left_unchanged(self):
        note = format_feedback_issue_work_note(
            "Quiz function issue_ccrses",
            current_value="Lab steps incorrect_ccrses",
            overwritten=False,
        )
        assert note == (
            "Feedback Issue (LLM): Quiz function issue "
            "(left unchanged: Lab steps incorrect)"
        )

    def test_write_failed(self):
        note = format_feedback_issue_work_note(
            "Quiz function issue_ccrses", overwritten=True, write_failed=True
        )
        assert "dropdown update failed" in note

    def test_display_label_strips_suffix(self):
        assert feedback_issue_display_label("Other_ccrses") == "Other"
        assert feedback_issue_display_label("") == "-- None --"
