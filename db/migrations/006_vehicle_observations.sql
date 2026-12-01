CREATE TABLE vehicle_observations(
  operation TEXT PRIMARY KEY REFERENCES operations(id) ON DELETE CASCADE,
  plate TEXT NOT NULL,
  model TEXT NOT NULL,
  color TEXT NOT NULL,
  photo TEXT NOT NULL,
  updated TEXT NOT NULL
);
