import os
from typing import Optional

from PIL import Image, ImageDraw
from pyhanko.sign import signers
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "static")

def vectors_to_image(paths, width=1800, height=600):
    img = Image.new("RGBA", (width, height), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)

    all_x, all_y = [], []
    for path in paths:
        if len(path) < 2:
            continue
        points = [(pt["x"] * width, pt["y"] * height) for pt in path]
        draw.line(points, fill=(0, 0, 0, 255), width=12)
        all_x.extend(p[0] for p in points)
        all_y.extend(p[1] for p in points)

    if all_x and all_y:
        pad = 20
        left = max(0, min(all_x) - pad)
        top = max(0, min(all_y) - pad)
        right = min(width, max(all_x) + pad)
        bottom = min(height, max(all_y) + pad)
        img = img.crop((left, top, right, bottom))

    img_path = "/tmp/temp_signature.png"
    img.save(img_path, "PNG")
    return img_path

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
    cert_path = find_project_file("fastsign.p12")

    if not cert_path:
        print("Certificate not found! The container cannot see 'fastsign.p12'.")
        return

    try:
        signer = signers.SimpleSigner.load_pkcs12(cert_path, passphrase=b'fastsign123')

        with open(pdf_path, 'r+b') as f:
            w = IncrementalPdfFileWriter(f)
            meta = signers.PdfSignatureMetadata(
                field_name='FastSign_Digital_Seal',
                location='FastSign Server',
                reason='Tamper-Evident Security Seal (eIDAS compliant)',
            )
            signers.sign_pdf(w, meta, signer=signer, in_place=True)

        print("Cryptographic seal applied successfully (in-place)!")
    except Exception as e:
        print(f"Failed to apply digital seal: {e}")