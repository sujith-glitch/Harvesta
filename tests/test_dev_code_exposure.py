"""
Tests for offline-mode diagnostics and the opt-in DEV_SHOW_CODES helper.

Covers:
  1. Offline mode (conftest default) without DEV_SHOW_CODES:
     - signup reports email_delivery=offline but never exposes the code
     - forgot-password responses stay byte-identical for known/unknown emails
  2. Offline mode with DEV_SHOW_CODES=true:
     - signup returns a dev_verification_code that actually verifies
     - forgot-password returns a dev_reset_token that completes a reset
  3. With a real transport configured (SMTP creds + delivery enabled):
     - dev codes are never exposed even when DEV_SHOW_CODES=true
"""

import os
import sys
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

WORKSPACE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)

import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.services.email_service import EmailService

client = TestClient(app)


@pytest.fixture
def dev_show_codes(monkeypatch):
    """Enable the opt-in dev exposure for a single test."""
    monkeypatch.setenv("DEV_SHOW_CODES", "true")


@pytest.fixture
def smtp_configured(monkeypatch):
    """Pretend a real SMTP transport is configured."""
    monkeypatch.setenv("SMTP_DELIVERY_ENABLED", "true")
    monkeypatch.setenv("SMTP_USERNAME", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-1234")


def _unique_email(prefix="devcode"):
    return f"{prefix}_{uuid.uuid4().hex[:6]}@example.com"


# --- 1. Offline mode without DEV_SHOW_CODES (default) -----------------------

def test_offline_signup_reports_offline_but_hides_code():
    """Signup in offline mode labels email_delivery=offline and never leaks the code."""
    email = _unique_email()
    with patch.object(EmailService, "send_verification_email") as mock_send:
        mock_send.return_value = True
        res = client.post("/api/auth/signup", json={"email": email, "full_name": "Dev Farmer"})
    assert res.status_code == 201
    body = res.json()
    assert body["email_delivery"] == "offline"
    assert "dev_verification_code" not in body
    # The code itself is passed to the (simulated) email sender only.
    assert mock_send.call_args[0][2].isdigit() and len(mock_send.call_args[0][2]) == 4


def test_offline_forgot_password_identical_known_and_unknown():
    """Anti-enumeration: known and unknown emails produce identical JSON offline."""
    email = _unique_email("devcode_known")
    with patch.object(EmailService, "send_verification_email") as mock_send:
        mock_send.return_value = True
        signup_res = client.post("/api/auth/signup", json={"email": email, "full_name": "Dev Farmer"})
        assert signup_res.status_code == 201
        code = mock_send.call_args[0][2]
    otp_res = client.post("/api/auth/verify-registration-otp", json={
        "setup_token": signup_res.json()["setup_token"], "code": code,
    })
    assert otp_res.status_code == 200
    complete = client.post("/api/auth/complete-registration", json={
        "setup_token": signup_res.json()["setup_token"], "password": "password123",
    })
    assert complete.status_code == 200

    with patch.object(EmailService, "send_password_reset_email") as mock_reset:
        mock_reset.return_value = True
        known = client.post("/api/auth/forgot-password", json={"email": email})
        unknown = client.post("/api/auth/forgot-password", json={"email": _unique_email("ghost")})

    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert known.json()["email_delivery"] == "offline"
    assert "dev_reset_token" not in known.json()


# --- 2. Offline mode with DEV_SHOW_CODES=true --------------------------------

def test_dev_code_shown_and_verifies(dev_show_codes):
    """With DEV_SHOW_CODES=true the code is returned and actually verifies."""
    email = _unique_email("devshow")
    with patch.object(EmailService, "send_verification_email") as mock_send:
        mock_send.return_value = True
        res = client.post("/api/auth/signup", json={"email": email, "full_name": "Dev Farmer"})
    assert res.status_code == 201
    body = res.json()
    assert body["email_delivery"] == "offline"
    dev_code = body.get("dev_verification_code")
    assert dev_code and len(dev_code) == 4 and dev_code.isdigit()
    assert dev_code == mock_send.call_args[0][2]

    otp_res = client.post("/api/auth/verify-registration-otp", json={
        "setup_token": body["setup_token"], "code": dev_code,
    })
    assert otp_res.status_code == 200
    assert otp_res.json()["status"] == "ready_for_password"

    complete = client.post("/api/auth/complete-registration", json={
        "setup_token": body["setup_token"], "password": "password123",
    })
    assert complete.status_code == 200

    login_res = client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert login_res.status_code == 200


def test_dev_reset_token_completes_password_reset(dev_show_codes):
    """With DEV_SHOW_CODES=true forgot-password hands back a working token."""
    email = _unique_email("devreset")
    with patch.object(EmailService, "send_verification_email") as mock_send:
        mock_send.return_value = True
        signup_res = client.post("/api/auth/signup", json={"email": email, "full_name": "Dev Farmer"})
        assert signup_res.status_code == 201
        code = signup_res.json()["dev_verification_code"]
    client.post("/api/auth/verify-registration-otp", json={
        "setup_token": signup_res.json()["setup_token"], "code": code,
    })
    client.post("/api/auth/complete-registration", json={
        "setup_token": signup_res.json()["setup_token"], "password": "oldpassword123",
    })

    with patch.object(EmailService, "send_password_reset_email") as mock_reset:
        mock_reset.return_value = True
        forgot_res = client.post("/api/auth/forgot-password", json={"email": email})
    assert forgot_res.status_code == 200
    dev_token = forgot_res.json().get("dev_reset_token")
    assert dev_token and dev_token == mock_reset.call_args[0][2]

    reset_res = client.post("/api/auth/reset-password", json={
        "token": dev_token, "new_password": "newpassword456",
    })
    assert reset_res.status_code == 200

    login_res = client.post("/api/auth/login", json={"email": email, "password": "newpassword456"})
    assert login_res.status_code == 200


# --- 3. Real transport configured: dev exposure stays off --------------------

def test_no_dev_code_with_real_transport(dev_show_codes, smtp_configured):
    """Even with DEV_SHOW_CODES=true a real transport never exposes the code."""
    assert EmailService.delivery_channel() == "smtp"
    email = _unique_email("smtpmode")
    with patch.object(EmailService, "send_verification_email") as mock_send:
        mock_send.return_value = True
        res = client.post("/api/auth/signup", json={"email": email, "full_name": "SMTP Farmer"})
    assert res.status_code == 201
    body = res.json()
    assert body["email_delivery"] == "smtp"
    assert "dev_verification_code" not in body

    # Cooldown bypass helper: registration already "sent" now.
    with patch.object(EmailService, "send_password_reset_email") as mock_reset:
        mock_reset.return_value = True
        forgot_res = client.post("/api/auth/forgot-password", json={"email": email})
    # The account is unverified-pending-password, so reset is only generated for
    # verified users; guard the assertion to the response shape instead.
    assert forgot_res.status_code == 200
    assert "dev_reset_token" not in forgot_res.json()


def test_dev_code_cooldown_does_not_replay_stale_code(dev_show_codes):
    """Inside the 60s resend cooldown no new code is minted and none is exposed."""
    email = _unique_email("cooldown")
    with patch.object(EmailService, "send_verification_email") as mock_send:
        mock_send.return_value = True
        first = client.post("/api/auth/signup", json={"email": email, "full_name": "Cool Farmer"})
        assert first.status_code == 201
        assert first.json()["dev_verification_code"]

        # Immediately re-run signup for the same unverified account: inside cooldown.
        second = client.post("/api/auth/signup", json={"email": email, "full_name": "Cool Farmer"})
        assert second.status_code == 201
        assert second.json()["email_delivery"] == "offline"
        assert "dev_verification_code" not in second.json()
