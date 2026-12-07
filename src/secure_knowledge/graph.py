import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from secure_knowledge.config import Settings
from secure_knowledge.models import Citation, SearchResult
from secure_knowledge.relevance import filter_relevant
from secure_knowledge.store import KnowledgeStore


class AssistantState(TypedDict, total=False):
    question: str
    search_query: str
    team: str
    intent: str
    rewrite_count: int
    results: list[SearchResult]
    answer: str
    citations: list[Citation]
    outcome: str


class KnowledgeGraph:
    def __init__(self, store: KnowledgeStore, settings: Settings) -> None:
        self.store = store
        self.settings = settings
        graph = StateGraph(AssistantState)
        graph.add_node("route", self._route)
        graph.add_node("retrieve", self._retrieve)
        graph.add_node("validate", self._validate)
        graph.add_node("rewrite", self._rewrite)
        graph.add_node("synthesize", self._answer)
        graph.add_node("refuse", self._refuse)
        graph.add_edge(START, "route")
        graph.add_edge("route", "retrieve")
        graph.add_edge("retrieve", "validate")
        graph.add_conditional_edges(
            "validate",
            self._next_step,
            {"answer": "synthesize", "rewrite": "rewrite", "refuse": "refuse"},
        )
        graph.add_edge("rewrite", "retrieve")
        graph.add_edge("synthesize", END)
        graph.add_edge("refuse", END)
        self.app = graph.compile()

    def ask(self, question: str, team: str) -> AssistantState:
        return self.app.invoke(
            {
                "question": question,
                "search_query": question,
                "team": team,
                "rewrite_count": 0,
            }
        )

    @staticmethod
    def _route(state: AssistantState) -> AssistantState:
        question = state["question"].lower()
        procedure_words = {"how", "steps", "process", "procedure", "runbook"}
        intent = (
            "procedure"
            if any(word in question.split() for word in procedure_words)
            else "policy"
        )
        return {"intent": intent}

    def _retrieve(self, state: AssistantState) -> AssistantState:
        results = self.store.search(
            state["search_query"], state["team"], self.settings.retrieval_limit
        )
        return {"results": results}

    def _validate(self, state: AssistantState) -> AssistantState:
        relevant = filter_relevant(state["question"], state.get("results", []), self.settings)
        return {"results": relevant}

    @staticmethod
    def _next_step(state: AssistantState) -> str:
        if state.get("results"):
            return "answer"
        return "rewrite" if state.get("rewrite_count", 0) == 0 else "refuse"

    @staticmethod
    def _rewrite(state: AssistantState) -> AssistantState:
        normalized = " ".join(re.findall(r"[a-zA-Z0-9-]+", state["question"].lower()))
        synonyms = {
            "pto": "annual leave",
            "abroad": "another country",
            "laptop": "device",
            "severance": "restructuring",
            "therapy": "counselling",
        }
        expansions = [value for key, value in synonyms.items() if key in normalized.split()]
        rewritten = f"{normalized} {' '.join(expansions)}".strip()
        return {"search_query": rewritten, "rewrite_count": 1}

    @staticmethod
    def _answer(state: AssistantState) -> AssistantState:
        top = state["results"][0]
        same_document = [
            result
            for result in state["results"][1:]
            if result.section.document_id == top.section.document_id
        ]
        other_documents = [
            result
            for result in state["results"][1:]
            if result.section.document_id != top.section.document_id
        ]
        selected = [top, *same_document, *other_documents][:3]
        lines: list[str] = []
        citations: list[Citation] = []
        for result in selected:
            excerpt = result.section.content.strip()
            if len(excerpt) > 600:
                excerpt = excerpt[:597].rsplit(" ", 1)[0] + "..."
            lines.append(f"{excerpt} {result.citation}")
            citations.append(
                Citation(
                    document_id=result.section.document_id,
                    document=result.section.title,
                    section=result.section.heading,
                    version=result.section.version,
                    effective_date=result.section.effective_date,
                )
            )
        return {"answer": "\n\n".join(lines), "citations": citations, "outcome": "answered"}

    @staticmethod
    def _refuse(_state: AssistantState) -> AssistantState:
        return {"answer": "I don't know.", "citations": [], "outcome": "not_found"}
