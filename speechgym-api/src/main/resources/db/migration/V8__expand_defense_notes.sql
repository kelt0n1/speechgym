-- Scientific terminology, definitions and committee requirements need more context.
-- Increasing varchar length preserves all existing notes.
ALTER TABLE sessions ALTER COLUMN notes TYPE VARCHAR(20000);
