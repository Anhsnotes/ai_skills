"""Orchestrates document ingestion: load → chunk → extract → store."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from pathlib import Path

import anthropic

from ..db.connection import Database
from ..storage import DocumentStorage
from ..models.types import (
    Condition,
    Action,
    ExtractedCondition,
    ExtractionResult,
)
from .chunker import load_text, chunk_text_string
from .extractor import extract_from_chunk


class IngestionPipeline:
    def __init__(
        self,
        db: Database,
        client: anthropic.Anthropic,
        model: str,
        storage: DocumentStorage | None = None,
    ):
        self.db = db
        self.client = client
        self.model = model
        self.storage = storage

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------

    def ingest_file(
        self,
        file_path: str,
        title: str | None = None,
        doc_type: str = "policy",
    ) -> str:
        """Ingest a file (PDF or text).  Returns the new document ID."""
        path = Path(file_path)
        raw_chunks = load_text(file_path)
        resolved_title = title or path.stem.replace("_", " ").title()
        full_text = "\n\n".join(c.text for c in raw_chunks)

        # Upload original binary to object storage (if configured)
        doc_id = str(uuid.uuid4())
        storage_uri: str | None = None
        if self.storage is not None:
            raw_bytes = path.read_bytes()
            import mimetypes
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            storage_uri = self.storage.upload(
                data=raw_bytes,
                key=f"{doc_id}/{path.name}",
                content_type=content_type,
            )

        return self._ingest(
            doc_id=doc_id,
            filename=path.name,
            title=resolved_title,
            doc_type=doc_type,
            content=full_text,
            raw_chunks=raw_chunks,
            storage_uri=storage_uri,
        )

    def ingest_text(
        self,
        text: str,
        title: str,
        doc_type: str = "policy",
        source: str = "manual",
    ) -> str:
        """Ingest a plain-text string.  Returns the new document ID."""
        raw_chunks = chunk_text_string(text)

        doc_id = str(uuid.uuid4())
        storage_uri: str | None = None
        if self.storage is not None:
            storage_uri = self.storage.upload(
                data=text.encode("utf-8"),
                key=f"{doc_id}/{source}.txt",
                content_type="text/plain; charset=utf-8",
            )

        return self._ingest(
            doc_id=doc_id,
            filename=source,
            title=title,
            doc_type=doc_type,
            content=text,
            raw_chunks=raw_chunks,
            storage_uri=storage_uri,
        )

    # ------------------------------------------------------------------
    # Core ingestion logic
    # ------------------------------------------------------------------

    def _ingest(
        self,
        filename,
        title,
        doc_type,
        content,
        raw_chunks,
        doc_id: str | None = None,
        storage_uri: str | None = None,
    ) -> str:
        if doc_id is None:
            doc_id = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()

        # 1. Store document
        self.db.execute(
            "INSERT INTO documents (id, filename, title, doc_type, content, metadata, ingested_at, storage_uri) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (doc_id, filename, title, doc_type, content, "{}", now, storage_uri),
        )

        # 2. Store chunks
        chunk_ids: list[str] = []
        for raw in raw_chunks:
            chunk_id = str(uuid.uuid4())
            chunk_ids.append(chunk_id)
            self.db.execute(
                "INSERT INTO chunks (id, document_id, chunk_index, text, page_number, section) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (chunk_id, doc_id, raw.chunk_index, raw.text, raw.page_number, raw.section),
            )

        self.db.commit()

        # 3. Extract from each chunk and store results
        print(f"  Extracting knowledge from {len(raw_chunks)} chunk(s)…")
        for idx, (raw, chunk_id) in enumerate(zip(raw_chunks, chunk_ids)):
            print(f"    chunk {idx + 1}/{len(raw_chunks)}", end="\r")
            try:
                result: ExtractionResult = extract_from_chunk(self.client, self.model, raw.text)
                self._store_extraction(result, chunk_id, doc_id, raw.page_number, raw.section)
            except Exception as e:
                print(f"\n    Warning: extraction failed for chunk {idx}: {e}")

        print()
        self.db.commit()
        return doc_id

    def _store_extraction(
        self,
        result: ExtractionResult,
        chunk_id: str,
        doc_id: str,
        page_number: int | None,
        section: str | None,
    ):
        now = datetime.utcnow().isoformat()
        today = date.today().isoformat()

        for obj in result.business_objects:
            obj_id = str(uuid.uuid4())
            attrs = {a.name: a.value for a in obj.attributes}
            self.db.execute(
                "INSERT INTO business_objects "
                "(id, name, object_type, description, attributes, version, valid_from, valid_to, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 1, ?, NULL, ?, ?)",
                (
                    obj_id,
                    obj.name,
                    obj.object_type,
                    obj.description,
                    self.db.to_json(attrs),
                    today,
                    now,
                    now,
                ),
            )
            self.db.execute(
                "INSERT INTO object_sources (object_id, chunk_id) VALUES (?, ?)",
                (obj_id, chunk_id),
            )

        for rule in result.rules:
            rule_id = str(uuid.uuid4())
            condition = _to_condition(rule.condition)
            action = Action(
                outcome=rule.outcome_if_met,
                outcome_detail=rule.outcome_detail_if_met,
                stop_evaluation=rule.stop_evaluation_if_met,
            )
            self.db.execute(
                "INSERT INTO rules "
                "(id, name, description, object_type, condition, action, priority, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    rule_id,
                    rule.name,
                    rule.description,
                    rule.object_type,
                    self.db.to_json(condition.model_dump()),
                    self.db.to_json(action.model_dump()),
                    rule.priority,
                    now,
                    now,
                ),
            )
            self.db.execute(
                "INSERT INTO rule_sources (rule_id, chunk_id, verbatim, confidence) "
                "VALUES (?, ?, ?, 1.0)",
                (rule_id, chunk_id, rule.verbatim_text),
            )


# ---------------------------------------------------------------------------
# Convert ExtractedCondition → Condition (validates & normalises)
# ---------------------------------------------------------------------------

def _to_condition(ec: ExtractedCondition) -> Condition:
    if ec.type in ("and", "or"):
        return Condition(
            type=ec.type,
            description=ec.description,
            conditions=[_to_condition(c) for c in ec.conditions],
        )
    if ec.type == "not":
        inner = _to_condition(ec.condition) if ec.condition else Condition(
            type="existence", description="unknown", field="unknown"
        )
        return Condition(type="not", description=ec.description, condition=inner)
    if ec.type == "membership":
        return Condition(
            type="membership",
            description=ec.description,
            field=ec.field,
            operator=ec.operator or "in",
            values=ec.values,
        )
    if ec.type == "existence":
        return Condition(
            type="existence",
            description=ec.description,
            field=ec.field,
            present=ec.present,
        )
    # default: comparison
    return Condition(
        type="comparison",
        description=ec.description,
        field=ec.field,
        operator=ec.operator,
        value=ec.value,
    )
