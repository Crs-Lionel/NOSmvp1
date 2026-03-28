import json
import os
import re
import sys
from pathlib import Path

# allow imports from project root
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.config.settings import ENV_PATH, PROJECT_ROOT, get_settings, validate_runtime_config


SUSPECT_PATTERNS = [
    re.compile(r"sk-or-v1-[A-Za-z0-9]+"),
    re.compile(r"hf_[A-Za-zA-Z0-9]{20,}"),
    re.compile(r"OPENROUTER_API_KEY\s*=\s*[\"'][^\"']+[\"']"),
]

IGNORE_DIRS = {".git", "venv", "__pycache__", "tests_artifacts", ".pytest_tmp"}
IGNORE_SUFFIXES = {".db", ".pyc", ".pyo", ".log"}


def run_security_audit():
    settings = get_settings()

    results = {
        "env_file_present": ENV_PATH.exists(),
        "runtime_config_valid": True,
        "findings": [],
        "checked_files": 0,
    }

    try:
        validate_runtime_config(require_openrouter=False)
    except Exception as exc:
        results["runtime_config_valid"] = False
        results["findings"].append(
            {
                "type": "runtime_config",
                "message": str(exc),
            }
        )

    if settings.openrouter_api_key.strip().lower() in {"", "your_key", "replace_me", "changeme", "test-key"}:
        results["findings"].append(
            {
                "type": "secret_config",
                "message": "OPENROUTER_API_KEY is missing or still set to a placeholder value.",
            }
        )

    for path in _iter_files(PROJECT_ROOT):
        results["checked_files"] += 1
        text = _read_text(path)
        if text is None:
            continue

        for pattern in SUSPECT_PATTERNS:
            for match in pattern.finditer(text):
                results["findings"].append(
                    {
                        "type": "secret_pattern",
                        "file": str(path.relative_to(PROJECT_ROOT)),
                        "match": match.group(0)[:40],
                    }
                )

    print(json.dumps(results, indent=2))


def _iter_files(root: Path):
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORE_DIRS for part in path.parts):
            continue
        if path.suffix.lower() in IGNORE_SUFFIXES:
            continue
        yield path


def _read_text(path: Path):
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None


if __name__ == "__main__":
    run_security_audit()
