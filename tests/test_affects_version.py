"""Unit tests for Jira Affects version LLM selection helpers."""

import json

from lx_toolbox.core.affects_version import (
    affects_version_menu_matches_course,
    affects_version_sort_key,
    build_latest_released_prompt,
    build_prefer_platform_prompt,
    choose_latest_released_affects_version,
    choose_prefer_platform_affects_version,
    filter_released_affects_version_options,
    filter_released_version_names_from_api,
    parse_affects_version_choice,
    pick_affects_version,
    pick_affects_version_with_llm,
)

# Names aligned with GET /rest/api/3/project/PTL/versions (released RH199 rows).
RH199_RELEASED = [
    "RH199 - RH199-RHEL9.3-en-2-20250415",
    "RH199 - RHEL9.3-en-1-20240723",
    "RH199 - RHEL9.0-en-6-20230516",
    "RH199 - RHEL10.0-en-1-20250820",
    "RH199 - RHEL10.0-en-2-20251212",
    "RH199 - RHEL10.0-en-3-20260403",
    "RH199 - RHEL9.3-en-3-20260403",
]

RH124_RELEASED = [
    "RH124 - RHEL9.3-en-1-20240717",
    "RH124 - RHEL10.0-en-1-20250630",
    "RH124 - RHEL10.0-en-5-20260402",
]


class TestAffectsVersionMenuMatchesCourse:
    def test_unfiltered_first_page_is_not_ready(self):
        raw = [
            {"text": "TL112 - SRE1.x NEXT", "group": ""},
            {"text": "RH124 - RHEL9.0-en-5-20230516", "group": ""},
        ]
        assert affects_version_menu_matches_course(raw, "DO180") is False

    def test_sku_search_results_are_ready(self):
        raw = [
            {"text": "DO180 - RHOCP4.x NEXT", "group": "Unreleased"},
            {"text": "DO180 - RHOCP5.0-en-1-20261208", "group": "Released"},
        ]
        assert affects_version_menu_matches_course(raw, "do180") is True

    def test_empty_menu_is_not_ready(self):
        assert affects_version_menu_matches_course([], "DO180") is False


class TestFilterReleasedAffectsVersionOptions:
    def test_drops_unreleased_group_and_keeps_released(self):
        raw = [
            {"text": "DO288 - RHOCP4.x NEXT", "group": "Unreleased"},
            {"text": "DO288 - RHOCP4.18-en-1-20250731", "group": "Released"},
            {"text": "DO288 - OCP4.14-en-1-20240529", "group": "Released"},
            {"text": "RH124 - 9.3", "group": "Released"},
        ]
        assert filter_released_affects_version_options(raw, "DO288") == [
            "DO288 - RHOCP4.18-en-1-20250731",
            "DO288 - OCP4.14-en-1-20240529",
        ]

    def test_empty_course_code_returns_empty(self):
        assert filter_released_affects_version_options([{"text": "X", "group": ""}], "") == []


class TestDeterministicAffectsVersionChoice:
    def test_sort_key_orders_10_0_above_9_3(self):
        nine_three = "RH199 - RH199-RHEL9.3-en-2-20250415"
        ten_zero = "RH199 - RHEL10.0-en-2-20251212"
        assert affects_version_sort_key(ten_zero) > affects_version_sort_key(nine_three)

    def test_latest_picks_newest_10_0_over_9_3(self):
        assert choose_latest_released_affects_version(RH199_RELEASED) == (
            "RH199 - RHEL10.0-en-3-20260403"
        )

    def test_prefer_platform_10_0_picks_newest_10_0_not_9_3(self):
        assert choose_prefer_platform_affects_version(RH199_RELEASED, "10.0") == (
            "RH199 - RHEL10.0-en-3-20260403"
        )

    def test_prefer_platform_falls_back_to_latest_when_no_match(self):
        labels = [
            "RH199 - RH199-RHEL9.3-en-2-20250415",
            "RH199 - RHEL9.0-en-6-20230516",
        ]
        assert choose_prefer_platform_affects_version(labels, "10.0") == labels[0]

    def test_partial_visible_list_without_10_0_picks_wrong_latest(self):
        """Documents why the menu must be scrolled: only DOM-visible rows count."""
        partial = [
            "RH199 - RH199-RHEL9.3-en-2-20250415",
            "RH199 - RHEL9.3-en-1-20240723",
            "RH199 - RHEL9.0-en-6-20230516",
        ]
        assert choose_prefer_platform_affects_version(partial, "10.0") == partial[0]
        assert choose_latest_released_affects_version(partial) == partial[0]

    def test_prefer_platform_with_only_visible_dom_subset_stays_on_9_3(self):
        dom_subset = [
            "RH199 - RH199-RHEL9.3-en-2-20250415",
            "RH199 - RHEL9.3-en-1-20240723",
            "RH199 - RHEL9.0-en-6-20230516",
        ]
        assert choose_prefer_platform_affects_version(dom_subset, "10.0") == dom_subset[0]

    def test_rh124_latest_is_newest_10_0_build(self):
        assert choose_latest_released_affects_version(RH124_RELEASED) == (
            "RH124 - RHEL10.0-en-5-20260402"
        )

    def test_pick_affects_version_uses_deterministic_choice_without_llm(self):
        chosen = pick_affects_version(
            RH199_RELEASED,
            mode="prefer_platform",
            platform_version="10.0",
            ask_llm=lambda _prompt: (_ for _ in ()).throw(AssertionError("no LLM")),
            course_code="RH199",
        )
        assert chosen == "RH199 - RHEL10.0-en-3-20260403"


class TestFilterReleasedVersionNamesFromApi:
    def test_maps_rest_rows_to_dropdown_labels(self):
        records = [
            {"name": "RH199 - RHOCP4.x NEXT", "released": False, "archived": False},
            {"name": "RH199 - RHEL10.0-en-2-20251212", "released": True, "archived": False},
            {"name": "RH199 - RHEL9.3-en-1-20240723", "released": True, "archived": False},
            {"name": "RH124 - RHEL10.0-en-1-20250630", "released": True, "archived": False},
            {"name": "RH199 - retired", "released": True, "archived": True},
        ]
        assert filter_released_version_names_from_api(records, "RH199") == [
            "RH199 - RHEL10.0-en-2-20251212",
            "RH199 - RHEL9.3-en-1-20240723",
        ]


class TestParseAffectsVersionChoice:
    def test_accepts_exact_label_from_list(self):
        allowed = ["DO288 - RHOCP4.18-en-1-20250731", "DO288 - OCP4.14-en-1-20240529"]
        response = json.dumps(
            {
                "affects_version": "DO288 - RHOCP4.18-en-1-20250731",
                "reason": "newest date",
            }
        )
        assert parse_affects_version_choice(response, allowed) == allowed[0]

    def test_rejects_unknown_label(self):
        allowed = ["DO288 - RHOCP4.18-en-1-20250731"]
        response = json.dumps({"affects_version": "DO288 - made up", "reason": "nope"})
        assert parse_affects_version_choice(response, allowed) is None


class TestPickAffectsVersionWithLlm:
    def test_delegates_to_parser(self):
        allowed = ["DO288 - RHOCP4.18-en-1-20250731"]
        payload = json.dumps({"affects_version": allowed[0], "reason": "latest"})

        def fake_llm(prompt: str) -> str:
            assert "DO288" in prompt
            assert allowed[0] in prompt
            return payload

        assert (
            pick_affects_version_with_llm(
                fake_llm, "latest_released", "do288", allowed
            )
            == allowed[0]
        )

    def test_prefer_platform_mode_uses_platform_in_prompt(self):
        allowed = ["DO288 - RHOCP4.18-en-1-20250731"]
        payload = json.dumps({"affects_version": allowed[0], "reason": "match"})

        def fake_llm(prompt: str) -> str:
            assert "4.18" in prompt
            assert "prefer" not in prompt.lower() or "platform" in prompt.lower()
            return payload

        pick_affects_version_with_llm(
            fake_llm,
            "prefer_platform",
            "DO288",
            allowed,
            platform_version="4.18",
        )


class TestPromptBuilders:
    def test_latest_prompt_lists_options(self):
        opts = ["DO288 - A", "DO288 - B"]
        prompt = build_latest_released_prompt("DO288", opts)
        assert "1. DO288 - A" in prompt
        assert "newest" in prompt.lower()

    def test_prefer_platform_prompt_includes_version(self):
        prompt = build_prefer_platform_prompt("DO288", "4.18", ["DO288 - A"])
        assert "4.18" in prompt