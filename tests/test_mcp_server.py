from pathlib import Path

import pytest
from test_secure_knowledge import make_service

import secure_knowledge.mcp_server as mcp_server
from secure_knowledge.models import Identity


def test_mcp_server_imports_with_pinned_dependencies() -> None:
    assert callable(mcp_server.search_knowledge)
    assert callable(mcp_server.get_document_section)
    assert callable(mcp_server.list_sources)


def test_mcp_search_refuses_like_ask_and_respects_team(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path)
    team = {"value": "general"}
    monkeypatch.setattr(mcp_server, "get_service", lambda: service)
    monkeypatch.setattr(
        mcp_server, "resolve_api_key", lambda _key: Identity(team=team["value"])
    )

    refused = mcp_server.search_knowledge("What is the company's policy on pets?")
    assert refused == {"outcome": "not_found", "message": "Not found", "results": []}

    found = mcp_server.search_knowledge("What are the office hours?")
    assert found["outcome"] == "found"

    hr_query = "How many days of annual leave do employees get?"
    team["value"] = "hr"
    assert mcp_server.search_knowledge(hr_query)["outcome"] == "found"
    team["value"] = "general"
    general_hr = mcp_server.search_knowledge(hr_query)
    assert all(hit["document_id"] != "hr-leave-policy" for hit in general_hr["results"])

    missing = mcp_server.get_document_section("does-not-exist", "Annual Leave")
    restricted = mcp_server.get_document_section("hr-leave-policy", "Annual Leave")
    assert missing == restricted == {"outcome": "not_found", "message": "Not found"}
