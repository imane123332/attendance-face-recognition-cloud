import logging, threading, json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .config import settings, cors_origin_list, check_production_settings
from .observability import setup_observability
from prometheus_client import Counter
from .kafka_utils import make_consumer, consume_forever

logger = logging.getLogger(__name__)
app = FastAPI(title="Notification Service", version="1.0.0")
setup_observability(app, "notification-service", log_level=settings.log_level)
NOTIFICATIONS = Counter("notifications_sent_total", "Notifications sent", ["channel", "result"])

check_production_settings()
app.add_middleware(CORSMiddleware, allow_origins=cors_origin_list(), allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

def send_notification(payload: dict):
    """Demo notification: log + optional webhook/email.
    In production: send email/SMS/push to the teacher with attendance summary."""
    session_id = payload.get("session_id")
    present = payload.get("present")
    absent = payload.get("absent")
    total = payload.get("total")
    msg = f"[NOTIFICATION] Attendance sheet generated for session {session_id}: present={present}, absent={absent}, total={total}"
    logger.info(msg)

    # Optional webhook
    import os, httpx
    webhook = os.getenv("NOTIFY_WEBHOOK_URL")
    if webhook:
        try:
            httpx.post(webhook, json={"text": msg, **{k: v for k, v in payload.items() if k != "_trace"}}, timeout=5)
            NOTIFICATIONS.labels("webhook", "ok").inc()
        except Exception as e:
            NOTIFICATIONS.labels("webhook", "error").inc()
            logger.warning("Webhook failed: %s", e)

    # Demo SMTP (MailHog) - best effort
    try:
        import smtplib
        from email.message import EmailMessage
        em = EmailMessage()
        em["From"] = settings.smtp_from
        em["To"] = "teacher@demo.local"
        em["Subject"] = f"Attendance sheet ready - session {session_id}"
        em.set_content(msg + "\n\nPayload:\n" + json.dumps({k: v for k, v in payload.items() if k != "_trace"}, indent=2))
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as s:
            s.send_message(em)
        NOTIFICATIONS.labels("email", "ok").inc()
        logger.info("Email notification sent via %s:%s", settings.smtp_host, settings.smtp_port)
    except Exception as e:
        NOTIFICATIONS.labels("email", "error").inc()
        logger.info("SMTP notification skipped/failed (non-blocking): %s", e)

def _consumer_loop():
    consume_forever(settings.kafka_topic_sheet_generated, "notification-service", send_notification)

@app.on_event("startup")
def startup():
    t = threading.Thread(target=_consumer_loop, daemon=True)
    t.start()

@app.get("/health")
def health():
    return {"status": "ok", "service": "notification-service"}
