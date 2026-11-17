"""Run every test offline with temporary databases, graphs, and output artifacts."""

import os
from pathlib import Path
import socket
import sqlite3
import tempfile
from typing import Any, Iterator
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

import dotenv
import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Install guards before collection can import code that loads local secrets."""
    guard = pytest.MonkeyPatch()
    config.add_cleanup(guard.undo)
    guard.setenv("PYTHON_DOTENV_DISABLED", "1")
    guard.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "GOOGLE_MAPS_API_KEY"):
        guard.delenv(key, raising=False)
    guard.setenv("RAIN_LIVE_ENABLED", "0")
    guard.setenv("AI_NARRATION_ENABLED", "0")

    def deny_network(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("Network access is forbidden in the offline test suite", pytrace=False)

    # Streamlit AppTest creates an asyncio socketpair on Windows. Permit only
    # loopback connections for this local IPC; external traffic stays blocked.
    real_socket_connect = socket.socket.connect

    def local_ipc_connect(sock: socket.socket, address: Any) -> Any:
        if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
            return real_socket_connect(sock, address)
        return deny_network(sock, address)

    guard.setattr(socket.socket, "connect", local_ipc_connect)
    for method in ("connect_ex", "sendto"):
        guard.setattr(socket.socket, method, deny_network)
    guard.setattr(socket, "create_connection", deny_network)
    guard.setattr(socket, "getaddrinfo", deny_network)

    real_connect = sqlite3.connect
    temporary_root = Path(tempfile.gettempdir()).resolve()

    def temporary_sqlite(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        """Fail closed for persistent databases, including explicit repository paths."""
        name = os.fsdecode(database)
        if name != ":memory:":
            path_name = url2pathname(unquote(urlsplit(name).path)) if name.startswith("file:") else name
            path = Path(path_name).resolve()
            if not path.is_relative_to(temporary_root):
                pytest.fail(f"SQLite must use a temporary path, got: {name}", pytrace=False)
        return real_connect(database, *args, **kwargs)

    guard.setattr(sqlite3, "connect", temporary_sqlite)


@pytest.fixture(scope="session", autouse=True)
def temporary_session_directory(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Protect default relative paths even in module/session-scoped fixtures."""
    with pytest.MonkeyPatch.context() as patch:
        root = tmp_path_factory.mktemp("offline-session")
        patch.chdir(root)
        yield root


@pytest.fixture(autouse=True)
def temporary_test_directory(
    temporary_session_directory: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Give each test fresh defaults; relative HTML/CSV/GraphML stay temporary."""
    monkeypatch.chdir(tmp_path)
