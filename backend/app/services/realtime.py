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


async def _redis_listener():
    global _listener_ready

    client = _get_redis_client()

    while True:
        pubsub = None

        try:
            pubsub = client.pubsub()

            await pubsub.psubscribe(
                f"{CHANNEL_PREFIX}*"
            )

            if _listener_ready:
                _listener_ready.set()

            while True:
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=None
                )

                if not message:
                    continue

                if message.get("type") != "pmessage":
                    continue

                channel = message.get("channel")
                raw_data = message.get("data")

                if (
                    not isinstance(channel, str)
                    or not channel.startswith(
                        CHANNEL_PREFIX
                    )
                ):
                    continue

                try:
                    envelope = json.loads(
                        raw_data
                    )
                except (
                    TypeError,
                    json.JSONDecodeError
                ):
                    continue

                if not isinstance(
                    envelope,
                    dict
                ):
                    continue

                if (
                    envelope.get("source")
                    == _INSTANCE_ID
                ):
                    continue

                payload = envelope.get(
                    "payload"
                )

                if not isinstance(
                    payload,
                    dict
                ):
                    continue

                raw_user_id = channel[
                    len(CHANNEL_PREFIX):
                ]

                try:
                    user_id = int(
                        raw_user_id
                    )
                except ValueError:
                    user_id = raw_user_id

                _dispatch_local(
                    user_id,
                    payload
                )

        except asyncio.CancelledError:
            raise

        except Exception as e:
            print(
                f"Realtime Redis listener error: {e}"
            )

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