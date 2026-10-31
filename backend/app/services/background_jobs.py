import asyncio, os, stripe
from datetime import datetime, timedelta, timezone
from app.core.config import settings
from app.db import models
from app.db.database import SessionLocal
from app.services.email_service import send_reminder_email, send_multi_signer_reminder_email
from app.services.email_abuse import (OutboundEmailLimitExceeded, reserve_outbound_emails)
from app.services.realtime import (notify_document_event)
from app.services.file_storage import remove_files_best_effort, enqueue_file_deletions, retry_pending_file_deletions
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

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
        db = None

        try:
            db = SessionLocal()

            now = datetime.now(timezone.utc)
            # Compute the reminder window in PostgreSQL. The previous code
            # loaded every outstanding agreement into Python every 10 seconds.
            due_at = (
                models.Document.email_sent_at
                + func.make_interval(0, 0, 0, models.User.reminder_days)
            )
            pending_docs = (
                db.query(models.Document)
                .options(joinedload(models.Document.owner))
                .join(models.User)
                .filter(
                    models.Document.status == "pending",
                    models.Document.is_deleted == False,
                    models.Document.signer_email.isnot(None),
                    models.Document.email_sent_at.isnot(None),
                    models.Document.email_sent_at <= now - timedelta(days=1),
                    models.Document.reminder_sent == False,
                    models.User.automated_reminders == True,
                    models.User.reminder_days > 0,
                    or_(
                        models.Document.expires_on.is_(None),
                        models.Document.expires_on >= now.date(),
                    ),
                    due_at <= now,
                    due_at > now - timedelta(days=1),
                )
                .all()
            )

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

        except Exception as e:
            print(f"Error in background reminder task: {e}")
        finally:
            if db is not None:
                db.close()

        await asyncio.sleep(60)

async def check_for_reminders_multi_signer():
    while True:
        db = None

        try:
            db = SessionLocal()

            now = datetime.now(timezone.utc)
            due_at = (
                models.DocumentSigner.invited_at
                + func.make_interval(0, 0, 0, models.User.reminder_days)
            )
            pending_signers = (
                db.query(models.DocumentSigner)
                .options(
                    joinedload(models.DocumentSigner.document)
                    .joinedload(models.Document.owner)
                )
                .join(
                    models.Document,
                    models.DocumentSigner.document_id == models.Document.id,
                )
                .join(models.User, models.Document.owner_id == models.User.id)
                .filter(
                    models.DocumentSigner.status == "pending",
                    models.DocumentSigner.invited_at.isnot(None),
                    models.DocumentSigner.invited_at <= now - timedelta(days=1),
                    models.DocumentSigner.reminder_sent == False,
                    models.Document.status == "pending",
                    models.Document.is_deleted == False,
                    models.User.automated_reminders == True,
                    models.User.reminder_days > 0,
                    or_(
                        models.Document.expires_on.is_(None),
                        models.Document.expires_on >= now.date(),
                    ),
                    due_at <= now,
                    due_at > now - timedelta(days=1),
                )
                .all()
            )

            for signer in pending_signers:
                document = signer.document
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

        except Exception as e:
            print(f"Error in background multi-signer reminder task: {e}")
        finally:
            if db is not None:
                db.close()

        await asyncio.sleep(60)

def retry_pending_stripe_customers(db, limit=25):
    if not settings.STRIPE_SECRET_KEY:
        print("Stripe cleanup skipped: missing API key", flush=True)
        return

    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    jobs = (
        db.query(models.PendingStripeCustomerDeletion)
        .filter(or_(
            models.PendingStripeCustomerDeletion.last_attempt_at.is_(None),
            models.PendingStripeCustomerDeletion.last_attempt_at <= cutoff
        ))
        .order_by(models.PendingStripeCustomerDeletion.id)
        .limit(limit).all()
    )

    for job in jobs:
        try:
            assigned = db.query(models.User.id).filter(
                models.User.stripe_customer_id == job.stripe_customer_id
            ).first()
            if assigned:
                raise RuntimeError("Stripe customer is linked to an active user")

            subscriptions = stripe.Subscription.list(
                customer=job.stripe_customer_id, status="all", limit=100,
                api_key=settings.STRIPE_SECRET_KEY
            )
            if any(s.status not in {"canceled", "incomplete_expired"}
                   for s in subscriptions.auto_paging_iter()):
                raise RuntimeError("Unresolved Stripe subscription")

            result = stripe.Customer.delete(
                job.stripe_customer_id, api_key=settings.STRIPE_SECRET_KEY
            )
            if not getattr(result, "deleted", False):
                raise RuntimeError("Stripe deletion was not confirmed")

        except stripe.error.InvalidRequestError as exc:
            if getattr(exc, "code", None) == "resource_missing":
                db.delete(job)
            else:
                job.attempts += 1
                job.last_attempt_at = datetime.now(timezone.utc)
                print(f"Stripe cleanup #{job.id}: {type(exc).__name__}", flush=True)

        except (stripe.error.StripeError, RuntimeError) as exc:
            job.attempts += 1
            job.last_attempt_at = datetime.now(timezone.utc)
            print(f"Stripe cleanup #{job.id}: {type(exc).__name__}", flush=True)

        else:
            db.delete(job)

        db.commit()

async def cleanup_deleted_documents():
    while True:
        db = None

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

            file_paths_to_delete = []
            for doc in expired_docs:
                file_paths_to_delete.extend((doc.file_url, doc.signed_file_url))
                db.delete(doc)
            
            enqueue_file_deletions(db, file_paths_to_delete)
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
            privacy_cutoff = datetime.now(timezone.utc) - timedelta(days=365)

            deleted_privacy_requests = db.query(models.PrivacyRequest).filter(
                models.PrivacyRequest.status == "closed",
                models.PrivacyRequest.responded_at.isnot(None),
                models.PrivacyRequest.responded_at < privacy_cutoff
            ).delete(synchronize_session=False)
            support_cutoff = datetime.now(timezone.utc) - timedelta(days=180)

            deleted_support_cases = db.query(models.SupportCase).filter(
                models.SupportCase.status == "closed",
                models.SupportCase.closed_at.isnot(None),
                models.SupportCase.closed_at < support_cutoff
            ).delete(synchronize_session=False)
            ninety_days_ago = datetime.now(timezone.utc) - timedelta(days=90)
            deleted_activity_logs = db.query(models.ActivityLog).filter(models.ActivityLog.created_at < ninety_days_ago).delete(synchronize_session=False)
            deleted_security_events = db.query(models.AccountSecurityEvent).filter(
                models.AccountSecurityEvent.created_at < ninety_days_ago
            ).delete(synchronize_session=False)
            admin_audit_cutoff = datetime.now(timezone.utc) - timedelta(days=180)
            deleted_admin_audit = db.query(models.AdminAuditEvent).filter(
                models.AdminAuditEvent.created_at < admin_audit_cutoff
            ).delete(synchronize_session=False)
            old_devices = db.query(models.KnownLoginDevice).filter(
                models.KnownLoginDevice.last_seen_at < datetime.now(timezone.utc) - timedelta(days=180)
            ).delete(synchronize_session=False)

            if (expired_docs or deleted_email_events or deleted_creation_events or deleted_auth_events or deleted_activity_logs or deleted_security_events or deleted_privacy_requests or old_devices or deleted_admin_audit):
                db.commit()
                remove_files_best_effort(file_paths_to_delete)

                if expired_docs:
                    print(
                        f"Cleanup Task: Permanently deleted "
                        f"{len(expired_docs)} documents."
                    )
            retry_pending_file_deletions(db)
            retry_pending_stripe_customers(db)
        except Exception as e:
            print(f"Error in background cleanup task: {e}")
        finally:
            if db is not None:
                db.close()

        await asyncio.sleep(3600)