"""Strict common-format catalog import; vendor-specific POS mapping is separate."""

import csv
import io
import secrets
import time
from collections import OrderedDict
from threading import Lock

from pydantic import ValidationError

from database.catalog import CSV_COLUMNS, Catalog
from database.models import ProductInput

MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000
FIELDS = ("jan_code", "name", "price_jpy", "tax_category", "category")
HEADERS = {
    **{key: key for key in FIELDS},
    **{CSV_COLUMNS[key]: key for key in FIELDS},
    "JAN商品コード": "jan_code", "商品JANコード": "jan_code",
    "商品名": "name", "商品名称": "name",
    "販売価格": "price_jpy", "単価": "price_jpy",
    "税区分": "tax_category", "部門・カテゴリー": "category",
}
TAX_LABELS = {"標準税率": "standard", "軽減税率": "reduced", "非課税": "exempt",
              "standard": "standard", "reduced": "reduced", "exempt": "exempt"}


class ImportInvalid(ValueError):
    def __init__(self, errors: list[dict]):
        super().__init__("Check the CSV contents.")
        self.errors = errors


def parse_csv(content: bytes) -> tuple[list[ProductInput], str]:
    if not content or len(content) > MAX_CSV_BYTES:
        raise ImportInvalid([{"row": 0, "message": "Choose a nonempty CSV file of 2 MB or less."}])
    for encoding in ("utf-8-sig", "cp932"):
        try:
            decoded = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportInvalid([{"row": 0, "message": "Use a UTF-8 or CP932 (Windows Shift-JIS) CSV file."}])
    rows = csv.reader(io.StringIO(decoded, newline=""), strict=True)
    try:
        header = next(rows, [])
        keys = [HEADERS.get(column.strip()) for column in header]
        if len(keys) != len(FIELDS) or set(keys) != set(FIELDS):
            raise ImportInvalid([{"row": 1, "message": "Use exactly the five template columns without duplicate or extra headers."}])
        values, errors, seen = [], [], {}
        for record_number, row in enumerate(rows, 1):
            line_number = rows.line_num
            if record_number > MAX_ROWS:
                raise ImportInvalid([{"row": line_number, "message": f"Each import supports up to {MAX_ROWS} products."}])
            if len(row) != len(keys):
                errors.append({"row": line_number, "message": "The number of columns differs from the header."})
                continue
            fields = {key: value.strip() for key, value in zip(keys, row)}
            if len(fields["price_jpy"]) > 8 or not fields["price_jpy"].isascii() or not fields["price_jpy"].isdecimal():
                errors.append({"row": line_number, "message": "UNIT_PRICE must be a whole yen amount without currency symbols or decimals."})
                continue
            fields["price_jpy"] = int(fields["price_jpy"])
            fields["tax_category"] = TAX_LABELS.get(fields["tax_category"], fields["tax_category"])
            try:
                product = ProductInput.model_validate(fields)
            except ValidationError as exc:
                invalid = ", ".join(str(error["loc"][0]) for error in exc.errors())
                errors.append({"row": line_number, "message": f"Check the input format: {invalid}"})
                continue
            if product.jan_code in seen:
                errors.append({"row": line_number, "message": f"{seen[product.jan_code]}: this earlier row has the same JAN."})
            else:
                seen[product.jan_code] = line_number
                values.append(product)
        if errors:
            raise ImportInvalid(errors)
        if not values:
            raise ImportInvalid([{"row": 2, "message": "The CSV contains no product rows."}])
        return values, encoding
    except csv.Error as exc:
        raise ImportInvalid([{"row": rows.line_num, "message": "Invalid CSV syntax. Check quotation marks and field lengths."}]) from exc


class ImportDrafts:
    """Preview exact server-held rows, then commit once against the same catalog.

    Drafts expire after ten minutes and on server restart. At most eight drafts
    are retained so repeated uploads cannot grow server memory without a bound.
    """

    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self.pending = OrderedDict()
        self.lock = Lock()

    def prepare(self, content: bytes) -> dict:
        values, encoding = parse_csv(content)
        preview = self.catalog.preview_import(values)
        token = secrets.token_urlsafe(24)
        with self.lock:
            now = time.monotonic()
            self.pending = OrderedDict((key, draft) for key, draft in self.pending.items() if draft[0] > now)
            while len(self.pending) >= 8:
                self.pending.popitem(last=False)
            self.pending[token] = (now + 600, preview.pop("catalog_version"), values)
        return {**preview, "token": token, "encoding": encoding, "expires_in_seconds": 600}

    def commit(self, token: str) -> dict:
        with self.lock:
            draft = self.pending.get(token)
            if draft is None or draft[0] <= time.monotonic():
                self.pending.pop(token, None)
                raise ValueError("This preview has expired or was already applied. Preview the CSV again.")
            result = self.catalog.apply_import(draft[2], draft[1])
            del self.pending[token]
            return result


def template_csv() -> str:
    # Header-only template avoids registering fictitious products accidentally.
    return "\ufeff" + ",".join(CSV_COLUMNS[key] for key in FIELDS) + "\r\n"
