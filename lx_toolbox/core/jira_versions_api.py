"""Fetch Jira project versions via REST (Atlassian Cloud)."""

from __future__ import annotations

import logging
import os
from typing import Any

import requests

log = logging.getLogger(__name__)

_PTL_VERSIONS_CACHE: list[dict[str, Any]] | None = None


def jira_cloud_session() -> tuple[str, requests.Session] | None:
    """Return (base_url, session) when Cloud email+token env vars are set."""
    base_url = (os.getenv("JIRA_URL") or "").rstrip("/")
    email = os.getenv("JIRA_EMAIL")
    token = os.getenv("JIRA_API_TOKEN")
    if not base_url or not email or not token:
        return None
    session = requests.Session()
    session.auth = (email, token)
    session.headers["Accept"] = "application/json"
    return base_url, session


def fetch_project_versions(
    project_key: str = "PTL",
    *,
    use_cache: bool = True,
    timeout: int = 60,
) -> list[dict[str, Any]]:
    """Return all version records for a Jira project (name, released, archived, …)."""
    global _PTL_VERSIONS_CACHE
    if use_cache and project_key.upper() == "PTL" and _PTL_VERSIONS_CACHE is not None:
        return _PTL_VERSIONS_CACHE

    auth = jira_cloud_session()
    if auth is None:
        raise RuntimeError("JIRA_URL, JIRA_EMAIL, and JIRA_API_TOKEN must be set for the versions API")
    base_url, session = auth
    url = f"{base_url}/rest/api/3/project/{project_key}/versions"
    resp = session.get(url, params={"maxResults": 0}, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        raise RuntimeError(f"Unexpected versions API payload: {type(data).__name__}")
    if use_cache and project_key.upper() == "PTL":
        _PTL_VERSIONS_CACHE = data
    log.debug("Fetched %d version(s) for project %s via REST API", len(data), project_key)
    return data


def clear_project_versions_cache() -> None:
    """Drop cached PTL versions (for tests)."""
    global _PTL_VERSIONS_CACHE
    _PTL_VERSIONS_CACHE = None