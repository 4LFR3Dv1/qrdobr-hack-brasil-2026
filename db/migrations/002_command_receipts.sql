ALTER TABLE operations ADD COLUMN revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1);
CREATE TABLE command_receipts (
    workspace TEXT NOT NULL REFERENCES workspaces ON DELETE CASCADE,
    scope TEXT NOT NULL,
    nonce TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    response TEXT NOT NULL,
    status INTEGER NOT NULL,
    PRIMARY KEY(workspace, scope, nonce)
);
CREATE INDEX operations_context_idx ON operations(context);
CREATE INDEX history_operation_idx ON history(operation, id);
