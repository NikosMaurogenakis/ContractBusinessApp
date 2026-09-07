import asyncio
import os
from datetime import datetime, timedelta, timezone
from app.db import models
from app.db.database import SessionLocal
from app.services.email_service import send_reminder_email, send_multi_signer_reminder_email

subscribers: dict[int, list[asyncio.Queue]] = {}


async def notify_user(user_id: int, payload: dict):
    for queue in subscribers.get(user_id, []):
        await queue.put(payload)


async def check_for_reminders():
    while True:
        try:
            db = SessionLocal()

            one_min_ago = datetime.now(timezone.utc) - timedelta(minutes=1)  # Θα γίνει days=3
            two_mins_ago = datetime.now(timezone.utc) - timedelta(minutes=2)  # Θα γίνει days=4

            pending_docs = db.query(models.Document).join(models.User).filter(
                models.Document.status == "pending",
                models.Document.signer_email.isnot(None),
                models.Document.email_sent_at.isnot(None),
                models.Document.reminder_sent == False,
                models.Document.email_sent_at <= one_min_ago,
                models.Document.email_sent_at >= two_mins_ago,
                models.User.automated_reminders == True
            ).all()

            for doc in pending_docs:
                send_reminder_email(doc.signer_email, doc.title, doc.secure_token)
                doc.reminder_sent = True
                db.commit()

                await notify_user(doc.owner_id, {"type": "updated"})

            db.close()
        except Exception as e:
            print(f"Error in background reminder task: {e}")

        await asyncio.sleep(10)

async def check_for_reminders_multi_signer():
    while True:
        try:
            db = SessionLocal()

            one_min_ago = datetime.now(timezone.utc) - timedelta(minutes=1)  # Θα γίνει days=3, όπως και το άλλο
            two_mins_ago = datetime.now(timezone.utc) - timedelta(minutes=2)  # Θα γίνει days=4

            pending_signers = db.query(models.DocumentSigner).join(
                models.Document, models.DocumentSigner.document_id == models.Document.id
            ).join(
                models.User, models.Document.owner_id == models.User.id
            ).filter(
                models.DocumentSigner.status == "pending",
                models.DocumentSigner.invited_at.isnot(None),
                models.DocumentSigner.reminder_sent == False,
                models.DocumentSigner.invited_at <= one_min_ago,
                models.DocumentSigner.invited_at >= two_mins_ago,
                models.Document.is_deleted == False,
                models.User.automated_reminders == True
            ).all()

            for signer in pending_signers:
                document = db.query(models.Document).filter(models.Document.id == signer.document_id).first()
                if not document:
                    continue

                send_multi_signer_reminder_email(signer.email, document.title, document.secure_token, signer.id)
                signer.reminder_sent = True
                db.commit()

                await notify_user(document.owner_id, {"type": "updated"})

            db.close()
        except Exception as e:
            print(f"Error in background multi-signer reminder task: {e}")

        await asyncio.sleep(10)
        
async def check_for_reminders_real():
    while True:
        try:
            db = SessionLocal()
            three_days_ago = datetime.now(timezone.utc) - timedelta(days=3)

            pending_docs = db.query(models.Document).filter(
                models.Document.status == "pending",
                models.Document.signer_email.isnot(None),
                models.Document.reminder_sent == False,
                models.Document.created_at <= three_days_ago
            ).all()

            for doc in pending_docs:
                send_reminder_email(doc.signer_email, doc.title, doc.secure_token)
                doc.reminder_sent = True
                db.commit()

            db.close()
        except Exception as e:
            print(f"Error in background reminder task: {e}")

        await asyncio.sleep(86400)


async def cleanup_deleted_documents():
    while True:
        try:
            db = SessionLocal()

            seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)

            expired_docs = db.query(models.Document).filter(
                models.Document.is_deleted == True,
                models.Document.deleted_at <= seven_days_ago
            ).all()

            for doc in expired_docs:
                if doc.file_url and os.path.exists(doc.file_url):
                    try:
                        os.remove(doc.file_url)
                    except Exception as e:
                        print(f"Failed to remove file {doc.file_url}: {e}")

                if doc.signed_file_url and os.path.exists(doc.signed_file_url):
                    try:
                        os.remove(doc.signed_file_url)
                    except Exception as e:
                        print(f"Failed to remove signed file {doc.signed_file_url}: {e}")

                db.delete(doc)

            if expired_docs:
                db.commit()
                print(f"Cleanup Task: Permanently deleted {len(expired_docs)} documents.")

            db.close()

        except Exception as e:
            print(f"Error in background cleanup task: {e}")

        await asyncio.sleep(86400)