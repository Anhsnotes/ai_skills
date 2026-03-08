"""FastAPI application — REST interface for the regulatory compliance KMS."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Optional

import anthropic
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from .batch import BatchProcessor, BatchResult, BatchStatus, DecisionRequest, ExtractionRequest
from .client import KMSClient
from .storage import create_storage_from_env
from .db.connection import Database
from .models.types import (
    AmendmentValidation,
    BusinessObject,
    DecisionResult,
    Document,
    Rule,
)

# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------


class IngestTextRequest(BaseModel):
    text: str
    title: str
    doc_type: str = "policy"
    source: str = "api"


class DecideRequest(BaseModel):
    context: dict[str, Any]
    question: str = ""
    object_type: Optional[str] = None


class ValidateAmendmentRequest(BaseModel):
    rule_id: str
    proposed_change: dict[str, Any]
    rationale: str = ""


class BatchDecideRequest(BaseModel):
    requests: list[DecideRequest]


class BatchExtractRequest(BaseModel):
    texts: list[str]


class BatchSubmitResponse(BaseModel):
    batch_id: str
    request_count: int
    message: str = "Batch submitted. Poll /batch/{batch_id}/status for progress."


class BatchStatusResponse(BaseModel):
    batch_id: str
    processing_status: str
    total: int
    succeeded: int
    errored: int
    canceled: int
    expired: int


class BatchResultItem(BaseModel):
    custom_id: str
    succeeded: bool
    data: Optional[dict[str, Any]] = None
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# App factory & lifespan
# ---------------------------------------------------------------------------


def _require_api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY env var is required")
    return key


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create shared KMS client on startup, clean up on shutdown."""
    db_path = os.environ.get("KMS_DB_PATH", "kms.db")
    api_key = _require_api_key()
    model = os.environ.get("KMS_MODEL", "claude-opus-4-6")

    storage = create_storage_from_env()  # None if KMS_STORAGE_BACKEND not set
    db = Database(db_path).connect()
    client = anthropic.Anthropic(api_key=api_key)
    kms = KMSClient(db_path=db_path, api_key=api_key, model=model, storage=storage)
    batch_processor = BatchProcessor(db=db, client=client, model=model)

    app.state.kms = kms
    app.state.db = db
    app.state.client = client
    app.state.batch_processor = batch_processor

    yield

    kms.close()
    db.close()


app = FastAPI(
    title="Regulatory Compliance KMS API",
    description=(
        "AI-powered knowledge management and decision-support system for regulatory compliance. "
        "Ingest documents, extract rules, evaluate decisions, validate amendments, "
        "and run large workloads via the Batch API."
    ),
    version="0.1.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Dependency helpers
# ---------------------------------------------------------------------------


def get_kms() -> KMSClient:
    return app.state.kms


def get_batch_processor() -> BatchProcessor:
    return app.state.batch_processor


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


@app.get("/health", tags=["system"])
def health():
    """Liveness check."""
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


@app.post("/documents/ingest-text", response_model=Document, tags=["documents"])
def ingest_text(
    req: IngestTextRequest,
    kms: KMSClient = Depends(get_kms),
):
    """
    Ingest a text string into the knowledge base.

    Claude extracts business objects and decision rules from each chunk and
    stores them with full provenance back to the source text.
    """
    try:
        return kms.ingest_text(
            text=req.text,
            title=req.title,
            doc_type=req.doc_type,
            source=req.source,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/documents", response_model=list[Document], tags=["documents"])
def list_documents(kms: KMSClient = Depends(get_kms)):
    """List all ingested documents."""
    return kms.list_documents()


@app.get("/documents/{doc_id}/download", tags=["documents"])
def download_document(doc_id: str, kms: KMSClient = Depends(get_kms)):
    """
    Stream the original document binary (PDF or text file).

    Requires a storage backend to be configured (`KMS_STORAGE_BACKEND` env var).
    Returns the raw bytes with the appropriate `Content-Type` header and a
    `Content-Disposition: attachment` header for browser downloads.
    """
    try:
        data, filename, content_type = kms.get_document_bytes(doc_id)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    import io
    return StreamingResponse(
        io.BytesIO(data),
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/documents/{doc_id}/download-url", tags=["documents"])
def document_download_url(
    doc_id: str,
    expires_in: int = Query(3600, description="URL expiry in seconds (S3 only)"),
    kms: KMSClient = Depends(get_kms),
):
    """
    Get a presigned download URL for the original document binary.

    For S3 backends this is a time-limited HTTPS URL valid for `expires_in` seconds.
    For local storage the `file://` URI is returned — use the `/download` endpoint
    for HTTP access instead.

    Requires a storage backend to be configured.
    """
    try:
        url = kms.get_document_download_url(doc_id, expires_in=expires_in)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {"doc_id": doc_id, "url": url, "expires_in": expires_in}


# ---------------------------------------------------------------------------
# Decisions
# ---------------------------------------------------------------------------


@app.post("/decide", response_model=DecisionResult, tags=["decisions"])
def decide(
    req: DecideRequest,
    kms: KMSClient = Depends(get_kms),
):
    """
    Evaluate all active rules against the provided context.

    Returns a full decision trace including:
    - `decision` — final outcome (APPROVE, DENY, CONDITIONAL, ESCALATE, …)
    - `decision_path` — each rule evaluated and whether it fired
    - `evidence` — verbatim source quotes supporting each rule
    - `explanation` — plain-language summary from Claude
    """
    try:
        return kms.decide(
            context=req.context,
            question=req.question,
            object_type=req.object_type,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------


@app.get("/rules", response_model=list[Rule], tags=["rules"])
def list_rules(
    object_type: Optional[str] = Query(None, description="Filter by object type"),
    status: str = Query("active", description="Rule status: active | deprecated | draft"),
    kms: KMSClient = Depends(get_kms),
):
    """List decision rules stored in the knowledge base."""
    return kms.list_rules(object_type=object_type, status=status)


@app.get("/rules/{rule_id}", response_model=Rule, tags=["rules"])
def get_rule(rule_id: str, kms: KMSClient = Depends(get_kms)):
    """Fetch a single rule by ID."""
    rule = kms.get_rule(rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail=f"Rule {rule_id!r} not found")
    return rule


# ---------------------------------------------------------------------------
# Business objects
# ---------------------------------------------------------------------------


@app.get("/business-objects", response_model=list[BusinessObject], tags=["knowledge"])
def list_business_objects(
    object_type: Optional[str] = Query(None, description="Filter by object type"),
    active_only: bool = Query(True, description="Only return currently active objects"),
    kms: KMSClient = Depends(get_kms),
):
    """List extracted business objects (domain entities with attributes)."""
    return kms.list_business_objects(object_type=object_type, active_only=active_only)


# ---------------------------------------------------------------------------
# Amendments
# ---------------------------------------------------------------------------


@app.post("/amendments/validate", response_model=AmendmentValidation, tags=["amendments"])
def validate_amendment(
    req: ValidateAmendmentRequest,
    kms: KMSClient = Depends(get_kms),
):
    """
    Propose an amendment to a rule and receive a structured validation report.

    Claude analyses the change for conflicts, scenario impacts, side effects,
    and implementation recommendations.
    """
    try:
        return kms.validate_amendment(
            rule_id=req.rule_id,
            proposed_change=req.proposed_change,
            rationale=req.rationale,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/amendments/{amendment_id}/apply", tags=["amendments"])
def apply_amendment(
    amendment_id: str,
    kms: KMSClient = Depends(get_kms),
):
    """
    Apply a previously validated amendment.

    Updates the target rule in-place and marks the amendment as applied.
    Returns the ID of the updated rule.
    """
    try:
        rule_id = kms.apply_amendment(amendment_id)
        return {"rule_id": rule_id, "amendment_id": amendment_id, "status": "applied"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/amendments", tags=["amendments"])
def list_amendments(
    status: Optional[str] = Query(None, description="Filter by status: pending | validated | applied | rejected"),
    kms: KMSClient = Depends(get_kms),
):
    """List amendment proposals."""
    return kms.list_amendments(status=status)


# ---------------------------------------------------------------------------
# Batch API endpoints
# ---------------------------------------------------------------------------


@app.post("/batch/decide", response_model=BatchSubmitResponse, tags=["batch"])
def batch_decide(
    req: BatchDecideRequest,
    processor: BatchProcessor = Depends(get_batch_processor),
):
    """
    Submit a batch of decision queries for asynchronous processing at 50% cost.

    Requests are processed by Claude in the background (typically within 1 hour,
    max 24 hours).  Poll `/batch/{batch_id}/status` to check progress and
    `/batch/{batch_id}/results` to retrieve responses.

    Up to 100,000 requests or 256 MB per batch.
    """
    if not req.requests:
        raise HTTPException(status_code=422, detail="requests list cannot be empty")

    decision_reqs = [
        DecisionRequest(
            context=r.context,
            question=r.question,
            object_type=r.object_type,
        )
        for r in req.requests
    ]

    try:
        batch_id = processor.submit_decisions(decision_reqs)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return BatchSubmitResponse(
        batch_id=batch_id,
        request_count=len(decision_reqs),
    )


@app.post("/batch/extract", response_model=BatchSubmitResponse, tags=["batch"])
def batch_extract(
    req: BatchExtractRequest,
    processor: BatchProcessor = Depends(get_batch_processor),
):
    """
    Submit a batch of knowledge-extraction requests at 50% cost.

    Each text is processed by Claude to extract business objects and decision
    rules.  Poll `/batch/{batch_id}/status` and `/batch/{batch_id}/results`.
    """
    if not req.texts:
        raise HTTPException(status_code=422, detail="texts list cannot be empty")

    extract_reqs = [ExtractionRequest(text=t) for t in req.texts]

    try:
        batch_id = processor.submit_extractions(extract_reqs)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return BatchSubmitResponse(
        batch_id=batch_id,
        request_count=len(extract_reqs),
    )


@app.get("/batch/{batch_id}/status", response_model=BatchStatusResponse, tags=["batch"])
def batch_status(
    batch_id: str,
    processor: BatchProcessor = Depends(get_batch_processor),
):
    """
    Check the processing status of a submitted batch.

    `processing_status` is one of: `in_progress`, `ended`, `canceling`.
    """
    try:
        s = processor.status(batch_id)
    except anthropic.NotFoundError:
        raise HTTPException(status_code=404, detail=f"Batch {batch_id!r} not found")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return BatchStatusResponse(
        batch_id=s.batch_id,
        processing_status=s.processing_status,
        total=s.total,
        succeeded=s.succeeded,
        errored=s.errored,
        canceled=s.canceled,
        expired=s.expired,
    )


@app.get("/batch/{batch_id}/results", response_model=list[BatchResultItem], tags=["batch"])
def batch_results(
    batch_id: str,
    processor: BatchProcessor = Depends(get_batch_processor),
):
    """
    Retrieve results for a completed batch.

    Returns 400 if the batch is still in progress.  Each item contains:
    - `custom_id` — matches your original request ID
    - `succeeded` — whether this individual request succeeded
    - `data.response` — Claude's response text (on success)
    - `error` — error description (on failure)
    """
    try:
        s = processor.status(batch_id)
    except anthropic.NotFoundError:
        raise HTTPException(status_code=404, detail=f"Batch {batch_id!r} not found")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if s.processing_status != "ended":
        raise HTTPException(
            status_code=400,
            detail=f"Batch is still {s.processing_status!r}. "
                   "Poll /batch/{batch_id}/status and retry when status is 'ended'.",
        )

    try:
        items = list(processor.results(batch_id))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return [
        BatchResultItem(
            custom_id=r.custom_id,
            succeeded=r.succeeded,
            data=r.data,
            error=r.error,
        )
        for r in items
    ]


@app.delete("/batch/{batch_id}", tags=["batch"])
def cancel_batch(
    batch_id: str,
    processor: BatchProcessor = Depends(get_batch_processor),
):
    """Request cancellation of an in-progress batch."""
    try:
        s = processor.cancel(batch_id)
    except anthropic.NotFoundError:
        raise HTTPException(status_code=404, detail=f"Batch {batch_id!r} not found")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {
        "batch_id": s.batch_id,
        "processing_status": s.processing_status,
        "message": "Cancellation requested. Batch may still process some requests.",
    }


# ---------------------------------------------------------------------------
# Entrypoint for `ai-kms-api` CLI script
# ---------------------------------------------------------------------------


def run():
    """Run the API server with uvicorn (used by the `ai-kms-api` CLI entry point)."""
    import uvicorn

    host = os.environ.get("KMS_HOST", "0.0.0.0")
    port = int(os.environ.get("KMS_PORT", "8000"))
    reload = os.environ.get("KMS_RELOAD", "false").lower() == "true"

    uvicorn.run(
        "ai_skills.api:app",
        host=host,
        port=port,
        reload=reload,
        log_level="info",
    )


if __name__ == "__main__":
    run()
