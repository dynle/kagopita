import os
import time
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from database.catalog import Catalog
from database.imports import ImportDrafts, ImportInvalid, MAX_CSV_BYTES, template_csv
from database.models import BasketInput, ProductInput
from jev.client import RecognitionError
from jev.openjev import MAX_PRODUCTS, openjev_from_env
from jev.pricing import price_basket
from web.images import MAX_UPLOAD_BYTES, normalize_image


def create_app(data_dir: Path | None = None, recognizer=None) -> FastAPI:
    app = FastAPI(title="Kagopita", version="0.1.0")
    catalog = Catalog(data_dir or Path(os.getenv("KAGOPITA_DATA_DIR", "database/data")))
    catalog.migrate_headers()
    provider = recognizer if recognizer is not None else openjev_from_env()
    recognition_lock = Lock()
    static = Path(__file__).parent / "dist"
    app.state.catalog = catalog
    imports = ImportDrafts(catalog)

    @app.middleware("http")
    async def local_write_guard(request, call_next):
        # No auth in this local-only prototype. Prevent cross-site form submissions.
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and (
            (origin and origin != str(request.base_url).rstrip("/"))
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return Response("Cross-origin writes are disabled", status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/status")
    def status():
        return {"recognition_configured": recognizer is not None or provider.configured,
                "recognition_max_products": getattr(provider, "max_products", MAX_PRODUCTS),
                "mode": "prototype", "currency": "JPY", "tax_included": True}

    @app.get("/api/products")
    def products():
        return [{**p.model_dump(), "photo_ready": bool(p.image_name) and (catalog.images / p.image_name).is_file()}
                for p in catalog.list()]

    @app.post("/api/products", status_code=201)
    def create_product(name: str = Form(...), price_jpy: str = Form(...),
                       jan_code: str = Form(...), tax_category: str = Form(...),
                       category: str = Form(...), photo: UploadFile = File(...)):
        try:
            if not price_jpy.isascii() or not price_jpy.isdecimal():
                raise ValueError("Enter a nonnegative price in whole yen.")
            values = ProductInput(name=name, price_jpy=int(price_jpy), jan_code=jan_code,
                                  tax_category=tax_category, category=category)
            image = normalize_image(photo.file.read(MAX_UPLOAD_BYTES + 1))
            return catalog.create(values, image)
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            photo.file.close()

    @app.patch("/api/products/{product_id}")
    def update_product(product_id: str, values: ProductInput):
        try:
            return catalog.update(product_id, values)
        except KeyError as exc:
            raise HTTPException(404, "Product not found.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/products/{product_id}/photo")
    def product_photo(product_id: str):
        product = next((p for p in catalog.list() if p.id == product_id), None)
        if not product or not (catalog.images / product.image_name).is_file():
            raise HTTPException(404, "Product photo not found.")
        return FileResponse(catalog.images / product.image_name, media_type="image/jpeg")

    @app.put("/api/products/{product_id}/photo")
    def attach_photo(product_id: str, photo: UploadFile = File(...)):
        try:
            image = normalize_image(photo.file.read(MAX_UPLOAD_BYTES + 1))
            return catalog.attach_photo(product_id, image)
        except KeyError as exc:
            raise HTTPException(404, "Product not found.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            photo.file.close()

    @app.get("/api/catalog-template.csv")
    def import_template():
        return Response(template_csv(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="kagopita-import-template.csv"'})

    @app.post("/api/catalog/import/preview")
    def preview_import(file: UploadFile = File(...)):
        try:
            return {"valid": True, **imports.prepare(file.file.read(MAX_CSV_BYTES + 1))}
        except ImportInvalid as exc:
            return {"valid": False, "errors": exc.errors}
        finally:
            file.file.close()

    @app.post("/api/catalog/import/commit")
    def commit_import(token: str = Form(...)):
        try:
            return imports.commit(token)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(503, "Could not back up or save the catalog. Check server disk space and file permissions.") from exc

    @app.get("/api/catalog.csv")
    def export_catalog():
        return Response("\ufeff" + catalog.export(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="kagopita-products.csv"'})

    @app.post("/api/basket/quote")
    def quote(basket: BasketInput):
        try:
            return {**price_basket(basket.items, catalog.list()), "source": "manual", "needs_review": True}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/basket/recognize")
    def recognize(photo: UploadFile = File(...)):
        if not recognition_lock.acquire(blocking=False):
            photo.file.close()
            raise HTTPException(429, "A captured frame is already being analyzed.")
        started = time.monotonic()
        try:
            frame = normalize_image(photo.file.read(MAX_UPLOAD_BYTES + 1))
            snapshot = catalog.list()
            decision = provider.recognize(frame, snapshot, catalog.images)
            quote = price_basket(decision.pop("items"), snapshot)
            return {**quote, **decision, "source": "openjev", "elapsed_ms": round((time.monotonic() - started) * 1000)}
        except RecognitionError as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            photo.file.close()
            recognition_lock.release()

    @app.get("/")
    def index():
        if not (static / "index.html").is_file():
            raise HTTPException(503, "Build the React app first: cd web/frontend && npm ci && npm run build")
        return FileResponse(static / "index.html")

    app.mount("/assets", StaticFiles(directory=static / "assets", check_dir=False), name="assets")
    return app
