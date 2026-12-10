"""Auto-Assign peek/commit HTTP contract (issues #32, #33)."""

import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from lx_toolbox.core.servicenow_autoassign import ServiceNowAutoAssign, TeamConfig


def _config():
    config = MagicMock()

    def get(section, key):
        return {
            ("ServiceNow", "SNOW_INSTANCE_URL"): "https://example.service-now.com",
            ("ServiceNow", "SNOW_API_USER"): "user",
            ("ServiceNow", "SNOW_API_PASSWORD"): "pass",
            ("T1", "FRONTEND_OPENSHIFT_ROUTE"): "http://t1-frontend",
            ("T1", "ASSIGNMENT_GROUP_ID"): "t1-ag",
            ("T2", "FRONTEND_OPENSHIFT_ROUTE"): "http://t2-frontend",
            ("T2", "ASSIGNMENT_GROUP_ID"): "t2-ag",
        }.get((section, key), "")

    config.get.side_effect = get
    return config


@pytest.fixture
def assigner():
    return ServiceNowAutoAssign(_config())


def _ticket(number="RHT0001"):
    return {"sys_id": "sys1", "number": number, "description": "", "short_description": ""}


def test_t2_empty_queue_does_not_call_shift_frontend(assigner):
    with patch.object(assigner, "auto_resolve_tickets_by_reporter", return_value=0), \
         patch.object(assigner, "get_unassigned_tickets", return_value=[]), \
         patch("lx_toolbox.core.servicenow_autoassign.requests.get") as mock_get, \
         patch("lx_toolbox.core.servicenow_autoassign.requests.post") as mock_post:
        assigner.run_auto_assignment("t2")
    mock_get.assert_not_called()
    mock_post.assert_not_called()


def _shift_response(name, round_robin=True):
    resp = MagicMock(spec=requests.Response)
    resp.ok = True
    resp.json.return_value = {"name": name, "on_shift": True, "round_robin": round_robin}
    return resp


def test_t2_peek_assign_commit_name(assigner):
    peek = _shift_response("Samik Sanyal")
    commit = _shift_response("Shashi Singh")
    with patch.object(assigner, "auto_resolve_tickets_by_reporter", return_value=0), \
         patch.object(assigner, "get_unassigned_tickets", return_value=[_ticket()]), \
         patch.object(assigner, "process_t2_ticket", return_value=True) as process, \
         patch("lx_toolbox.core.servicenow_autoassign.requests.get", return_value=peek) as mock_get, \
         patch("lx_toolbox.core.servicenow_autoassign.requests.post", return_value=commit) as mock_post:
        stats = assigner.run_auto_assignment("t2")
    assert stats["assigned"] == 1
    process.assert_called_once()
    assert process.call_args[0][2] == "Samik Sanyal"
    assert mock_get.call_args[0][0] == "http://t2-frontend/api/shift"
    assert "advance" not in mock_get.call_args[1].get("params", {})
    mock_post.assert_called_once()
    assert mock_post.call_args[0][0] == "http://t2-frontend/api/shift/commit"
    assert mock_post.call_args[1]["json"] == {"assigned_name": "Samik Sanyal"}


def test_t2_failed_assign_does_not_commit(assigner):
    peek = _shift_response("Samik Sanyal")
    with patch.object(assigner, "auto_resolve_tickets_by_reporter", return_value=0), \
         patch.object(assigner, "get_unassigned_tickets", return_value=[_ticket()]), \
         patch.object(assigner, "process_t2_ticket", return_value=False), \
         patch("lx_toolbox.core.servicenow_autoassign.requests.get", return_value=peek), \
         patch("lx_toolbox.core.servicenow_autoassign.requests.post") as mock_post:
        stats = assigner.run_auto_assignment("t2")
    assert stats["assigned"] == 0
    mock_post.assert_not_called()


def test_t2_in_batch_uses_commit_next_name(assigner):
    peek = _shift_response("Samik Sanyal")
    first_commit = _shift_response("Shashi Singh")
    second_commit = _shift_response("Wasim Raja")
    with patch.object(assigner, "auto_resolve_tickets_by_reporter", return_value=0), \
         patch.object(assigner, "get_unassigned_tickets", return_value=[_ticket("RHT1"), _ticket("RHT2")]), \
         patch.object(assigner, "process_t2_ticket", return_value=True) as process, \
         patch("lx_toolbox.core.servicenow_autoassign.requests.get", return_value=peek), \
         patch("lx_toolbox.core.servicenow_autoassign.requests.post", side_effect=[first_commit, second_commit]):
        assigner.run_auto_assignment("t2")
    names = [call[0][2] for call in process.call_args_list]
    assert names == ["Samik Sanyal", "Shashi Singh"]


def test_t1_empty_queue_does_not_call_shift_frontend(assigner):
    with patch.object(assigner, "get_unassigned_tickets", return_value=[]), \
         patch("lx_toolbox.core.servicenow_autoassign.requests.get") as mock_get, \
         patch("lx_toolbox.core.servicenow_autoassign.requests.post") as mock_post:
        assigner.run_auto_assignment("t1")
    mock_get.assert_not_called()
    mock_post.assert_not_called()


def test_t1_peek_assign_commit_name(assigner):
    peek = _shift_response("Abdul Patel")
    commit = _shift_response("Bhawyya Mittal")
    with patch.object(assigner, "get_unassigned_tickets", return_value=[_ticket()]), \
         patch.object(assigner, "process_t1_ticket", return_value=True) as process, \
         patch("lx_toolbox.core.servicenow_autoassign.requests.get", return_value=peek) as mock_get, \
         patch("lx_toolbox.core.servicenow_autoassign.requests.post", return_value=commit) as mock_post:
        stats = assigner.run_auto_assignment("t1")
    assert stats["assigned"] == 1
    process.assert_called_once()
    assert process.call_args[0][2] == "Abdul Patel"
    assert mock_get.call_args[0][0] == "http://t1-frontend/api/shift"
    get_urls = [call[0][0] for call in mock_get.call_args_list]
    assert all("/api/round_robin" not in url for url in get_urls)
    mock_post.assert_called_once()
    assert mock_post.call_args[0][0] == "http://t1-frontend/api/shift/commit"
    assert mock_post.call_args[1]["json"] == {"assigned_name": "Abdul Patel"}


def test_cx_commit_uses_audit_pool_group(assigner):
    from lx_toolbox.core.servicenow_autoassign import TeamConfig
    anz = TeamConfig(
        team_name="GLS CX - ANZ",
        assignment_group_id=["ag"],
        frontend_shift_manager_url="http://cx-frontend",
        frontend_group_param="anz",
    )
    audit = TeamConfig(
        team_name="GLS CX - Audit APAC",
        assignment_group_id=["ag-audit"],
        frontend_shift_manager_url="http://cx-frontend",
        frontend_group_param="audit-apac",
    )
    assigner.teams["gls-cx-apac-anz"] = anz
    peek = _shift_response("Zone Person")
    commit = _shift_response("Next Person")
    with patch.object(assigner, "get_unassigned_tickets", return_value=[_ticket()]), \
         patch.object(assigner, "process_gls_cx_ticket", return_value=("Audit Person", audit)), \
         patch("lx_toolbox.core.servicenow_autoassign.requests.get", return_value=peek), \
         patch("lx_toolbox.core.servicenow_autoassign.requests.post", return_value=commit) as mock_post:
        stats = assigner.run_auto_assignment("gls-cx-apac-anz")
    assert stats["assigned"] == 1
    assert mock_post.call_args[1]["json"] == {"assigned_name": "Audit Person"}
    assert mock_post.call_args[1]["params"] == {"group": "audit-apac"}


# ---------------------------------------------------------------------------
# Helpers for GLS CX subject-routing tests (Features 1 & 2)
# ---------------------------------------------------------------------------

def _cx_assigner():
    """Assigner with an APAC zone that has ANZ, rhls-entitlement, and tua schedule blocks."""
    sa = ServiceNowAutoAssign(_config())
    sa._gls_cx_team_zone = {}
    sa._email_alias_to_team_key = {}
    sa._schedule_only_team_keys = set()
    sa._subject_country_routing = {}

    sa.teams["gls-cx-apac-anz"] = TeamConfig(
        team_name="GLS CX - ANZ",
        assignment_group_id=["ag-anz"],
        frontend_shift_manager_url="http://cx-frontend",
        frontend_group_param="anz",
    )
    sa._gls_cx_team_zone["gls-cx-apac-anz"] = "apac"

    sa.teams["gls-cx-apac-audit-apac"] = TeamConfig(
        team_name="GLS CX - Audit APAC",
        assignment_group_id=["ag-audit"],
        frontend_shift_manager_url="http://cx-frontend",
        frontend_group_param="audit-apac",
    )
    sa._gls_cx_team_zone["gls-cx-apac-audit-apac"] = "apac"
    sa._schedule_only_team_keys.add("gls-cx-apac-audit-apac")

    sa.teams["gls-cx-apac-rhls-entitlement-apac"] = TeamConfig(
        team_name="GLS CX - RHLS Entitlement APAC",
        assignment_group_id=["ag-rhls"],
        frontend_shift_manager_url="http://cx-frontend",
        frontend_group_param="rhls-entitlement-apac",
    )
    sa._gls_cx_team_zone["gls-cx-apac-rhls-entitlement-apac"] = "apac"
    sa._schedule_only_team_keys.add("gls-cx-apac-rhls-entitlement-apac")

    sa.teams["gls-cx-apac-tua-apac"] = TeamConfig(
        team_name="GLS CX - TUA APAC",
        assignment_group_id=["ag-tua"],
        frontend_shift_manager_url="http://cx-frontend",
        frontend_group_param="tua-apac",
    )
    sa._gls_cx_team_zone["gls-cx-apac-tua-apac"] = "apac"
    sa._schedule_only_team_keys.add("gls-cx-apac-tua-apac")

    return sa


def _cx_ticket(short_desc="", email=""):
    return {
        "sys_id": "sys1",
        "number": "RHT0001",
        "description": "",
        "short_description": short_desc,
        "u_email_from_address": email,
        "contact_source": "",
    }


# ---------------------------------------------------------------------------
# Feature 1 — RHLS Course Entitlement routing
# ---------------------------------------------------------------------------

def test_rhls_entitlement_ticket_routes_to_rhls_schedule():
    sa = _cx_assigner()
    ticket = _cx_ticket("New RHLS Course Entitlement")
    with patch.object(sa, "peek_shift", return_value="Rajini Kumar") as mock_peek, \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-raj"), \
         patch.object(sa, "update_ticket", return_value=True):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams["gls-cx-apac-anz"], "Zone Person", team_key="gls-cx-apac-anz"
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Rajini Kumar"
    assert commit_config is sa.teams["gls-cx-apac-rhls-entitlement-apac"]
    mock_peek.assert_called_once_with(sa.teams["gls-cx-apac-rhls-entitlement-apac"])


def test_rhls_entitlement_with_suffix_in_subject_still_matches():
    sa = _cx_assigner()
    ticket = _cx_ticket("New RHLS Course Entitlement - DO180LS - Start Date: 10-APR-2026")
    with patch.object(sa, "peek_shift", return_value="Malini Aloysius"), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-mal"), \
         patch.object(sa, "update_ticket", return_value=True):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams["gls-cx-apac-anz"], "Zone Person", team_key="gls-cx-apac-anz"
        )
    assert result is not None
    assert result[0] == "Malini Aloysius"


def test_rhls_entitlement_skips_when_nobody_on_shift():
    sa = _cx_assigner()
    ticket = _cx_ticket("New RHLS Course Entitlement")
    with patch.object(sa, "peek_shift", return_value="None"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams["gls-cx-apac-anz"], "Zone Person", team_key="gls-cx-apac-anz"
        )
    assert result is None


def test_audit_takes_priority_over_rhls_entitlement():
    """'Audit Request received' wins when both patterns appear in subject."""
    sa = _cx_assigner()
    ticket = _cx_ticket("Audit Request received - New RHLS Course Entitlement")
    with patch.object(sa, "peek_shift", return_value="Audit Person"), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-aud"), \
         patch.object(sa, "update_ticket", return_value=True):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams["gls-cx-apac-anz"], "Zone Person", team_key="gls-cx-apac-anz"
        )
    assert result is not None
    _, commit_config = result
    assert commit_config is sa.teams["gls-cx-apac-audit-apac"]


def test_audit_takes_priority_over_tua():
    """'Audit Request received' (slot 1) wins over TUA (slot 3) when both appear."""
    sa = _cx_assigner()
    ticket = _cx_ticket("Audit Request received - Daniel Joyner mentioned you in Pending TUAs")
    with patch.object(sa, "peek_shift", return_value="Audit Person"), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-aud"), \
         patch.object(sa, "update_ticket", return_value=True):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams["gls-cx-apac-anz"], "Zone Person", team_key="gls-cx-apac-anz"
        )
    assert result is not None
    _, commit_config = result
    assert commit_config is sa.teams["gls-cx-apac-audit-apac"]


# ---------------------------------------------------------------------------
# Feature 2 — TUA routing
# ---------------------------------------------------------------------------

def test_tua_ticket_routes_to_tua_schedule():
    sa = _cx_assigner()
    ticket = _cx_ticket("Akshit Kapoor mentioned you in Pending TUAs")
    with patch.object(sa, "peek_shift", return_value="Malini Aloysius") as mock_peek, \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-mal"), \
         patch.object(sa, "update_ticket", return_value=True):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams["gls-cx-apac-anz"], "Zone Person", team_key="gls-cx-apac-anz"
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Malini Aloysius"
    assert commit_config is sa.teams["gls-cx-apac-tua-apac"]
    mock_peek.assert_called_once_with(sa.teams["gls-cx-apac-tua-apac"])


def test_tua_skips_when_nobody_on_shift():
    sa = _cx_assigner()
    ticket = _cx_ticket("Daniel Joyner mentioned you in Pending TUAs")
    with patch.object(sa, "peek_shift", return_value="None"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams["gls-cx-apac-anz"], "Zone Person", team_key="gls-cx-apac-anz"
        )
    assert result is None


def test_rhls_entitlement_takes_priority_over_tua():
    """RHLS Entitlement check (slot 2) wins over TUA (slot 3) when both match."""
    sa = _cx_assigner()
    ticket = _cx_ticket("New RHLS Course Entitlement - mentioned you in Pending TUAs")
    with patch.object(sa, "peek_shift", return_value="Rajini Kumar"), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-raj"), \
         patch.object(sa, "update_ticket", return_value=True):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams["gls-cx-apac-anz"], "Zone Person", team_key="gls-cx-apac-anz"
        )
    assert result is not None
    _, commit_config = result
    assert commit_config is sa.teams["gls-cx-apac-rhls-entitlement-apac"]


# ---------------------------------------------------------------------------
# Feature 3 — LMS country in work note
# ---------------------------------------------------------------------------

def test_lms_work_note_includes_country_when_present():
    sa = ServiceNowAutoAssign(_config())
    entries = [{"fullName": "Arnold Fields", "userName": "FIELDSA_HHMI",
                "email": "fjeldsa@hhmi.org", "firstName": "Arnold",
                "lastName": "Fields", "country": "United States"}]
    note = sa._format_lms_work_note(entries)
    assert "Country: United States" in note


def test_lms_work_note_shows_blank_country_when_field_missing():
    sa = ServiceNowAutoAssign(_config())
    entries = [{"fullName": "Arnold Fields", "userName": "FIELDSA_HHMI"}]
    note = sa._format_lms_work_note(entries)
    assert "Country:" in note


def test_lms_work_note_shows_blank_country_when_field_is_empty_string():
    sa = ServiceNowAutoAssign(_config())
    entries = [{"fullName": "Arnold Fields", "country": ""}]
    note = sa._format_lms_work_note(entries)
    assert "Country:" in note


def test_lms_work_note_country_always_last():
    sa = ServiceNowAutoAssign(_config())
    entries = [{"fullName": "Arnold Fields", "country": "Spain"}]
    note = sa._format_lms_work_note(entries)
    lines = note.splitlines()
    country_idx = next(i for i, l in enumerate(lines) if "Country" in l)
    # Country is the final field line
    assert all("Country" not in l for l in lines[country_idx + 1:])


# ---------------------------------------------------------------------------
# Feature 4 — LMS Country → Sub-region (ADR 0004)
# ---------------------------------------------------------------------------

def _emea_groups_config():
    return json.dumps({
        "zones": [{"id": "emea", "name": "EMEA"}],
        "groups": [
            {
                "id": "gls-cx-emea",
                "name": "GLS Customer Experience - EMEA",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-emea"],
            },
            {
                "id": "emea-iberia",
                "name": "Iberia",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-emea"],
                "email_aliases": ["training-es@redhat.com", "training-pt@redhat.com"],
                "countries": ["Spain", "ES", "Portugal", "PT"],
            },
            {
                "id": "emea-ukie",
                "name": "UK & IE",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-emea"],
                "email_aliases": ["training-uk@redhat.com"],
                "countries": ["Ireland", "IE", "United Kingdom", "UK", "GB"],
            },
            {
                "id": "gls-cx-namer",
                "name": "GLS Customer Experience - NAMER",
                "zone_id": "na",
                "assignment_group_ids": ["ag-namer"],
            },
            {
                "id": "audit-na",
                "name": "Audit - NA",
                "zone_id": "na",
                "assignment_group_ids": ["ag-namer"],
            },
            {
                "id": "emea-france",
                "name": "France",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-emea"],
                "email_aliases": ["training-fr@redhat.com"],
                "countries": ["France", "FR"],
            },
            {
                "id": "emea-germany",
                "name": "Germany",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-emea"],
                "email_aliases": ["training-de@redhat.com"],
                "countries": ["Germany", "DE"],
            },
            {
                "id": "emea-mena",
                "name": "MENA, SSA & Turkey",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-emea"],
                "email_aliases": ["training-mena@redhat.com"],
                "countries": ["Pakistan", "PK", "Saudi Arabia", "SA", "Egypt", "EG"],
            },
            {
                "id": "emea-it-igc",
                "name": "IT & IGC",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-emea"],
                "email_aliases": ["training-it@redhat.com", "training-emea@redhat.com"],
                "countries": ["Italy", "IT", "Malta", "MT", "San Marino", "SM", "Vatican", "VA"],
            },
            {
                "id": "turkiye",
                "name": "Türkiye GLS Support",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-turkiye"],
                "countries": ["Turkey", "Türkiye", "TR"],
            },
            {
                "id": "igc",
                "name": "IGC GLS Support",
                "zone_id": "emea",
                "assignment_group_ids": ["ag-igc"],
                "countries": ["Greece", "GR", "Cyprus", "CY", "Israel", "IL", "Palestine", "PS"],
            },
        ],
    })


def _emea_config():
    config = MagicMock()
    groups = _emea_groups_config()

    def get(section, key):
        return {
            ("ServiceNow", "SNOW_INSTANCE_URL"): "https://example.service-now.com",
            ("ServiceNow", "SNOW_API_USER"): "user",
            ("ServiceNow", "SNOW_API_PASSWORD"): "pass",
            ("SNOW", "GROUPS_CONFIG"): groups,
            ("FRONTEND", "OPENSHIFT_ROUTE"): "http://cx-frontend",
        }.get((section, key), "")

    config.get.side_effect = get
    return config


def _emea_assigner():
    return ServiceNowAutoAssign(_emea_config())


EMEA_MIXED = "gls-cx-emea-gls-cx-emea"


def test_lms_country_spain_dispatches_iberia_on_shift_pool():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.es")
    with patch.object(sa, "peek_shift", return_value="Miguel Sans Catchot") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"fullName": "Ana Garcia", "country": "ES"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-miguel"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Miguel Sans Catchot"
    assert commit_config is sa.teams["gls-cx-emea-emea-iberia"]
    mock_peek.assert_called_once_with(sa.teams["gls-cx-emea-emea-iberia"])


def test_redhat_sender_skips_lms_country():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="msanscat@redhat.com")
    with patch.object(sa, "peek_shift", return_value="Miguel Sans Catchot") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "ES"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-daniel"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Daniel Sherlock"
    assert commit_config is sa.teams[EMEA_MIXED]
    mock_peek.assert_not_called()


def test_email_alias_wins_over_lms_country():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.es")
    ticket["description"] = "Received from: training-fr@redhat.com"
    with patch.object(sa, "peek_shift", return_value="Serge Alladaye") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "ES"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-serge"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Serge Alladaye"
    assert commit_config is sa.teams["gls-cx-emea-emea-france"]
    mock_peek.assert_called_once_with(sa.teams["gls-cx-emea-emea-france"])


def test_lms_country_skips_when_subregion_off_shift():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.es")
    with patch.object(sa, "peek_shift", return_value="None"), \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "ES"}]), \
         patch.object(sa, "lookup_user_sys_id") as lookup_user, \
         patch.object(sa, "update_ticket") as update:
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is None
    lookup_user.assert_not_called()
    update.assert_not_called()


def test_lms_country_moves_turkey_without_assigning():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.tr")
    with patch.object(sa, "lookup_user_details", return_value=[{"country": "TR"}]), \
         patch.object(sa, "lookup_user_sys_id") as lookup_user, \
         patch.object(sa, "update_ticket", return_value=True) as update, \
         patch.object(sa, "peek_shift") as peek:
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is None
    update.assert_called_once_with("sys1", {"assignment_group": "ag-turkiye"})
    lookup_user.assert_not_called()
    peek.assert_not_called()


def test_lms_country_uses_first_lms_record_only():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.com")
    with patch.object(sa, "peek_shift", return_value="Agathe Sabih") as mock_peek, \
         patch.object(sa, "lookup_user_details",
                      return_value=[{"country": "DE"}, {"country": "ES"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-agathe"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Agathe Sabih"
    assert commit_config is sa.teams["gls-cx-emea-emea-germany"]
    mock_peek.assert_called_once_with(sa.teams["gls-cx-emea-emea-germany"])


def test_unmapped_lms_country_stays_on_mixed_pool():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.com")
    with patch.object(sa, "peek_shift") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "US"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-daniel"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Daniel Sherlock"
    assert commit_config is sa.teams[EMEA_MIXED]
    mock_peek.assert_not_called()


def test_turkiye_worker_does_not_country_reroute():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.es")
    turkiye = "gls-cx-emea-turkiye"
    with patch.object(sa, "peek_shift") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "ES"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-rana"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[turkiye], "Rana Salman", team_key=turkiye
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Rana Salman"
    assert commit_config is sa.teams[turkiye]
    mock_peek.assert_not_called()


def test_lms_country_still_runs_when_mixed_pool_empty():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.es")
    iberia = sa.teams["gls-cx-emea-emea-iberia"]

    def peek(cfg):
        if cfg is iberia:
            return "Miguel Sans Catchot"
        return "None"

    with patch.object(sa, "get_unassigned_tickets", return_value=[ticket]), \
         patch.object(sa, "peek_shift", side_effect=peek), \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "ES"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-miguel"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch.object(sa, "commit_shift", return_value="Miguel Sans Catchot") as commit, \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        stats = sa.run_auto_assignment(EMEA_MIXED)
    assert stats["assigned"] == 1
    assert commit.call_args[0][0] is iberia


def test_moved_ticket_does_not_commit_round_robin():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.tr")
    with patch.object(sa, "get_unassigned_tickets", return_value=[ticket]), \
         patch.object(sa, "peek_shift", return_value="Daniel Sherlock"), \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "TR"}]), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch.object(sa, "commit_shift") as commit, \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        stats = sa.run_auto_assignment(EMEA_MIXED)
    assert stats["assigned"] == 0
    assert stats["skipped"] == 1
    commit.assert_not_called()


def test_lms_country_turkiye_diacritic_maps_to_turkiye_group():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.tr")
    with patch.object(sa, "lookup_user_details", return_value=[{"country": "Türkiye"}]), \
         patch.object(sa, "update_ticket", return_value=True) as update, \
         patch.object(sa, "peek_shift"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is None
    update.assert_called_once_with("sys1", {"assignment_group": "ag-turkiye"})


def test_lms_country_pakistan_dispatches_mena_on_shift_pool():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.pk")
    with patch.object(sa, "peek_shift", return_value="Rana Salman") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "PK"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-rana"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Rana Salman"
    assert commit_config is sa.teams["gls-cx-emea-emea-mena"]
    mock_peek.assert_called_once_with(sa.teams["gls-cx-emea-emea-mena"])


def test_lms_country_italy_stays_on_it_igc_pool():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.it")
    with patch.object(sa, "peek_shift", return_value="Miguel Sans Catchot") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "Italy"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-miguel"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Miguel Sans Catchot"
    assert commit_config is sa.teams["gls-cx-emea-emea-it-igc"]
    mock_peek.assert_called_once_with(sa.teams["gls-cx-emea-emea-it-igc"])


def test_lms_country_greece_moves_to_igc_assignment_group():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.gr")
    with patch.object(sa, "lookup_user_details", return_value=[{"country": "Greece"}]), \
         patch.object(sa, "update_ticket", return_value=True) as update, \
         patch.object(sa, "peek_shift"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is None
    update.assert_called_once_with("sys1", {"assignment_group": "ag-igc"})


NAMER = "gls-cx-na-gls-cx-namer"


def test_namer_does_not_move_ireland_ticket_to_emea():
    """NAMER shares a sys_id with Audit-NA; that must not make it a mixed Country queue.

    RHT0035391: LMS Country IE was moved NAMER → EMEA because NAMER was
    wrongly treated as a mixed Assignment Group.
    """
    sa = _emea_assigner()
    ticket = _cx_ticket(email="chaariadam@hotmail.com")
    with patch.object(sa, "peek_shift") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "IE"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-namer"), \
         patch.object(sa, "update_ticket", return_value=True) as update, \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[NAMER], "Namer Person", team_key=NAMER
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Namer Person"
    assert commit_config is sa.teams[NAMER]
    mock_peek.assert_not_called()
    for call in update.call_args_list:
        assert call[0][1].get("assignment_group") != "ag-emea"


def test_lms_country_ireland_dispatches_ukie_on_shift_pool():
    sa = _emea_assigner()
    ticket = _cx_ticket(email="learner@example.ie")
    with patch.object(sa, "peek_shift", return_value="Adnan Mustajbasic") as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "IE"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-adnan"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[EMEA_MIXED], "Daniel Sherlock", team_key=EMEA_MIXED
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Adnan Mustajbasic"
    assert commit_config is sa.teams["gls-cx-emea-emea-ukie"]
    mock_peek.assert_called_once_with(sa.teams["gls-cx-emea-emea-ukie"])


# ---------------------------------------------------------------------------
# Feature 5 — Offering Request Subject Country routing (ADR 0005 / issue #36)
# ---------------------------------------------------------------------------

BLR_AG = "ag-blr"
BLR = "gls-cx-apac-gls-cx-int-apac-blr"
OFFERING_JAPAN = "gls-cx-apac-offering-japan"
OFFERING_GC = "gls-cx-apac-offering-greater-china"
OFFERING_KOREA = "gls-cx-apac-offering-korea"


def _blr_groups_config():
    return json.dumps({
        "zones": [{"id": "apac", "name": "APAC"}],
        "groups": [
            {
                "id": "gls-cx-int-apac-blr",
                "name": "GLS CX Internal - APAC Bangalore",
                "zone_id": "apac",
                "assignment_group_ids": [BLR_AG],
                "subject_country_routing": {
                    "match_phrase": "offering creation request",
                    "routes": [
                        {
                            "countries": ["japan", "jp", "jpn"],
                            "schedule_group": "offering-japan",
                        },
                        {
                            "countries": [
                                "hong kong", "hk", "hongkong", "taiwan", "tw",
                                "china", "cn", "mainland china", "prc",
                            ],
                            "schedule_group": "offering-greater-china",
                        },
                        {
                            "countries": ["korea", "kr", "south korea", "republic of korea"],
                            "schedule_group": "offering-korea",
                        },
                    ],
                },
            },
            {
                "id": "offering-japan",
                "name": "Offering - Japan",
                "zone_id": "apac",
                "assignment_group_ids": [BLR_AG],
            },
            {
                "id": "offering-greater-china",
                "name": "Offering - Greater China",
                "zone_id": "apac",
                "assignment_group_ids": [BLR_AG],
            },
            {
                "id": "offering-korea",
                "name": "Offering - Korea",
                "zone_id": "apac",
                "assignment_group_ids": [BLR_AG],
            },
            {
                "id": "japan",
                "name": "Japan GLS Support",
                "zone_id": "apac",
                "assignment_group_ids": ["ag-japan"],
                "email_aliases": ["training-jp@redhat.com"],
            },
            {
                "id": "tua-apac",
                "name": "TUA - APAC",
                "zone_id": "apac",
                "assignment_group_ids": [BLR_AG],
            },
            {
                "id": "blr-lms-dummy",
                "name": "BLR LMS Dummy",
                "zone_id": "apac",
                "assignment_group_ids": [BLR_AG],
                "email_aliases": ["training-dummy@redhat.com"],
                "countries": ["Spain", "ES"],
            },
        ],
    })


def _blr_config():
    config = MagicMock()
    groups = _blr_groups_config()

    def get(section, key):
        return {
            ("ServiceNow", "SNOW_INSTANCE_URL"): "https://example.service-now.com",
            ("ServiceNow", "SNOW_API_USER"): "user",
            ("ServiceNow", "SNOW_API_PASSWORD"): "pass",
            ("SNOW", "GROUPS_CONFIG"): groups,
            ("FRONTEND", "OPENSHIFT_ROUTE"): "http://cx-frontend",
        }.get((section, key), "")

    config.get.side_effect = get
    return config


def _blr_assigner():
    return ServiceNowAutoAssign(_blr_config())


def test_offering_schedule_blocks_are_schedule_only():
    sa = _blr_assigner()
    for key in (OFFERING_JAPAN, OFFERING_GC, OFFERING_KOREA):
        assert key in sa._schedule_only_team_keys
    resolved = sa._resolve_team_keys("gls-cx-apac")
    assert BLR in resolved
    assert OFFERING_JAPAN not in resolved
    assert OFFERING_GC not in resolved
    assert OFFERING_KOREA not in resolved


def test_offering_request_canonical_japan_routes_to_japan_specialist():
    sa = _blr_assigner()
    ticket = _cx_ticket("Subject Line Offering Creation Request: Japan")
    japan_block = sa.teams[OFFERING_JAPAN]

    def peek(cfg):
        if cfg is japan_block:
            return "Sayuri Tanioka"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek) as mock_peek, \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-sayuri"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Sayuri Tanioka"
    assert commit_config is None
    mock_peek.assert_called_once_with(japan_block)


def test_offering_request_cn_prefix_routes_to_greater_china():
    sa = _blr_assigner()
    ticket = _cx_ticket("CN Offering Creation Request Sheet")
    gc_block = sa.teams[OFFERING_GC]

    def peek(cfg):
        if cfg is gc_block:
            return "Lingling Yang"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-lingling"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Lingling Yang"
    assert commit_config is None


def test_offering_request_taiwan_routes_to_greater_china():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request: Taiwan")
    gc_block = sa.teams[OFFERING_GC]

    def peek(cfg):
        if cfg is gc_block:
            return "Lingling Yang"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-lingling"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assert result[0] == "Lingling Yang"
    assert result[1] is None


def test_offering_request_korea_routes_to_korea_specialist():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request: Korea")
    korea_block = sa.teams[OFFERING_KOREA]

    def peek(cfg):
        if cfg is korea_block:
            return "Jennifer Jin"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-jennifer"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assert result[0] == "Jennifer Jin"
    assert result[1] is None


def test_offering_request_country_code_inside_word_does_not_match():
    sa = _blr_assigner()
    for short_desc in (
        "Offering Creation Request: Japanese",
        "SCN Offering Creation Request Sheet",
    ):
        ticket = _cx_ticket(short_desc)
        with patch.object(sa, "peek_shift") as mock_peek, \
             patch.object(sa, "lookup_user_sys_id", return_value="sys-blr"), \
             patch.object(sa, "update_ticket", return_value=True), \
             patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
            result = sa.process_gls_cx_ticket(
                ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
            )
        assert result is not None, short_desc
        assignee_name, commit_config = result
        assert assignee_name == "Bangalore Person", short_desc
        assert commit_config is sa.teams[BLR], short_desc
        mock_peek.assert_not_called()


def test_offering_request_off_shift_stays_unassigned_no_pool_fallback():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request: Taiwan")
    gc_block = sa.teams[OFFERING_GC]

    def peek(cfg):
        if cfg is gc_block:
            return "None"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek) as mock_peek, \
         patch.object(sa, "lookup_user_sys_id") as lookup_user, \
         patch.object(sa, "update_ticket") as update:
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is None
    lookup_user.assert_not_called()
    update.assert_not_called()
    mock_peek.assert_called_once_with(gc_block)


def test_offering_request_unmapped_country_falls_through_to_bangalore_pool():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request: India")
    with patch.object(sa, "peek_shift") as mock_peek, \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-blr"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "Bangalore Person"
    assert commit_config is sa.teams[BLR]
    mock_peek.assert_not_called()


def test_offering_request_without_country_falls_through_to_bangalore_pool():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request")
    with patch.object(sa, "peek_shift") as mock_peek, \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-blr"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assert result[0] == "Bangalore Person"
    assert result[1] is sa.teams[BLR]
    mock_peek.assert_not_called()


def test_offering_request_posts_ack_routing_work_note_skips_lms_note():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request: Taiwan", email="learner@example.com")
    gc_block = sa.teams[OFFERING_GC]

    def peek(cfg):
        if cfg is gc_block:
            return "Lingling Yang"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-lingling"), \
         patch.object(sa, "lookup_user_details",
                      return_value=[{"fullName": "Ada Learner", "country": "TW"}]), \
         patch.object(sa, "update_ticket", return_value=True) as update, \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assert result[0] == "Lingling Yang"
    assert len(update.call_args_list) == 2
    ack_updates = update.call_args_list[0][0][1]
    assert "Thanks for contacting Red Hat Customer Experience team." in ack_updates["comments"]
    assert ack_updates.get("assignment_group") == BLR_AG
    assert "state" not in ack_updates
    work_note = ack_updates["work_notes"]
    assert work_note == (
        "Routed to Lingling Yang — Offering Request, Subject Country: Taiwan"
    )
    assert "[LMS Lookup Results]" not in work_note
    assign_updates = update.call_args_list[1][0][1]
    assert assign_updates == {"assigned_to": "sys-lingling"}


def test_tua_takes_priority_over_offering_request():
    sa = _blr_assigner()
    ticket = _cx_ticket(
        "Akshit Kapoor mentioned you in Pending TUAs - Offering Creation Request: Japan"
    )
    tua_block = sa.teams["gls-cx-apac-tua-apac"]
    japan_block = sa.teams[OFFERING_JAPAN]

    def peek(cfg):
        if cfg is tua_block:
            return "TUA Person"
        if cfg is japan_block:
            return "Sayuri Tanioka"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek) as mock_peek, \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-tua"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assignee_name, commit_config = result
    assert assignee_name == "TUA Person"
    assert commit_config is tua_block
    peeked = [call[0][0] for call in mock_peek.call_args_list]
    assert tua_block in peeked
    assert japan_block not in peeked


def test_offering_request_does_not_run_email_alias_after_match():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request: Japan")
    ticket["description"] = "Received from: training-jp@redhat.com"
    japan_block = sa.teams[OFFERING_JAPAN]
    japan_alias = sa.teams["gls-cx-apac-japan"]

    def peek(cfg):
        if cfg is japan_block:
            return "Sayuri Tanioka"
        if cfg is japan_alias:
            return "Japan Alias Person"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek) as mock_peek, \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-sayuri"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assert result[0] == "Sayuri Tanioka"
    assert result[1] is None
    peeked = [call[0][0] for call in mock_peek.call_args_list]
    assert japan_block in peeked
    assert japan_alias not in peeked


def test_offering_request_does_not_run_lms_country_after_match():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request: Taiwan", email="learner@example.es")
    gc_block = sa.teams[OFFERING_GC]
    lms_dummy = sa.teams["gls-cx-apac-blr-lms-dummy"]

    def peek(cfg):
        if cfg is gc_block:
            return "Lingling Yang"
        if cfg is lms_dummy:
            return "LMS Dummy Person"
        return "Bangalore Person"

    with patch.object(sa, "peek_shift", side_effect=peek) as mock_peek, \
         patch.object(sa, "lookup_user_details", return_value=[{"country": "ES"}]), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-lingling"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        result = sa.process_gls_cx_ticket(
            ticket, sa.teams[BLR], "Bangalore Person", team_key=BLR
        )
    assert result is not None
    assert result[0] == "Lingling Yang"
    assert result[1] is None
    peeked = [call[0][0] for call in mock_peek.call_args_list]
    assert gc_block in peeked
    assert lms_dummy not in peeked


def test_offering_request_empty_bangalore_pool_still_assigns_via_own_block():
    sa = _blr_assigner()
    ticket = _cx_ticket("Offering Creation Request: Taiwan")
    gc_block = sa.teams[OFFERING_GC]

    def peek(cfg):
        if cfg is gc_block:
            return "Lingling Yang"
        return "None"

    with patch.object(sa, "get_unassigned_tickets", return_value=[ticket]), \
         patch.object(sa, "peek_shift", side_effect=peek), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-lingling"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch.object(sa, "commit_shift") as commit, \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        stats = sa.run_auto_assignment(BLR)
    assert stats["assigned"] == 1
    commit.assert_not_called()


def test_offering_request_on_shift_does_not_commit_round_robin():
    sa = _blr_assigner()
    ticket = _cx_ticket("Subject Line Offering Creation Request: Japan")
    japan_block = sa.teams[OFFERING_JAPAN]

    def peek(cfg):
        if cfg is japan_block:
            return "Sayuri Tanioka"
        return "Bangalore Person"

    with patch.object(sa, "get_unassigned_tickets", return_value=[ticket]), \
         patch.object(sa, "peek_shift", side_effect=peek), \
         patch.object(sa, "lookup_user_sys_id", return_value="sys-sayuri"), \
         patch.object(sa, "update_ticket", return_value=True), \
         patch.object(sa, "commit_shift") as commit, \
         patch("lx_toolbox.core.servicenow_autoassign.time.sleep"):
        stats = sa.run_auto_assignment(BLR)
    assert stats["assigned"] == 1
    commit.assert_not_called()
