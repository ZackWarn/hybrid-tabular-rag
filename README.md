# Tabular RAG

Tabular RAG is a local, privacy-oriented retrieval-augmented generation (RAG)
application for asking questions about PDF, text, and structured records. It
combines a Python/FastAPI backend, a Next.js/React frontend, PostgreSQL with
the `pgvector` extension, the BGE-M3 embedding model, and a locally hosted
Ollama language model. MongoDB persists conversation history; PostgreSQL
continues to store documents, embeddings, and query logs.

This document describes the contents of the repository, the role of each
folder and application file, the technology stack, and the difference between
the two available retrieval pipelines.

For interview preparation and hands-on revision across all three project
variants, see [`VARIANTS_INTERVIEW_GUIDE.md`](./VARIANTS_INTERVIEW_GUIDE.md).
For the rationale, implementation notes, verification, and remaining
limitations of the latest baseline changes, see
[`IMPLEMENTATION_CHANGES_REFERENCE.md`](./IMPLEMENTATION_CHANGES_REFERENCE.md).

## 1. High-level architecture

```text
Browser (Next.js/React)
        |
        | HTTP JSON and multipart requests
        v
FastAPI application (:8002)
        |
        +--> DocumentParser (Docling)
        +--> chunker.py
        +--> EmbeddingModel (BAAI/bge-m3)
        +--> LocalLLM / ConsolidatedLLM (Ollama)
        +--> VectorStore (psycopg2 + pgvector)
        +--> Conversation history (PyMongo)
                         |
              +----------+----------+
              v                     v
 PostgreSQL + pgvector (:5435)   MongoDB (:27017)
```

Documents are parsed into text or table records, converted into JSON-shaped
chunks, embedded into 1,024-dimensional vectors, and stored in PostgreSQL.
When a user asks a question, the question is embedded and relevant chunks are
retrieved. Custom retrieval combines BM25 and dense cosine rankings with RRF.
Both retrieval modes pass records through a local redaction call before the
answer-generation call. Query logs are written to PostgreSQL `chat_logs`, and
visible conversation sessions are persisted in MongoDB.

## 2. Repository layout

The project root is `tab-rag-nor`.

| Path | Purpose | How it differs from the other folders |
|---|---|---|
| `src/api/` | HTTP API and application orchestration | Owns request/response behavior and workflow coordination; it does not define low-level parsing or vector operations. |
| `src/rag/` | Reusable RAG building blocks | Contains parsing, chunking, model wrappers, and database search primitives; it is not the web or UI layer. |
| `src/ui/` | Browser application | Contains Next.js routes, React state, styling, and reusable UI components; it does not connect directly to PostgreSQL. |
| `database/` | Database schema | Defines PostgreSQL tables and the `vector` extension; it contains no Python runtime code. |
| MongoDB `conversations` collection | Conversation history | Stores browser chat sessions and messages separately from RAG documents and query logs. |
| `data/` | Ingested/sample source documents | Runtime input data, mostly PDFs and one text file; these are not application modules. |
| `designs/` | Design and implementation notes | Historical or planning material explaining intended changes, not executable application code. |
| `test scripts/` | Manual smoke and utility scripts | Operational checks and export helpers rather than a formal unit-test package. |
| `.venv/` | Local Python environment | Generated third-party packages; do not document or commit its contents. |
| `src/ui/node_modules/` | Local JavaScript dependencies | Generated package-manager output; do not edit or commit its contents. |
| `src/ui/.next/` | Next.js build/development output | Generated cache and build artifacts; it is not source code. |

The root also contains sample PDFs and planning documents. They are useful for
testing or understanding the project history, but they are separate from the
runtime implementation.

## 3. Python backend and RAG files

### `src/rag/models.py`

This is the model-adapter module. It is the tagged file and contains three
classes:

* **`LocalLLM`** wraps the Ollama HTTP API. `generate()` sends a prompt to
  `POST /api/generate` and returns the model response. The default model is
  `llama3.2:3b`, and the default Ollama URL is
  `http://localhost:11434`.
* **`EmbeddingModel`** loads `BAAI/bge-m3` with Hugging Face Transformers,
  executes inference with PyTorch, takes the CLS representation, and
  L2-normalizes it. The resulting vector has 1,024 dimensions, matching the
  database schema.
* **`RedactorLLM`** asks the local model to redact retrieved records and
  validates that the output is a JSON array with the original record count.
  A deterministic sanitizer redacts sensitive fields and common email/GPA
  values as a second safeguard; malformed redactor output fails closed.
* **`ConsolidatedLLM`** groups redacted records by topic and makes a separate
  local-model call to generate the answer.

The module is different from `vector_store.py`: it performs model inference,
not persistence or similarity search. It is different from `parser.py`: it
does not understand PDF structure. It is different from the API route files:
it can be reused by an API workflow without knowing anything about HTTP.

### `src/rag/parser.py`

Defines `DocumentParser`, backed by Docling's `DocumentConverter`. It converts
input documents into an internal collection of text and table records. Its
private helpers parse Markdown tables and extract table rows, while
`parse_document()` is the public entry point.

This file is responsible for **document interpretation**. It does not create
embeddings, call Ollama, or insert database rows.

### `src/rag/chunker.py`

Contains small transformations used before embedding:

* `chunk_text()` splits long prose using LangChain's
  `RecursiveCharacterTextSplitter`, preferring paragraphs, lines, sentences,
  spaces, and finally characters.
* `process_row()` converts a dictionary row into a searchable string such as
  `Name: Alice, Dept: Engineering`.

Chunking is different from parsing: parsing extracts structure from a file,
whereas chunking turns extracted content into embedding-sized/searchable
units.

### `src/rag/vector_store.py`

Defines `VectorStore`, a thin PostgreSQL/pgvector persistence layer. It opens a
psycopg2 connection, registers pgvector, inserts document chunks and vectors,
and runs cosine-distance search with the PostgreSQL `<=>` operator.

It does not load an embedding model or generate answers. The API layer decides
when to call it and how to interpret the returned records.

### `src/api/main.py`

Creates the FastAPI application, enables permissive CORS, and mounts the four
route modules:

| Prefix | Route module | Responsibility |
|---|---|---|
| `/api/ingest` | `routes_ingest.py` | Upload files and raw structured data. |
| `/api/chat` | `routes_chat.py` | Direct semantic and custom chat endpoints. |
| `/api/documents` | `routes_documents.py` | List ingested documents and chunk counts. |
| `/api/process` | `routes_process.py` | Main query/upload processing workflow and search-only endpoint. |

This file is the composition root. It should remain focused on application
setup rather than business logic.

### `src/api/routes_ingest.py`

Implements document and raw-data ingestion:

* `POST /api/ingest/upload` accepts an uploaded document and schedules
  background processing.
* `POST /api/ingest/upload-raw` accepts raw JSON/XML-like data and converts it
  into records.
* Background processing parses the source, creates document/chunk records,
  embeds searchable content, and stores the vectors.

It is the input boundary for new knowledge. It differs from
`routes_process.py`, which handles interactive query processing, and from
`routes_documents.py`, which only reads document metadata.

### `src/api/routes_chat.py`

Provides direct chat endpoints:

* `POST /api/chat/` uses pgvector database-level cosine search and a direct
  semantic retrieval path followed by `ConsolidatedLLM`.
* `POST /api/chat/custom` uses the shared BM25+dense RRF ranking and
  `ConsolidatedLLM`.

Both endpoints log the question, selected chunks, and answer to `chat_logs`.
This module is a direct chat API; the more feature-oriented `/api/process`
workflow contains additional intent and processing helpers.

### `src/api/routes_documents.py`

Implements `GET /api/documents`. It returns document IDs, filenames,
ingestion timestamps, status, and chunk counts. It deduplicates results by
filename and keeps the most recently ingested row.

It intentionally does not parse, embed, search, or generate answers.

### `src/api/routes_process.py`

This is the main orchestration module for the newer UI workflow. Its helpers
classify query intent, perform semantic or custom search, structure data,
process uploaded files in the background, and log chats. Its public routes are:

* `POST /api/process/` for the main chat/processing request.
* `POST /api/process/search` for search-only behavior.

Compared with `routes_chat.py`, this module is a higher-level workflow
coordinator. It reuses the lower-level classes in `src/rag/` instead of
replacing them.

### `src/api/routes_conversations.py`

Provides `GET /api/conversations` and `PUT /api/conversations/{session_id}`.
The Next.js chat context loads MongoDB history, migrates browser-local sessions
when the collection is empty, and keeps local browser storage as a fallback
when MongoDB is unavailable. Persistence failures are shown in the UI.

## 4. Frontend files

The frontend is a Next.js App Router application under `src/ui/`.

### Application routes and state

| File | Responsibility |
|---|---|
| `app/layout.tsx` | Root HTML layout, global CSS import, metadata, and `ChatProvider` mounting. |
| `app/page.tsx` | Main chat screen: message entry, conversation rendering, file-related UI, and navigation to settings. |
| `app/settings/page.tsx` | Settings screen for choosing Semantic Search or Custom RAG and showing the inspector. |
| `app/ChatContext.tsx` | Shared React context for sessions, active session, loading state, selected mode, and API calls. |
| `app/globals.css` | Global visual theme and shared CSS classes such as panels, colors, layout, and typography. |

`app/` defines URL-addressable pages and application-wide state. It differs
from `components/`, which contains reusable visual/interaction units.

### Reusable components

| File | Responsibility |
|---|---|
| `components/Inspector.tsx` | Displays document inventory/status from `/api/documents`. |
| `components/KnowledgeBase.tsx` | Uploads files to `/api/ingest/upload` and displays the knowledge-base list. |
| `components/Playground.tsx` | Standalone comparison UI for calling the semantic and custom chat endpoints. |
| `components/RawDataImportor.tsx` | Sends pasted raw records to `/api/ingest/upload-raw`. |

These components are client-side React components and communicate with the
backend over HTTP. They do not import Python modules or database drivers.

### Frontend configuration

* `package.json` declares Next.js, React, TypeScript, Markdown rendering, and
  PDF export dependencies plus `dev`, `build`, and `start` scripts.
* `package-lock.json` locks the exact npm dependency tree.
* `tsconfig.json` configures TypeScript compilation.
* `next-env.d.ts` supplies Next.js TypeScript declarations.
* `tsconfig.tsbuildinfo` is generated TypeScript incremental-build state and
  should not be treated as source.

## 5. Database files and data model

### `database/schema.sql`

The schema enables pgvector and creates three tables:

* **`documents`**: one row per ingested source, with filename, status, and
  ingestion time.
* **`document_chunks`**: searchable content belonging to a document. It stores
  `content_json`, a content type, source, and `embedding vector(1024)`.
* **`chat_logs`**: question, selected chunks, answer, session ID, and a
  descriptive SQL/search tag.

The schema is declarative database setup. It differs from `vector_store.py`,
which executes application-time inserts and searches against these tables.

### `docker-compose.yml`

Starts a PostgreSQL 16 container using the `pgvector/pgvector:pg16` image,
publishes container port 5432 as host port 5435, mounts `schema.sql` for
first-start initialization, and uses a named `pgdata` volume so stopping the
container does not remove database data.

### `setup_db.py` and `check_db.py`

* `setup_db.py` applies `database/schema.sql` to the configured PostgreSQL
  instance.
* `check_db.py` is a diagnostic reader that prints documents, sample chunks,
  and the latest chat log.

These scripts are operational utilities, not part of the FastAPI request
path.

## 6. Retrieval pipeline modes

The UI stores the active mode in `ChatContext.tsx` and sends requests to the
processing API.

### Semantic Search

1. Embed the question with BGE-M3.
2. Ask PostgreSQL/pgvector to order rows by `<=>` cosine distance.
3. Keep the top 10 chunks.
4. Redact retrieved records with one local Llama call.
5. Generate the answer from redacted, topic-grouped records with a second call.

This mode lets the database perform vector ordering and is normally the
simpler retrieval path for a populated pgvector database. It shares the
redaction and answer-generation stages with custom retrieval.

### Custom RAG

1. Embed the question with BGE-M3.
2. Fetch stored embeddings as text from PostgreSQL.
3. Parse vectors and compute cosine similarity in Python/NumPy.
4. Rank the records lexically with BM25.
5. Fuse the dense and lexical rankings with Reciprocal Rank Fusion (RRF).
6. Pass the top 10 records through the redaction and answer-generation stages.

This mode deliberately avoids the pgvector similarity operator and combines
dense semantic matching with lexical term matching. Fetching every embedding
is less scalable as the corpus grows.

| Concern | Semantic Search | Custom RAG |
|---|---|---|
| Similarity computation | PostgreSQL `pgvector` `<=>` | NumPy cosine + BM25, fused by RRF |
| Rows read for ranking | Database returns top rows | Application fetches all embeddings |
| Answer wrapper | `ConsolidatedLLM` | `ConsolidatedLLM` |
| LLM calls | Two: redaction and answer | Two: redaction and answer |
| PII policy | Redacted records and answer | Redacted records and answer |
| Main trade-off | Database dependency and operator | More application work and memory/time cost |

## 7. End-to-end data flow

### Ingestion

1. The UI uploads a file or raw record payload.
2. FastAPI creates/identifies a document and schedules processing.
3. Docling extracts text/tables, or the raw-data path normalizes records.
4. Text is split and table rows are rendered into searchable strings.
5. BGE-M3 generates a normalized 1,024-value vector for each chunk.
6. PostgreSQL stores the document, JSON content, metadata, and vector.
7. MongoDB stores conversation sessions independently of the RAG corpus.

### Query

1. The UI sends a session ID and message.
2. The selected route embeds the message.
3. One of the retrieval modes selects the most similar chunks.
4. The local Ollama model answers using retrieved context only.
5. The backend returns `response` and `chunks`.
6. The request and result are recorded in `chat_logs`.

## 8. Technology stack

### Backend

* Python
* FastAPI and Uvicorn
* Pydantic request models
* psycopg2 and SQLAlchemy-related PostgreSQL tooling
* pgvector for vector storage/search
* Docling for document conversion
* LangChain text splitters for recursive chunking
* Hugging Face Transformers and PyTorch for BGE-M3 embeddings
* NumPy for custom cosine similarity
* Requests for the Ollama HTTP API
* `python-dotenv` for environment variables
* `xmltodict`, pandas, and multipart upload support for data handling

### Frontend

* Next.js App Router
* React
* TypeScript
* `react-markdown` and `remark-gfm` for rendered answers/tables
* `html2pdf.js` for client-side PDF export functionality

### Runtime services and models

* PostgreSQL 16 with pgvector, normally at `localhost:5435`
* Ollama, normally at `localhost:11434`
* `llama3.2:3b` for answer generation
* `BAAI/bge-m3` for embeddings

## 9. Configuration and local setup

Copy `.env.example` to `.env` and set local credentials before starting the
services. The root `.env` is ignored by Git.

```text
DATABASE_URL=postgresql://<user>:<password>@localhost:5435/postgres
MONGODB_URI=mongodb://<user>:<password>@localhost:27017/?authSource=admin
MONGODB_DATABASE=tabular_rag
OLLAMA_URL=http://localhost:11434
```

Do not commit `.env`, source PDFs, or local data. Set the same PostgreSQL
credentials in `DATABASE_URL`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`.

Typical startup sequence:

```powershell
# From tab-rag-nor
Copy-Item .env.example .env
# Edit .env and replace sample passwords before starting services.
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
docker compose up -d
python setup_db.py

# Start Ollama separately and make sure llama3.2:3b is available.
ollama pull llama3.2:3b
python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8002

# In a second terminal
Set-Location src\ui
npm install
npm run dev
```

Open the frontend URL printed by Next.js. The frontend currently calls the
backend at `http://localhost:8002` unless `NEXT_PUBLIC_API_URL` is set.

## 10. Tests and utilities

The `test scripts/` folder contains manual scripts rather than a conventional
pytest suite:

The focused regression tests for hybrid ranking helpers, redaction validation,
and mocked conversation routes can be run with:

```powershell
python -m unittest discover -s tests -t . -v
```

| File | Purpose |
|---|---|
| `test_backend.py` | Checks Docling initialization, Ollama connectivity, and BGE-M3 vector generation. |
| `test_api.py` | Exercises API behavior. |
| `test_chat.py` | Exercises chat behavior. |
| `test_parser.py` | Checks document parsing. |
| `export_md.py` | Export/helper script for Markdown content. |
| `export_texts.py` | Export/helper script for extracted text. |
| `check_db.py` | Database inspection utility; a similar root-level utility also exists. |

The root planning/evaluation documents (`consolidation_v2_implementation_plan.md`,
`pdf_export_plan.md`, and `tabular_rag_plan_v2_evaluation.md`) explain design
decisions and rollout history. They are documentation artifacts, not imported
at runtime.

## 11. Tagged variants: same stack, different functionality

Two additional tagged artifacts are present beside this project:

* `tab-rag-nor-v-diff-data-2-call/`
* `tab-rag-nor-v-same-data.zip`

They should be understood as implementation snapshots/experiments, not as
different technology stacks. Both retain the same broad stack:
Python, FastAPI, Next.js/React, PostgreSQL/pgvector, BGE-M3, Ollama/Llama,
Docling, Transformers, PyTorch, NumPy, and LangChain text splitting.

The meaningful differences are the retrieval strategy, the number and purpose
of LLM calls, the shape of the context passed to the generator, the frontend
workflow details, and the sample data shipped with each snapshot.

### 11.1 Shared functionality in the variants

Both variants add or emphasize a unified `/api/process` workflow:

1. Classify input as a file, structured data, or a question.
2. Parse and ingest files or raw data.
3. Use BGE-M3 embeddings for dense retrieval.
4. Offer a semantic mode using PostgreSQL/pgvector.
5. Offer a custom mode that ranks records in application code.
6. Preserve topic metadata and return retrieved chunks for UI inspection.

Both variants also introduce `src/api/data_helpers.py`, which centralizes
input intent classification and raw-data structuring. This is a functional
change from the baseline's more direct chat/ingest route split: one processing
endpoint now decides whether the message is a query, data import, or file
operation.

### 11.2 `tab-rag-nor-v-same-data.zip`

This is a compressed project snapshot. It must be extracted before it can be
run; the archive itself is not a Python package or executable.

Its custom retrieval mode uses **hybrid search with Reciprocal Rank Fusion
(RRF)**:

* dense ranking from BGE-M3 cosine similarity;
* lexical ranking from BM25 using `rank_bm25`;
* final score:
  `1 / (60 + cosine_rank) + 1 / (60 + bm25_rank)`;
* the top 10 fused records are passed to the answer stage.

This hybrid behavior is important for exact names, IDs, field labels, and
keywords that a purely semantic search can miss.

Its answer stage uses a **single `ConsolidatedLLM` call**. The model receives
formatted records and is instructed to:

* answer only from the retrieved records;
* redact email addresses and department values;
* answer directly for matching employees;
* explicitly identify requested employees that were not found.

The single-call design is lower-latency and simpler than a separate
redaction/generation pipeline, but it relies on one model response to both
protect sensitive values and produce the answer.

### 11.3 `tab-rag-nor-v-diff-data-2-call/`

This is an extracted working directory rather than an archive. Based on the
project owner's clarification, its name describes two intended characteristics:

* **diff-data**: move beyond a prototype tailored to a known document or
  structure and explore handling structured input plus varied documents,
  including SAP material organized by topic; and
* **2-call**: use a redaction call followed by a separate answer-generation
  call.

The code supports the generalization direction: compared with the
same-data parser's known-content special case, this parser converts key-value
prose into structured records and carries document headings into `TOPIC`
metadata for both text and tables. Its answer prompt uses the topic relevant
to the question. This is a broader mixed-content prototype, not proof of
support for arbitrary schemas or every file type.

The two ZIPs currently available do not contain different unique input PDFs:
SHA-256 comparison found the same five unique PDF contents under `data/`.
The diff-data ZIP includes extra UUID-named copies and Markdown sidecars, and
no database data dump is included. Thus the intended generalization goal is
clearer than any claim that a distinct corpus was used.

The retrieval implementation is still hybrid RRF, so this is not a different
retrieval stack. Its query sequence is:

1. Rank records using BM25 plus dense cosine ranking.
2. **Call 1 — `RedactorLLM`:** ask Ollama to return a JSON array with selected
   fields redacted.
3. Parse the model's JSON, with a fallback attempt to extract a JSON array
   from fenced or surrounding text.
4. **Call 2 — `LocalLLM`:** format the redacted records, group them by
   `TOPIC`, and generate a concise lookup answer.

This two-call design separates privacy processing from answer generation and
makes the generator context cleaner and topic-oriented. Its costs are an
additional Ollama request, increased latency, and an additional JSON parsing
failure point. The redactor's fallback behavior should be reviewed carefully
before using this snapshot for sensitive production data.

### 11.4 Functional comparison

| Area | Baseline `tab-rag-nor` | `same-data.zip` | `diff-data-2-call` |
|---|---|---|---|
| Main workflow | Separate chat, ingest, and process routes | Unified process workflow | Unified process workflow |
| Custom retrieval | BM25 + dense cosine fused with RRF | BM25 + dense cosine fused with RRF | BM25 + dense cosine fused with RRF |
| Custom result count | Top 10 | Top 10 in the archived hybrid process path | Top 10 in the archived hybrid process path |
| Privacy/answer stage | Redactor LLM call, then generator LLM call | One consolidated LLM call | Redactor LLM call, then generator LLM call |
| Context organization | Redacted records grouped by `TOPIC` | Record-oriented context | Records grouped by `TOPIC` before generation |
| Missing requested records | Depends on the direct prompt | Prompt asks for explicit not-found bullets | Topic-aware generator prompt asks for direct lookup/not-found behavior |
| Data/design focus | Baseline implementation | Focused prototype for a known document/structure | Generalization-oriented mixed-content prototype; ZIP input PDFs are the same unique set |
| Packaging | Working directory | ZIP archive | Working directory |

The project owner's clarification is that “same data” refers to a focused
prototype for a known document/structure, while “diff data” describes a move
toward handling more varied structured and document content, including
topic-oriented SAP information. The code supports this direction: the
diff-data parser converts key-value prose into structured records and carries
headings into `TOPIC` metadata. The ZIPs currently available nevertheless
contain the same five unique input PDF contents; no database dump is present
to establish whether a different corpus was loaded at runtime. “2-call”
identifies the separate redaction and generation stages.

### 11.5 File-level differences in the variants

| File/folder | Variant-specific role |
|---|---|
| `src/api/data_helpers.py` | New shared intent gatekeeper and raw-data structuring helper. |
| `src/api/routes_process.py` | Unified routing plus hybrid BM25/RRF custom search. |
| `src/rag/models.py` | Single-call consolidated answer in the same-data snapshot versus `RedactorLLM` plus generator in the two-call snapshot. |
| `src/rag/parser.py` | Carries `TOPIC` metadata into parsed text/table records in the variant workflow. |
| `src/ui/app/ChatContext.tsx` | Sends the selected mode and session data to the unified process endpoint. |
| `src/ui/app/page.tsx` | Supports the variant chat workflow and report/PDF-oriented answer display behavior. |
| `plan_hybrid_search_rrf.md` | Explains the intended BM25/RRF design; it is a plan/reference document, not the runtime implementation itself. |
| `data/` | Contains the actual corpus used for ingestion and therefore changes the answers even when code is identical. |

### 11.6 Operational differences

The variants also carry environment and startup differences. For example, the
variant `.env` files use a PostgreSQL host port of `5438`, while the baseline
documentation uses `5435`; the variant frontend calls the process API on port
`8005`. These are deployment/configuration differences, not technology-stack
differences. Always use the ports in the selected snapshot's `.env`,
`docker-compose.yml`, and frontend fetch URLs consistently.

## 12. Important maintenance boundaries

* Change extraction behavior in `src/rag/parser.py`, not in a React component.
* Change chunk formatting/sizing in `src/rag/chunker.py`.
* Change model names, embedding behavior, or Ollama integration in
  `src/rag/models.py`.
* Change database queries and vector persistence in `src/rag/vector_store.py`.
* Change endpoint contracts and orchestration in `src/api/`.
* Change screens and browser state in `src/ui/`.
* Change table definitions or vector dimensions in `database/schema.sql`, and
  update every embedding/storage consumer if the dimension changes.
* Treat `.venv`, `node_modules`, `.next`, Python caches, and TypeScript build
  info as generated output rather than source.
