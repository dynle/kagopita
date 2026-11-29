import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg import OperationalError
from pydantic import ValidationError

from database.accounts import Accounts
from database.catalog import Catalog
from database.cloud import CloudStore, PhotoUnavailable
from database.imports import ImportDrafts, ImportInvalid, MAX_CSV_BYTES, template_csv
from database.models import BasketInput, ProductInput
from jev.client import MAX_PRODUCTS as JEV_MAX_PRODUCTS, JevClient, RecognitionError
from jev.openjev import MAX_PRODUCTS as OPENJEV_MAX_PRODUCTS, openjev_from_env
from jev.pricing import price_basket
from web.auth import setup_auth
from web.images import CLOUD_UPLOAD_BYTES, MAX_UPLOAD_BYTES, PhotoRequestLimit, normalize_image


def create_app(data_dir: Path | None = None, recognizer=None, *,
               cloud: CloudStore | None = None, vercel: bool = False) -> FastAPI:
    if cloud is None and data_dir is None:
        cloud = CloudStore.from_env(require_config=True)

    @asynccontextmanager
    async def lifespan(app):
        if cloud:
            cloud.pool.open()
        try:
            yield
        finally:
            if cloud:
                cloud.pool.close()
                cloud.photos.client.close()

    app = FastAPI(title="Kagopita", version="0.1.0", lifespan=lifespan,
                  docs_url=None if vercel else "/docs", redoc_url=None if vercel else "/redoc",
                  openapi_url=None if vercel else "/openapi.json")
    if cloud:
        catalog, accounts, imports = cloud.catalog, cloud.accounts, cloud.imports

        @app.exception_handler(OperationalError)
        @app.exception_handler(PhotoUnavailable)
        async def store_unavailable(request, exc):
            return JSONResponse({"detail": "Cloud storage is temporarily unavailable."}, status_code=503)
    else:
        catalog = Catalog(data_dir)
        catalog.migrate_headers()
        accounts, imports = Accounts(catalog.directory), ImportDrafts(catalog)
    if vercel:
        app.add_middleware(PhotoRequestLimit, limit=CLOUD_UPLOAD_BYTES)
    photo_limit = CLOUD_UPLOAD_BYTES if vercel else MAX_UPLOAD_BYTES
    default_provider = "jev" if vercel else os.getenv("KAGOPITA_RECOGNIZER", "jev").strip().lower()
    if default_provider not in {"openjev", "jev"}:
        raise ValueError("KAGOPITA_RECOGNIZER must be openjev or jev.")
    providers = {
        "jev": JevClient(
            os.getenv("TYPESAFE_API_KEY", "").strip(),
            os.getenv("JEV_MODEL", "jev-1.14.0"),
            localize=os.getenv("KAGOPITA_JEV_OUTLINES", "1").strip() == "1",
        ),
    }
    if not vercel:
        providers["openjev"] = openjev_from_env()
    if recognizer is not None:
        providers[default_provider] = recognizer
    recognition_lock = Lock()
    static = Path(__file__).parent / "dist"
    app.state.catalog = catalog
    auth = setup_auth(app, accounts, cloud, vercel=vercel)
    signed_in = [Depends(auth.require_user)]
    admin_only = [Depends(auth.require_admin)]

    @app.middleware("http")
    async def same_origin_write_guard(request, call_next):
        # Restrict cross-site requests before account or catalog mutations.
        origin = request.headers.get("origin")
        if vercel and request.headers.get("x-forwarded-proto") == "https":
            request.scope["scheme"] = "https"
        # Vercel may replace Host during proxying. Use its public host for Origin checks.
        forwarded_host = request.headers.get("x-forwarded-host") if vercel else None
        expected_origin = (f"{request.scope['scheme']}://{forwarded_host}"
                           if forwarded_host else str(request.base_url).rstrip("/"))
        if request.method not in {"GET", "HEAD", "OPTIONS"} and (
            (origin and origin != expected_origin)
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return Response("Cross-origin writes are disabled", status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/status", dependencies=signed_in)
    def status():
        models = {}
        for name, provider in providers.items():
            configured = provider is recognizer or provider.configured
            reason = None
            if not configured:
                reason = provider.configuration_error
            elif name == "openjev" and provider is not recognizer:
                reason = provider.availability_error()
            max_products = JEV_MAX_PRODUCTS if name == "jev" else OPENJEV_MAX_PRODUCTS
            models[name] = {"configured": configured, "available": reason is None,
                            "reason": reason, "max_products": getattr(provider, "max_products", max_products)}
        if vercel:
            models["openjev"] = {"configured": False, "available": False, "disabled": True,
                                 "reason": "Local OpenJev is disabled on this deployment.",
                                 "max_products": OPENJEV_MAX_PRODUCTS}
        selected = models[default_provider]
        return {"recognition_configured": selected["configured"],
                "recognition_provider": default_provider, "recognition_max_products": selected["max_products"],
                "recognition_models": models, "photo_max_bytes": photo_limit,
                "mode": "prototype", "currency": "JPY", "tax_included": True}

    @app.get("/api/products", dependencies=signed_in)
    def products():
        return [{**p.model_dump(), "photo_ready": catalog.has_photo(p)}
                for p in catalog.list()]

    @app.post("/api/products", status_code=201, dependencies=admin_only)
    def create_product(name: str = Form(...), price_jpy: str = Form(...),
                       jan_code: str = Form(...), tax_category: str = Form(...),
                       category: str = Form(...), photo: UploadFile = File(...)):
        try:
            if not price_jpy.isascii() or not price_jpy.isdecimal():
                raise ValueError("Enter a nonnegative price in whole yen.")
            values = ProductInput(name=name, price_jpy=int(price_jpy), jan_code=jan_code,
                                  tax_category=tax_category, category=category)
            image = normalize_image(photo.file.read(photo_limit + 1), photo_limit)
            return catalog.create(values, image)
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            photo.file.close()

    @app.patch("/api/products/{product_id}", dependencies=admin_only)
    def update_product(product_id: str, values: ProductInput):
        try:
            return catalog.update(product_id, values)
        except KeyError as exc:
            raise HTTPException(404, "Product not found.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/products/{product_id}/photo", dependencies=admin_only)
    def product_photo(product_id: str):
        product = next((p for p in catalog.list() if p.id == product_id), None)
        if not product or not catalog.has_photo(product):
            raise HTTPException(404, "Product photo not found.")
        if cloud:
            return Response(catalog.read_photo(product.image_name), media_type="image/jpeg")
        return FileResponse(catalog.images / product.image_name, media_type="image/jpeg")

    @app.put("/api/products/{product_id}/photo", dependencies=admin_only)
    def attach_photo(product_id: str, photo: UploadFile = File(...)):
        try:
            image = normalize_image(photo.file.read(photo_limit + 1), photo_limit)
            return catalog.attach_photo(product_id, image)
        except KeyError as exc:
            raise HTTPException(404, "Product not found.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            photo.file.close()

    @app.get("/api/catalog-template.csv", dependencies=admin_only)
    def import_template():
        return Response(template_csv(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="kagopita-import-template.csv"'})

    @app.post("/api/catalog/import/preview")
    def preview_import(user: dict = Depends(auth.require_admin), file: UploadFile = File(...)):
        try:
            content = file.file.read(MAX_CSV_BYTES + 1)
            result = imports.prepare(content, user["user_id"]) if cloud else imports.prepare(content)
            return {"valid": True, **result}
        except ImportInvalid as exc:
            return {"valid": False, "errors": exc.errors}
        finally:
            file.file.close()

    @app.post("/api/catalog/import/commit")
    def commit_import(user: dict = Depends(auth.require_admin), token: str = Form(...)):
        try:
            return imports.commit(token, user["user_id"]) if cloud else imports.commit(token)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(503, "Could not back up or save the catalog. Check server disk space and file permissions.") from exc

    @app.get("/api/catalog.csv", dependencies=admin_only)
    def export_catalog():
        return Response("\ufeff" + catalog.export(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="kagopita-products.csv"'})

    @app.post("/api/basket/quote", dependencies=signed_in)
    def quote(basket: BasketInput):
        try:
            return {**price_basket(basket.items, catalog.list()), "source": "manual", "needs_review": True}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/basket/recognize")
    def recognize(
        user: dict = Depends(auth.require_user),
        photo: UploadFile = File(...),
        provider: Literal["jev", "openjev"] | None = Form(None),
    ):
        provider_name = provider or default_provider
        if provider_name not in providers:
            photo.file.close()
            raise HTTPException(403, "Local OpenJev is disabled on this deployment.")
        recognizer_for_request = providers[provider_name]
        if not vercel and not recognition_lock.acquire(blocking=False):
            photo.file.close()
            raise HTTPException(429, "A captured frame is already being analyzed.")
        started = time.monotonic()
        try:
            frame = normalize_image(photo.file.read(photo_limit + 1), photo_limit)
            snapshot = catalog.list()
            limit_notice = None
            if cloud:
                def reserve():
                    nonlocal limit_notice
                    reservation = cloud.reserve_recognition(user["user_id"])
                    if not reservation.allowed:
                        raise HTTPException(429, reservation.notice)
                    limit_notice = reservation.notice

                decision = recognizer_for_request.recognize(
                    frame, snapshot, catalog.read_photo,
                    before_request=reserve if provider_name == "jev" else None,
                )
            else:
                decision = recognizer_for_request.recognize(frame, snapshot, catalog.images)
            quote = price_basket(decision.pop("items"), snapshot)
            outlines = []
            count = sum(line["quantity"] for line in quote["items"])
            outline_notice = None
            if provider_name == "openjev" and count and not decision.get("detections"):
                if decision.get("complete_estimate"):
                    from jev.regions import estimate_foreground_outlines

                    outlines = estimate_foreground_outlines(frame, count)
                    if not outlines:
                        outline_notice = "Outlines unavailable. Use a plain background and leave space between products."
                else:
                    outline_notice = "Outlines withheld because this estimate needs review."
            return {
                **quote, **decision, "item_outlines": outlines,
                **({"recognition_limit": limit_notice} if limit_notice else {}),
                "outline_notice": outline_notice, "source": provider_name,
                "elapsed_ms": round((time.monotonic() - started) * 1000),
            }
        except RecognitionError as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            photo.file.close()
            if not vercel:
                recognition_lock.release()

    @app.get("/")
    def index():
        if not (static / "index.html").is_file():
            raise HTTPException(503, "Build the React app first: cd web/frontend && npm ci && npm run build")
        return FileResponse(static / "index.html")

    app.mount("/assets", StaticFiles(directory=static / "assets", check_dir=False), name="assets")
    return app
