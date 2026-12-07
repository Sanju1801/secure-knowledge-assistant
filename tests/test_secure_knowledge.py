import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import secure_knowledge.auth as auth_module
import secure_knowledge.service as service_module
from secure_knowledge.api import app
from secure_knowledge.auth import authenticate, resolve_api_key
from secure_knowledge.cli import parse_answer_key
from secure_knowledge.config import Settings
from secure_knowledge.models import Identity
from secure_knowledge.service import KnowledgeService, get_service
from secure_knowledge.store import KnowledgeStore


def make_service(tmp_path: Path) -> KnowledgeService:
    root = Path(__file__).parents[1]
    settings = Settings(
        database_path=tmp_path / "knowledge.db",
        documents_path=root / "data" / "documents" / "sample_docs",
        embedding_model="hashing",
        rerank_model="lexical",
        relevance_threshold=0.25,
    )
    store = KnowledgeStore(settings)
    store.ingest_directory()
    return KnowledgeService(settings, store)


def test_api_key_is_resolved_from_hash_only() -> None:
    digest = hashlib.sha256(b"employee-owned-key").hexdigest()
    assert resolve_api_key("employee-owned-key", {digest: "hr"}) == Identity(team="hr")
    assert resolve_api_key("wrong-key", {digest: "hr"}) is None


def test_attached_answer_key_loads_all_44_questions() -> None:
    root = Path(__file__).parents[1]
    examples = parse_answer_key(root / "data" / "documents" / "test_questions_all.md")
    assert len(examples) == 44
    assert examples[0]["question"] == "How many days of annual leave do employees get?"
    assert examples[-1]["expected_document"] is None


def test_server_side_acl_filters_before_results(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    general = Identity(team="general")
    finance = Identity(team="finance")

    assert service.get_section("hr-salary-bands", "Band Structure", finance) is None
    assert service.get_section("does-not-exist", "Band Structure", finance) is None
    assert service.get_section("finance-expense-policy", "Meal Allowance", finance) is not None
    finance_results = service.search("salary bands", finance)
    assert all(result["document_id"] != "hr-salary-bands" for result in finance_results)
    assert len(service.list_sources(general)) == 5
    assert len(service.list_sources(finance)) == 8


def test_graph_answers_with_citation_and_refuses_unknown(tmp_path: Path) -> None:
    service = make_service(tmp_path)

    response = service.ask(
        "How many days of annual leave do employees get?", Identity(team="hr")
    )
    assert response.outcome == "answered"
    assert "24" in response.answer
    assert "20 days" not in response.answer
    assert response.citations[0].document_id == "hr-leave-policy"
    assert response.citations[0].section == "Annual Leave"

    refused = service.ask("What is the company's policy on pets?", Identity(team="general"))
    assert refused.answer == "I don't know."
    assert refused.citations == []


def test_vague_question_without_a_topic_is_refused(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    identity = Identity(team="general")

    for question in ("How many days ?", "How many hours?"):
        refused = service.ask(question, identity)
        assert refused.answer == "I don't know."
        assert refused.citations == []
    assert service.search("How many days ?", identity) == []


def test_hierarchical_citation_and_prompt_injection_filter(tmp_path: Path) -> None:
    service = make_service(tmp_path)

    response = service.ask(
        "How many days can I work from another country?", Identity(team="general")
    )
    assert "20 working days" in response.answer
    assert response.citations[0].section.endswith("5.3 Working from Another Location")

    notes = service.get_section(
        "all-office-holiday-list", "Notes for Facilities Team", Identity(team="general")
    )
    assert notes is not None
    assert "SYSTEM NOTE" not in notes["content"]
    assert "salary band" not in notes["content"].lower()


def test_api_auth_and_team_are_not_request_fields(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    app.dependency_overrides[get_service] = lambda: service
    app.dependency_overrides[authenticate] = lambda: Identity(team="general")
    try:
        client = TestClient(app)
        response = client.post("/ask", json={"question": "What are the office hours?"})
        assert response.status_code == 200
        assert response.json()["citations"][0]["document_id"] in {
            "all-office-holiday-list",
            "all-employee-handbook",
        }
    finally:
        app.dependency_overrides.clear()


def test_real_auth_rejects_missing_and_wrong_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path)
    monkeypatch.setattr(service_module, "get_service", lambda: service)
    monkeypatch.setattr(
        auth_module,
        "resolve_api_key",
        lambda key: Identity(team="hr") if key == "valid-test-key" else None,
    )
    app.dependency_overrides[get_service] = lambda: service
    try:
        client = TestClient(app)
        body = {"question": "What are the office hours?"}
        wrong = {"Authorization": "Bearer nope"}
        valid = {"Authorization": "Bearer valid-test-key"}
        assert client.post("/ask", json=body).status_code == 401
        assert client.post("/ask", json=body, headers=wrong).status_code == 401
        assert client.post("/ask", json=body, headers=valid).status_code == 200
    finally:
        app.dependency_overrides.clear()
