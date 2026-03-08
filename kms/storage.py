"""Local JSON-based document storage for the knowledge management system."""

import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class Document:
    title: str
    content: str
    summary: str = ""
    tags: list[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Document":
        return cls(**data)


class Storage:
    def __init__(self, db_path: str = "knowledge_base.json"):
        self.db_path = Path(db_path)
        self._ensure_db()

    def _ensure_db(self):
        if not self.db_path.exists():
            self.db_path.write_text(json.dumps({"documents": {}}, indent=2))

    def _load(self) -> dict:
        return json.loads(self.db_path.read_text())

    def _save(self, data: dict):
        self.db_path.write_text(json.dumps(data, indent=2))

    def add(self, doc: Document) -> Document:
        data = self._load()
        data["documents"][doc.id] = doc.to_dict()
        self._save(data)
        return doc

    def get(self, doc_id: str) -> Optional[Document]:
        data = self._load()
        raw = data["documents"].get(doc_id)
        return Document.from_dict(raw) if raw else None

    def update(self, doc: Document) -> Document:
        doc.updated_at = datetime.now().isoformat()
        data = self._load()
        data["documents"][doc.id] = doc.to_dict()
        self._save(data)
        return doc

    def delete(self, doc_id: str) -> bool:
        data = self._load()
        if doc_id not in data["documents"]:
            return False
        del data["documents"][doc_id]
        self._save(data)
        return True

    def list_all(self) -> list[Document]:
        data = self._load()
        return [Document.from_dict(d) for d in data["documents"].values()]

    def count(self) -> int:
        return len(self._load()["documents"])
