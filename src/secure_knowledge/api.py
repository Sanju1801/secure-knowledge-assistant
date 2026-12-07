from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import RedirectResponse

from secure_knowledge.auth import authenticate
from secure_knowledge.models import AskRequest, AskResponse, Identity
from secure_knowledge.service import KnowledgeService, get_service

app = FastAPI(
    title="Secure Knowledge Assistant",
    version="0.1.0",
    description="Team-filtered retrieval with citations and generic not-found responses.",
)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse, tags=["knowledge"])
def ask(
    request: AskRequest,
    identity: Annotated[Identity, Depends(authenticate)],
    service: Annotated[KnowledgeService, Depends(get_service)],
) -> AskResponse:
    return service.ask(request.question, identity)
