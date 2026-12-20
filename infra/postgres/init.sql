-- Runs automatically on first PostgreSQL container initialization.
-- Enables pgvector (for semantic search embeddings) and pg_trgm (for fuzzy title search).
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
