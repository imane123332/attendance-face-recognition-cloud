"""notification-service : e-mail et webhook, sans fuite du contexte de trace interne."""
import pytest

pytest.importorskip("kafka")
pytest.importorskip("httpx")

from app import main  # noqa: E402

PAYLOAD = {"session_id": "s1", "module_id": "m1", "present": 2, "absent": 1, "total": 3,
           "_trace": {"traceparent": "00-abc-def-01"}}


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def test_email_and_webhook_without_trace_context(monkeypatch):
    import smtplib

    import httpx

    posts = []
    FakeSMTP.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(httpx, "post", lambda url, json, timeout: posts.append((url, json)))
    monkeypatch.setenv("NOTIFY_WEBHOOK_URL", "http://hook.local/x")

    main.send_notification(dict(PAYLOAD))

    assert len(FakeSMTP.sent) == 1
    mail = FakeSMTP.sent[0]
    assert "s1" in mail["Subject"]
    body = mail.get_content()
    assert "present=2, absent=1, total=3" in body and "traceparent" not in body
    url, json_body = posts[0]
    assert url == "http://hook.local/x" and "_trace" not in json_body and json_body["present"] == 2


def test_smtp_failure_does_not_raise(monkeypatch):
    import smtplib

    def broken(*a, **k):
        raise OSError("smtp down")

    monkeypatch.setattr(smtplib, "SMTP", broken)
    monkeypatch.delenv("NOTIFY_WEBHOOK_URL", raising=False)
    main.send_notification(dict(PAYLOAD))  # best effort : ne bloque pas le consumer Kafka


def test_health():
    from fastapi.testclient import TestClient
    assert TestClient(main.app).get("/health").json()["service"] == "notification-service"
