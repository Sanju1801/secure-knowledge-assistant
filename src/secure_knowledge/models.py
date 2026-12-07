from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field


@dataclass(frozen=True)
class Identity:
    team: str


@dataclass(frozen=True)
class Section:
    id: str
    document_id: str
    title: str
    heading: str
    team: str
    effective_date: str
    version: str
    content: str


@dataclass(frozen=True)
class SearchResult:
    section: Section
    score: float

    @property
    def citation(self) -> str:
        return f"[{self.section.title} — {self.section.heading}]"


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2_000)


class Citation(BaseModel):
    document_id: str
    document: str
    section: str
    version: str
    effective_date: str


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]
    outcome: Literal["answered", "not_found"]
