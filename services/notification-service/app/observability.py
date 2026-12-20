"""Observability shared by all microservices (same file in every service).

- Logs   : JSON on stdout (one line per event) with service, session_id and trace_id,
           collected by Grafana Alloy -> Loki. LOG_FORMAT=text for human-readable logs.
- Metrics: Prometheus endpoint GET /metrics (HTTP traffic + business metrics).
- Traces : OpenTelemetry -> OTLP/HTTP (Jaeger), enabled when OTEL_EXPORTER_OTLP_ENDPOINT
           is set. The trace context travels inside Kafka messages ("_trace" field), so one
           trace follows a photo through attendance -> face-recognition -> attendance -> notification.
"""
import contextvars
import json
import logging
import os
import time
from contextlib import contextmanager

from fastapi import Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

SERVICE_NAME = os.getenv("SERVICE_NAME", "service")

# session_id of the attendance session being processed (set by Kafka consumers / handlers)
current_session_id = contextvars.ContextVar("current_session_id", default=None)

# ---------------------------------------------------------------- metrics
HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP requests", ["service", "method", "route", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds", "HTTP request latency", ["service", "method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
KAFKA_PUBLISHED = Counter(
    "kafka_messages_published_total", "Kafka messages published", ["service", "topic", "result"])
KAFKA_CONSUMED = Counter(
    "kafka_messages_consumed_total", "Kafka messages consumed", ["service", "topic", "result"])
KAFKA_HANDLER_LATENCY = Histogram(
    "kafka_message_processing_seconds", "Time to process one Kafka message", ["service", "topic"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60))
SERVICE_INFO = Gauge("service_info", "Static service information", ["service", "version"])


# ---------------------------------------------------------------- logs
class JsonFormatter(logging.Formatter):
    def format(self, record):
        entry = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S") + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "service": SERVICE_NAME,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        sid = current_session_id.get()
        if sid:
            entry["session_id"] = sid
        trace_id = _current_trace_id()
        if trace_id:
            entry["trace_id"] = trace_id
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def _setup_logging(level: str):
    handler = logging.StreamHandler()
    if os.getenv("LOG_FORMAT", "json").lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # uvicorn access logs duplicate our metrics; keep its errors only
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("kafka").setLevel(logging.WARNING)


# ---------------------------------------------------------------- traces
_tracer = None


def _setup_tracing(app):
    global _tracer
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logging.getLogger(__name__).warning("OpenTelemetry not installed: tracing disabled")
        return
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    # the exporter reads OTEL_EXPORTER_OTLP_ENDPOINT and appends /v1/traces
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="health,metrics", exclude_spans=["receive", "send"])
    _tracer = trace.get_tracer(SERVICE_NAME)
    logging.getLogger(__name__).info("Tracing enabled -> %s", endpoint)


def _current_trace_id():
    if _tracer is None:
        return None
    from opentelemetry import trace
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def inject_trace(payload: dict) -> dict:
    """Add the current trace context to a Kafka message (W3C traceparent in "_trace")."""
    if _tracer is None:
        return payload
    from opentelemetry.propagate import inject
    carrier = {}
    inject(carrier)
    return {**payload, "_trace": carrier} if carrier else payload


@contextmanager
def consume_span(topic: str, payload: dict):
    """Context for handling one Kafka message: continues the producer's trace and sets
    session_id for the logs."""
    token = current_session_id.set(payload.get("session_id") if isinstance(payload, dict) else None)
    try:
        if _tracer is None:
            yield
            return
        from opentelemetry.propagate import extract
        from opentelemetry.trace import SpanKind
        ctx = extract(payload.get("_trace") or {}) if isinstance(payload, dict) else None
        with _tracer.start_as_current_span(f"consume {topic}", context=ctx, kind=SpanKind.CONSUMER) as span:
            span.set_attribute("messaging.system", "kafka")
            span.set_attribute("messaging.destination.name", topic)
            if current_session_id.get():
                span.set_attribute("attendance.session_id", current_session_id.get())
            yield
    finally:
        current_session_id.reset(token)


@contextmanager
def span(name: str, **attributes):
    """Child span for a step (e.g. face detection). No-op when tracing is disabled."""
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name) as s:
        for k, v in attributes.items():
            if v is not None:
                s.set_attribute(k, v)
        yield s


# ---------------------------------------------------------------- setup
def setup_observability(app, service_name: str, version: str = "1.0.0", log_level: str = "INFO"):
    global SERVICE_NAME
    SERVICE_NAME = service_name
    _setup_logging(log_level)
    _setup_tracing(app)
    SERVICE_INFO.labels(service_name, version).set(1)

    @app.middleware("http")
    async def _metrics_middleware(request: Request, call_next):
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            # route template (/sessions/{session_id}) and not the raw path: bounded cardinality
            route = getattr(request.scope.get("route"), "path", "unmatched")
            if route != "/metrics":
                HTTP_REQUESTS.labels(service_name, request.method, route, str(status)).inc()
                HTTP_LATENCY.labels(service_name, request.method, route).observe(time.perf_counter() - start)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
