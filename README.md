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

## Quick start (local, Windows PowerShell)

Requirements: Python 3.11 or newer. Run everything from the project folder.

```powershell
# 1. Create the environment and install the project with test tools
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2. Create your settings file (it is git-ignored, so it never gets committed)
Copy-Item .env.example .env

# 3. Generate one API key per team (see "API keys for different people" below)
.\.venv\Scripts\python.exe scripts\generate_api_keys.py

# 4. Load the documents into the local database
.\.venv\Scripts\ingest-knowledge

# 5. Start the API
.\.venv\Scripts\uvicorn secure_knowledge.api:app --port 8000
```

Then open `http://localhost:8000/docs` (the root URL redirects there) and check
`http://localhost:8000/health`.

The server reads `.env` only when it starts. Restart it after changing keys or
settings, and re-run `ingest-knowledge` after changing documents.

## API keys for different people

Every request is authenticated with a key. The server stores only a SHA-256 hash of each
key and looks up the team from that hash. Nothing the user types can change the team.

`scripts/generate_api_keys.py` creates three random keys, prints them **once**, and writes
only their hashes to `.env`:

| Key printed as | Represents | Can read |
|---|---|---|
| `general` | Any employee | The 5 company-wide documents |
| `hr` | HR team member | The company-wide documents plus the 3 HR documents |
| `finance` | Finance team member | The company-wide documents plus the 3 Finance documents |

Rules for the keys:

- Copy the three raw keys into a password manager straight away. They cannot be
  recovered, because only hashes are stored.
- Never commit them or paste them into chat or screenshots. `.env` is git-ignored and
  contains only hashes.
- To replace the keys (for example after one leaks), run
  `.\.venv\Scripts\python.exe scripts\generate_api_keys.py --force`, then restart the
  server. All previously issued keys stop working.
- The script refuses to overwrite existing keys without `--force`.

### Try it in Swagger

1. Open `http://localhost:8000/docs` and click **Authorize**.
2. Paste the raw key only. Do not type `Bearer`; Swagger adds it. Click **Authorize**
   inside the dialog, then **Close**. The padlock next to `POST /ask` should now be closed.
3. Open `POST /ask`, click **Try it out**, edit the question, and click **Execute**.
4. To act as someone else, click **Authorize**, then **Logout**, and paste another key.

### Try it from the command line

```powershell
$headers = @{ Authorization = "Bearer <paste-a-raw-key>" }
Invoke-RestMethod -Method Post http://localhost:8000/ask -Headers $headers `
  -ContentType "application/json" `
  -Body '{"question":"How many days of annual leave do employees get?"}'
```

### What each person should see

Use these to demonstrate that access depends on the key and not on the question.

| Question | `general` key | `hr` key | `finance` key |
|---|---|---|---|
| How many days of annual leave do employees get? | `I don't know.` | Answer (24 days), cited to Leave Policy | `I don't know.` |
| What is the salary range for Band C? | `I don't know.` | Answer from Salary Bands | `I don't know.` |
| What is the daily meal allowance for international travel? | `I don't know.` | `I don't know.` | Answer (60 USD), cited to Expense Policy |
| What are the office hours? | Answer | Answer | Answer |
| What is the company's policy on pets? | `I don't know.` | `I don't know.` | `I don't know.` |

A document the key cannot see gets exactly the same `I don't know.` as one that does not
exist, so the answer never reveals that a restricted document exists. A request with a
missing or wrong key returns HTTP 401.

Known limitation: retrieval is word-based, so a question can occasionally return a loosely
related section instead of `I don't know.` For example, asking "Who must approve a
7,500 USD purchase?" with a non-finance key returns the Employee Handbook's learning
budget section, because the Budget Approval document is hidden from that key. It never
returns content the key is not allowed to see. Real embeddings (the optional `[ml]`
backend) would reduce these cases.

## Run with Docker

Requirements: Docker with Compose and internet access while building the image.

```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe scripts\generate_api_keys.py   # or any Python 3; stdlib only
docker compose up --build
```

The container ingests the documents on start. Check `http://localhost:8000/health`, then
use the keys exactly as in the sections above.

If you generate or replace keys while the container is already running, apply them with:

```powershell
docker compose up -d --force-recreate
```

If Docker reports `unable to get image ... unexpected end of JSON input`, the local image
metadata is corrupted. Remove the image and rebuild:

```powershell
docker image rm c2-knowledge-api
docker compose up --build
```

## MCP / Claude Desktop

Install the project and ingest the documents first (steps 1 and 4 of the quick start),
then configure Claude Desktop to launch the stdio server. Use one person's key per entry.

Claude Desktop does not read this project's `.env`, so the key, hash map, and database
path are passed explicitly. `<employee-key>` is that person's raw key. The hash map is the
value of `API_KEY_HASHES_JSON` from your `.env`, with the quotes escaped.

```json
{
  "mcpServers": {
    "secure-knowledge": {
      "command": "C:\\absolute\\path\\.venv\\Scripts\\knowledge-mcp.exe",
      "env": {
        "KNOWLEDGE_API_KEY": "<employee-key>",
        "API_KEY_HASHES_JSON": "{\"<sha256-hash-1>\":\"general\",\"<sha256-hash-2>\":\"hr\",\"<sha256-hash-3>\":\"finance\"}",
        "DATABASE_PATH": "C:\\absolute\\path\\data\\runtime\\knowledge.db"
      }
    }
  }
}
```

Restart Claude Desktop after editing the file. To act as a different person, change
`KNOWLEDGE_API_KEY` and restart.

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
`ingest-knowledge` after changing documents. Documents marked as superseded by a newer
version are skipped.

## Tests and evaluation

```powershell
.\.venv\Scripts\pytest
.\.venv\Scripts\ruff check .
.\.venv\Scripts\evaluate-knowledge
.\.venv\Scripts\evaluate-knowledge --dataset eval\heldout.json
```

The tests cover team filtering, citations, refusals, real API-key rejection, the MCP
tools, and the key generator.

Evaluation reads `data/documents/test_questions_all.md` when present, otherwise it
uses `eval/heldout.json`, and writes `evaluation/report.md` (or
`evaluation/<dataset>-report.md` with `--dataset`). Retrieval accuracy is reported as
Hit@5 and the stricter Hit@1 (the top result is correct). Answer accuracy requires the
expected outcome, terms, and citation.

| Dataset | Questions | Hit@5 | Hit@1 | Answer accuracy |
|---|---:|---:|---:|---:|
| Provided answer key (used while tuning the relevance gate) | 44 | 100% | 88.6% | 100% |
| Held-out set `eval/heldout.json` (not used for tuning) | 23 | 100% | 82.6% | 82.6% |

The held-out figure is the more honest estimate. Its misses are cases where a broad
handbook section outranks the specific policy section, which better embeddings would
fix.

The committed reports use deterministic `hashing` embeddings and `lexical` reranking so
they can be reproduced without model downloads. To evaluate the optional neural backend,
install `.[ml]`, then set `EMBEDDING_MODEL` to `sentence-transformers/all-MiniLM-L6-v2`
and `RERANK_MODEL` to `cross-encoder/ms-marco-MiniLM-L-6-v2` in `.env`.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `401 Invalid credentials` | The request carried no key or a wrong one. In Swagger, click **Authorize**, paste the raw key without `Bearer`, and confirm the padlock is closed. Keys are the raw values printed by the script, not the hashes in `.env`. |
| Every question returns `I don't know.` | Check that you ran `ingest-knowledge`, and that you are using the key for the team that owns the document (see the table above). |
| Changed `.env` but nothing changed | Restart the server (or recreate the container). Settings are read at start. |
| `Missing .env` from the key script | Run `Copy-Item .env.example .env` first. |
| `API_KEY_HASHES_JSON already contains keys` | Add `--force` to replace them. Old keys stop working. |
| Docker: `unexpected end of JSON input` | See "Run with Docker" above to remove and rebuild the image. |

## Suggested 4–5 minute recording

1. **0:00–0:40** — problem, document metadata, and architecture diagram.
2. **0:40–1:30** — show that `.env` holds only key hashes, and the SQL ACL boundary.
3. **1:30–2:30** — ask the leave and meal-allowance questions with the `general`, `hr`,
   and `finance` keys to demonstrate team scoping and generic not-found behavior.
4. **2:30–3:20** — call all three tools from Claude/MCP and show that tool schemas
   contain no team field.
5. **3:20–4:10** — ask an unsupported question and show `I don't know.`, then inspect
   audit rows without exposing credentials or content.
6. **4:10–4:50** — run tests/evaluation and summarize the report.

Blur or avoid showing raw keys on screen.

## Production notes

For this 40-document scope, SQLite is intentionally simple. For multiple replicas,
move sections and audit events to PostgreSQL/pgvector and use an append-only audit
sink. Review model/data residency before replacing extractive answers with a hosted
LLM. Rotate employee keys through the company secret manager; never commit them.
