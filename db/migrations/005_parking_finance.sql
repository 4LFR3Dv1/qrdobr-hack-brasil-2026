CREATE TABLE parking_finance(
  operation TEXT PRIMARY KEY REFERENCES operations(id) ON DELETE CASCADE,
  cents INTEGER NOT NULL CHECK(cents>0),
  quoted_at TEXT NOT NULL,
  method TEXT CHECK(method IN ('pix','cartao','dinheiro')),
  paid_at TEXT,
  receipt TEXT UNIQUE,
  CHECK((method IS NULL AND paid_at IS NULL AND receipt IS NULL)
     OR (method IS NOT NULL AND paid_at IS NOT NULL AND receipt IS NOT NULL))
);
