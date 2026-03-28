"""
Narrative OS — Self-Service Setup Wizard

Guides a new user through configuring their .env file interactively.
Validates each credential before saving.

Usage:
    python scripts/setup_wizard.py               # interactive wizard
    python scripts/setup_wizard.py --validate    # validate existing .env without changing it
    python scripts/setup_wizard.py --non-interactive --env-file /path/to/.env
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
ENV_EXAMPLE_PATH = Path(__file__).resolve().parents[1] / ".env.example"

RESET = "\033[0m"
BOLD = "\033[1m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"


def _c(color: str, text: str) -> str:
    return f"{color}{text}{RESET}"


def _print_header() -> None:
    print()
    print(_c(BOLD, "=" * 60))
    print(_c(BOLD, "  Narrative OS — Setup Wizard"))
    print(_c(BOLD, "=" * 60))
    print()
    print("This wizard will guide you through configuring Narrative OS.")
    print("At each step, press Enter to keep the existing/default value.")
    print()


def _ask(prompt: str, default: str = "", secret: bool = False) -> str:
    display_default = "***" if secret and default else (f"[{default}]" if default else "")
    full_prompt = f"  {prompt} {display_default}: " if display_default else f"  {prompt}: "
    try:
        if secret and default:
            print(full_prompt, end="", flush=True)
            value = input("").strip()
        else:
            value = input(full_prompt).strip()
    except (KeyboardInterrupt, EOFError):
        print("\nSetup cancelled.")
        sys.exit(0)
    return value if value else default


def _confirm(prompt: str, default: bool = True) -> bool:
    default_str = "Y/n" if default else "y/N"
    try:
        answer = input(f"  {prompt} [{default_str}]: ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        return default
    if not answer:
        return default
    return answer in ("y", "yes")


def _ok(msg: str) -> None:
    print(f"  {_c(GREEN, '✓')} {msg}")


def _warn(msg: str) -> None:
    print(f"  {_c(YELLOW, '!')} {msg}")


def _fail(msg: str) -> None:
    print(f"  {_c(RED, '✗')} {msg}")


def _section(title: str) -> None:
    print()
    print(_c(CYAN, f"── {title} " + "─" * max(0, 50 - len(title))))


# ── Validation helpers ────────────────────────────────────────────────────────

def _test_openrouter_key(key: str) -> bool:
    """Test OpenRouter API key with a minimal request."""
    if not key:
        return False
    try:
        import urllib.request, json
        data = json.dumps({
            "model": "qwen/qwen-2.5-7b-instruct",
            "messages": [{"role": "user", "content": "Reply with one word: OK"}],
            "max_tokens": 5,
        }).encode()
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=data,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception:
        return False


def _test_newsapi_key(key: str) -> bool:
    if not key:
        return False
    try:
        import urllib.request
        url = f"https://newsapi.org/v2/top-headlines?country=us&pageSize=1&apiKey={key}"
        with urllib.request.urlopen(url, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def _test_twitter_bearer(token: str) -> bool:
    if not token:
        return False
    try:
        import urllib.request
        req = urllib.request.Request(
            "https://api.twitter.com/2/tweets/search/recent?query=hello&max_results=10",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def _test_youtube_key(key: str) -> bool:
    if not key:
        return False
    try:
        import urllib.request
        url = f"https://www.googleapis.com/youtube/v3/search?part=id&q=test&maxResults=1&key={key}"
        with urllib.request.urlopen(url, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def _test_telegram_bot(token: str) -> bool:
    if not token:
        return False
    try:
        import urllib.request
        url = f"https://api.telegram.org/bot{token}/getMe"
        with urllib.request.urlopen(url, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


# ── Config collection ─────────────────────────────────────────────────────────

def _load_existing_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, val = line.partition("=")
                values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def run_wizard(existing: dict[str, str]) -> dict[str, str]:
    config = dict(existing)

    _print_header()

    # ── Core settings ──────────────────────────────────────────────────────────
    _section("Environment")
    env_choices = {"1": "local", "2": "dev", "3": "prod"}
    current_env = config.get("APP_ENV", "local")
    print(f"  Current: {current_env}")
    print("  Options: 1=local  2=dev  3=prod")
    choice = _ask("Select environment", "1" if current_env == "local" else "2" if current_env == "dev" else "3")
    config["APP_ENV"] = env_choices.get(choice, current_env)
    _ok(f"APP_ENV={config['APP_ENV']}")

    # ── Database ───────────────────────────────────────────────────────────────
    _section("Database")
    print("  Options: 1=SQLite (local dev)  2=PostgreSQL (production)")
    db_choice = _ask("Select database backend", "1" if config.get("DATABASE_BACKEND", "sqlite") == "sqlite" else "2")
    if db_choice == "2":
        config["DATABASE_BACKEND"] = "postgres"
        db_url = _ask("PostgreSQL URL", config.get("DATABASE_URL", "postgresql://narrative:password@localhost:5432/narrative_os"))
        config["DATABASE_URL"] = db_url
        _ok("PostgreSQL selected")
    else:
        config["DATABASE_BACKEND"] = "sqlite"
        _ok("SQLite selected (good for local development)")

    # ── LLM / AI ───────────────────────────────────────────────────────────────
    _section("LLM API (Required for intelligence analysis and content generation)")
    print("  Get your key at: https://openrouter.ai/keys")
    current_key = config.get("OPENROUTER_API_KEY", "")
    key = _ask("OpenRouter API Key", current_key, secret=True)
    if key and key != current_key:
        print("  Testing OpenRouter key...", end=" ", flush=True)
        if _test_openrouter_key(key):
            print(_c(GREEN, "OK"))
            config["OPENROUTER_API_KEY"] = key
        else:
            print(_c(RED, "FAILED"))
            _warn("Key test failed. Check the key or your network connection. Saving anyway.")
            config["OPENROUTER_API_KEY"] = key
    elif key:
        config["OPENROUTER_API_KEY"] = key
        _ok("OpenRouter key kept (not re-tested)")

    # ── News collectors ────────────────────────────────────────────────────────
    _section("News API Keys (optional — each adds more data sources)")

    print("\n  NewsAPI.org — https://newsapi.org (free tier: 100 requests/day)")
    newsapi = _ask("NewsAPI Key", config.get("NEWSAPI_KEY", ""), secret=True)
    if newsapi:
        print("  Testing NewsAPI key...", end=" ", flush=True)
        if _test_newsapi_key(newsapi):
            print(_c(GREEN, "OK"))
        else:
            print(_c(YELLOW, "FAILED (may be rate limited — saving anyway)"))
        config["NEWSAPI_KEY"] = newsapi

    # ── Social media collectors ────────────────────────────────────────────────
    _section("Social Media Collectors (optional — each requires API credentials)")

    if _confirm("Configure Twitter/X collector?", default=False):
        print("  Get your key at: https://developer.twitter.com")
        token = _ask("Twitter Bearer Token", config.get("TWITTER_BEARER_TOKEN", ""), secret=True)
        if token:
            print("  Testing Twitter token...", end=" ", flush=True)
            if _test_twitter_bearer(token):
                print(_c(GREEN, "OK"))
            else:
                print(_c(YELLOW, "FAILED"))
            config["TWITTER_BEARER_TOKEN"] = token
        keywords = _ask("Twitter keywords to track (comma-separated)", config.get("TWITTER_KEYWORDS", ""))
        if keywords:
            config["TWITTER_KEYWORDS"] = keywords

    if _confirm("Configure YouTube collector?", default=False):
        print("  Get your key at: https://console.cloud.google.com → YouTube Data API v3")
        yt_key = _ask("YouTube API Key", config.get("YOUTUBE_API_KEY", ""), secret=True)
        if yt_key:
            print("  Testing YouTube key...", end=" ", flush=True)
            if _test_youtube_key(yt_key):
                print(_c(GREEN, "OK"))
            else:
                print(_c(YELLOW, "FAILED"))
            config["YOUTUBE_API_KEY"] = yt_key
        yt_kw = _ask("YouTube keywords (comma-separated)", config.get("YOUTUBE_KEYWORDS", ""))
        if yt_kw:
            config["YOUTUBE_KEYWORDS"] = yt_kw

    if _confirm("Configure Telegram collector?", default=False):
        print("  Note: Public channels only. No bot token needed for reading.")
        channels = _ask("Telegram channel usernames (comma-separated, no @)",
                        config.get("TELEGRAM_CHANNELS", ""))
        if channels:
            config["TELEGRAM_CHANNELS"] = channels

    # ── Deployment channels ────────────────────────────────────────────────────
    _section("Deployment Channels (for publishing counter-narratives)")

    if _confirm("Configure Twitter publishing?", default=False):
        print("  Requires Twitter API v2 with write access (Elevated tier or higher)")
        tw_api_key = _ask("Twitter API Key", config.get("TWITTER_API_KEY", ""), secret=True)
        tw_api_secret = _ask("Twitter API Secret", config.get("TWITTER_API_SECRET", ""), secret=True)
        tw_access_token = _ask("Twitter Access Token", config.get("TWITTER_ACCESS_TOKEN", ""), secret=True)
        tw_access_secret = _ask("Twitter Access Token Secret", config.get("TWITTER_ACCESS_TOKEN_SECRET", ""), secret=True)
        if tw_api_key:
            config["TWITTER_API_KEY"] = tw_api_key
        if tw_api_secret:
            config["TWITTER_API_SECRET"] = tw_api_secret
        if tw_access_token:
            config["TWITTER_ACCESS_TOKEN"] = tw_access_token
        if tw_access_secret:
            config["TWITTER_ACCESS_TOKEN_SECRET"] = tw_access_secret

    if _confirm("Configure Telegram bot publishing?", default=False):
        print("  Create a bot at: https://t.me/BotFather → /newbot")
        tg_token = _ask("Telegram Bot Token", config.get("TELEGRAM_BOT_TOKEN", ""), secret=True)
        if tg_token:
            print("  Testing Telegram bot token...", end=" ", flush=True)
            if _test_telegram_bot(tg_token):
                print(_c(GREEN, "OK"))
            else:
                print(_c(RED, "FAILED"))
            config["TELEGRAM_BOT_TOKEN"] = tg_token

    # ── Alerting ───────────────────────────────────────────────────────────────
    _section("Alerting (get notified when CRITICAL narratives are detected)")

    webhook = _ask("Slack/webhook URL for CRITICAL alerts",
                   config.get("ALERT_WEBHOOK_URL", ""))
    if webhook:
        config["ALERT_WEBHOOK_URL"] = webhook

    if _confirm("Configure email alerts?", default=False):
        smtp_host = _ask("SMTP host (e.g. smtp.gmail.com)", config.get("SMTP_HOST", ""))
        smtp_port = _ask("SMTP port", config.get("SMTP_PORT", "587"))
        smtp_user = _ask("SMTP username / email", config.get("SMTP_USER", ""))
        smtp_pass = _ask("SMTP password / app password", config.get("SMTP_PASSWORD", ""), secret=True)
        alert_to = _ask("Send alerts to (email address)", config.get("ALERT_EMAIL_TO", ""))
        if smtp_host:
            config["SMTP_HOST"] = smtp_host
            config["SMTP_PORT"] = smtp_port
            config["SMTP_USER"] = smtp_user
            config["SMTP_PASSWORD"] = smtp_pass
            config["ALERT_EMAIL_TO"] = alert_to

    # ── Dashboard credentials ──────────────────────────────────────────────────
    _section("Dashboard Access")

    dash_user = _ask("Dashboard username", config.get("DASHBOARD_USERNAME", "admin"))
    config["DASHBOARD_USERNAME"] = dash_user

    dash_pass = _ask("Dashboard password", config.get("DASHBOARD_PASSWORD", ""), secret=True)
    if dash_pass:
        config["DASHBOARD_PASSWORD"] = dash_pass
    elif not config.get("DASHBOARD_PASSWORD"):
        _warn("No dashboard password set. Dashboard will run without authentication (local only).")

    # ── API keys ───────────────────────────────────────────────────────────────
    _section("API Keys")

    def _gen_key() -> str:
        import secrets
        return secrets.token_urlsafe(32)

    if not config.get("API_ADMIN_KEY"):
        config["API_ADMIN_KEY"] = _gen_key()
        _ok(f"Generated admin API key: {config['API_ADMIN_KEY']}")

    if not config.get("API_VIEWER_KEY"):
        config["API_VIEWER_KEY"] = _gen_key()
        _ok(f"Generated viewer API key: {config['API_VIEWER_KEY']}")

    return config


def _write_env(config: dict[str, str], path: Path) -> None:
    """Write config to .env preserving comments from .env.example."""
    if not ENV_EXAMPLE_PATH.exists():
        # Fallback: write as simple key=value
        lines = []
        for k, v in sorted(config.items()):
            lines.append(f'{k}="{v}"\n')
        path.write_text("".join(lines))
        return

    # Load example structure and fill in values
    example_lines = ENV_EXAMPLE_PATH.read_text().splitlines()
    output_lines = []
    written_keys = set()

    for line in example_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            output_lines.append(line)
            continue
        if "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in config:
                output_lines.append(f'{key}="{config[key]}"')
                written_keys.add(key)
            else:
                output_lines.append(line)

    # Append any config keys not in the example
    extra = {k: v for k, v in config.items() if k not in written_keys}
    if extra:
        output_lines.append("")
        output_lines.append("## Additional configured keys")
        for k, v in sorted(extra.items()):
            output_lines.append(f'{k}="{v}"')

    path.write_text("\n".join(output_lines) + "\n")


def validate_env(path: Path) -> bool:
    print(f"\nValidating: {path}\n")
    if not path.exists():
        _fail(f"{path} not found")
        return False

    config = _load_existing_env(path)
    issues = 0

    checks = [
        ("OPENROUTER_API_KEY", "LLM analysis and counter-narrative generation will not work"),
        ("API_ADMIN_KEY", "API will be unauthenticated"),
        ("API_VIEWER_KEY", "API will be unauthenticated"),
    ]

    for key, warning in checks:
        val = config.get(key, "")
        if not val or val in {"your_key", "replace_me", "changeme", ""}:
            _warn(f"{key} not set — {warning}")
            issues += 1
        else:
            _ok(f"{key} is set")

    db_backend = config.get("DATABASE_BACKEND", "sqlite")
    _ok(f"DATABASE_BACKEND={db_backend}")
    if db_backend == "postgres":
        if not config.get("DATABASE_URL"):
            _fail("DATABASE_BACKEND=postgres but DATABASE_URL is empty")
            issues += 1
        else:
            _ok("DATABASE_URL is set")

    queue_backend = config.get("QUEUE_BACKEND", "memory")
    _ok(f"QUEUE_BACKEND={queue_backend}")
    if queue_backend == "redis":
        if not config.get("QUEUE_REDIS_URL"):
            _fail("QUEUE_BACKEND=redis but QUEUE_REDIS_URL is empty")
            issues += 1
        else:
            _ok("QUEUE_REDIS_URL is set")

    optional_collectors = ["NEWSAPI_KEY", "TWITTER_BEARER_TOKEN", "YOUTUBE_API_KEY"]
    enabled = [k for k in optional_collectors if config.get(k)]
    _ok(f"Collectors with credentials: {len(enabled)}/{len(optional_collectors)} "
        f"({', '.join(enabled) if enabled else 'none — only free sources will be used'})")

    alert_webhook = config.get("ALERT_WEBHOOK_URL", "")
    alert_email = config.get("ALERT_EMAIL_TO", "")
    if alert_webhook or alert_email:
        _ok(f"Alerting configured: {'webhook' if alert_webhook else ''} {'email' if alert_email else ''}")
    else:
        _warn("No alerting configured. Set ALERT_WEBHOOK_URL or SMTP_* for critical notifications.")

    print()
    if issues == 0:
        print(_c(GREEN, "  Configuration looks valid."))
    else:
        print(_c(YELLOW, f"  {issues} issue(s) found. Review warnings above."))
    print()

    return issues == 0


def main():
    parser = argparse.ArgumentParser(description="Narrative OS setup wizard")
    parser.add_argument("--validate", action="store_true",
                        help="Validate existing .env without making changes")
    parser.add_argument("--non-interactive", action="store_true",
                        help="Skip interactive prompts (useful in CI)")
    parser.add_argument("--env-file", default=str(ENV_PATH),
                        help=f"Path to .env file (default: {ENV_PATH})")
    args = parser.parse_args()

    env_path = Path(args.env_file)

    if args.validate:
        ok = validate_env(env_path)
        sys.exit(0 if ok else 1)

    if args.non_interactive:
        print("Non-interactive mode: validating existing config only")
        validate_env(env_path)
        return

    existing = _load_existing_env(env_path)
    config = run_wizard(existing)

    print()
    if _confirm(f"Save configuration to {env_path}?", default=True):
        _write_env(config, env_path)
        _ok(f"Saved: {env_path}")
    else:
        print("  Configuration not saved.")
        return

    print()
    print(_c(BOLD, "  Next steps:"))
    print()
    print("  1. Run health check:")
    print("       python scripts/health_check.py")
    print()
    print("  2. Start the pipeline:")
    print("       python scripts/run_pipeline.py")
    print()
    print("  3. Open the dashboard:")
    print("       streamlit run dashboard.py")
    print()
    print("  4. Or start everything with Docker:")
    print("       docker compose up -d")
    print()
    print(_c(GREEN, "  Setup complete."))
    print()


if __name__ == "__main__":
    main()
