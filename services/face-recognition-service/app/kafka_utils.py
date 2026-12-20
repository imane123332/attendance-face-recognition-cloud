import json, logging
from kafka import KafkaProducer, KafkaConsumer
from .config import settings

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
    producer = get_producer()
    producer.send(topic, key=key, value=payload)
    producer.flush()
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
    import time
    while True:
        try:
            consumer = make_consumer(topic, group_id)
            logger.info("Consumer group=%s listening on %s", group_id, topic)
            for msg in consumer:
                try:
                    handler(msg.value)
                except Exception:
                    logger.exception("Handler failed for message on %s (offset=%s)", topic, msg.offset)
        except Exception as e:
            logger.warning("Kafka consumer error on %s: %s - retry in %ss", topic, e, retry_seconds)
            time.sleep(retry_seconds)
