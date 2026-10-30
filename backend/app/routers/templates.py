from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from urllib.parse import quote
import pymupdf as fitz
import os, uuid, shutil, asyncio
from app.db.models import Document, User, Template, ActivityLog, TemplateSignatureField, DocumentSignatureField, TemplateRecipientField, DocumentRecipientField, TemplatePdfField, DocumentPdfField
from app.db.database import get_db
from app.schemas import documents as schemas
from app.core.config import settings
from app.core.security import limiter, get_current_user
from app.services.realtime import notify_user
from app.services.pdf_constraints import validated_pdf_filename, require_existing_pdf_pages, pdf_page_count
from app.services.pdf_preview_cache import render_pdf_preview
from app.services.file_storage import atomic_write_bytes, atomic_copy_file, remove_files_best_effort, enqueue_file_deletions
from app.services.account_abuse import (AccountCreationLimitExceeded, reserve_account_creations)

router = APIRouter(prefix="/documents/templates", tags=["Templates"])

UPLOAD_DIR = "uploads"
TEMPLATE_DIR = "templates_storage"

def _reserve_creation_or_429(
    db: Session,
    current_user,
    operations: list[str]
):
    try:
        reserve_account_creations(
            db,
            current_user.id,
            operations
        )

    except AccountCreationLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={
                "Retry-After":
                    str(exc.retry_after)
            }
        )

@router.get("/all")
def get_user_templates(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    has_positions = (
        db.query(TemplateSignatureField.id)
        .filter(
            TemplateSignatureField.template_id == Template.id
        )
        .exists()
    )

    rows = (
        db.query(
            Template.id,
            Template.title,
            Template.created_at,
            has_positions.label("has_signature_position")
        )
        .filter(Template.owner_id == current_user.id)
        .order_by(Template.created_at.desc())
        .all()
    )

    return [
        {
            "id": row.id,
            "title": row.title,
            "created_at": (
                row.created_at.isoformat()
                if row.created_at else None
            ),
            "has_signature_position": bool(
                row.has_signature_position
            )
        }
        for row in rows
    ]

def _validate_uploaded_template_pdf(file_bytes: bytes) -> None:
    with fitz.open(stream=file_bytes, filetype="pdf"):
        pass


@router.post("/upload")
@limiter.limit("100/hour")
async def upload_template(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    # Upload metadata belongs to the client. Validate it before using it in paths.
    safe_filename, title = validated_pdf_filename(file.filename)

    MAX_PDF_BYTES = 5 * 1024 * 1024
    file_bytes = await file.read(MAX_PDF_BYTES + 1)

    if len(file_bytes) > MAX_PDF_BYTES:
        raise HTTPException(status_code=400, detail="File size exceeds the 5MB limit.")
    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Security Alert: Invalid PDF signature (Magic bytes mismatch).")

    _reserve_creation_or_429(
        db,
        current_user,
        [
            "template_upload"
        ]
    )
    
    try:
        # Validate uploaded PDF in a worker so other users' API requests
        # are not blocked by synchronous PDF parsing.
        await asyncio.to_thread(_validate_uploaded_template_pdf, file_bytes)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="Security Alert: Corrupted or disguised file detected."
        ) from exc

    filename = f"{uuid.uuid4().hex}.pdf"
    file_path = os.path.join(TEMPLATE_DIR, filename)
    await asyncio.to_thread(atomic_write_bytes, file_path, file_bytes)

    new_template = Template(title=title, file_path=file_path, owner_id=current_user.id)
    db.add(new_template)
    db.commit()
    db.refresh(new_template)

    return {"message": "Template created successfully", "id": new_template.id}

@router.put("/{template_id}/rename")
async def rename_template(template_id: str, data: schemas.RenameDocumentRequest, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    template.title = data.new_title.strip()
    db.commit()
    await notify_user(current_user.id, {"type": "updated"})
    return {"message": "Template renamed successfully"}

@router.post("/{template_id}/use")
async def use_template(request: Request, template_id: str, data: schemas.UseTemplateRequest, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    if current_user.subscription_plan != "pro" and current_user.total_uploads >= 5:
        raise HTTPException(status_code=403, detail="You have reached the limit of 5 free documents. Please upgrade to Pro for unlimited access.")

    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template or not os.path.exists(template.file_path):
        raise HTTPException(status_code=404, detail="Template not found.")

    _reserve_creation_or_429(
        db,
        current_user,
        [
            "template_use"
        ]
    )

    locked_user = (db.query(User).filter(User.id == current_user.id).with_for_update().first())

    if not locked_user:
        raise HTTPException(
            status_code=401,
            detail="User not found"
        )

    if (locked_user.subscription_plan != "pro" and (locked_user.total_uploads or 0) >= 5):
        raise HTTPException(
            status_code=403,
            detail="You have reached the limit of 5 free documents. Please upgrade to Pro for unlimited access."
        )
    
    new_filename = f"{uuid.uuid4()}_from_template.pdf"
    new_file_path = os.path.join(UPLOAD_DIR, new_filename)
    await asyncio.to_thread(atomic_copy_file, template.file_path, new_file_path)

    secure_token = str(uuid.uuid4())

    new_doc_id = uuid.uuid4().hex
    new_doc = Document(
        id=new_doc_id,
        title=template.title, file_url=new_file_path, secure_token=secure_token,
        signer_email=data.signer_email, owner_id=current_user.id
    )
    db.add(new_doc)

    for field in template.signature_fields:
        db.add(DocumentSignatureField(document_id=new_doc_id, page=field.page, x=field.x, y=field.y))

    template_to_document_recipient_ids = {}

    for field in sorted(
        template.recipient_fields,
        key=lambda item: item.order_index
    ):
        document_field = DocumentRecipientField(
            document_id=new_doc_id,
            label=field.label,
            field_type=field.field_type,
            required=field.required,
            order_index=field.order_index
        )

        db.add(document_field)
        db.flush()

        template_to_document_recipient_ids[field.id] = document_field.id


    for field in template.pdf_fields:

        document_recipient_field_id = None

        if field.field_type == "recipient":

            document_recipient_field_id = (
                template_to_document_recipient_ids.get(
                    field.recipient_field_id
                )
            )

            if document_recipient_field_id is None:
                continue

        db.add(
            DocumentPdfField(
                document_id=new_doc_id,
                signer_id=None,
                field_type=field.field_type,
                recipient_field_id=document_recipient_field_id,
                page=field.page,
                x=field.x,
                y=field.y
            )
        )

    client_ip = request.client.host if request.client else "Unknown IP"
    new_log = ActivityLog(user_id=current_user.id, action="USE_TEMPLATE", details=f"Generated document from template: {template.title}", ip_address=client_ip)
    db.add(new_log)

    if locked_user.subscription_plan != "pro":
        locked_user.total_uploads = (locked_user.total_uploads or 0) + 1

    db.commit()
    db.refresh(new_doc)

    await notify_user(
        current_user.id,
        {
            "type": "document_event",
            "document_token": str(new_doc.secure_token),
            "event": "created",
            "upload_limit_reached": (
                current_user.subscription_plan != "pro"
                and (current_user.total_uploads or 0) >= 5
            )
        }
    )

    return {
        "message": "Document generated from template",
        "secure_token": secure_token,
        "signing_url": f"{settings.FRONTEND_URL}/sign.html?token={secure_token}"
    }


@router.delete("/{template_id}")
async def delete_template(template_id: str, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    file_path_to_delete = template.file_path
    enqueue_file_deletions(db, (file_path_to_delete,))
    db.delete(template)
    db.commit()
    remove_files_best_effort((file_path_to_delete,))
    await notify_user(current_user.id, {"type": "updated"})
    return {"message": "Template deleted successfully"}


@router.get("/{template_id}/view")
def view_template(template_id: str, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template or not os.path.exists(template.file_path):
        raise HTTPException(status_code=404, detail="Template not found")

    encoded_title = quote(f"{template.title}.pdf")
    return FileResponse(template.file_path, media_type="application/pdf", headers={"Content-Disposition": f"inline; filename*=utf-8''{encoded_title}", "Cache-Control": "private, no-store", "Pragma": "no-cache"})

@router.get("/{template_id}/signature-positions")
def get_signature_positions(template_id: str, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    return [{"page": f.page, "x": f.x, "y": f.y} for f in template.signature_fields]


@router.put("/{template_id}/signature-positions")
async def set_signature_positions(
    template_id: str,
    data: schemas.SetSignaturePositionsRequest,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    require_existing_pdf_pages(template.file_path, (pos.page for pos in data.positions))
    for pos in data.positions:
        if pos.page < 1:
            raise HTTPException(status_code=400, detail="Invalid page number")
        if not (0 <= pos.x <= 1) or not (0 <= pos.y <= 1):
            raise HTTPException(status_code=400, detail="Coordinates must be between 0 and 1")

    db.query(TemplateSignatureField).filter(TemplateSignatureField.template_id == template_id).delete()

    for pos in data.positions:
        db.add(TemplateSignatureField(template_id=template_id, page=pos.page, x=pos.x, y=pos.y))

    db.commit()
    return {"message": "Signature positions saved", "count": len(data.positions)}

@router.get("/{template_id}/recipient-fields")
def get_template_recipient_fields(
    template_id: str,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    template = db.query(Template).filter(
        Template.id == template_id,
        Template.owner_id == current_user.id
    ).first()

    if not template:
        raise HTTPException(
            status_code=404,
            detail="Template not found"
        )

    fields = sorted(
        template.recipient_fields,
        key=lambda field: field.order_index
    )

    return [
        {
            "id": field.id,
            "label": field.label,
            "field_type": field.field_type,
            "required": field.required,
            "signer_id": None,
            "order_index": field.order_index
        }
        for field in fields
    ]

@router.put("/{template_id}/recipient-fields")
async def set_template_recipient_fields(
    template_id: str,
    data: schemas.SetRecipientFieldsRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    template = db.query(Template).filter(
        Template.id == template_id,
        Template.owner_id == current_user.id
    ).first()

    if not template:
        raise HTTPException(
            status_code=404,
            detail="Template not found"
        )

    existing_fields = list(template.recipient_fields)

    existing_by_id = {
        field.id: field
        for field in existing_fields
    }

    existing_by_label = {
        field.label.strip().casefold(): field
        for field in existing_fields
    }

    seen_ids = set()
    seen_labels = set()
    saved_fields = []

    for index, item in enumerate(data.fields):

        normalized_label = item.label.strip().casefold()

        if normalized_label in seen_labels:
            raise HTTPException(
                status_code=400,
                detail="Duplicate recipient field label"
            )

        seen_labels.add(normalized_label)

        field = None

        # An explicitly supplied ID must belong to this template.
        if item.id is not None:
            field = existing_by_id.get(item.id)

            if field is None:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid recipient field id for this template"
                )

            if field.id in seen_ids:
                raise HTTPException(
                    status_code=400,
                    detail="Duplicate recipient field id"
                )

        # Preserve backwards compatibility for fields without IDs.
        else:
            candidate = existing_by_label.get(
                normalized_label
            )

            if (
                candidate
                and candidate.id not in seen_ids
            ):
                field = candidate

        if field is None:
            field = TemplateRecipientField(
                template_id=template.id
            )

            db.add(field)

        field.label = item.label
        field.field_type = item.field_type
        field.required = item.required
        field.order_index = index

        db.flush()

        seen_ids.add(field.id)
        saved_fields.append(field)

    removed_ids = [
        field.id
        for field in existing_fields
        if field.id not in seen_ids
    ]

    if removed_ids:

        # Remove placements pointing to deleted recipient fields.
        db.query(TemplatePdfField).filter(
            TemplatePdfField.template_id == template.id,
            TemplatePdfField.recipient_field_id.in_(removed_ids)
        ).delete(
            synchronize_session=False
        )

        db.query(TemplateRecipientField).filter(
            TemplateRecipientField.template_id == template.id,
            TemplateRecipientField.id.in_(removed_ids)
        ).delete(
            synchronize_session=False
        )

    db.commit()

    fields = sorted(
        saved_fields,
        key=lambda field: field.order_index
    )

    return {
        "message": "Recipient fields saved",
        "count": len(fields),
        "fields": [
            {
                "id": field.id,
                "label": field.label,
                "field_type": field.field_type,
                "required": field.required,
                "signer_id": None,
                "order_index": field.order_index
            }
            for field in fields
        ]
    }

@router.get("/{template_id}/document-fields")
def get_template_pdf_fields(
    template_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    template = db.query(Template).filter(
        Template.id == template_id,
        Template.owner_id == current_user.id
    ).first()

    if not template:
        raise HTTPException(
            status_code=404,
            detail="Template not found"
        )

    recipient_by_id = {
        field.id: field
        for field in template.recipient_fields
    }

    return [
        {
            "id": field.id,
            "page": field.page,
            "x": field.x,
            "y": field.y,
            "field_type": field.field_type,
            "recipient_field_id": field.recipient_field_id,
            "recipient_field_label": (
                recipient_by_id[field.recipient_field_id].label
                if field.recipient_field_id in recipient_by_id
                else None
            ),
            "signer_id": None
        }
        for field in template.pdf_fields
    ]

@router.put("/{template_id}/document-fields")
async def set_template_pdf_fields(
    template_id: str,
    data: schemas.SetPdfFieldsRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    template = db.query(Template).filter(
        Template.id == template_id,
        Template.owner_id == current_user.id
    ).first()

    if not template:
        raise HTTPException(
            status_code=404,
            detail="Template not found"
        )

    recipient_by_id = {
        field.id: field
        for field in template.recipient_fields
    }

    recipient_by_label = {
        field.label.strip().casefold(): field
        for field in template.recipient_fields
    }

    require_existing_pdf_pages(template.file_path, (item.page for item in data.fields))
    resolved = []

    for item in data.fields:

        if item.page < 1:
            raise HTTPException(
                status_code=400,
                detail="Invalid page number"
            )

        if (
            not 0 <= item.x <= 1
            or not 0 <= item.y <= 1
        ):
            raise HTTPException(
                status_code=400,
                detail="Coordinates must be between 0 and 1"
            )

        recipient_field = None

        if item.field_type == "recipient":

            if item.recipient_field_id is not None:
                recipient_field = recipient_by_id.get(
                    item.recipient_field_id
                )

            elif item.recipient_field_label:
                recipient_field = recipient_by_label.get(
                    item.recipient_field_label
                    .strip()
                    .casefold()
                )

            if not recipient_field:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid recipient field for template placement"
                )

        resolved.append(
            (
                item,
                recipient_field
            )
        )

    db.query(TemplatePdfField).filter(
        TemplatePdfField.template_id == template.id
    ).delete(
        synchronize_session=False
    )

    for item, recipient_field in resolved:

        db.add(
            TemplatePdfField(
                template_id=template.id,
                field_type=item.field_type,
                recipient_field_id=(
                    recipient_field.id
                    if recipient_field
                    else None
                ),
                page=item.page,
                x=item.x,
                y=item.y
            )
        )

    db.commit()

    return {
        "message": "Template document fields saved",
        "count": len(resolved)
    }

@router.get("/{template_id}/page-count")
def get_template_page_count(template_id: str, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template or not os.path.exists(template.file_path):
        raise HTTPException(status_code=404, detail="Template not found")

    return {"page_count": pdf_page_count(template.file_path)}

@router.get("/{template_id}/preview-image")
def get_template_preview_image(template_id: str, page: int = 1, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template or not os.path.exists(template.file_path):
        raise HTTPException(status_code=404, detail="Template not found")

    try:
        image_bytes = render_pdf_preview(template.file_path, page)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid page number") from exc
    return Response(content=image_bytes, media_type="image/png")