# Knowledge Management System

An AI-powered knowledge management and regulatory compliance decision-support system built on the [Claude API](https://docs.anthropic.com/en/api). It comes in two layers:

| Layer | Location | Purpose |
|---|---|---|
| **Simple KMS** | `kms/` + `main.py` | Lightweight, JSON-backed document store with AI enrichment and semantic search |
| **Regulatory Compliance KMS** | `src/ai_skills/` | Full-featured SQLite-backed system with rule extraction, decision tracing, amendment workflows, REST API, and batch processing |

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Component Map](#component-map)
3. [Data Flow](#data-flow)
4. [Simple KMS — Quick Start](#simple-kms--quick-start)
5. [Regulatory Compliance KMS — Quick Start](#regulatory-compliance-kms--quick-start)
6. [REST API Reference](#rest-api-reference)
7. [Batch Processing](#batch-processing)
8. [Storage Backends](#storage-backends)
9. [Database Schema](#database-schema)
10. [Configuration](#configuration)
11. [Running Tests](#running-tests)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        User / Client                            │
│  CLI commands · REST API calls · Python SDK                     │
└─────────────────────────┬───────────────────────────────────────┘
                          │
          ┌───────────────┼───────────────┐
          ▼               ▼               ▼
   ┌─────────────┐ ┌───────────┐  ┌─────────────────┐
   │  Simple KMS │ │  REST API │  │  Batch Processor │
   │  (kms/)     │ │ (FastAPI) │  │  (Batches API)   │
   └──────┬──────┘ └─────┬─────┘  └────────┬────────┘
          │              │                  │
          └──────────────▼──────────────────┘
                         │
                  ┌──────▼──────┐
                  │  KMSClient  │  ← main Python API
                  └──────┬──────┘
                         │
          ┌──────────────┼──────────────┐
          ▼              ▼              ▼
  ┌──────────────┐ ┌──────────┐ ┌──────────────────┐
  │  Ingestion   │ │ Decision │ │ Amendment        │
  │  Pipeline    │ │ Engine   │ │ Validator        │
  └──────┬───────┘ └────┬─────┘ └────────┬─────────┘
         │              │                │
         └──────────────▼────────────────┘
                        │
             ┌──────────▼──────────┐
             │   SQLite Database   │
             │  (WAL mode, FTS5)   │
             └─────────────────────┘
                        │
             ┌──────────▼──────────┐
             │  Document Storage   │
             │  local / S3         │
             └─────────────────────┘
                        │
             ┌──────────▼──────────┐
             │   Claude API        │
             │  (claude-opus-4-6)  │
             └─────────────────────┘
```

---

## Component Map

```
knowledge-management-system/
│
├── main.py                          # Entry point for the Simple KMS CLI
├── pyproject.toml                   # Package build config (Regulatory KMS)
├── requirements.txt                 # Minimal deps (Simple KMS)
├── architecture-diagram.md          # Claude Code / MCP architecture reference
│
├── kms/                             # ── Simple KMS ──────────────────────────
│   ├── __init__.py                  #   Public exports: KnowledgeBase, Document
│   ├── storage.py                   #   JSON file-backed document store
│   ├── knowledge_base.py            #   AI enrichment + semantic search
│   └── cli.py                       #   add / list / get / delete / search / ask
│
├── src/ai_skills/                   # ── Regulatory Compliance KMS ────────────
│   ├── __init__.py                  #   Public export: KMSClient
│   ├── client.py                    #   KMSClient — main Python entry point
│   ├── api.py                       #   FastAPI REST application
│   ├── batch.py                     #   BatchProcessor (Anthropic Batches API)
│   ├── storage.py                   #   DocumentStorage: LocalStorage / S3Storage
│   ├── cli.py                       #   ai-kms CLI (ingest / decide / rules / …)
│   │
│   ├── db/
│   │   ├── connection.py            #   SQLite connection wrapper
│   │   └── schema.sql               #   Full DB schema (tables, FTS5, triggers)
│   │
│   ├── engine/
│   │   ├── evaluator.py             #   Condition tree evaluator (pure Python, no LLM)
│   │   ├── decision.py              #   DecisionEngine — applies rules + Claude explanation
│   │   └── amendment.py            #   AmendmentValidator — rule change analysis
│   │
│   ├── ingestion/
│   │   ├── chunker.py               #   Text/PDF chunker
│   │   ├── extractor.py             #   Claude extraction prompts & schemas
│   │   └── pipeline.py              #   IngestionPipeline — orchestrates chunking + extraction
│   │
│   └── models/
│       └── types.py                 #   All Pydantic models (Document, Rule, Decision, …)
│
└── tests/
    └── test_evaluator.py            #   Unit tests for condition evaluator (no LLM)
```

---

## Data Flow

### Ingestion

```
File / Text input
      │
      ▼
  chunker.py          ← splits into overlapping text windows
      │
      ▼ (chunks)
  extractor.py        ← Claude reads each chunk and returns structured JSON:
      │                    { business_objects: [...], rules: [...], summary: "..." }
      ▼
  pipeline.py         ← stores Document, Chunks, BusinessObjects, Rules in SQLite
                         (with provenance: each rule/object traces back to its source chunk)
```

### Decision Query

```
Context dict  (e.g. {"capital_ratio": 0.09, "entity_type": "bank"})
      │
      ▼
  evaluator.py        ← fast, deterministic condition tree evaluation (no API call)
      │                    for each active Rule: evaluates Condition → True/False/None
      ▼
  decision.py         ← assembles DecisionPath + Evidence
      │
      ▼ (Claude)      ← generates plain-language explanation
      │
      ▼
  DecisionResult      ← decision, decision_path, evidence, explanation
```

### Amendment Workflow

```
validate_amendment(rule_id, proposed_change)
      │
      ▼ (Claude)      ← analyses conflicts, scenario impacts, side effects
      │
      ▼
  AmendmentValidation ← is_valid, conflicts, scenario_impacts, recommendations
      │
apply_amendment(amendment_id)
      │
      ▼
  Rule updated in DB, amendment marked "applied"
```

---

## Simple KMS — Quick Start

The simple KMS stores documents as JSON, auto-enriches them with Claude (summary + tags), and supports semantic search and Q&A.

### Setup

```bash
cd knowledge-management-system
pip install anthropic
export ANTHROPIC_API_KEY=sk-ant-...
```

### CLI Usage

```bash
# Add a document (paste content, press Ctrl+D to finish)
python main.py add "Q3 Sales Report"

# List all documents
python main.py list

# Show full document content
python main.py get <doc-id>

# Semantic search
python main.py search "quarterly revenue"

# Ask a question answered from the knowledge base
python main.py ask "What was the revenue in Q3?"

# Get a high-level overview of the knowledge base
python main.py overview

# Delete a document
python main.py delete <doc-id>
```

### Python API

```python
from kms import KnowledgeBase

kb = KnowledgeBase()                         # stores in knowledge_base.json

# Add a document
doc = kb.add_document("My Policy", "Content here...")
print(doc.id, doc.summary, doc.tags)

# Search
results = kb.search("policy threshold")
for r in results:
    print(r["relevance_score"], r["document"].title)

# Ask a question
answer = kb.ask("What is the maximum allowed threshold?")
print(answer)
```

---

## Regulatory Compliance KMS — Quick Start

The full KMS extracts structured business objects and decision rules from source documents, evaluates them against arbitrary contexts, and maintains a full audit trail.

### Installation

```bash
cd knowledge-management-system
pip install -e .               # installs ai-kms and ai-kms-api CLI scripts
# optional S3 support:
pip install -e '.[s3]'
export ANTHROPIC_API_KEY=sk-ant-...
```

### CLI Usage

```bash
# Ingest a PDF or text file
ai-kms ingest capital_requirements.pdf --title "Basel III Rules" --type regulation

# Ingest from stdin
echo "Customers with credit score >= 700 are approved." | ai-kms ingest-text "Credit Policy"

# Evaluate a context against all active rules
ai-kms decide '{"capital_ratio": 0.09, "leverage_ratio": 0.04}' \
    --question "Does this institution meet capital requirements?"

# List extracted rules
ai-kms rules

# List extracted business objects
ai-kms objects

# List ingested documents
ai-kms docs

# Propose and validate an amendment to a rule
ai-kms amend <rule-id> '{"condition": {"value": 0.10}}' \
    --rationale "Updated regulatory guidance"

# Apply an approved amendment
ai-kms apply-amendment <amendment-id>

# Use a different database file
ai-kms --db /path/to/compliance.db rules
```

### Python API

```python
from ai_skills import KMSClient

kms = KMSClient(db_path="compliance.db")

# Ingest documents
kms.ingest_file("capital_requirements.pdf", title="Basel III Capital Rules")
kms.ingest_text("Entities must hold 8% capital.", title="Capital Rule", doc_type="regulation")

# Evaluate a decision
result = kms.decide(
    context={"capital_ratio": 0.09, "leverage_ratio": 0.04},
    question="Is this institution compliant?"
)
print(result.decision)           # "APPROVE"
print(result.explanation)
for node in result.decision_path:
    fired = "✓" if node.condition_met else "✗"
    print(f"  {fired} {node.rule_name} → {node.outcome}")
for ev in result.evidence:
    print(f'  [{ev.doc_title}] "{ev.verbatim}"')

# Inspect knowledge base
rules = kms.list_rules()
objects = kms.list_business_objects()
docs = kms.list_documents()

# Propose a rule amendment
validation = kms.validate_amendment(
    rule_id=rules[0].id,
    proposed_change={"condition": {"value": 0.10}},
    rationale="Tightened regulatory guidance"
)
if validation.is_valid:
    kms.apply_amendment(validation.amendment_id)

# Context manager (auto-closes DB)
with KMSClient() as kms:
    result = kms.decide({"ratio": 0.09})
```

---

## REST API Reference

Start the server:

```bash
ai-kms-api
# or with options:
KMS_HOST=0.0.0.0 KMS_PORT=8000 KMS_DB_PATH=kms.db ai-kms-api
# hot-reload for development:
KMS_RELOAD=true ai-kms-api
```

Interactive docs at `http://localhost:8000/docs`.

### Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Liveness check |
| `POST` | `/documents/ingest-text` | Ingest a text string |
| `GET` | `/documents` | List all documents |
| `GET` | `/documents/{id}/download` | Stream original file binary |
| `GET` | `/documents/{id}/download-url` | Get presigned download URL |
| `POST` | `/decide` | Evaluate context against all rules |
| `GET` | `/rules` | List decision rules |
| `GET` | `/rules/{id}` | Fetch a single rule |
| `GET` | `/business-objects` | List extracted business objects |
| `POST` | `/amendments/validate` | Validate a proposed rule change |
| `POST` | `/amendments/{id}/apply` | Apply a validated amendment |
| `GET` | `/amendments` | List amendment proposals |
| `POST` | `/batch/decide` | Submit batch decision requests |
| `POST` | `/batch/extract` | Submit batch extraction requests |
| `GET` | `/batch/{id}/status` | Poll batch status |
| `GET` | `/batch/{id}/results` | Retrieve completed batch results |
| `DELETE` | `/batch/{id}` | Cancel an in-progress batch |

### Example: Ingest text

```bash
curl -X POST http://localhost:8000/documents/ingest-text \
  -H "Content-Type: application/json" \
  -d '{"text": "Capital ratio must be >= 8%.", "title": "Capital Rule", "doc_type": "regulation"}'
```

### Example: Evaluate a decision

```bash
curl -X POST http://localhost:8000/decide \
  -H "Content-Type: application/json" \
  -d '{"context": {"capital_ratio": 0.09}, "question": "Is the institution compliant?"}'
```

---

## Batch Processing

Batch processing uses the [Anthropic Batches API](https://docs.anthropic.com/en/docs/build-with-claude/message-batches) to process large workloads at 50% cost, asynchronously (max 100,000 requests or 256 MB per batch, completed within 24 hours).

### Python

```python
from ai_skills.batch import BatchProcessor, DecisionRequest, ExtractionRequest
import anthropic
from ai_skills.db.connection import Database

db = Database("kms.db").connect()
client = anthropic.Anthropic()
processor = BatchProcessor(db=db, client=client)

# Submit a batch of decisions
batch_id = processor.submit_decisions([
    DecisionRequest(context={"capital_ratio": 0.09}, question="Compliant?"),
    DecisionRequest(context={"capital_ratio": 0.05}, question="Compliant?"),
])

# Block until done (polls every 30s, 24h timeout)
status = processor.wait(batch_id)
print(status.succeeded, status.errored)

# Iterate results
for result in processor.results(batch_id):
    print(result.custom_id, result.succeeded, result.data)
```

### REST API

```bash
# Submit batch
curl -X POST http://localhost:8000/batch/decide \
  -H "Content-Type: application/json" \
  -d '{"requests": [{"context": {"ratio": 0.09}, "question": "Compliant?"}]}'

# Poll status
curl http://localhost:8000/batch/msgbatch_.../status

# Retrieve results (only when status = "ended")
curl http://localhost:8000/batch/msgbatch_.../results
```

---

## Storage Backends

Original document binaries can be persisted to a storage backend so they can be downloaded later. If no backend is configured, only extracted text is stored.

### Local filesystem (development)

```bash
export KMS_STORAGE_BACKEND=local
export KMS_STORAGE_LOCAL_DIR=./doc_store   # default
```

### AWS S3

```bash
export KMS_STORAGE_BACKEND=s3
export KMS_STORAGE_S3_BUCKET=my-kms-docs
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
# Optional — for S3-compatible services (MinIO, R2, DigitalOcean Spaces):
export KMS_STORAGE_S3_ENDPOINT=http://localhost:9000
export KMS_STORAGE_S3_REGION=us-east-1
```

Install the S3 extra:

```bash
pip install -e '.[s3]'
```

### Programmatic

```python
from ai_skills.storage import LocalStorage, S3Storage
from ai_skills import KMSClient

# Local
kms = KMSClient(storage=LocalStorage("./doc_store"))

# S3
kms = KMSClient(storage=S3Storage(bucket="my-kms-docs"))
```

---

## Database Schema

The Regulatory KMS uses SQLite with WAL journaling and FTS5 full-text search.

| Table | Description |
|-------|-------------|
| `documents` | Ingested source documents (title, type, content, storage URI) |
| `chunks` | Text windows extracted from documents (with page/section metadata) |
| `chunks_fts` | FTS5 virtual table for full-text search across chunks |
| `business_objects` | Extracted domain entities with attributes and validity ranges |
| `object_sources` | Links business objects back to source chunks |
| `rules` | Decision rules (condition tree JSON + action JSON) |
| `rule_sources` | Links rules back to source chunks with verbatim quotes |
| `decision_log` | Full audit trail of every decision evaluated |
| `amendments` | Rule amendment proposals and validation reports |
| `batch_jobs` | Anthropic Batches API submission records |

The condition tree stored in `rules.condition` supports these node types:

| Type | Description | Key fields |
|------|-------------|------------|
| `comparison` | `field OPERATOR value` | `field`, `operator` (`>=` `<=` `>` `<` `==` `!=`), `value` |
| `membership` | `field in [v1, v2, …]` | `field`, `operator` (`in`/`not_in`), `values` |
| `existence` | field is present/absent | `field`, `present` |
| `and` | all sub-conditions must hold | `conditions` |
| `or` | at least one sub-condition holds | `conditions` |
| `not` | negates a sub-condition | `condition` |

---

## Configuration

| Environment variable | Default | Description |
|---------------------|---------|-------------|
| `ANTHROPIC_API_KEY` | *(required)* | Anthropic API key |
| `KMS_DB_PATH` | `kms.db` | SQLite database file path |
| `KMS_MODEL` | `claude-opus-4-6` | Claude model to use |
| `KMS_HOST` | `0.0.0.0` | API server bind host |
| `KMS_PORT` | `8000` | API server port |
| `KMS_RELOAD` | `false` | Enable uvicorn hot-reload |
| `KMS_STORAGE_BACKEND` | *(unset)* | `local` or `s3`; unset disables file storage |
| `KMS_STORAGE_LOCAL_DIR` | `./doc_store` | Base directory for local storage |
| `KMS_STORAGE_S3_BUCKET` | *(required for s3)* | S3 bucket name |
| `KMS_STORAGE_S3_ENDPOINT` | *(AWS default)* | S3-compatible endpoint URL |
| `KMS_STORAGE_S3_REGION` | `us-east-1` | AWS region |
| `AWS_ACCESS_KEY_ID` | *(IAM role)* | AWS access key |
| `AWS_SECRET_ACCESS_KEY` | *(IAM role)* | AWS secret key |

---

## Running Tests

```bash
cd knowledge-management-system
pip install -e '.[dev]'
pytest tests/
```

The test suite in `tests/test_evaluator.py` covers the condition evaluator (comparison, membership, existence, composite `and`/`or`/`not`) without any LLM calls.
