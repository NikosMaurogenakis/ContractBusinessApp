import asyncio
import json
import os
import uuid

import redis.asyncio as redis


REDIS_URL = os.getenv(
    "REDIS_URL",
    "redis://redis:6379/0"
)

CHANNEL_PREFIX = "fastsign:user:"
QUEUE_MAXSIZE = 100

subscribers: dict[
    object,
    list[asyncio.Queue]
] = {}

_redis_client = None
_listener_task = None
_listener_ready = None

_INSTANCE_ID = uuid.uuid4().hex
_subscriptions_changed = asyncio.Event()


def _get_redis_client():
    global _redis_client

    if _redis_client is None:
        _redis_client = redis.from_url(
            REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            health_check_interval=30
        )

    return _redis_client


def _channel(user_id) -> str:
    return f"{CHANNEL_PREFIX}{user_id}"


def _dispatch_local(
    user_id,
    payload: dict
):
    for queue in list(
        subscribers.get(
            user_id,
            []
        )
    ):
        try:
            queue.put_nowait(payload)

        except asyncio.QueueFull:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass

            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                pass


async def ping_realtime_redis() -> bool:
    """Readiness probe using the shared async Redis client."""
    return bool(await _get_redis_client().ping())


async def _redis_listener():
    """Subscribe only to users with SSE clients on this FastAPI instance.

    A wildcard PSUBSCRIBE forwards *every* FastSign event to *every*
    API instance. Exact channels avoid that multiplication as we scale.
    The listener re-subscribes after a Redis reconnect; local SSE delivery
    remains available even if Redis is temporarily unavailable.
    """
    client = _get_redis_client()

    while True:
        pubsub = None

        try:
            pubsub = client.pubsub()
            active_channels: set[str] = set()
            needs_sync = True

            while True:
                if needs_sync or _subscriptions_changed.is_set():
                    # Clear BEFORE awaiting Redis to avoid missing a new
                    # registration/removal that occurs during I/O.
                    _subscriptions_changed.clear()
                    desired_channels = {
                        _channel(user_id)
                        for user_id, queues in subscribers.items()
                        if queues
                    }
                    to_add = desired_channels - active_channels
                    to_remove = active_channels - desired_channels

                    if to_add:
                        await pubsub.subscribe(*sorted(to_add))
                        active_channels.update(to_add)

                    if to_remove:
                        await pubsub.unsubscribe(*sorted(to_remove))
                        active_channels.difference_update(to_remove)

                    needs_sync = False

                if _listener_ready is not None:
                    _listener_ready.set()

                if not active_channels:
                    # No local viewers: no Redis channels, and no busy loop.
                    await _subscriptions_changed.wait()
                    continue

                # Periodically re-evaluate subscriptions. Redis Pub/Sub
                # delivers live events; it is not a durable event queue.
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0
                )

                if not message or message.get("type") != "message":
                    continue

                channel = message.get("channel")
                if (
                    not isinstance(channel, str)
                    or not channel.startswith(CHANNEL_PREFIX)
                    or channel not in active_channels
                ):
                    continue

                try:
                    envelope = json.loads(message.get("data"))
                except (TypeError, json.JSONDecodeError):
                    continue

                if not isinstance(envelope, dict):
                    continue
                if envelope.get("source") == _INSTANCE_ID:
                    continue

                payload = envelope.get("payload")
                if not isinstance(payload, dict):
                    continue

                # User IDs are UUID strings. Only dispatch to a user that
                # currently has local SSE connections (defense in depth).
                user_id = channel[len(CHANNEL_PREFIX):]
                if user_id in subscribers:
                    _dispatch_local(user_id, payload)

        except asyncio.CancelledError:
            raise

        except Exception as exc:
            print(f"Realtime Redis listener error: {exc}")
            await asyncio.sleep(2)

        finally:
            if pubsub is not None:
                try:
                    await pubsub.aclose()
                except Exception:
                    pass

async def _ensure_redis_listener():
    global _listener_task
    global _listener_ready

    if (
        _listener_task is None
        or _listener_task.done()
    ):
        _listener_ready = asyncio.Event()

        _listener_task = asyncio.create_task(
            _redis_listener()
        )

    if _listener_ready:
        try:
            await asyncio.wait_for(
                _listener_ready.wait(),
                timeout=2
            )
        except asyncio.TimeoutError:
            pass


async def subscribe_user(user_id):
    queue = asyncio.Queue(
        maxsize=QUEUE_MAXSIZE
    )

    subscribers.setdefault(
        user_id,
        []
    ).append(queue)
    _subscriptions_changed.set()

    await _ensure_redis_listener()

    return queue


def unsubscribe_user(
    user_id,
    queue
):
    user_queues = subscribers.get(
        user_id
    )

    if not user_queues:
        return

    try:
        user_queues.remove(queue)
    except ValueError:
        return

    if not user_queues:
        subscribers.pop(
            user_id,
            None
        )
        _subscriptions_changed.set()


async def notify_user(
    user_id,
    payload: dict
):
    # Immediate delivery to SSE connections
    # connected to this FastAPI process.
    _dispatch_local(
        user_id,
        payload
    )

    envelope = {
        "source": _INSTANCE_ID,
        "payload": payload
    }

    try:
        client = _get_redis_client()

        await client.publish(
            _channel(user_id),
            json.dumps(envelope)
        )

    except Exception as e:
        # Local realtime still works even if
        # Redis is temporarily unavailable.
        print(
            f"Realtime Redis publish error: {e}"
        )

async def notify_document_event(
    user_id,
    document_token,
    event: str,
    **extra
):
    await notify_user(
        user_id,
        {
            "type": "document_event",
            "document_token": str(document_token),
            "event": event,
            **extra
        }
    )

async def shutdown_realtime():
    global _listener_task
    global _listener_ready
    global _redis_client

    # Stop the Redis Pub/Sub listener first.
    if _listener_task is not None:
        _listener_task.cancel()

        try:
            await _listener_task
        except asyncio.CancelledError:
            pass

        _listener_task = None

    _listener_ready = None

    # Close the Redis connection pool cleanly.
    if _redis_client is not None:
        try:
            await _redis_client.aclose()
        except Exception as e:
            print(
                f"Realtime Redis shutdown error: {e}"
            )

        _redis_client = None

    # The process is shutting down, so no local
    # SSE subscriber queues need to remain.
    subscribers.clear()