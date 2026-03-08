"""Batch processing layer — submits bulk Claude requests at 50% cost via the Batches API."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterator

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

from .db.connection import Database
from .engine.decision import DecisionEngine
from .ingestion.extractor import _SYSTEM as _EXTRACT_SYSTEM, _USER_TEMPLATE as _EXTRACT_TEMPLATE
from .models.types import DecisionResult, ExtractionResult

DEFAULT_MODEL = "claude-opus-4-6"
_POLL_INTERVAL = 30  # seconds between status checks


# ---------------------------------------------------------------------------
# Public data classes
# ---------------------------------------------------------------------------


@dataclass
class DecisionRequest:
    """A single decision request for batch processing."""
    context: dict[str, Any]
    question: str = ""
    object_type: str | None = None
    custom_id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass
class ExtractionRequest:
    """A single extraction request for batch processing."""
    text: str
    custom_id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass
class BatchResult:
    """Result for a single item in a batch."""
    custom_id: str
    succeeded: bool
    data: dict[str, Any] | None = None
    error: str | None = None


@dataclass
class BatchStatus:
    """Current state of a submitted batch."""
    batch_id: str
    processing_status: str          # "in_progress" | "ended" | "canceling"
    total: int = 0
    succeeded: int = 0
    errored: int = 0
    canceled: int = 0
    expired: int = 0


# ---------------------------------------------------------------------------
# BatchProcessor
# ---------------------------------------------------------------------------


class BatchProcessor:
    """
    Submits large sets of Claude requests via the Batches API (50% cheaper,
    async, up to 100 000 requests or 256 MB per batch).

    Typical flow::

        processor = BatchProcessor(db=..., client=..., model=...)

        # Submit a batch of decisions
        batch_id = processor.submit_decisions([
            DecisionRequest(context={"capital_ratio": 0.09}, question="..."),
            DecisionRequest(context={"capital_ratio": 0.05}),
        ])

        # Poll until done
        status = processor.wait(batch_id)

        # Retrieve results
        for result in processor.results(batch_id):
            print(result.custom_id, result.succeeded, result.data)
    """

    def __init__(
        self,
        db: Database,
        client: anthropic.Anthropic,
        model: str = DEFAULT_MODEL,
    ):
        self._db = db
        self._client = client
        self._model = model
        self._engine = DecisionEngine(db, client, model)

    # ------------------------------------------------------------------
    # Decision batches
    # ------------------------------------------------------------------

    def submit_decisions(self, requests: list[DecisionRequest]) -> str:
        """
        Submit a batch of decision queries.

        Each request uses Claude to evaluate rules and generate an explanation.
        Returns the Anthropic batch ID — use :meth:`status` / :meth:`wait` /
        :meth:`results` to track and retrieve results.
        """
        batch_requests = []
        # Store request metadata for later result reconstruction
        request_meta: dict[str, DecisionRequest] = {}

        for req in requests:
            rules = self._engine._load_rules(req.object_type)
            if not rules:
                # No rules — Claude will just explain there are none
                context_summary = str(req.context)
                prompt = (
                    f"Context: {context_summary}\n"
                    f"Question: {req.question or 'Should this be approved?'}\n\n"
                    "No decision rules are currently configured. Summarise the context and "
                    "state that no determination can be made."
                )
            else:
                # Build a prompt that lets Claude reason and explain
                rules_summary = "\n".join(
                    f"- Rule '{r.name}' ({r.object_type}): {r.condition.description} → {r.action.outcome}"
                    for r in rules[:20]  # cap to avoid prompt bloat
                )
                prompt = (
                    f"Context: {req.context}\n"
                    f"Question: {req.question or 'Evaluate all rules against this context.'}\n\n"
                    f"Active rules:\n{rules_summary}\n\n"
                    "For each rule, state whether its condition is met in this context and what "
                    "outcome it produces. Then give the final overall decision and a plain-language "
                    "explanation (3-5 sentences)."
                )

            batch_requests.append(Request(
                custom_id=req.custom_id,
                params=MessageCreateParamsNonStreaming(
                    model=self._model,
                    max_tokens=1024,
                    thinking={"type": "adaptive"},
                    system=(
                        "You are a regulatory compliance analyst. Be concise and precise. "
                        "Always state the final outcome explicitly."
                    ),
                    messages=[{"role": "user", "content": prompt}],
                ),
            ))
            request_meta[req.custom_id] = req

        batch = self._client.messages.batches.create(requests=batch_requests)
        self._save_batch_meta(batch.id, "decision", request_meta)
        return batch.id

    # ------------------------------------------------------------------
    # Extraction batches
    # ------------------------------------------------------------------

    def submit_extractions(self, requests: list[ExtractionRequest]) -> str:
        """
        Submit a batch of knowledge-extraction requests.

        Each request uses Claude to extract business objects and decision rules
        from a text chunk.  Returns the Anthropic batch ID.
        """
        batch_requests = [
            Request(
                custom_id=req.custom_id,
                params=MessageCreateParamsNonStreaming(
                    model=self._model,
                    max_tokens=4096,
                    system=_EXTRACT_SYSTEM,
                    messages=[{"role": "user", "content": _EXTRACT_TEMPLATE.format(text=req.text)}],
                ),
            )
            for req in requests
        ]

        batch = self._client.messages.batches.create(requests=batch_requests)
        request_meta = {req.custom_id: req for req in requests}
        self._save_batch_meta(batch.id, "extraction", request_meta)
        return batch.id

    # ------------------------------------------------------------------
    # Status & results
    # ------------------------------------------------------------------

    def status(self, batch_id: str) -> BatchStatus:
        """Return the current processing status of a batch."""
        b = self._client.messages.batches.retrieve(batch_id)
        rc = b.request_counts
        return BatchStatus(
            batch_id=batch_id,
            processing_status=b.processing_status,
            total=rc.processing + rc.succeeded + rc.errored + rc.canceled + rc.expired,
            succeeded=rc.succeeded,
            errored=rc.errored,
            canceled=rc.canceled,
            expired=rc.expired,
        )

    def wait(
        self,
        batch_id: str,
        poll_interval: int = _POLL_INTERVAL,
        timeout: int = 86_400,  # 24 hours
    ) -> BatchStatus:
        """
        Block until the batch completes (or times out).

        Args:
            batch_id:      Batch to monitor.
            poll_interval: Seconds between API polls (default 30).
            timeout:       Maximum seconds to wait (default 24 h).

        Returns:
            :class:`BatchStatus` with final counts.
        """
        elapsed = 0
        while elapsed < timeout:
            s = self.status(batch_id)
            if s.processing_status == "ended":
                return s
            time.sleep(poll_interval)
            elapsed += poll_interval
        raise TimeoutError(f"Batch {batch_id} did not complete within {timeout}s")

    def results(self, batch_id: str) -> Iterator[BatchResult]:
        """
        Iterate over results for a completed batch.

        Each item is a :class:`BatchResult` with ``custom_id``, ``succeeded``,
        ``data`` (parsed response text), and ``error``.
        """
        for item in self._client.messages.batches.results(batch_id):
            if item.result.type == "succeeded":
                text = next(
                    (b.text for b in item.result.message.content if b.type == "text"),
                    "",
                )
                yield BatchResult(
                    custom_id=item.custom_id,
                    succeeded=True,
                    data={"response": text},
                )
            elif item.result.type == "errored":
                err = item.result.error
                yield BatchResult(
                    custom_id=item.custom_id,
                    succeeded=False,
                    error=f"{err.type}: {getattr(err, 'message', str(err))}",
                )
            elif item.result.type == "canceled":
                yield BatchResult(
                    custom_id=item.custom_id,
                    succeeded=False,
                    error="canceled",
                )
            else:  # expired
                yield BatchResult(
                    custom_id=item.custom_id,
                    succeeded=False,
                    error="expired — resubmit",
                )

    def cancel(self, batch_id: str) -> BatchStatus:
        """Request cancellation of a running batch."""
        b = self._client.messages.batches.cancel(batch_id)
        rc = b.request_counts
        return BatchStatus(
            batch_id=batch_id,
            processing_status=b.processing_status,
            total=rc.processing + rc.succeeded + rc.errored + rc.canceled + rc.expired,
            succeeded=rc.succeeded,
            errored=rc.errored,
            canceled=rc.canceled,
            expired=rc.expired,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _save_batch_meta(
        self,
        batch_id: str,
        batch_type: str,
        request_meta: dict,
    ):
        """Persist lightweight batch metadata to SQLite for later reference."""
        import json
        from datetime import datetime

        self._db.execute(
            "INSERT OR IGNORE INTO batch_jobs "
            "(id, batch_type, status, request_count, submitted_at) "
            "VALUES (?, ?, 'in_progress', ?, ?)",
            (
                batch_id,
                batch_type,
                len(request_meta),
                datetime.utcnow().isoformat(),
            ),
        )
        self._db.commit()
