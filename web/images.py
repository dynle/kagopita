import io
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.responses import JSONResponse

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
CLOUD_UPLOAD_BYTES = 4 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 20_000_000


def normalize_image(data: bytes, limit: int = MAX_UPLOAD_BYTES) -> bytes:
    """Validate content, apply phone rotation, strip EXIF and bound provider payloads."""
    if not data or len(data) > limit:
        raise ValueError(f"Select a JPEG or PNG image of {limit // (1024 * 1024)} MB or less.")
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


class PhotoRequestLimit:
    """Enforce the total multipart limit, including boundaries and form fields."""

    def __init__(self, app, limit: int):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and self.is_photo_request(scope):
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > self.limit:
                    response = JSONResponse({"detail": "Photo request exceeds 4 MiB."}, status_code=413)
                    await response(scope, receive, send)
                    return
                body.extend(chunk)
                if not message.get("more_body"):
                    break
            original_receive = receive
            replayed = False

            async def receive():
                nonlocal replayed
                if not replayed:
                    replayed = True
                    chunk = bytes(body)
                    body.clear()
                    return {"type": "http.request", "body": chunk, "more_body": False}
                return await original_receive()

        await self.app(scope, receive, send)

    @staticmethod
    def is_photo_request(scope) -> bool:
        path = scope["path"].rstrip("/")
        if scope["method"] == "POST":
            return path in {"/api/products", "/api/basket/recognize"}
        return scope["method"] == "PUT" and path.startswith("/api/products/") and path.endswith("/photo")
