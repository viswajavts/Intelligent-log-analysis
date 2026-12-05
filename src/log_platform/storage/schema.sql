-- SQLite schema for parsed log data. All timestamps are UTC ISO-8601 text ending in Z.

CREATE TABLE IF NOT EXISTS ingestions (
    id INTEGER PRIMARY KEY,
    source_name TEXT NOT NULL CHECK (length(trim(source_name)) > 0),
    ingested_at TEXT NOT NULL CHECK (ingested_at GLOB '????-??-??T??:??:??*Z'),
    format_name TEXT NOT NULL CHECK (length(trim(format_name)) > 0)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    ingestion_id INTEGER NOT NULL,
    source_line_number INTEGER NOT NULL CHECK (source_line_number > 0),
    timestamp TEXT NOT NULL CHECK (timestamp GLOB '????-??-??T??:??:??*Z'),
    level TEXT NOT NULL CHECK (level IN ('INFO', 'WARN', 'ERROR')),
    service TEXT NOT NULL CHECK (length(trim(service)) > 0),
    event_type TEXT NOT NULL CHECK (length(trim(event_type)) > 0),
    message TEXT NOT NULL CHECK (length(trim(message)) > 0),
    request_id TEXT NOT NULL CHECK (length(trim(request_id)) > 0),
    trace_id TEXT NOT NULL CHECK (length(trim(trace_id)) > 0),
    status_code INTEGER CHECK (status_code IS NULL OR status_code BETWEEN 100 AND 599),
    duration_ms INTEGER CHECK (duration_ms IS NULL OR duration_ms >= 0),
    error_code TEXT CHECK (error_code IS NULL OR length(trim(error_code)) > 0),
    raw_line TEXT NOT NULL,
    FOREIGN KEY (ingestion_id) REFERENCES ingestions(id),
    UNIQUE (ingestion_id, source_line_number)
);

CREATE TABLE IF NOT EXISTS parse_errors (
    id INTEGER PRIMARY KEY,
    ingestion_id INTEGER NOT NULL,
    source_line_number INTEGER NOT NULL CHECK (source_line_number > 0),
    error_code TEXT NOT NULL CHECK (length(trim(error_code)) > 0),
    message TEXT NOT NULL CHECK (length(trim(message)) > 0),
    raw_line TEXT NOT NULL,
    FOREIGN KEY (ingestion_id) REFERENCES ingestions(id),
    UNIQUE (ingestion_id, source_line_number)
);

-- These support the planned time, service, severity, request, and trace lookups.
-- SQLite creates indexes for the UNIQUE constraints above, so no duplicates are added.
CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);
CREATE INDEX IF NOT EXISTS idx_events_service_timestamp ON events(service, timestamp);
CREATE INDEX IF NOT EXISTS idx_events_level_timestamp ON events(level, timestamp);
CREATE INDEX IF NOT EXISTS idx_events_request_id ON events(request_id);
CREATE INDEX IF NOT EXISTS idx_events_trace_id ON events(trace_id);
