CREATE TABLE guest_visits(
  context TEXT NOT NULL REFERENCES contexts(slug) ON DELETE CASCADE,
  browser_hash TEXT NOT NULL,
  operation TEXT NOT NULL UNIQUE REFERENCES operations(id) ON DELETE CASCADE,
  PRIMARY KEY(context,browser_hash)
);
ALTER TABLE credentials ADD COLUMN guest_revision INTEGER;
