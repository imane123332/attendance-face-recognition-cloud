"""Observability module (identical copy in every service): JSON logs, /metrics, Kafka trace context."""
import json
import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "auth-service"))
pytest.importorskip("prometheus_client")
pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import observability as obs  # noqa: E402


def _app():
    app = FastAPI()
    obs.setup_observability(app, "test-service")

    @app.get("/items/{item_id}")
    def item(item_id: str):
        return {"id": item_id}

    @app.get("/boom")
    def boom():
        raise RuntimeError("boom")

    return app


def test_metrics_use_route_template_not_raw_path():
    client = TestClient(_app(), raise_server_exceptions=False)
    for i in range(3):
        assert client.get(f"/items/{i}").status_code == 200
    assert client.get("/boom").status_code == 500
    body = client.get("/metrics").text
    assert 'http_requests_total{method="GET",route="/items/{item_id}",service="test-service",status="200"} 3.0' in body
    assert 'route="/boom",service="test-service",status="500"' in body
    assert "/items/1" not in body            # no high-cardinality raw paths
    assert 'route="/metrics"' not in body    # scrapes are not counted


def test_json_log_contains_service_and_session_id():
    record = logging.LogRecord("app.main", logging.INFO, __file__, 1, "Detected %s faces", (2,), None)
    token = obs.current_session_id.set("1234-session")
    try:
        line = json.loads(obs.JsonFormatter().format(record))
    finally:
        obs.current_session_id.reset(token)
    assert line["msg"] == "Detected 2 faces"
    assert line["level"] == "INFO"
    assert line["service"] == "test-service"
    assert line["session_id"] == "1234-session"


def test_kafka_helpers_are_noops_without_tracing():
    payload = {"session_id": "abc"}
    assert obs.inject_trace(payload) == payload        # no "_trace" when tracing is off
    with obs.consume_span("topic", payload):
        assert obs.current_session_id.get() == "abc"
    assert obs.current_session_id.get() is None
