"""FastSign's single-leader background-job process.

Run with ``python -m app.worker``. All API replicas remain job-free.
A PostgreSQL session advisory lock prevents a second worker from starting
the same jobs. If the DB connection drops, stop all jobs and retry.
"""

import asyncio
import signal

from sqlalchemy import text

from app.db.database import engine
from app.services.background_jobs import (
    check_for_reminders,
    check_for_reminders_multi_signer,
    cleanup_deleted_documents,
)
from app.services.realtime import shutdown_realtime

# Fixed application-wide advisory lock, not a per-user or per-document key.
_WORKER_LOCK_ID = 4931761026
_RETRY_SECONDS = 20
_HEARTBEAT_SECONDS = 15


def _get_leadership_connection():
    connection = engine.connect()
    try:
        acquired = connection.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": _WORKER_LOCK_ID},
        ).scalar()
        connection.commit()
        if acquired:
            return connection
    except Exception:
        connection.close()
        raise
    connection.close()
    return None


def _check_leadership(connection):
    # If PostgreSQL has closed this session the advisory lock is gone.
    # Never continue sending reminders without our leader connection.
    connection.execute(text("SELECT 1"))
    connection.commit()


async def _run_leader(connection, stop: asyncio.Event):
    tasks = [
        asyncio.create_task(check_for_reminders(), name="reminders"),
        asyncio.create_task(check_for_reminders_multi_signer(), name="multi_reminders"),
        asyncio.create_task(cleanup_deleted_documents(), name="cleanup"),
    ]
    print("FastSign background worker started", flush=True)
    try:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=_HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                pass
            if stop.is_set():
                break
            if any(task.done() for task in tasks):
                raise RuntimeError("Background job unexpectedly exited")
            _check_leadership(connection)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await shutdown_realtime()
        print("FastSign background worker stopped", flush=True)


async def main():
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass

    while not stop.is_set():
        connection = None
        try:
            connection = _get_leadership_connection()
            if connection is not None:
                try:
                    await _run_leader(connection, stop)
                finally:
                    # PostgreSQL session advisory locks are released when
                    # the underlying DB connection ends. Unlock explicitly
                    # before returning this pooled connection.
                    try:
                        await asyncio.to_thread(
                            connection.execute,
                            text("SELECT pg_advisory_unlock(:lock_id)"),
                            {"lock_id": _WORKER_LOCK_ID},
                        )
                        await asyncio.to_thread(connection.commit)
                    except Exception:
                        connection.invalidate()
                    finally:
                        connection.close()
            else:
                print("FastSign background worker: another instance is leader", flush=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"Background worker lost leadership or DB: {exc}", flush=True)
            if connection is not None:
                try:
                    connection.invalidate()
                finally:
                    connection.close()
        if not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=_RETRY_SECONDS)
            except asyncio.TimeoutError:
                pass
    await shutdown_realtime()


if __name__ == "__main__":
    asyncio.run(main())
