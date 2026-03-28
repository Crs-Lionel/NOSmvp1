from __future__ import annotations

import os
import uuid
import warnings
from pathlib import Path

import pytest


class LocalTmpPathFactory:
    def __init__(self, base_root: Path):
        self._base_root = base_root
        self._base_root.mkdir(parents=True, exist_ok=True)

    def mktemp(self, basename: str, numbered: bool = True) -> Path:
        suffix = f"_{uuid.uuid4().hex}" if numbered else ""
        path = self._base_root / f"{basename}{suffix}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def getbasetemp(self) -> Path:
        return self._base_root


def pytest_configure(config):
    """Force pytest temp roots into a writable per-session workspace path on Windows.

    The default temp roots used by pytest have been intermittently inaccessible
    in this environment (`%LOCALAPPDATA%\\Temp\\pytest-of-*` and a fixed
    repo-local `.pytest_tmp`). A unique per-session basetemp avoids cross-run
    reuse and keeps temp files inside the workspace.
    """
    if getattr(config.option, "basetemp", None):
        return

    base_root = Path("tests_artifacts")
    base_root.mkdir(parents=True, exist_ok=True)
    config.option.basetemp = str(base_root / f".pytest_tmp_{uuid.uuid4().hex}")


@pytest.hookimpl(wrapper=True)
def pytest_sessionfinish(session, exitstatus):
    """Ignore pytest's temp-dir cleanup PermissionError on Windows.

    This preserves real test failures while preventing session-finish cleanup
    bugs from turning a green run into a harness error.
    """
    try:
        yield
    except PermissionError as exc:
        path_text = str(exc)
        basetemp = str(getattr(session.config.option, "basetemp", ""))
        if os.name == "nt" and (".pytest_tmp" in path_text or basetemp and basetemp in path_text):
            warnings.warn(
                f"Ignoring Windows temp cleanup PermissionError for {path_text}",
                RuntimeWarning,
                stacklevel=1,
            )
            return
        raise


@pytest.fixture(scope="session")
def tmp_path_factory() -> LocalTmpPathFactory:
    return LocalTmpPathFactory(Path("tests_artifacts") / "pytest_tmp_factory")


@pytest.fixture
def tmp_path(tmp_path_factory: LocalTmpPathFactory) -> Path:
    return tmp_path_factory.mktemp("test")
