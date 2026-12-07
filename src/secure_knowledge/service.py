from functools import lru_cache

from secure_knowledge.audit import AuditLogger
from secure_knowledge.config import Settings, get_settings
from secure_knowledge.graph import KnowledgeGraph
from secure_knowledge.models import AskResponse, Identity
from secure_knowledge.relevance import filter_relevant
from secure_knowledge.store import KnowledgeStore


class KnowledgeService:
    def __init__(self, settings: Settings, store: KnowledgeStore | None = None) -> None:
        self.settings = settings
        self.store = store or KnowledgeStore(settings)
        self.audit = AuditLogger(settings)
        self.graph = KnowledgeGraph(self.store, settings)

    def ask(self, question: str, identity: Identity) -> AskResponse:
        state = self.graph.ask(question, identity.team)
        outcome = state["outcome"]
        self.audit.log(identity.team, "ask", question, outcome)
        return AskResponse(
            answer=state["answer"],
            citations=state["citations"],
            outcome=outcome,
        )

    def search(self, query: str, identity: Identity, limit: int = 5) -> list[dict[str, object]]:
        results = filter_relevant(
            query, self.store.search(query, identity.team, limit), self.settings
        )
        outcome = "found" if results else "not_found"
        self.audit.log(identity.team, "search_knowledge", query, outcome)
        return [
            {
                "document_id": result.section.document_id,
                "document": result.section.title,
                "section": result.section.heading,
                "version": result.section.version,
                "effective_date": result.section.effective_date,
                "excerpt": result.section.content,
                "score": round(result.score, 4),
            }
            for result in results
        ]

    def get_section(
        self, document_id: str, section_heading: str, identity: Identity
    ) -> dict[str, str] | None:
        section = self.store.get_section(document_id, section_heading, identity.team)
        outcome = "found" if section else "not_found"
        self.audit.log(
            identity.team,
            "get_document_section",
            f"{document_id}#{section_heading}",
            outcome,
        )
        if section is None:
            return None
        return {
            "document_id": section.document_id,
            "document": section.title,
            "section": section.heading,
            "version": section.version,
            "effective_date": section.effective_date,
            "content": section.content,
        }

    def list_sources(self, identity: Identity) -> list[dict[str, str]]:
        sources = self.store.list_sources(identity.team)
        self.audit.log(identity.team, "list_sources", "", "found")
        return sources


@lru_cache
def get_service() -> KnowledgeService:
    return KnowledgeService(get_settings())
