ALTER TABLE history ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
WITH ordered AS (
    SELECT id, row_number() OVER (PARTITION BY operation ORDER BY id) AS revision FROM history
)
UPDATE history SET revision=(SELECT ordered.revision FROM ordered WHERE ordered.id=history.id);
UPDATE operations SET revision=(SELECT max(revision) FROM history WHERE history.operation=operations.id)
    WHERE EXISTS(SELECT 1 FROM history WHERE history.operation=operations.id);
