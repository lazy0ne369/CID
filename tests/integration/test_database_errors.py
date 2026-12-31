import pytest

from investigator.persistence.store import InvalidDatabase, StorageError, initialize


def test_corrupt_database_returns_safe_storage_error(tmp_path) -> None:
    database = tmp_path / "broken.db"
    database.write_bytes(b"this is not an sqlite database")

    with pytest.raises(InvalidDatabase, match="invalid database"):
        initialize(database)


def test_unwritable_parent_returns_safe_storage_error(tmp_path) -> None:
    blocked = tmp_path / "regular-file"
    blocked.write_text("not a directory", encoding="utf-8")

    with pytest.raises(StorageError):
        initialize(blocked / "investigations.db")
