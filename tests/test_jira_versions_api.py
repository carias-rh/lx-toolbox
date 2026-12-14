"""Tests for Jira project version REST fetch."""

from unittest.mock import MagicMock, patch

import pytest

from lx_toolbox.core.affects_version import (
    choose_prefer_platform_affects_version,
    filter_released_version_names_from_api,
)
from lx_toolbox.core.jira_handler import JiraHandler
from lx_toolbox.core.jira_versions_api import clear_project_versions_cache


class TestJiraHandlerUsesVersionsApi:
    def setup_method(self):
        clear_project_versions_cache()

    def test_collect_prefers_api_over_dom_menu(self):
        handler = JiraHandler.__new__(JiraHandler)
        handler.driver = MagicMock()
        handler._ptl_versions_api = [
            {"name": "RH199 - RHEL10.0-en-2-20251212", "released": True, "archived": False},
            {"name": "RH199 - RH199-RHEL9.3-en-2-20250415", "released": True, "archived": False},
        ]
        labels = handler.collect_released_affects_version_options("RH199")
        assert "RH199 - RHEL10.0-en-2-20251212" in labels
        handler.driver.execute_script.assert_not_called()

    def test_api_filter_then_prefer_platform_10_0(self):
        records = [
            {"name": "RH199 - RH199-RHEL9.3-en-2-20250415", "released": True, "archived": False},
            {"name": "RH199 - RHEL10.0-en-2-20251212", "released": True, "archived": False},
        ]
        labels = filter_released_version_names_from_api(records, "RH199")
        assert choose_prefer_platform_affects_version(labels, "10.0") == (
            "RH199 - RHEL10.0-en-2-20251212"
        )

    @patch("lx_toolbox.core.jira_handler.fetch_project_versions")
    def test_fetch_populates_cache_on_first_call(self, fetch_mock):
        fetch_mock.return_value = [
            {"name": "DO180 - RHOCP5.0-en-1-20261208", "released": True, "archived": False},
        ]
        handler = JiraHandler.__new__(JiraHandler)
        handler._ptl_versions_api = None
        labels = handler._released_affects_versions_from_api("DO180")
        assert labels == ["DO180 - RHOCP5.0-en-1-20261208"]
        fetch_mock.assert_called_once_with("PTL")
        handler._released_affects_versions_from_api("DO180")
        fetch_mock.assert_called_once()