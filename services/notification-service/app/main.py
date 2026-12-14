import logging, threading, json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .kafka_utils import make_consumer

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)
app = FastAPI(title="Notification Service", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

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
            httpx.post(webhook, json={"text": msg, **payload}, timeout=5)
        except Exception as e:
            logger.warning("Webhook failed: %s", e)

    # Demo SMTP (MailHog) - best effort
    try:
        import smtplib
        from email.message import EmailMessage
        em = EmailMessage()
        em["From"] = settings.smtp_from
        em["To"] = "teacher@demo.local"
        em["Subject"] = f"Attendance sheet ready - session {session_id}"
        em.set_content(msg + "\n\nPayload:\n" + json.dumps(payload, indent=2))
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as s:
            s.send_message(em)
        logger.info("Email notification sent via %s:%s", settings.smtp_host, settings.smtp_port)
    except Exception as e:
        logger.info("SMTP notification skipped/failed (non-blocking): %s", e)

def _consumer_loop():
    try:
        consumer = make_consumer(settings.kafka_topic_sheet_generated, "notification-service")
        logger.info("Notification consumer listening on %s", settings.kafka_topic_sheet_generated)
        for msg in consumer:
            send_notification(msg.value)
    except Exception:
        logger.exception("Kafka consumer stopped")

@app.on_event("startup")
def startup():
    t = threading.Thread(target=_consumer_loop, daemon=True)
    t.start()

@app.get("/health")
def health():
    return {"status": "ok", "service": "notification-service"}
