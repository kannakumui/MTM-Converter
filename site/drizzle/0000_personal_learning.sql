CREATE TABLE learning_sync (
  owner TEXT NOT NULL,
  id TEXT NOT NULL,
  version INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  state TEXT NOT NULL,
  payload TEXT,
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (owner, id)
);
--> statement-breakpoint
CREATE UNIQUE INDEX learning_sync_owner_seq ON learning_sync(owner, seq);
