import json, logging, time
from kafka import KafkaProducer, KafkaConsumer
from .config import settings
from . import observability as obs

logger = logging.getLogger(__name__)
_producer = None

def get_producer() -> KafkaProducer:
    global _producer
    if _producer is None:
        _producer = KafkaProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers.split(","),
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            key_serializer=lambda k: k.encode("utf-8") if k else None,
            acks="all",
            retries=3,
        )
    return _producer

def publish_event(topic: str, key: str, payload: dict):
    try:
        producer = get_producer()
        producer.send(topic, key=key, value=obs.inject_trace(payload))
        producer.flush()
    except Exception:
        obs.KAFKA_PUBLISHED.labels(obs.SERVICE_NAME, topic, "error").inc()
        raise
    obs.KAFKA_PUBLISHED.labels(obs.SERVICE_NAME, topic, "ok").inc()
    logger.info("Published event topic=%s key=%s", topic, key)

def make_consumer(topic: str, group_id: str) -> KafkaConsumer:
    return KafkaConsumer(
        topic,
        bootstrap_servers=settings.kafka_bootstrap_servers.split(","),
        group_id=group_id,
        value_deserializer=lambda v: json.loads(v.decode("utf-8")),
        key_deserializer=lambda k: k.decode("utf-8") if k else None,
        auto_offset_reset="earliest",
        enable_auto_commit=True,
    )

def consume_forever(topic: str, group_id: str, handler, retry_seconds: int = 5):
    """Consume `topic` forever. If Kafka is not reachable yet (startup) or the
    connection drops, wait and reconnect instead of letting the thread die."""
    while True:
        try:
            consumer = make_consumer(topic, group_id)
            logger.info("Consumer group=%s listening on %s", group_id, topic)
            for msg in consumer:
                start = time.perf_counter()
                with obs.consume_span(topic, msg.value):
                    try:
                        handler(msg.value)
                        obs.KAFKA_CONSUMED.labels(obs.SERVICE_NAME, topic, "ok").inc()
                    except Exception:
                        obs.KAFKA_CONSUMED.labels(obs.SERVICE_NAME, topic, "error").inc()
                        logger.exception("Handler failed for message on %s (offset=%s)", topic, msg.offset)
                    finally:
                        obs.KAFKA_HANDLER_LATENCY.labels(obs.SERVICE_NAME, topic).observe(time.perf_counter() - start)
        except Exception as e:
            logger.warning("Kafka consumer error on %s: %s - retry in %ss", topic, e, retry_seconds)
            time.sleep(retry_seconds)
