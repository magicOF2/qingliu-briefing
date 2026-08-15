from backend.app.db import Database


def test_migrations_apply_on_new_database(tmp_path):
    db = Database(tmp_path)
    rows = db.query("SELECT version FROM schema_migrations ORDER BY version")
    assert any(row["version"] == "0001_indexes" for row in rows)
    indexes = db.query(
        "SELECT name FROM sqlite_master WHERE type='index' AND name=?",
        ("idx_read_state_state",),
    )
    assert any(row["name"] == "idx_read_state_state" for row in indexes)
    db.close()
