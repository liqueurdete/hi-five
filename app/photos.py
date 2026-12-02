"""Photo processing: Pillow resize to max 1200px, JPEG ~80%, EXIF stripped."""
import io

from fastapi import HTTPException
from PIL import Image, ImageOps

MAX_DIM = 1200


def process_photo(raw: bytes) -> bytes:
    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((MAX_DIM, MAX_DIM))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)  # re-encode without exif -> EXIF stripped
        return buf.getvalue()
    except Exception:
        raise HTTPException(status_code=400, detail="error_bad_image")
