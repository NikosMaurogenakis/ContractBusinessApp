import os, tempfile
from typing import Optional

from PIL import Image, ImageDraw
from pyhanko.sign import signers
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from app.core.config import settings

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "static")

def vectors_to_image(
    paths,
    width=1600,
    height=400
):
    """
    Render signature vectors into a clean high-resolution
    transparent PNG.

    Final canvas: 1600 x 400
    Internal render: 3200 x 800
    """

    supersample = 2

    # Keep the same source-space proportions that
    # FastSign has historically used for normalized
    # signature coordinates.
    source_width = 1800
    source_height = 600

    # Internal whitespace around the actual signature.
    padding_ratio = 0.06

    # Final stroke thickness before supersampling.
    stroke_width = 10


    # -----------------------------------
    # Validate and collect vector paths
    # -----------------------------------

    valid_paths = []
    all_points = []


    for path in paths or []:

        if (
            not isinstance(path, list)
            or len(path) < 2
        ):
            continue


        current_path = []


        for point in path:

            if not isinstance(point, dict):
                continue


            try:
                x = float(point.get("x"))
                y = float(point.get("y"))

            except (TypeError, ValueError):
                continue


            if not (
                0 <= x <= 1
                and 0 <= y <= 1
            ):
                continue


            # Convert normalized coordinates into
            # source-space coordinates.
            px = x * source_width
            py = y * source_height


            current_path.append(
                (px, py)
            )


        if len(current_path) >= 2:

            valid_paths.append(
                current_path
            )

            all_points.extend(
                current_path
            )


    # -----------------------------------
    # Empty fallback
    # -----------------------------------

    if not all_points:

        img = Image.new(
            "RGBA",
            (width, height),
            (255, 255, 255, 0)
        )

        temp_file = tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".png"
        )

        img_path = temp_file.name
        temp_file.close()

        img.save(
            img_path,
            "PNG",
            compress_level=6
        )

        return img_path


    # -----------------------------------
    # Real signature bounds
    # -----------------------------------

    all_x = [
        point[0]
        for point in all_points
    ]

    all_y = [
        point[1]
        for point in all_points
    ]


    min_x = min(all_x)
    max_x = max(all_x)

    min_y = min(all_y)
    max_y = max(all_y)


    content_width = max(
        max_x - min_x,
        1.0
    )

    content_height = max(
        max_y - min_y,
        1.0
    )


    # -----------------------------------
    # Adaptive scale
    # -----------------------------------

    padding_x = (
        width *
        padding_ratio
    )

    padding_y = (
        height *
        padding_ratio
    )


    available_width = max(
        width -
        padding_x * 2,
        1
    )

    available_height = max(
        height -
        padding_y * 2,
        1
    )


    # Uniform scale:
    # never stretch X and Y independently.
    scale = min(
        available_width /
        content_width,

        available_height /
        content_height
    )


    fitted_width = (
        content_width *
        scale
    )

    fitted_height = (
        content_height *
        scale
    )


    offset_x = (
        width -
        fitted_width
    ) / 2

    offset_y = (
        height -
        fitted_height
    ) / 2


    # -----------------------------------
    # 2x supersampled render
    # -----------------------------------

    render_width = (
        width *
        supersample
    )

    render_height = (
        height *
        supersample
    )


    high_res_img = Image.new(
        "RGBA",
        (
            render_width,
            render_height
        ),
        (255, 255, 255, 0)
    )


    draw = ImageDraw.Draw(
        high_res_img
    )


    rendered_stroke_width = max(
        2,
        round(
            stroke_width *
            supersample
        )
    )


    for path in valid_paths:

        transformed_points = []


        for px, py in path:

            new_x = (
                (
                    (px - min_x) *
                    scale
                )
                +
                offset_x
            ) * supersample


            new_y = (
                (
                    (py - min_y) *
                    scale
                )
                +
                offset_y
            ) * supersample


            transformed_points.append(
                (new_x, new_y)
            )


        draw.line(
            transformed_points,
            fill=(0, 0, 0, 255),
            width=rendered_stroke_width,
            joint="curve"
        )


        # Rounded caps at the beginning
        # and end of each stroke.
        radius = (
            rendered_stroke_width /
            2
        )


        for px, py in (
            transformed_points[0],
            transformed_points[-1]
        ):

            draw.ellipse(
                (
                    px - radius,
                    py - radius,
                    px + radius,
                    py + radius
                ),
                fill=(0, 0, 0, 255)
            )


    # -----------------------------------
    # Antialias down to 1600 x 400
    # -----------------------------------

    img = high_res_img.resize(
        (width, height),
        Image.Resampling.LANCZOS
    )

    high_res_img.close()


    # -----------------------------------
    # Unique temporary signature
    # -----------------------------------

    temp_file = tempfile.NamedTemporaryFile(
        delete=False,
        suffix=".png"
    )

    img_path = temp_file.name
    temp_file.close()


    img.save(
        img_path,
        "PNG",
        compress_level=6
    )

    img.close()


    return img_path



def prepare_document_upload_pdf(file_bytes: bytes, trial_watermark: bool) -> bytes:
    """Parse and serialize an uploaded PDF entirely within one worker thread.

    No database objects or live PyMuPDF objects cross thread boundaries.
    The output PDF is identical to the existing upload flow.
    """
    import pymupdf as fitz

    with fitz.open(stream=file_bytes, filetype="pdf") as pdf_doc:
        if trial_watermark:
            watermark_text = (
                "GENERATED VIA FASTSIGN FREE TRIAL - "
                "NOT FOR COMMERCIAL OR LEGAL USE."
            )
            for page in pdf_doc:
                page.insert_text(
                    fitz.Point(30, page.rect.height - 20),
                    watermark_text,
                    fontsize=10,
                    fontname="hebo",
                    color=(0.8, 0, 0),
                )

        return pdf_doc.tobytes()

def find_project_file(filename: str) -> Optional[str]:
    if os.path.exists(filename):
        return filename

    current_dir = os.path.dirname(os.path.abspath(__file__))
    path_in_current = os.path.join(current_dir, filename)
    if os.path.exists(path_in_current):
        return path_in_current

    parent_dir = os.path.dirname(current_dir)
    path_in_parent = os.path.join(parent_dir, filename)
    if os.path.exists(path_in_parent):
        return path_in_parent

    return None


def get_unicode_font_path():
    font_path = os.path.join(STATIC_DIR, "fonts", "arial.TTF")
    return font_path if os.path.exists(font_path) else None


def apply_digital_seal(pdf_path: str):
    cert_path = settings.PDF_SEAL_CERT_PATH or find_project_file("fastsign.p12")
    passphrase = settings.PDF_SEAL_PASSPHRASE

    if not cert_path or not os.path.isfile(cert_path):
        raise RuntimeError("PDF signing certificate is unavailable")

    if not passphrase:
        raise RuntimeError("PDF signing passphrase is not configured")

    signer = signers.SimpleSigner.load_pkcs12(
        cert_path, passphrase=passphrase.encode("utf-8")
    )
    if signer is None:
        raise RuntimeError("Could not load the PDF signing certificate")

    with open(pdf_path, 'r+b') as f:
        writer = IncrementalPdfFileWriter(f)
        metadata = signers.PdfSignatureMetadata(
            field_name='FastSign_Digital_Seal',
            location='FastSign Server',
            reason='Tamper-Evident Security Seal',
        )
        signers.sign_pdf(writer, metadata, signer=signer, in_place=True)

    print("Cryptographic seal applied successfully (in-place)!")