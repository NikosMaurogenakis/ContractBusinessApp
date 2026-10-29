from app.db.database import SessionLocal
from app.db.models import Document
from app.functions import normalize_text


def main():
    last_id = ""
    total = 0

    with SessionLocal() as db:
        while True:
            rows = (
                db.query(
                    Document.id,
                    Document.title,
                    Document.signer_email
                )
                .filter(Document.id > last_id)
                .order_by(Document.id)
                .limit(500)
                .all()
            )

            if not rows:
                break

            db.bulk_update_mappings(
                Document,
                [
                    {
                        "id": row.id,
                        "title_search": normalize_text(row.title),
                        "signer_email_search": normalize_text(
                            row.signer_email
                        )
                    }
                    for row in rows
                ]
            )

            db.commit()
            total += len(rows)
            last_id = rows[-1].id

            print(f"Indexed {total} agreements")

    print("Document search backfill completed.")


if __name__ == "__main__":
    main()