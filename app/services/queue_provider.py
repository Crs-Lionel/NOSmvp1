import json
import uuid
from datetime import datetime, date, timezone
from queue import Queue

from app.config import settings as settings_module
from app.services.tenant_context import get_tenant_id, is_multi_tenant_enabled
from app.storage.db_provider import connect
from app.storage.sql_backend import scalar


PROCESSING_TIMEOUT_SECONDS = 120


def _json_default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"Object of type {value.__class__.__name__} is not JSON serializable")


class InMemoryQueueProvider:
    def __init__(self):
        self.raw_queue = Queue()
        self.clean_queue = Queue()
        self.filter_queue = Queue()

    def publish(self, queue_name: str, event: dict):
        self._queue(queue_name).put(event)

    def consume(self, queue_name: str):
        queue = self._queue(queue_name)
        if queue.empty():
            return None
        return queue.get()

    def reserve(self, queue_name: str):
        result = self.consume(queue_name)
        if result is None:
            return None
        return result, "noop-receipt"

    def ack(self, queue_name: str, msg_id: str) -> bool:
        return True

    def requeue_expired(self, queue_name: str, timeout_seconds: int = PROCESSING_TIMEOUT_SECONDS) -> int:
        return 0

    def clear(self):
        for name in ("raw", "clean", "filter"):
            queue = self._queue(name)
            while not queue.empty():
                queue.get()

    def depth(self) -> dict[str, int]:
        return {
            "raw": self.raw_queue.qsize(),
            "clean": self.clean_queue.qsize(),
            "filter": self.filter_queue.qsize(),
        }

    def _queue(self, queue_name: str):
        return getattr(self, f"{queue_name}_queue")

    def claim_worker(self, worker_name: str, ttl_seconds: int = 30):
        return {"claimed": True, "worker_name": worker_name, "expires_in": ttl_seconds}

    def refresh_worker_claim(self, worker_name: str, ttl_seconds: int = 30):
        return {"claimed": True, "worker_name": worker_name, "expires_in": ttl_seconds}

    def release_worker(self, worker_name: str):
        return {"released": True, "worker_name": worker_name}

    def lease_state(self) -> dict[str, dict]:
        return {}


class NoopQueueProvider:
    def publish(self, queue_name: str, event: dict):
        return None

    def consume(self, queue_name: str):
        return None

    def reserve(self, queue_name: str):
        return None

    def ack(self, queue_name: str, msg_id: str) -> bool:
        return True

    def requeue_expired(self, queue_name: str, timeout_seconds: int = PROCESSING_TIMEOUT_SECONDS) -> int:
        return 0

    def clear(self):
        return None

    def depth(self) -> dict[str, int]:
        return {"raw": 0, "clean": 0, "filter": 0}

    def claim_worker(self, worker_name: str, ttl_seconds: int = 30):
        return {"claimed": False, "worker_name": worker_name, "expires_in": ttl_seconds}

    def refresh_worker_claim(self, worker_name: str, ttl_seconds: int = 30):
        return {"claimed": False, "worker_name": worker_name, "expires_in": ttl_seconds}

    def release_worker(self, worker_name: str):
        return {"released": False, "worker_name": worker_name}

    def lease_state(self) -> dict[str, dict]:
        return {}


class DatabaseQueueProvider:
    def publish(self, queue_name: str, event: dict):
        conn = connect()
        from app.storage.sql_backend import execute

        payload = dict(event)
        tenant_id = get_tenant_id()
        if is_multi_tenant_enabled() and "tenant_id" not in payload:
            payload["tenant_id"] = tenant_id
        execute(
            conn,
            "INSERT INTO event_queue (queue_name, payload, tenant_id) VALUES (?, ?, ?)",
            (queue_name, json.dumps(payload, default=_json_default), tenant_id),
        )
        conn.commit()
        conn.close()

    def consume(self, queue_name: str):
        conn = connect()
        from app.storage.sql_backend import execute, is_postgres

        if not is_postgres():
            conn.execute("BEGIN IMMEDIATE")
        row = execute(
            conn,
            """
            SELECT id, payload
            FROM event_queue
            WHERE queue_name = ?
            ORDER BY id ASC
            LIMIT 1
            """,
            (queue_name,),
        ).fetchone()
        if row is None:
            conn.commit()
            conn.close()
            return None

        execute(conn, "DELETE FROM event_queue WHERE id = ?", (row["id"],))
        conn.commit()
        conn.close()
        return json.loads(row["payload"])

    def reserve(self, queue_name: str):
        result = self.consume(queue_name)
        if result is None:
            return None
        return result, "noop-receipt"

    def ack(self, queue_name: str, msg_id: str) -> bool:
        return True

    def requeue_expired(self, queue_name: str, timeout_seconds: int = PROCESSING_TIMEOUT_SECONDS) -> int:
        return 0

    def clear(self):
        conn = connect()
        conn.execute("DELETE FROM event_queue")
        conn.commit()
        conn.close()

    def depth(self) -> dict[str, int]:
        conn = connect()
        from app.storage.sql_backend import execute

        result = {}
        for queue_name in ("raw", "clean", "filter"):
            row = execute(
                conn,
                "SELECT COUNT(*) AS total FROM event_queue WHERE queue_name = ?",
                (queue_name,),
            ).fetchone()
            result[queue_name] = scalar(row, "total") or 0
        conn.close()
        return result

    def claim_worker(self, worker_name: str, ttl_seconds: int = 30):
        return {"claimed": True, "worker_name": worker_name, "expires_in": ttl_seconds}

    def refresh_worker_claim(self, worker_name: str, ttl_seconds: int = 30):
        return {"claimed": True, "worker_name": worker_name, "expires_in": ttl_seconds}

    def release_worker(self, worker_name: str):
        return {"released": True, "worker_name": worker_name}

    def lease_state(self) -> dict[str, dict]:
        return {}


class RedisQueueProvider:
    def __init__(self, redis_url: str):
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError(
                "QUEUE_BACKEND=redis requires the redis package. Install requirements.txt first."
            ) from exc

        self._client = redis.from_url(redis_url, decode_responses=True)

    def publish(self, queue_name: str, event: dict):
        envelope = {
            "msg_id": str(uuid.uuid4()),
            "reserved_at": None,
            "queue": queue_name,
            "payload": event,
        }
        self._client.rpush(
            self._queue_name(queue_name),
            json.dumps(envelope, default=_json_default),
        )

    def consume(self, queue_name: str):
        payload = self._client.lpop(self._queue_name(queue_name))
        if payload is None:
            return None
        envelope = json.loads(payload)
        if isinstance(envelope, dict) and "payload" in envelope:
            return envelope["payload"]
        return envelope

    def reserve(self, queue_name: str):
        raw = self._client.rpoplpush(
            self._queue_name(queue_name),
            self._processing_queue(queue_name),
        )
        if raw is None:
            return None

        envelope = json.loads(raw)
        if not isinstance(envelope, dict) or "payload" not in envelope:
            envelope = {
                "msg_id": str(uuid.uuid4()),
                "reserved_at": None,
                "queue": queue_name,
                "payload": envelope,
            }
        envelope["reserved_at"] = datetime.now(timezone.utc).isoformat()

        self._client.lrem(self._processing_queue(queue_name), 1, raw)
        stamped = json.dumps(envelope, default=_json_default)
        self._client.lpush(self._processing_queue(queue_name), stamped)
        return envelope["payload"], envelope["msg_id"]

    def ack(self, queue_name: str, msg_id: str) -> bool:
        proc_key = self._processing_queue(queue_name)
        for item in self._client.lrange(proc_key, 0, -1):
            try:
                envelope = json.loads(item)
            except Exception:
                continue
            if envelope.get("msg_id") == msg_id:
                return bool(self._client.lrem(proc_key, 1, item))
        return False

    def requeue_expired(self, queue_name: str, timeout_seconds: int = PROCESSING_TIMEOUT_SECONDS) -> int:
        proc_key = self._processing_queue(queue_name)
        work_key = self._queue_name(queue_name)
        now = datetime.now(timezone.utc)
        requeued = 0
        for item in self._client.lrange(proc_key, 0, -1):
            try:
                envelope = json.loads(item)
                reserved_at = envelope.get("reserved_at")
                if reserved_at is None:
                    continue
                age_seconds = (now - datetime.fromisoformat(reserved_at)).total_seconds()
                if age_seconds < timeout_seconds:
                    continue
                if self._client.lrem(proc_key, 1, item):
                    envelope["reserved_at"] = None
                    self._client.rpush(work_key, json.dumps(envelope, default=_json_default))
                    requeued += 1
            except Exception:
                continue
        return requeued

    def clear(self):
        self._client.delete(
            *(
                key
                for name in ("raw", "clean", "filter")
                for key in (self._queue_name(name), self._processing_queue(name))
            )
        )

    def depth(self) -> dict[str, int]:
        return {
            queue_name: int(self._client.llen(self._queue_name(queue_name)))
            for queue_name in ("raw", "clean", "filter")
        }

    def _queue_name(self, queue_name: str) -> str:
        return f"narrative_os:{queue_name}"

    def _processing_queue(self, queue_name: str) -> str:
        return f"{self._queue_name(queue_name)}:processing"

    def claim_worker(self, worker_name: str, ttl_seconds: int = 30):
        lease_key = self._lease_key(worker_name)
        claimed = bool(self._client.set(lease_key, worker_name, nx=True, ex=ttl_seconds))
        return {"claimed": claimed, "worker_name": worker_name, "expires_in": ttl_seconds}

    def refresh_worker_claim(self, worker_name: str, ttl_seconds: int = 30):
        lease_key = self._lease_key(worker_name)
        if not self._client.get(lease_key):
            return {"claimed": False, "worker_name": worker_name, "expires_in": ttl_seconds}
        self._client.expire(lease_key, ttl_seconds)
        return {"claimed": True, "worker_name": worker_name, "expires_in": ttl_seconds}

    def release_worker(self, worker_name: str):
        deleted = self._client.delete(self._lease_key(worker_name))
        return {"released": bool(deleted), "worker_name": worker_name}

    def lease_state(self) -> dict[str, dict]:
        leases = {}
        for key in self._client.scan_iter(match="narrative_os:lease:*"):
            worker_name = key.split(":")[-1]
            leases[worker_name] = {
                "ttl_seconds": int(self._client.ttl(key)),
            }
        return leases

    def _lease_key(self, worker_name: str) -> str:
        return f"narrative_os:lease:{worker_name}"


class KafkaQueueProvider:
    """Kafka-backed queue provider using kafka-python.

    Topics follow the pattern: ``{prefix}:{queue_name}``
    e.g. ``narrative_os:raw``, ``narrative_os:clean``, ``narrative_os:filter``

    Each process maintains one producer and one consumer group per queue.
    Consumer group id is fixed to ``narrative_os_workers`` so multiple worker
    processes share the load via Kafka's native partition assignment.
    """

    QUEUE_NAMES = ("raw", "clean", "filter")
    GROUP_ID = "narrative_os_workers"

    def __init__(self, bootstrap_servers: str, topic_prefix: str) -> None:
        try:
            from kafka import KafkaProducer, KafkaConsumer  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "QUEUE_BACKEND=kafka requires kafka-python. Run: pip install kafka-python"
            ) from exc

        self._servers = bootstrap_servers
        self._prefix = topic_prefix
        self._producer = None
        self._consumers: dict = {}

    # ------------------------------------------------------------------
    def _get_producer(self):
        if self._producer is None:
            from kafka import KafkaProducer
            self._producer = KafkaProducer(
                bootstrap_servers=self._servers,
                value_serializer=lambda v: json.dumps(v, default=_json_default).encode(),
            )
        return self._producer

    def _get_consumer(self, queue_name: str):
        if queue_name not in self._consumers:
            from kafka import KafkaConsumer
            self._consumers[queue_name] = KafkaConsumer(
                self._topic(queue_name),
                bootstrap_servers=self._servers,
                group_id=self.GROUP_ID,
                auto_offset_reset="earliest",
                enable_auto_commit=True,
                value_deserializer=lambda v: json.loads(v.decode()),
                consumer_timeout_ms=100,   # non-blocking poll
            )
        return self._consumers[queue_name]

    def _topic(self, queue_name: str) -> str:
        return f"{self._prefix}:{queue_name}"

    # ------------------------------------------------------------------
    def publish(self, queue_name: str, event: dict) -> None:
        self._get_producer().send(self._topic(queue_name), event)

    def consume(self, queue_name: str):
        consumer = self._get_consumer(queue_name)
        try:
            msg = next(iter(consumer))
            return msg.value
        except StopIteration:
            return None

    def reserve(self, queue_name: str):
        result = self.consume(queue_name)
        if result is None:
            return None
        return result, "noop-receipt"

    def ack(self, queue_name: str, msg_id: str) -> bool:
        return True

    def requeue_expired(self, queue_name: str, timeout_seconds: int = PROCESSING_TIMEOUT_SECONDS) -> int:
        return 0

    def clear(self) -> None:
        # Seek all partitions to end — effectively clears the queue for this consumer group
        for name in self.QUEUE_NAMES:
            try:
                consumer = self._get_consumer(name)
                consumer.seek_to_end()
            except Exception:
                pass

    def depth(self) -> dict[str, int]:
        result = {}
        for name in self.QUEUE_NAMES:
            try:
                from kafka import KafkaConsumer, TopicPartition
                consumer = self._get_consumer(name)
                topic = self._topic(name)
                partitions = consumer.partitions_for_topic(topic) or set()
                tps = [TopicPartition(topic, p) for p in partitions]
                end_offsets = consumer.end_offsets(tps)
                committed = {tp: (consumer.committed(tp) or 0) for tp in tps}
                lag = sum(
                    max(0, end_offsets.get(tp, 0) - committed.get(tp, 0))
                    for tp in tps
                )
                result[name] = lag
            except Exception:
                result[name] = -1
        return result

    def claim_worker(self, worker_name: str, ttl_seconds: int = 30):
        return {"claimed": True, "worker_name": worker_name, "expires_in": ttl_seconds}

    def refresh_worker_claim(self, worker_name: str, ttl_seconds: int = 30):
        return {"claimed": True, "worker_name": worker_name, "expires_in": ttl_seconds}

    def release_worker(self, worker_name: str):
        return {"released": True, "worker_name": worker_name}

    def lease_state(self) -> dict:
        return {}


_provider = None
_provider_signature = None


def get_queue_provider():
    global _provider, _provider_signature
    settings = settings_module.get_settings()
    signature = (settings.queue_backend, settings.database_backend, str(settings.database_path), settings.database_url)

    if _provider is not None and _provider_signature == signature:
        return _provider

    if settings.queue_backend == "memory":
        _provider = InMemoryQueueProvider()
    elif settings.queue_backend in {"sqlite", "database"}:
        _provider = DatabaseQueueProvider()
    elif settings.queue_backend == "redis":
        _provider = RedisQueueProvider(settings.queue_redis_url)
    elif settings.queue_backend == "kafka":
        _provider = KafkaQueueProvider(
            bootstrap_servers=settings.queue_kafka_bootstrap_servers,
            topic_prefix=settings.queue_kafka_topic_prefix,
        )
    else:
        _provider = NoopQueueProvider()
    _provider_signature = signature

    return _provider
