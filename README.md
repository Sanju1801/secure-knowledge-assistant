# Secure Knowledge Assistant

A reference implementation of a team-aware knowledge assistant. It ingests
section-based Markdown documents, creates embeddings, applies a second-stage
reranker, and answers through both FastAPI and MCP. Docker defaults to deterministic
hashing embeddings and lexical reranking; neural models are optional.

## Security properties

- The server resolves a team from a SHA-256 API-key hash. Team is never accepted in a
  question, request body, or MCP tool argument.
- SQL applies `all/public OR authenticated_team` before similarity search and reranking.
- Restricted and missing sections both produce the same `not_found` response.
- Every authenticated operation records timestamp, team, tool, query, and outcome.
  Credentials and retrieved document content are never logged.
- Answers are extractive and always carry document/section citations. If no result
  clears the relevance threshold, the answer is exactly `I don't know.`
- The API schema contains no team field. MCP credentials live in the host process
  environment and are not model-visible tool parameters.

## Architecture

```mermaid
flowchart LR
    D[Markdown documents] --> I[Section parser + metadata]
    I --> E[Embeddings]
    E --> S[(SQLite section store)]
    K[API key] --> A[Server-side identity resolver]
    A --> F[ACL SQL filter]
    Q[Question] --> R[LangGraph router]
    R --> F
    S --> F
    F --> V[Vector candidates]
    V --> X["Reranker (lexical by default, cross-encoder optional)"]
    X --> C{"Relevant? (shared gate)"}
    C -->|no, once| W[Rewrite query]
    W --> F
    C -->|yes| N[Cited extractive answer]
    C -->|no| U["I don't know."]
    N --> API[POST /ask]
    U --> API
    C -->|yes| MCP[MCP search_knowledge]
```

The LangGraph nodes are `route → retrieve → validate → (rewrite once → retrieve) →
synthesize/refuse`. The relevance gate (`secure_knowledge/relevance.py`) is shared by
`POST /ask` and the MCP `search_knowledge` tool, so both say "not found" for the same
questions. Keeping authorization inside `KnowledgeStore` prevents a prompt or agent
decision from bypassing access control.

## Run with Docker

Requirements: Docker with Compose and internet access while building the image.

1. Copy `.env.example` to `.env`.
2. Create your own opaque API key outside the repository. Hash it without displaying
   the key:

   ```bash
   python -c "import getpass,hashlib; print(hashlib.sha256(getpass.getpass().encode()).hexdigest())"
   ```

3. Put only the resulting hash and its team (`general`, `hr`, or `finance`) in
   `API_KEY_HASHES_JSON`. Multiple hashes may be configured.
4. Start the service:

   ```bash
   docker compose up --build
   ```

OpenAPI is available at `http://localhost:8000/docs`. Check
`http://localhost:8000/health`, then try the same HR question with two keys: the
`general` key gets `I don't know.` and the `hr` key gets a cited answer.

```bash
curl -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer <your-key>" \
  -H "Content-Type: application/json" \
  -d '{"question":"How many days of annual leave do employees get?"}'
```

## Run locally (without Docker)

PowerShell, from the project folder. `scripts/generate_api_keys.py` creates one key per
team, prints the raw keys once, and writes only their hashes to `.env`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
python scripts\generate_api_keys.py      # skip if .env already has API_KEY_HASHES_JSON
.\.venv\Scripts\ingest-knowledge
.\.venv\Scripts\uvicorn secure_knowledge.api:app --port 8000
```

## MCP / Claude Desktop

Install the project in a Python 3.11 environment, ingest once (see above), and
configure Claude Desktop to launch the stdio server.

Example Claude Desktop entry (replace paths and use an employee-owned credential;
Claude Desktop does not read this project's `.env`, so the hash map and database
path are passed explicitly):

```json
{
  "mcpServers": {
    "secure-knowledge": {
      "command": "C:\\absolute\\path\\.venv\\Scripts\\knowledge-mcp.exe",
      "env": {
        "KNOWLEDGE_API_KEY": "<employee-key>",
        "API_KEY_HASHES_JSON": "{\"<sha256-hash>\":\"hr\"}",
        "DATABASE_PATH": "C:\\absolute\\path\\data\\runtime\\knowledge.db"
      }
    }
  }
}
```

The three tools are:

- `search_knowledge(query, limit)`
- `get_document_section(document_id, section)`
- `list_sources()`

No tool accepts a team or credential parameter. The team is always derived from
`KNOWLEDGE_API_KEY`, and `search_knowledge` returns `not_found` for questions the
documents do not answer, exactly like `POST /ask`.

**Known limitation (assignment scope):** this stdio server runs on the same machine as
the database and hash map, so it is a local demo of key-based scoping. In a real
deployment the MCP server would proxy to the Dockerized API so the database and key
map never leave the server.

## Document format and ingestion

Place Markdown files in `data/documents/sample_docs`. Required front matter:

```yaml
---
doc_id: stable-document-id
title: Human-readable title
team: all
date: 2026-01-15
version: "1.0"
status: current
---
```

Headings become independently retrievable sections. Long sections are split without
losing their document, heading, team, date, or version metadata. Re-run
`ingest-knowledge` after changing documents.

## Local development and evaluation

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
.venv/Scripts/ingest-knowledge
.venv/Scripts/pytest
.venv/Scripts/ruff check .
.venv/Scripts/evaluate-knowledge
```

Evaluation reads `data/documents/test_questions_all.md` when present, otherwise it
uses `eval/heldout.json`, and writes `evaluation/report.md`. Retrieval accuracy is
reported as Hit@5 and the stricter Hit@1 (the top result is correct). Answer accuracy
requires the expected outcome, terms, and citation. Run
`evaluate-knowledge --dataset eval\heldout.json` for the held-out set.

| Dataset | Questions | Hit@5 | Hit@1 | Answer accuracy |
|---|---:|---:|---:|---:|
| Provided answer key (used while tuning the relevance gate) | 44 | 100% | 88.6% | 100% |
| Held-out set `eval/heldout.json` (not used for tuning) | 23 | 100% | 82.6% | 82.6% |

The held-out figure is the more honest estimate. Its misses are cases where a broad
handbook section outranks the specific policy section, which better embeddings would
fix (see `[ml]` extra below).
The committed report uses deterministic `hashing` embeddings and `lexical` reranking
so CI can reproduce it without model downloads. To evaluate the optional neural
backend, install `.[ml]`, then set `EMBEDDING_MODEL` to
`sentence-transformers/all-MiniLM-L6-v2` and `RERANK_MODEL` to
`cross-encoder/ms-marco-MiniLM-L-6-v2`.

## Suggested 4–5 minute recording

1. **0:00–0:40** — problem, document metadata, and architecture diagram.
2. **0:40–1:30** — show API-key hash mapping and the SQL ACL boundary.
3. **1:30–2:30** — run a general answer with citations, then the same finance lookup
   as general and finance to demonstrate generic not-found behavior.
4. **2:30–3:20** — call all three tools from Claude/MCP and show that tool schemas
   contain no team field.
5. **3:20–4:10** — ask an unsupported question and show `I don't know.`, then inspect
   audit rows without exposing credentials or content.
6. **4:10–4:50** — run tests/evaluation and summarize the report.

## Production notes

For this 40-document scope, SQLite is intentionally simple. For multiple replicas,
move sections and audit events to PostgreSQL/pgvector and use an append-only audit
sink. Review model/data residency before replacing extractive answers with a hosted
LLM. Rotate employee keys through the company secret manager; never commit them.
