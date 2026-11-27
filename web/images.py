import io
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 20_000_000


def normalize_image(data: bytes) -> bytes:
    """Validate content, apply phone rotation, strip EXIF and bound provider payloads."""
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Select a JPEG or PNG image of 8 MB or less.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in {"JPEG", "PNG"}:
                    raise ValueError("Only JPEG and PNG images are supported.")
                image.load()
                normalized = ImageOps.exif_transpose(image).convert("RGB")
                normalized.thumbnail((1280, 1280))
                output = io.BytesIO()
                normalized.save(output, format="JPEG", quality=85)
                return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("Could not read the image. Try again with a JPEG or PNG.") from exc
