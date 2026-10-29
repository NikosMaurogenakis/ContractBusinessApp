-- FastSign performance indexes for existing PostgreSQL databases.
-- Run with psql autocommit ON, not inside BEGIN/COMMIT.
-- These indexes match definitions in app/db/models.py.

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_documents_owner_active_created
    ON documents (owner_id, created_at DESC, id DESC)
    WHERE is_deleted = FALSE;

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_templates_owner_created
    ON templates (owner_id, created_at DESC);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_template_signature_fields_template
    ON template_signature_fields (template_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_document_activities_document_created
    ON document_activities (document_id, created_at DESC, id DESC);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_document_signers_document_id
    ON document_signers (document_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_document_signature_fields_document_id
    ON document_signature_fields (document_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_document_recipient_fields_document_id
    ON document_recipient_fields (document_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_document_recipient_values_document_id
    ON document_recipient_field_values (document_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_template_recipient_fields_template_id
    ON template_recipient_fields (template_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_document_pdf_fields_document_id
    ON document_pdf_fields (document_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_template_pdf_fields_template_id
    ON template_pdf_fields (template_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_documents_pending_reminder_sent_at
    ON documents (email_sent_at)
    WHERE status = 'pending' AND reminder_sent = FALSE
      AND is_deleted = FALSE AND email_sent_at IS NOT NULL
      AND signer_email IS NOT NULL;

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_document_signers_pending_reminder_invited_at
    ON document_signers (invited_at)
    WHERE status = 'pending' AND reminder_sent = FALSE
      AND invited_at IS NOT NULL;

CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_documents_deleted_at_cleanup
    ON documents (deleted_at)
    WHERE is_deleted = TRUE;

ANALYZE documents;
ANALYZE document_signers;
