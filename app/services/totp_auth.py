"""
TOTP / MFA authentication for the Narrative OS dashboard.

When DASHBOARD_TOTP_SECRET is set in the environment, dashboard login requires
a valid time-based one-time password (RFC 6238) in addition to the password.

Usage in Streamlit:
    from app.services.totp_auth import require_totp_login

    if not require_totp_login():
        st.stop()          # halt rendering until authenticated

CLI (generate a QR-code URI for Authenticator apps):
    python -m app.services.totp_auth --show-qr
"""

from __future__ import annotations

import os
import sys
from typing import Optional

from app.services.logger import get_logger

logger = get_logger("totp_auth")

_TOTP_ENV_KEY = "DASHBOARD_TOTP_SECRET"
_PASSWORD_ENV_KEY = "DASHBOARD_PASSWORD"
_SESSION_KEY = "_totp_authenticated"
_ISSUER = "NarrativeOS"


def _get_totp_secret() -> Optional[str]:
    secret = os.environ.get(_TOTP_ENV_KEY, "").strip()
    return secret if secret else None


def _get_dashboard_password() -> Optional[str]:
    pw = os.environ.get(_PASSWORD_ENV_KEY, "").strip()
    return pw if pw else None


def verify_totp(token: str, secret: Optional[str] = None) -> bool:
    """Return True if *token* is a valid TOTP code for the configured secret.

    Args:
        token:  6-digit OTP string from the authenticator app.
        secret: Base32 secret. Defaults to env DASHBOARD_TOTP_SECRET.

    Returns:
        True if valid within ±1 time-step window (30 s each side = 90 s total).
    """
    resolved_secret = secret or _get_totp_secret()
    if not resolved_secret:
        return True  # TOTP not configured → treat as pass-through

    try:
        import pyotp  # type: ignore
    except ImportError:
        logger.warning("pyotp not installed — TOTP verification skipped. Run: pip install pyotp")
        return True

    totp = pyotp.TOTP(resolved_secret)
    return totp.verify(token.strip(), valid_window=1)


def get_provisioning_uri(account_name: str = "analyst", secret: Optional[str] = None) -> Optional[str]:
    """Return the otpauth:// URI for registering in an authenticator app."""
    resolved_secret = secret or _get_totp_secret()
    if not resolved_secret:
        return None
    try:
        import pyotp
        totp = pyotp.TOTP(resolved_secret)
        return totp.provisioning_uri(name=account_name, issuer_name=_ISSUER)
    except ImportError:
        return None


def require_totp_login() -> bool:
    """Streamlit integration: show a login form and return True only when
    the user has successfully authenticated.

    Call this at the very top of dashboard.py before any other rendering:

        from app.services.totp_auth import require_totp_login
        if not require_totp_login():
            st.stop()

    Returns:
        True  — user is authenticated (render the dashboard).
        False — login form was shown; caller must call st.stop().
    """
    try:
        import streamlit as st
    except ImportError:
        return True  # Not running in Streamlit context

    totp_secret = _get_totp_secret()
    dashboard_password = _get_dashboard_password()

    # No credentials configured → open access (dev mode)
    if not totp_secret and not dashboard_password:
        return True

    # Check session state
    if st.session_state.get(_SESSION_KEY):
        return True

    # ── Render login form ──────────────────────────────────────────────────────
    st.markdown(
        """
        <style>
        .login-card {
            max-width: 400px;
            margin: 80px auto;
            padding: 2rem;
            background: #1e1e2e;
            border-radius: 12px;
            border: 1px solid #3d3d5c;
        }
        .login-title {
            font-size: 1.5rem;
            font-weight: 700;
            color: #cdd6f4;
            margin-bottom: 1.5rem;
            text-align: center;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.container():
        st.markdown('<div class="login-card"><div class="login-title">🔐 Narrative OS Login</div>', unsafe_allow_html=True)

        if dashboard_password:
            entered_pw = st.text_input("Password", type="password", key="_login_pw")
        else:
            entered_pw = None

        if totp_secret:
            entered_otp = st.text_input(
                "Authenticator Code (6 digits)",
                max_chars=6,
                placeholder="123456",
                key="_login_otp",
            )
        else:
            entered_otp = None

        if st.button("Sign In", use_container_width=True):
            pw_ok = (not dashboard_password) or (entered_pw == dashboard_password)
            otp_ok = (not totp_secret) or verify_totp(entered_otp or "")

            if pw_ok and otp_ok:
                st.session_state[_SESSION_KEY] = True
                st.rerun()
            else:
                st.error("Invalid credentials. Please try again.")

        st.markdown("</div>", unsafe_allow_html=True)

    return False


def generate_secret() -> str:
    """Generate a new random Base32 TOTP secret suitable for .env."""
    try:
        import pyotp
        return pyotp.random_base32()
    except ImportError:
        import base64
        import secrets as _secrets
        raw = _secrets.token_bytes(20)
        return base64.b32encode(raw).decode("ascii").rstrip("=")


# ── CLI helper ─────────────────────────────────────────────────────────────────

def _cli_main() -> None:
    args = sys.argv[1:]

    if "--generate-secret" in args:
        secret = generate_secret()
        print(f"TOTP Secret (add to .env as DASHBOARD_TOTP_SECRET):\n  {secret}")
        return

    if "--show-qr" in args:
        secret = _get_totp_secret()
        if not secret:
            print("DASHBOARD_TOTP_SECRET not set in environment.")
            sys.exit(1)
        uri = get_provisioning_uri()
        print(f"Provisioning URI:\n  {uri}\n")
        try:
            import qrcode  # type: ignore
            qr = qrcode.QRCode()
            qr.add_data(uri)
            qr.print_ascii(invert=True)
        except ImportError:
            print("(Install qrcode[pil] to render a QR code in the terminal)")
        return

    if "--verify" in args:
        idx = args.index("--verify")
        if idx + 1 >= len(args):
            print("Usage: --verify <6-digit-token>")
            sys.exit(1)
        token = args[idx + 1]
        result = verify_totp(token)
        print(f"Token '{token}': {'VALID ✓' if result else 'INVALID ✗'}")
        sys.exit(0 if result else 1)

    print(
        "Usage:\n"
        "  python -m app.services.totp_auth --generate-secret\n"
        "  python -m app.services.totp_auth --show-qr\n"
        "  python -m app.services.totp_auth --verify <token>\n"
    )


if __name__ == "__main__":
    _cli_main()
