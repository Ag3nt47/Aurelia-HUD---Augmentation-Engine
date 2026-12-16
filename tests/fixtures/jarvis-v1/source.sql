CREATE TABLE tasks (
  id TEXT, title TEXT, details TEXT, state TEXT, priority INTEGER, created_at TEXT,
  updated_at TEXT, due_at TEXT, due_notified_at TEXT, last_activity_at TEXT, dedupe_key TEXT
);
CREATE TABLE projects (
  id TEXT, title TEXT, summary TEXT, status TEXT, priority INTEGER, progress INTEGER,
  next_action TEXT, tags_json TEXT, accent TEXT, pinned INTEGER, created_at TEXT,
  updated_at TEXT, last_activity_at TEXT
);
INSERT INTO tasks VALUES (
  '22222222-2222-4222-8222-222222222222', 'Verify migration', 'Keep JARVIS untouched',
  'open', 4, '2026-12-16T10:00:00+00:00', '2026-12-16T10:01:00+00:00', NULL, NULL,
  '2026-12-16T10:01:00+00:00', 'migration-check'
);
INSERT INTO projects VALUES (
  '33333333-3333-4333-8333-333333333333', 'Aurelia migration', 'Read-only first slice',
  'active', 5, 20, 'Verify dry run', '["aurelia","migration"]', 'cyan', 1,
  '2026-12-16T09:00:00+00:00', '2026-12-16T10:00:00+00:00',
  '2026-12-16T10:00:00+00:00'
);
