"""Single-process CSV repository. Photos and CSV stay under a private data dir."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

from database.models import Product, ProductInput


class CatalogChanged(ValueError):
    pass


def version_of(products: list[Product]) -> str:
    content = json.dumps([p.model_dump() for p in products], sort_keys=True).encode()
    return hashlib.sha256(content).hexdigest()


CSV_COLUMNS = {
    "id": "ID",
    "jan_code": "ITEM_JAN_CODE",
    "name": "ITEM_NAME",
    "price_jpy": "UNIT_PRICE",
    "tax_category": "TAX_CATEGORY",
    "category": "ITEM_CATEGORY",
    "image_name": "ITEM_IMAGE",
    "created_at": "CREATED_AT",
}


class Catalog:
    fields = list(CSV_COLUMNS.values())
    legacy_fields = list(CSV_COLUMNS)

    def __init__(self, directory: Path):
        self.directory = directory
        self.images = directory / "images"
        self.images.mkdir(parents=True, exist_ok=True)
        self.path = directory / "products.csv"
        self.lock = RLock()

    def list(self) -> list[Product]:
        with self.lock:
            if not self.path.exists():
                return []
            with self.path.open(encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames == self.fields:
                    column_names = CSV_COLUMNS
                elif reader.fieldnames == self.legacy_fields:
                    column_names = {field: field for field in self.legacy_fields}
                else:
                    raise ValueError("Invalid product CSV header.")
                products = []
                ids = set()
                jan_codes = set()
                for stored_row in reader:
                    row = {field: stored_row[column] for field, column in column_names.items()}
                    row["price_jpy"] = int(row["price_jpy"])
                    product = Product.model_validate(row)
                    if product.id in ids or product.jan_code in jan_codes:
                        raise ValueError("The product CSV contains duplicate IDs or JANs.")
                    ids.add(product.id)
                    jan_codes.add(product.jan_code)
                    products.append(product)
                return products

    def _write(self, products: list[Product]) -> None:
        # Replace an entire snapshot, so readers never see a partially written CSV.
        name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="", dir=self.directory,
                suffix=".tmp", delete=False,
            ) as handle:
                name = handle.name
                writer = csv.DictWriter(handle, fieldnames=self.fields)
                writer.writeheader()
                writer.writerows(self._csv_row(product.model_dump()) for product in products)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, self.path)
        finally:
            if name and Path(name).exists():
                Path(name).unlink()

    @staticmethod
    def _csv_row(row: dict) -> dict:
        return {column: row[field] for field, column in CSV_COLUMNS.items()}

    def _backup(self) -> str | None:
        if not self.path.exists():
            return None
        backups = self.directory / "backups"
        backups.mkdir(exist_ok=True)
        filename = f"products-{uuid4().hex}.csv"
        with (backups / filename).open("xb") as backup:
            backup.write(self.path.read_bytes())
            backup.flush()
            os.fsync(backup.fileno())
        return filename

    def migrate_headers(self) -> None:
        with self.lock:
            if not self.path.exists():
                return
            with self.path.open(encoding="utf-8", newline="") as handle:
                headings = next(csv.reader(handle), None)
            if headings != self.legacy_fields:
                return
            products = self.list()
            self._backup()
            self._write(products)

    def create(self, values: ProductInput, image: bytes) -> Product:
        with self.lock:
            products = self.list()
            if any(p.jan_code == values.jan_code for p in products):
                raise ValueError("This JAN is already registered.")
            product = Product(
                **values.model_dump(), id=uuid4().hex, image_name=f"{uuid4().hex}.jpg",
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            image_path = self.images / product.image_name
            image_path.write_bytes(image)
            try:
                self._write([*products, product])
            except Exception:
                image_path.unlink(missing_ok=True)
                raise
            return product

    def update(self, product_id: str, values: ProductInput) -> Product:
        with self.lock:
            products = self.list()
            if any(p.id != product_id and p.jan_code == values.jan_code for p in products):
                raise ValueError("This JAN is already registered.")
            for index, product in enumerate(products):
                if product.id == product_id:
                    updated = Product(**{**product.model_dump(), **values.model_dump()})
                    products[index] = updated
                    self._write(products)
                    return updated
            raise KeyError(product_id)

    def attach_photo(self, product_id: str, image: bytes) -> Product:
        with self.lock:
            products = self.list()
            for index, product in enumerate(products):
                if product.id != product_id:
                    continue
                # Keep old files so pre-import CSV backups can still reference them.
                image_name = f"{uuid4().hex}.jpg"
                image_path = self.images / image_name
                image_path.write_bytes(image)
                updated = Product(**{**product.model_dump(), "image_name": image_name})
                products[index] = updated
                try:
                    self._write(products)
                except Exception:
                    image_path.unlink(missing_ok=True)
                    raise
                return updated
            raise KeyError(product_id)

    def preview_import(self, values: list[ProductInput]) -> dict:
        with self.lock:
            products = self.list()
            return preview_rows(products, values, self.has_photo)

    def apply_import(self, values: list[ProductInput], expected_version: str) -> dict:
        with self.lock:
            products = self.list()
            if version_of(products) != expected_version:
                raise CatalogChanged("The catalog has changed since the preview. Preview the CSV again.")
            validate_import_rows(values)
            preview = self.preview_import(values)
            if not (preview["counts"]["new"] or preview["counts"]["update"]):
                return {"counts": preview["counts"], "backup_name": None}
            apply_rows(products, values)
            # Back up the exact previous catalog before any replacement. Images are retained.
            backup_name = self._backup()
            self._write(products)
            return {"counts": preview["counts"], "backup_name": backup_name}

    def has_photo(self, product: Product) -> bool:
        return bool(product.image_name) and (self.images / product.image_name).is_file()

    def read_photo(self, name: str) -> bytes:
        return (self.images / name).read_bytes()

    def export(self) -> str:
        return export_products(self.list())


def preview_rows(products: list[Product], values: list[ProductInput], has_photo) -> dict:
    by_jan = {p.jan_code: p for p in products}
    rows = []
    for value in values:
        previous = by_jan.get(value.jan_code)
        before = previous.model_dump(include=set(ProductInput.model_fields)) if previous else None
        after = value.model_dump()
        action = "new" if previous is None else "unchanged" if before == after else "update"
        rows.append({"action": action, "before": before, "after": after,
                     "needs_photo": previous is None or not previous.image_name
                     or not has_photo(previous)})
    return {"catalog_version": version_of(products), "rows": rows,
            "counts": {action: sum(row["action"] == action for row in rows)
                       for action in ("new", "update", "unchanged")},
            "needs_photo": sum(row["needs_photo"] for row in rows)}


def validate_import_rows(values: list[ProductInput]) -> None:
    if len({value.jan_code for value in values}) != len(values):
        raise ValueError("The import contains duplicate JANs.")


def apply_rows(products: list[Product], values: list[ProductInput]) -> None:
    by_jan = {p.jan_code: index for index, p in enumerate(products)}
    for value in values:
        if value.jan_code in by_jan:
            index = by_jan[value.jan_code]
            products[index] = Product(**{**products[index].model_dump(), **value.model_dump()})
        else:
            products.append(Product(**value.model_dump(), id=uuid4().hex,
                                    created_at=datetime.now(timezone.utc).isoformat()))


def export_products(products: list[Product]) -> str:
    # Spreadsheet-safe export; canonical storage keeps the exact product name.
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(CSV_COLUMNS.values()))
    writer.writeheader()
    for product in products:
        row = product.model_dump()
        row["name"] = spreadsheet_safe(row["name"])
        # Preserve leading zeroes and prevent spreadsheet formula interpretation.
        row["jan_code"] = "'" + row["jan_code"]
        row["category"] = spreadsheet_safe(row["category"])
        writer.writerow(Catalog._csv_row(row))
    return output.getvalue()


def spreadsheet_safe(value: str) -> str:
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
