"""API endpoint tests against the public backend URL for Phase 1 WhatsApp MVP."""
import os
import re
import subprocess
import time
import requests
import pytest

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://campaign-test-1.preview.emergentagent.com").rstrip("/")
OWNER_EMAIL = "owner@wappyapp.com"
OWNER_PASSWORD = "OwnerPass123!"


@pytest.fixture(scope="module")
def session():
    s = requests.Session()
    return s


@pytest.fixture(scope="module")
def auth_session(session):
    r = session.post(f"{BASE_URL}/api/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    assert r.status_code == 200, r.text
    return session


# -- Public endpoints --
def test_openapi_public():
    r = requests.get(f"{BASE_URL}/api/openapi.json")
    assert r.status_code == 200
    assert "openapi" in r.json()


# -- Auth --
def test_login_sets_cookie(session):
    r = session.post(f"{BASE_URL}/api/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    assert r.status_code == 200
    data = r.json()
    assert data.get("user", {}).get("email") == OWNER_EMAIL
    # httpOnly cookie set
    assert "access_token" in session.cookies.get_dict()


def test_me_with_cookie(auth_session):
    r = auth_session.get(f"{BASE_URL}/api/auth/me")
    assert r.status_code == 200
    body = r.json()
    user = body.get("user", body)
    assert user["email"] == OWNER_EMAIL


def test_me_without_cookie():
    r = requests.get(f"{BASE_URL}/api/auth/me")
    assert r.status_code == 401


def test_signup_blocked():
    r = requests.post(f"{BASE_URL}/api/auth/signup", json={
        "email": "newuser@example.com", "password": "TestPass123!", "name": "New"
    })
    assert r.status_code == 403
    assert "Registration is closed" in r.text


# -- WhatsApp settings --
def test_settings_status(auth_session):
    r = auth_session.get(f"{BASE_URL}/api/settings/whatsapp/status")
    assert r.status_code == 200
    d = r.json()
    assert d["status"] == "not_configured"
    assert d["phone_number_id"] == ""
    assert d["business_account_id"] == ""
    assert d["graph_api_version"] == "v23.0"
    assert d["webhook_url"].endswith("/api/whatsapp/webhook")
    assert d["verify_token_configured"] is False
    assert d["app_secret_configured"] is False
    assert "not configured" in d.get("message", "").lower()


def test_settings_test_connection(auth_session):
    r = auth_session.post(f"{BASE_URL}/api/settings/whatsapp/test-connection")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is False
    assert d["status"] == "not_configured"


def test_send_test_message_empty_creds(auth_session):
    r = auth_session.post(f"{BASE_URL}/api/settings/whatsapp/send-test-message", json={
        "recipient": "15550001111", "message_type": "text", "text": "hi"
    })
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is False


def test_sync_templates_empty_creds(auth_session):
    r = auth_session.post(f"{BASE_URL}/api/settings/whatsapp/sync-templates")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is False
    assert d.get("synced", 0) == 0


def test_templates_list(auth_session):
    r = auth_session.get(f"{BASE_URL}/api/settings/whatsapp/templates")
    assert r.status_code == 200
    d = r.json()
    assert "templates" in d
    assert isinstance(d["templates"], list)


def test_demo_data_remove(auth_session):
    r = auth_session.post(f"{BASE_URL}/api/settings/demo-data/remove")
    assert r.status_code == 200
    d = r.json()
    assert "removed" in d


# -- Webhook --
def test_webhook_get_wrong_token():
    r = requests.get(f"{BASE_URL}/api/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "123"
    })
    assert r.status_code == 403


def test_webhook_post_missing_app_secret():
    # META_APP_SECRET is empty in .env
    r = requests.post(f"{BASE_URL}/api/whatsapp/webhook", json={"entry": []},
                      headers={"X-Hub-Signature-256": "sha256=abc"})
    assert r.status_code == 503


# -- Forgot/Reset flow (run last, resets password back) --
def test_forgot_reset_flow():
    # Forgot
    r = requests.post(f"{BASE_URL}/api/auth/forgot-password", json={"email": OWNER_EMAIL})
    assert r.status_code == 200
    body = r.json()
    assert "If an account exists" in body.get("message", "")
    # ensure no token in response
    assert "token" not in str(body).lower() or body.get("token") is None
    text = str(body)
    assert "reset" not in text.lower() or "reset link has been generated" in text.lower()

    time.sleep(0.5)
    # Extract token from backend logs
    log_output = subprocess.run(
        ["tail", "-n", "500", "/var/log/supervisor/backend.err.log"],
        capture_output=True, text=True
    ).stdout + subprocess.run(
        ["tail", "-n", "500", "/var/log/supervisor/backend.out.log"],
        capture_output=True, text=True
    ).stdout

    # Find latest reset token in logs
    tokens = re.findall(r"PASSWORD_RESET[^\n]*?token[=:\s]+([A-Za-z0-9_\-\.]+)", log_output, re.IGNORECASE)
    if not tokens:
        # Try alternative patterns
        tokens = re.findall(r"reset[_-]?token[=:\s\"']+([A-Za-z0-9_\-\.]{20,})", log_output, re.IGNORECASE)
    if not tokens:
        tokens = re.findall(r"reset-password\?token=([A-Za-z0-9_\-\.]+)", log_output)
    assert tokens, f"No reset token found in logs. Last 2000 chars: {log_output[-2000:]}"
    token = tokens[-1]

    new_password = "TempPass123!"
    r = requests.post(f"{BASE_URL}/api/auth/reset-password", json={"token": token, "new_password": new_password})
    assert r.status_code == 200, r.text

    # Login with new password
    s = requests.Session()
    r = s.post(f"{BASE_URL}/api/auth/login", json={"email": OWNER_EMAIL, "password": new_password})
    assert r.status_code == 200

    # Reset back to original
    r = requests.post(f"{BASE_URL}/api/auth/forgot-password", json={"email": OWNER_EMAIL})
    assert r.status_code == 200
    time.sleep(0.5)
    log_output = subprocess.run(
        ["tail", "-n", "500", "/var/log/supervisor/backend.err.log"],
        capture_output=True, text=True
    ).stdout + subprocess.run(
        ["tail", "-n", "500", "/var/log/supervisor/backend.out.log"],
        capture_output=True, text=True
    ).stdout
    tokens = re.findall(r"PASSWORD_RESET[^\n]*?token[=:\s]+([A-Za-z0-9_\-\.]+)", log_output, re.IGNORECASE)
    if not tokens:
        tokens = re.findall(r"reset-password\?token=([A-Za-z0-9_\-\.]+)", log_output)
    assert tokens, "No token in logs for restore"
    token = tokens[-1]
    r = requests.post(f"{BASE_URL}/api/auth/reset-password", json={"token": token, "new_password": OWNER_PASSWORD})
    assert r.status_code == 200

    # Confirm original password works
    s2 = requests.Session()
    r = s2.post(f"{BASE_URL}/api/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    assert r.status_code == 200


def test_logout_clears_cookie():
    s = requests.Session()
    s.post(f"{BASE_URL}/api/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    assert "access_token" in s.cookies.get_dict()
    r = s.post(f"{BASE_URL}/api/auth/logout")
    assert r.status_code == 200
    # After logout, /me should be 401
    r = s.get(f"{BASE_URL}/api/auth/me")
    assert r.status_code == 401
