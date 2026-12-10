-- Runs automatically the first time the database volume is created.
-- pgvector ships with the image but the extension still has to be enabled
-- per database.
CREATE EXTENSION IF NOT EXISTS vector;
