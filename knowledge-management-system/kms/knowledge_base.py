"""Core knowledge management system powered by Claude."""

import json
import anthropic
from .storage import Document, Storage


class KnowledgeBase:
    """AI-powered knowledge management system using Claude for enrichment and search."""

    def __init__(self, db_path: str = "knowledge_base.json"):
        self.storage = Storage(db_path)
        self.client = anthropic.Anthropic()
        self.model = "claude-opus-4-6"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_document(self, title: str, content: str) -> Document:
        """Add a document, auto-generating a summary and tags via Claude."""
        print(f"  Enriching document with AI...")
        summary, tags = self._enrich(title, content)
        doc = Document(title=title, content=content, summary=summary, tags=tags)
        self.storage.add(doc)
        print(f"  Saved document: {doc.id}")
        return doc

    def get_document(self, doc_id: str) -> Document | None:
        """Retrieve a document by ID."""
        return self.storage.get(doc_id)

    def update_document(self, doc_id: str, title: str | None = None, content: str | None = None) -> Document | None:
        """Update a document and re-enrich it with Claude."""
        doc = self.storage.get(doc_id)
        if not doc:
            return None
        if title:
            doc.title = title
        if content:
            doc.content = content
        print(f"  Re-enriching document...")
        doc.summary, doc.tags = self._enrich(doc.title, doc.content)
        return self.storage.update(doc)

    def delete_document(self, doc_id: str) -> bool:
        """Delete a document by ID."""
        return self.storage.delete(doc_id)

    def list_documents(self) -> list[Document]:
        """List all documents."""
        return self.storage.list_all()

    def search(self, query: str) -> list[dict]:
        """Semantic search across all documents using Claude."""
        docs = self.storage.list_all()
        if not docs:
            return []

        print(f"  Searching {len(docs)} documents with AI...")
        corpus = "\n\n".join(
            f"[ID: {d.id}]\nTitle: {d.title}\nTags: {', '.join(d.tags)}\nSummary: {d.summary}\nContent excerpt: {d.content[:500]}"
            for d in docs
        )

        prompt = f"""You are a knowledge retrieval assistant. Given a search query and a corpus of documents,
identify the most relevant documents and explain why each is relevant.

Search query: "{query}"

Document corpus:
{corpus}

Return a JSON array of objects with fields:
- id: document ID
- relevance_score: float from 0 to 1 (1 = most relevant)
- reason: one sentence explaining relevance

Only include documents with relevance_score >= 0.3. Sort by score descending.
Return only the JSON array, no other text."""

        with self.client.messages.stream(
            model=self.model,
            max_tokens=2048,
            thinking={"type": "adaptive"},
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            response = stream.get_final_message()

        raw = next(b.text for b in response.content if b.type == "text")
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        results = json.loads(raw)

        doc_map = {d.id: d for d in docs}
        enriched = []
        for r in results:
            doc = doc_map.get(r["id"])
            if doc:
                enriched.append({
                    "document": doc,
                    "relevance_score": r["relevance_score"],
                    "reason": r["reason"],
                })
        return enriched

    def ask(self, question: str) -> str:
        """Answer a question using the knowledge base as context."""
        docs = self.storage.list_all()
        if not docs:
            return "The knowledge base is empty. Add some documents first."

        print(f"  Searching knowledge base for relevant context...")
        context = "\n\n---\n\n".join(
            f"Title: {d.title}\nTags: {', '.join(d.tags)}\n\n{d.content}"
            for d in docs
        )

        prompt = f"""You are a knowledgeable assistant. Answer the following question using ONLY the provided knowledge base content.
If the answer is not found in the knowledge base, say so clearly.

Knowledge Base:
{context}

Question: {question}"""

        with self.client.messages.stream(
            model=self.model,
            max_tokens=4096,
            thinking={"type": "adaptive"},
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            response = stream.get_final_message()

        return next(b.text for b in response.content if b.type == "text")

    def summarize_kb(self) -> str:
        """Generate a high-level summary of the entire knowledge base."""
        docs = self.storage.list_all()
        if not docs:
            return "The knowledge base is empty."

        topics = "\n".join(f"- {d.title}: {d.summary}" for d in docs)
        prompt = f"""Provide a concise, structured overview of this knowledge base containing {len(docs)} document(s).
Highlight key themes, relationships between topics, and any knowledge gaps.

Documents:
{topics}"""

        with self.client.messages.stream(
            model=self.model,
            max_tokens=2048,
            thinking={"type": "adaptive"},
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            response = stream.get_final_message()

        return next(b.text for b in response.content if b.type == "text")

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _enrich(self, title: str, content: str) -> tuple[str, list[str]]:
        """Use Claude to generate a summary and tags for a document."""
        prompt = f"""Analyze the following document and return a JSON object with:
- "summary": a concise 1-2 sentence summary
- "tags": an array of 3-7 relevant keyword tags (lowercase, no spaces, use hyphens)

Title: {title}

Content:
{content}

Return only the JSON object, no other text."""

        with self.client.messages.stream(
            model=self.model,
            max_tokens=512,
            thinking={"type": "adaptive"},
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            response = stream.get_final_message()

        raw = next(b.text for b in response.content if b.type == "text")
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        result = json.loads(raw)
        return result["summary"], result["tags"]
