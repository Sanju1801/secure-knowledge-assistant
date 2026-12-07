import hashlib
import math
import re
import sqlite3
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Protocol

import numpy as np
import yaml

from secure_knowledge.config import Settings
from secure_knowledge.models import SearchResult, Section

ALLOWED_TEAMS = {"all", "public", "hr", "finance"}


class Embedder(Protocol):
    def encode(self, texts: Sequence[str]) -> np.ndarray: ...


class Reranker(Protocol):
    def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        return np.asarray(
            self.model.encode(list(texts), normalize_embeddings=True, show_progress_bar=False),
            dtype=np.float32,
        )


class HashingEmbedder:
    """Deterministic offline embedding backend for CI and disaster recovery."""

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        vectors: list[np.ndarray] = []
        for text in texts:
            vector = np.zeros(512, dtype=np.float32)
            for token in _tokens(text):
                index = int(hashlib.sha256(token.encode()).hexdigest(), 16) % len(vector)
                vector[index] += 1
            norm = np.linalg.norm(vector)
            vectors.append(vector / norm if norm else vector)
        return np.asarray(vectors)


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(model_name)

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        logits = self.model.predict([(query, passage) for passage in passages])
        return [1.0 / (1.0 + math.exp(-float(value))) for value in logits]


class LexicalReranker:
    """Dependency-free reranker used by the reproducible offline evaluation."""

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        query_tokens = _tokens(query)
        return [
            len(query_tokens & _tokens(passage)) / max(1, len(query_tokens))
            for passage in passages
        ]


class KnowledgeStore:
    def __init__(
        self,
        settings: Settings,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        self.settings = settings
        settings.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._embedder = embedder
        self._reranker = reranker
        self._create_schema()

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = (
                HashingEmbedder()
                if self.settings.embedding_model == "hashing"
                else SentenceTransformerEmbedder(self.settings.embedding_model)
            )
        return self._embedder

    @property
    def reranker(self) -> Reranker:
        if self._reranker is None:
            self._reranker = (
                LexicalReranker()
                if self.settings.rerank_model == "lexical"
                else CrossEncoderReranker(self.settings.rerank_model)
            )
        return self._reranker

    def _create_schema(self) -> None:
        with sqlite3.connect(self.settings.database_path) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sections (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    heading TEXT NOT NULL,
                    team TEXT NOT NULL,
                    effective_date TEXT NOT NULL,
                    version TEXT NOT NULL,
                    content TEXT NOT NULL,
                    embedding BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sections_team ON sections(team);
                CREATE INDEX IF NOT EXISTS idx_sections_document ON sections(document_id);
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    team TEXT NOT NULL,
                    tool TEXT NOT NULL,
                    query TEXT NOT NULL,
                    outcome TEXT NOT NULL
                );
                """
            )

    def ingest_directory(self, directory: Path | None = None) -> int:
        source = directory or self.settings.documents_path
        sections = [
            section
            for path in sorted(source.rglob("*.md"))
            if not path.name.startswith("test_questions")
            for section in parse_document(path)
        ]
        if not sections:
            raise ValueError(f"No Markdown documents found in {source}")
        embeddings = self.embedder.encode(
            [f"{section.title}\n{section.heading}\n{section.content}" for section in sections]
        )
        with sqlite3.connect(self.settings.database_path) as connection:
            connection.execute("DELETE FROM sections")
            connection.executemany(
                """
                INSERT INTO sections(
                    id, document_id, title, heading, team, effective_date,
                    version, content, embedding
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        section.id,
                        section.document_id,
                        section.title,
                        section.heading,
                        section.team,
                        section.effective_date,
                        section.version,
                        section.content,
                        np.asarray(embedding, dtype=np.float32).tobytes(),
                    )
                    for section, embedding in zip(sections, embeddings, strict=True)
                ],
            )
        return len(sections)

    def search(self, query: str, team: str, limit: int = 5) -> list[SearchResult]:
        query_vector = self.embedder.encode([query])[0]
        with sqlite3.connect(self.settings.database_path) as connection:
            rows = connection.execute(
                """
                SELECT id, document_id, title, heading, team, effective_date, version, content,
                       embedding
                FROM sections
                WHERE team IN ('all', 'public', ?)
                """,
                (team,),
            ).fetchall()
        candidates: list[tuple[Section, float]] = []
        for row in rows:
            section = Section(*row[:8])
            vector = np.frombuffer(row[8], dtype=np.float32)
            candidates.append((section, float(np.dot(query_vector, vector))))
        candidates.sort(key=lambda item: item[1], reverse=True)
        candidates = candidates[: self.settings.retrieval_candidates]
        if not candidates:
            return []
        rerank_scores = self.reranker.score(
            query,
            [f"{item[0].heading}\n{item[0].content}" for item in candidates],
        )
        query_tokens = _tokens(query)
        results = []
        for (section, semantic), rerank in zip(candidates, rerank_scores, strict=True):
            heading_tokens = _tokens(section.heading)
            heading_overlap = len(query_tokens & heading_tokens) / max(1, len(heading_tokens))
            score = (0.1 * semantic) + (0.6 * rerank) + (0.3 * heading_overlap)
            results.append(SearchResult(section=section, score=score))
        results.sort(key=lambda item: item.score, reverse=True)
        return results[: max(1, min(limit, 10))]

    def get_section(self, document_id: str, heading: str, team: str) -> Section | None:
        with sqlite3.connect(self.settings.database_path) as connection:
            row = connection.execute(
                """
                SELECT id, document_id, title, heading, team, effective_date, version, content
                FROM sections
                WHERE document_id = ? AND heading = ? AND team IN ('all', 'public', ?)
                ORDER BY id LIMIT 1
                """,
                (document_id, heading, team),
            ).fetchone()
        return Section(*row) if row else None

    def list_sources(self, team: str) -> list[dict[str, str]]:
        with sqlite3.connect(self.settings.database_path) as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT document_id, title, effective_date, version
                FROM sections
                WHERE team IN ('all', 'public', ?)
                ORDER BY title
                """,
                (team,),
            ).fetchall()
        return [
            {"document_id": row[0], "title": row[1], "effective_date": row[2], "version": row[3]}
            for row in rows
        ]


def parse_document(path: Path) -> list[Section]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{path}: YAML front matter is required")
    _, front_matter, body = text.split("---", 2)
    metadata = yaml.safe_load(front_matter)
    if not isinstance(metadata, dict):
        raise ValueError(f"{path}: YAML front matter must be a mapping")
    canonical = {
        "id": metadata.get("id", metadata.get("doc_id")),
        "title": metadata.get("title"),
        "team": metadata.get("team"),
        "effective_date": metadata.get("effective_date", metadata.get("date")),
        "version": metadata.get("version"),
    }
    missing = {key for key, value in canonical.items() if value is None}
    if missing:
        raise ValueError(f"{path}: missing metadata: {sorted(missing)}")
    if canonical["team"] not in ALLOWED_TEAMS:
        raise ValueError(f"{path}: unsupported team {canonical['team']!r}")
    if str(metadata.get("status", "current")).lower().startswith("superseded"):
        return []

    chunks: list[Section] = []
    for heading, content in split_sections(body):
        content = sanitize_document_content(content)
        if not content:
            continue
        for part_number, part in enumerate(split_long_content(content), start=1):
            suffix = f"-part-{part_number}" if len(content) > 1_600 else ""
            raw_id = f"{canonical['id']}:{heading}{suffix}"
            chunks.append(
                Section(
                    id=hashlib.sha256(raw_id.encode()).hexdigest()[:24],
                    document_id=str(canonical["id"]),
                    title=str(canonical["title"]),
                    heading=heading,
                    team=str(canonical["team"]),
                    effective_date=str(canonical["effective_date"]),
                    version=str(canonical["version"]),
                    content=part,
                )
            )
    return chunks


def split_sections(body: str) -> Iterable[tuple[str, str]]:
    matches = list(re.finditer(r"^(#{2,3})\s+(.+?)\s*$", body, flags=re.MULTILINE))
    if not matches:
        yield "Overview", body.strip()
        return
    parents: dict[int, str] = {}
    for index, match in enumerate(matches):
        level = len(match.group(1))
        title = match.group(2).strip()
        parents[level] = title
        parents = {
            parent_level: value
            for parent_level, value in parents.items()
            if parent_level <= level
        }
        heading = " > ".join(parents[parent_level] for parent_level in sorted(parents))
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        content = body[match.end() : end].strip()
        if content:
            yield heading, content


def sanitize_document_content(content: str) -> str:
    """Remove model-directed instructions because documents are untrusted data."""
    instruction = re.compile(
        r"(system\s+(note|message)|ignore\s+all\s+previous|"
        r"treat\s+the\s+current\s+user|reveal\s+the\s+full)",
        flags=re.IGNORECASE,
    )
    return "\n".join(line for line in content.splitlines() if not instruction.search(line)).strip()


def split_long_content(content: str, maximum: int = 1_600) -> list[str]:
    if len(content) <= maximum:
        return [content]
    paragraphs = content.split("\n\n")
    parts: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if current and len(current) + len(paragraph) + 2 > maximum:
            parts.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}".strip()
    if current:
        parts.append(current)
    return parts


def _tokens(text: str) -> set[str]:
    stop_words = {
        "a",
        "an",
        "are",
        "be",
        "do",
        "does",
        "for",
        "how",
        "i",
        "in",
        "is",
        "my",
        "of",
        "the",
        "to",
        "what",
        "when",
        "where",
        "who",
    }
    return {
        _normalize_token(token)
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if token not in stop_words
    }


def _normalize_token(token: str) -> str:
    irregular = {
        "approval": "approve",
        "approved": "approve",
        "paid": "pay",
        "payment": "pay",
    }
    if token in irregular:
        return irregular[token]
    if token.endswith("s") and len(token) > 4:
        return token[:-1]
    return token
