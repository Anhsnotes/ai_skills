-- SQLite schema for the regulatory compliance KMS
-- Uses FTS5 for full-text search, JSON1 for structured storage
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- ---------------------------------------------------------------------------
-- Source documents
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS documents (
    id          TEXT PRIMARY KEY,
    filename    TEXT NOT NULL,
    title       TEXT NOT NULL,
    doc_type    TEXT NOT NULL DEFAULT 'policy',   -- policy | guidance | regulation | event | analytics
    content     TEXT NOT NULL,
    metadata    TEXT NOT NULL DEFAULT '{}',        -- JSON
    ingested_at TEXT NOT NULL,
    storage_uri TEXT                               -- file:// or s3:// URI of the original binary, NULL if not stored
);

-- ---------------------------------------------------------------------------
-- Text chunks (for evidence tracing)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chunks (
    id           TEXT PRIMARY KEY,
    document_id  TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index  INTEGER NOT NULL,
    text         TEXT NOT NULL,
    page_number  INTEGER,
    section      TEXT
);

-- Full-text search index on chunks
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    text,
    content='chunks',
    content_rowid='rowid'
);

-- Keep FTS in sync
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, text) VALUES (new.rowid, new.text);
END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.rowid, old.text);
END;

-- ---------------------------------------------------------------------------
-- Business objects  (slow-changing domain entities)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS business_objects (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    object_type  TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    attributes   TEXT NOT NULL DEFAULT '{}',  -- JSON
    version      INTEGER NOT NULL DEFAULT 1,
    valid_from   TEXT NOT NULL,
    valid_to     TEXT,                         -- NULL = currently active
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

-- Link business objects back to source chunks
CREATE TABLE IF NOT EXISTS object_sources (
    object_id  TEXT NOT NULL REFERENCES business_objects(id) ON DELETE CASCADE,
    chunk_id   TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
    PRIMARY KEY (object_id, chunk_id)
);

-- ---------------------------------------------------------------------------
-- Decision rules
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rules (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    object_type  TEXT NOT NULL,               -- matches business_objects.object_type
    condition    TEXT NOT NULL,               -- JSON condition tree
    action       TEXT NOT NULL,               -- JSON {outcome, outcome_detail, stop_evaluation}
    priority     INTEGER NOT NULL DEFAULT 0,  -- higher = evaluated first
    status       TEXT NOT NULL DEFAULT 'active',  -- active | deprecated | draft
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

-- Link rules back to source chunks
CREATE TABLE IF NOT EXISTS rule_sources (
    rule_id    TEXT NOT NULL REFERENCES rules(id) ON DELETE CASCADE,
    chunk_id   TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
    verbatim   TEXT NOT NULL,   -- exact quote from the source text
    confidence REAL NOT NULL DEFAULT 1.0,
    PRIMARY KEY (rule_id, chunk_id)
);

-- ---------------------------------------------------------------------------
-- Decision log  (audit trail)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS decision_log (
    id            TEXT PRIMARY KEY,
    question      TEXT NOT NULL DEFAULT '',
    context       TEXT NOT NULL,              -- JSON
    decision      TEXT NOT NULL,
    decision_path TEXT NOT NULL,              -- JSON array of nodes
    evidence      TEXT NOT NULL,              -- JSON array
    explanation   TEXT NOT NULL DEFAULT '',
    logged_at     TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Batch jobs  (tracks Anthropic Batches API submissions)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS batch_jobs (
    id              TEXT PRIMARY KEY,   -- Anthropic batch ID (msgbatch_...)
    batch_type      TEXT NOT NULL,      -- 'decision' | 'extraction'
    status          TEXT NOT NULL DEFAULT 'in_progress',
    request_count   INTEGER NOT NULL DEFAULT 0,
    submitted_at    TEXT NOT NULL,
    completed_at    TEXT
);

-- ---------------------------------------------------------------------------
-- Amendment proposals
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS amendments (
    id                TEXT PRIMARY KEY,
    rule_id           TEXT NOT NULL REFERENCES rules(id),
    proposed_change   TEXT NOT NULL,          -- JSON
    rationale         TEXT NOT NULL DEFAULT '',
    validation_report TEXT,                   -- JSON, populated after validation
    status            TEXT NOT NULL DEFAULT 'pending',  -- pending | validated | applied | rejected
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);
