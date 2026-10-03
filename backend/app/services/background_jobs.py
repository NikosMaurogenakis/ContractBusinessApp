import asyncio
import os
from datetime import datetime, timedelta, timezone
from app.db import models
from app.db.database import SessionLocal
from app.services.email_service import send_reminder_email, send_multi_signer_reminder_email
from app.services.email_abuse import (OutboundEmailLimitExceeded, reserve_outbound_emails)
from app.services.realtime import (notify_document_event)

def _is_document_expired(document) -> bool:
    if document.status == "signed":
        return False

    if document.expires_on is None:
        return False

    return (
        datetime.now(timezone.utc).date()
        > document.expires_on
    )

def _add_document_activity(
    db,
    document,
    event_type: str,
    actor_email: str | None = None
):
    activity = models.DocumentActivity(
        document_id=document.id,
        event_type=event_type,
        actor_email=(
            actor_email.lower().strip()
            if actor_email
            else None
        )
    )

    db.add(activity)

async def check_for_reminders():
    while True:
        try:
            db = SessionLocal()

            pending_docs = db.query(models.Document).join(models.User).filter(
                models.Document.status == "pending",
                models.Document.signer_email.isnot(None),
                models.Document.email_sent_at.isnot(None),
                models.Document.reminder_sent == False,
                models.User.automated_reminders == True
            ).all()

            now = datetime.now(timezone.utc)
            pending_docs = [
                doc
                for doc in pending_docs
                if (
                    doc.owner
                    and doc.owner.reminder_days
                    and not _is_document_expired(doc)
                    and timedelta(days=doc.owner.reminder_days)
                    <= (now - doc.email_sent_at)
                    < timedelta(days=doc.owner.reminder_days + 1)
                )
            ]

            for doc in pending_docs:

                try:
                    reserve_outbound_emails(
                        db,
                        doc.owner_id,
                        [{
                            "document_id": doc.id,
                            "recipient_email": doc.signer_email,
                            "email_type": "reminder"
                        }]
                    )

                except OutboundEmailLimitExceeded:
                    continue

                send_reminder_email(
                    doc.signer_email,
                    doc.title,
                    doc.secure_token
                )

                doc.reminder_sent = True

                _add_document_activity(
                    db,
                    doc,
                    "reminder_sent",
                    doc.signer_email
                )

                db.commit()

                await notify_document_event(
                    doc.owner_id,
                    doc.secure_token,
                    "reminder_sent"
                )

            db.close()
        except Exception as e:
            print(f"Error in background reminder task: {e}")

        await asyncio.sleep(10)

async def check_for_reminders_multi_signer():
    while True:
        try:
            db = SessionLocal()

            pending_signers = db.query(models.DocumentSigner).join(
                models.Document, models.DocumentSigner.document_id == models.Document.id
            ).join(
                models.User, models.Document.owner_id == models.User.id
            ).filter(
                models.DocumentSigner.status == "pending",
                models.DocumentSigner.invited_at.isnot(None),
                models.DocumentSigner.reminder_sent == False,
                models.Document.status == "pending",
                models.Document.is_deleted == False,
                models.User.automated_reminders == True
            ).all()

            now = datetime.now(timezone.utc)
            pending_signers = [
                s
                for s in pending_signers
                if (
                    s.document
                    and s.document.owner
                    and s.document.owner.reminder_days
                    and not _is_document_expired(s.document)
                    and timedelta(days=s.document.owner.reminder_days)
                    <= (now - s.invited_at)
                    < timedelta(days=s.document.owner.reminder_days + 1)
                )
            ]

            for signer in pending_signers:
                document = db.query(models.Document).filter(models.Document.id == signer.document_id).first()
                if not document:
                    continue
                try:
                    reserve_outbound_emails(
                        db,
                        document.owner_id,
                        [{
                            "document_id": document.id,
                            "recipient_email": signer.email,
                            "email_type": "reminder"
                        }]
                    )

                except OutboundEmailLimitExceeded:
                    continue

                send_multi_signer_reminder_email(
                    signer.email,
                    document.title,
                    document.secure_token,
                    signer.id
                )

                signer.reminder_sent = True

                _add_document_activity(
                    db,
                    document,
                    "reminder_sent",
                    signer.email
                )

                db.commit()

                await notify_document_event(
                    document.owner_id,
                    document.secure_token,
                    "reminder_sent"
                )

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

            pending_docs = [
                doc
                for doc in pending_docs
                if not _is_document_expired(doc)
            ]

            for doc in pending_docs:
                send_reminder_email(
                    doc.signer_email,
                    doc.title,
                    doc.secure_token
                )

                doc.reminder_sent = True

                _add_document_activity(
                    db,
                    doc,
                    "reminder_sent",
                    doc.signer_email
                )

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

            deleted_creation_events = (
                db.query(
                    models.AccountCreationEvent
                )
                .filter(
                    models.AccountCreationEvent.created_at
                    < seven_days_ago
                )
                .delete(
                    synchronize_session=False
                )
            )
            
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

            email_event_cutoff = (
                datetime.now(timezone.utc)
                - timedelta(days=30)
            )

            deleted_email_events = (
                db.query(models.OutboundEmailEvent)
                .filter(
                    models.OutboundEmailEvent.created_at
                    < email_event_cutoff
                )
                .delete(
                    synchronize_session=False
                )
            )

            auth_event_cutoff = (
                datetime.now(timezone.utc)
                - timedelta(days=7)
            )

            deleted_auth_events = (
                db.query(
                    models.AuthSecurityEvent
                )
                .filter(
                    models.AuthSecurityEvent.created_at
                    < auth_event_cutoff
                )
                .delete(
                    synchronize_session=False
                )
            )
            if (expired_docs or deleted_email_events or deleted_creation_events or deleted_auth_events):
                db.commit()

                if expired_docs:
                    print(
                        f"Cleanup Task: Permanently deleted "
                        f"{len(expired_docs)} documents."
                    )

            db.close()

        except Exception as e:
            print(f"Error in background cleanup task: {e}")

        await asyncio.sleep(86400)