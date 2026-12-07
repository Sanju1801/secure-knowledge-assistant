import os

from mcp.server.fastmcp import FastMCP

from secure_knowledge.auth import resolve_api_key
from secure_knowledge.models import Identity
from secure_knowledge.service import get_service

mcp = FastMCP("Secure Knowledge Assistant")


def _identity(tool: str, query: str = "") -> Identity:
    # With stdio MCP, the host injects this credential into the server process.
    # It is deliberately absent from tool schemas and model-visible arguments.
    identity = resolve_api_key(os.environ.get("KNOWLEDGE_API_KEY", ""))
    if identity is None:
        get_service().audit.log("unknown", tool, query, "unauthorized")
        raise PermissionError("Invalid credentials")
    return identity


@mcp.tool()
def search_knowledge(query: str, limit: int = 5) -> dict[str, object]:
    """Search only the company knowledge visible to the authenticated employee."""
    results = get_service().search(
        query, _identity("search_knowledge", query), max(1, min(limit, 10))
    )
    if not results:
        return {"outcome": "not_found", "message": "Not found", "results": []}
    return {"outcome": "found", "results": results}


@mcp.tool()
def get_document_section(document_id: str, section: str) -> dict[str, object]:
    """Return one visible section by document ID and exact section heading."""
    lookup = f"{document_id}#{section}"
    result = get_service().get_section(
        document_id, section, _identity("get_document_section", lookup)
    )
    if result is None:
        return {"outcome": "not_found", "message": "Not found"}
    return {"outcome": "found", "result": result}


@mcp.tool()
def list_sources() -> dict[str, object]:
    """List document metadata visible to the authenticated employee."""
    return {"sources": get_service().list_sources(_identity("list_sources"))}


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
