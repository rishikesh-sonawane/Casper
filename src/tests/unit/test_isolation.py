"""If this fails, stop: the other tests would write into the user's real notes and database."""

from src.shared import utils


def test_storage_stays_in_the_temp_folder_even_after_a_reload(tmp_path, monkeypatch):
    for _ in range(2):
        for key in ("obsidian_vault_path", "sqlite_db_path"):
            assert utils.get_setting("storage", key).startswith(str(tmp_path)), key
        monkeypatch.setattr(utils, "_SETTINGS", None)
