from backend.app.db import Database


def upgrade(db: Database) -> None:
    db.execute("CREATE INDEX IF NOT EXISTS idx_read_state_state ON read_state(state)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_favorites_type_id ON favorites(item_type, item_id)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON background_jobs(status)")
