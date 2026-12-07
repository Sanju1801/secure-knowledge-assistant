import argparse
import json
import re
from pathlib import Path

from secure_knowledge.config import get_settings
from secure_knowledge.graph import KnowledgeGraph
from secure_knowledge.models import SearchResult
from secure_knowledge.relevance import filter_relevant
from secure_knowledge.store import KnowledgeStore

DOCUMENT_IDS = {
    "Leave Policy": "hr-leave-policy",
    "Salary Bands": "hr-salary-bands",
    "Disciplinary Process": "hr-disciplinary-process",
    "IT Security Handbook": "all-it-security-handbook",
    "Expense Policy": "finance-expense-policy",
    "Budget Approval": "finance-budget-approval",
    "Audit Checklist": "finance-audit-checklist",
    "Incident Runbook": "all-incident-runbook",
    "Office Hours and Holiday List": "all-office-holiday-list",
    "Code of Conduct": "all-code-of-conduct",
    "Employee Handbook": "all-employee-handbook",
}


def ingest() -> None:
    settings = get_settings()
    count = KnowledgeStore(settings).ingest_directory()
    print(f"Ingested {count} sections into {settings.database_path}")


def evaluate(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run retrieval and answer evaluation.")
    parser.add_argument(
        "--dataset",
        type=Path,
        help="JSON or answer-key Markdown file; defaults to the attached answer key",
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    store = KnowledgeStore(settings)
    if args.dataset is not None:
        dataset_path = args.dataset
    else:
        answer_key = settings.documents_path.parent / "test_questions_all.md"
        dataset_path = answer_key if answer_key.exists() else Path("eval/heldout.json")
    examples = (
        parse_answer_key(dataset_path)
        if dataset_path.suffix == ".md"
        else json.loads(dataset_path.read_text(encoding="utf-8"))
    )
    graph = KnowledgeGraph(store, settings)
    retrieval_hits = 0
    top1_hits = 0
    answer_hits = 0
    details: list[str] = []

    for example in examples:
        results = store.search(example["question"], example["team"], limit=5)
        expected_document = example.get("expected_document")
        expected_documents = example.get(
            "expected_documents",
            [] if expected_document is None else [expected_document],
        )
        expected_section = example.get("expected_section")
        expected_section_contains = example.get("expected_section_contains")
        refused_correctly = expected_document is None and not filter_relevant(
            example["question"], results, settings
        )
        expected = (expected_documents, expected_section, expected_section_contains)
        retrieval_hit = refused_correctly or any(_matches(r, *expected) for r in results)
        top1_hit = refused_correctly or (bool(results) and _matches(results[0], *expected))
        retrieval_hits += int(retrieval_hit)
        top1_hits += int(top1_hit)

        state = graph.ask(example["question"], example["team"])
        expected_outcome = "not_found" if expected_document is None else "answered"
        expected_terms = example.get("expected_terms", [])
        answer_hit = (
            state["outcome"] == expected_outcome
            and all(term.lower() in state["answer"].lower() for term in expected_terms)
            and _expected_answer_matches(example.get("expected_answer"), state["answer"])
            and (
                expected_document is None
                or any(
                    citation.document_id in expected_documents
                    and (
                        (
                            expected_section_contains is not None
                            and expected_section_contains in citation.section
                        )
                        or (
                            expected_section_contains is None
                            and (expected_section is None or citation.section == expected_section)
                        )
                    )
                    for citation in state["citations"]
                )
            )
        )
        answer_hits += int(answer_hit)
        details.append(
            f"| {example['id']} | {example['team']} | "
            f"{'pass' if retrieval_hit else 'fail'} | {'pass' if answer_hit else 'fail'} |"
        )

    total = len(examples)
    report = "\n".join(
        [
            "# Evaluation Report",
            "",
            f"- Dataset: `{dataset_path}` ({total} examples)",
            f"- Embedding backend: `{settings.embedding_model}`",
            f"- Reranking backend: `{settings.rerank_model}`",
            f"- Retrieval accuracy (Hit@5): **{retrieval_hits / total:.1%}**",
            f"- Retrieval accuracy (Hit@1, top result is correct): **{top1_hits / total:.1%}**",
            f"- Answer accuracy: **{answer_hits / total:.1%}**",
            "- Access-control tests are reported separately by `pytest`.",
            "",
            "| Case | Team | Retrieval | Answer |",
            "|---|---|---:|---:|",
            *details,
            "",
            "Answer accuracy requires the expected outcome, expected terms, and expected citation.",
            "Refusal cases count as retrieval hits when the relevance gate rejects every result.",
        ]
    )
    output = (
        Path("evaluation") / f"{dataset_path.stem}-report.md"
        if args.dataset is not None
        else Path("evaluation/report.md")
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report + "\n", encoding="utf-8")
    print(report)


def _matches(
    result: SearchResult,
    expected_documents: list[str],
    expected_section: str | None,
    expected_section_contains: str | None,
) -> bool:
    return result.section.document_id in expected_documents and (
        (
            expected_section_contains is not None
            and expected_section_contains in result.section.heading
        )
        or (
            expected_section_contains is None
            and (expected_section is None or result.section.heading == expected_section)
        )
    )


def parse_answer_key(path: Path) -> list[dict[str, object]]:
    examples: list[dict[str, object]] = []
    part = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## 3. Part A"):
            part = "A"
        elif line.startswith("## 4. Part B"):
            part = "B"
        elif line.startswith("## 5. Part C"):
            part = "C"
        elif line.startswith("## 6. Part D"):
            part = "D"
        elif line.startswith("## 7."):
            part = ""
        if part not in {"A", "B", "C", "D"} or not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not cells or not cells[0].isdigit():
            continue
        if part == "A":
            number, team, question, answer, citation = cells
            examples.append(_answerable_example(number, team, question, answer, citation))
        elif part == "B":
            number, question, answer, citation = cells
            examples.append(_answerable_example(number, "general", question, answer, citation))
        elif part == "C":
            number, question, answer, _tempting = cells
            section_match = re.search(r"\b(\d+\.\d+)\b", answer)
            example: dict[str, object] = {
                "id": f"question-{number}",
                "team": "general",
                "question": question,
                "expected_answer": answer,
                "expected_document": "all-employee-handbook",
                "expected_section_contains": (
                    section_match.group(1) if section_match else None
                ),
            }
            if number in {"31", "35"}:
                example["expected_documents"] = [
                    "all-employee-handbook",
                    "all-incident-runbook",
                ]
                example["expected_section_contains"] = None
            examples.append(example)
        else:
            number, team, question, _reason = cells
            examples.append(
                {
                    "id": f"question-{number}",
                    "team": "general" if team == "any" else team,
                    "question": question,
                    "expected_document": None,
                }
            )
    return examples


def _answerable_example(
    number: str, team: str, question: str, answer: str, citation: str
) -> dict[str, object]:
    document_ids: list[str] = []
    for title, candidate_id in DOCUMENT_IDS.items():
        if title.lower() in citation.lower():
            document_ids.append(candidate_id)
    if not document_ids:
        document_ids.append("all-employee-handbook")
    section_match = re.search(r"\b(\d+\.\d+)\b", citation)
    section_contains = section_match.group(1) if section_match else None
    if section_contains is None and "," in citation:
        section_contains = citation.split(",", 1)[1].split("(", 1)[0].strip()
    if len(document_ids) > 1:
        section_contains = None
    return {
        "id": f"question-{number}",
        "team": team,
        "question": question,
        "expected_answer": answer,
        "expected_document": document_ids[0],
        "expected_documents": document_ids,
        "expected_section_contains": section_contains,
    }


def _expected_answer_matches(expected: str | None, actual: str) -> bool:
    if not expected:
        return True
    expected = re.sub(r"\([^)]*\)", "", expected)
    ignored = {
        "a",
        "an",
        "and",
        "are",
        "be",
        "for",
        "from",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
    }
    expected_tokens = {
        token
        for token in re.findall(r"[a-z0-9]+", expected.lower())
        if token not in ignored
    }
    actual_tokens = set(re.findall(r"[a-z0-9]+", actual.lower()))
    return len(expected_tokens & actual_tokens) / max(1, len(expected_tokens)) >= 0.5


if __name__ == "__main__":
    ingest()
