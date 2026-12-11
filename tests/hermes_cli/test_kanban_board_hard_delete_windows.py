"""Windows regression for #157000: a refused hard delete must not orphan a board.

The gateway holds every board's ``kanban.db`` open, so ``remove_board(...,
archive=False)`` can be refused mid-way by a sharing violation. Before the fix
``shutil.rmtree`` unlinked ``board.json`` (the identity marker) first, so the
board vanished from ``board_exists``/``list_boards`` while its rows survived.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

from hermes_cli import kanban_db as kb
from hermes_cli import kanban_db_connect as kbc

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="NTFS sharing violations are Windows-only"
)


@pytest.fixture
def kanban_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_KANBAN_HOME", str(tmp_path / "kh"))
    for var in ("HERMES_KANBAN_DB", "HERMES_KANBAN_BOARD", "HERMES_HOME"):
        monkeypatch.delenv(var, raising=False)
    kb._INITIALIZED_PATHS.clear()
    yield tmp_path / "kh"
    kb._INITIALIZED_PATHS.clear()


@windows_only
def test_hard_delete_refused_while_db_is_open_keeps_the_board(kanban_home):
    kb.create_board("victim")
    with kbc.connect_closing(board="victim") as conn:
        kb.create_task(conn, title="t1", assignee="dev")

    d = kb.board_dir("victim")
    holder = sqlite3.connect(str(d / "kanban.db"))  # the gateway/worker handle
    try:
        with pytest.raises(PermissionError):
            kb.remove_board("victim", archive=False)

        # The refusal must not have touched the board's identity or its rows.
        assert (d / "board.json").exists(), "board.json was unlinked before the refusal"
        assert kb.board_exists("victim")
        assert "victim" in [b["slug"] for b in kb.list_boards()]
        assert holder.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 1
    finally:
        holder.close()

    # Once the handle is gone the same call completes normally.
    kb.remove_board("victim", archive=False)
    assert not d.exists()
