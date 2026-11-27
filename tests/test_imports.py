import csv
import io
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from database.catalog import Catalog
from database.imports import ImportDrafts, ImportInvalid, MAX_CSV_BYTES, parse_csv
from database.models import ProductInput
from jev.client import JevClient, RecognitionError
from web.app import create_app

FIELDS = ["JAN商品コード", "商品名", "販売価格", "税区分", "部門・カテゴリー"]
MILK = ["0490123456789", "牛乳 1L", "198", "軽減税率", "食品 / 乳製品"]
TEA = ["12345678", "お茶", "120", "軽減税率", "飲料"]


def csv_bytes(rows, encoding="utf-8-sig", header=FIELDS):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue().encode(encoding)


@pytest.fixture
def client(tmp_path, monkeypatch, sign_in_admin):
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    return sign_in_admin(TestClient(create_app(tmp_path), base_url="https://testserver"))


@pytest.fixture
def photo():
    output = io.BytesIO()
    Image.new("RGB", (20, 20), "blue").save(output, "PNG")
    return output.getvalue()


def preview(client, rows):
    return client.post("/api/catalog/import/preview", files={"file": ("products.csv", csv_bytes(rows), "text/csv")}).json()


def commit(client, draft):
    return client.post("/api/catalog/import/commit", data={"token": draft["token"]})


def test_preview_is_read_only_commit_persists_and_repeat_is_idempotent(client, tmp_path):
    draft = preview(client, [MILK, TEA])
    assert draft["valid"] is True
    assert draft["counts"] == {"new": 2, "update": 0, "unchanged": 0}
    assert draft["needs_photo"] == 2
    assert client.get("/api/products").json() == []
    assert not (tmp_path / "products.csv").exists()
    assert commit(client, draft).status_code == 200
    products = client.get("/api/products").json()
    assert products[0]["jan_code"] == MILK[0]
    assert products[0]["tax_category"] == "reduced"
    assert not any(product["photo_ready"] for product in products)
    assert len(Catalog(tmp_path).list()) == 2  # Re-open repository, not cached state.
    assert commit(client, draft).status_code == 409
    next_draft = preview(client, [MILK, TEA])
    assert next_draft["counts"] == {"new": 0, "update": 0, "unchanged": 2}
    assert commit(client, next_draft).json()["backup_name"] is None
    assert client.get("/api/products").json() == products


def test_photo_completion_merge_backup_and_manual_pricing(client, photo, tmp_path):
    commit(client, preview(client, [MILK, TEA]))
    product = client.get("/api/products").json()[0]
    photo_url = f"/api/products/{product['id']}/photo"
    assert client.get(photo_url).status_code == 404
    assert client.put(photo_url, files={"photo": ("milk.png", photo, "image/png")}).status_code == 200
    product = client.get("/api/products").json()[0]
    assert product["photo_ready"] is True
    assert client.get(photo_url).headers["content-type"] == "image/jpeg"
    before = (tmp_path / "products.csv").read_bytes()
    updated = [*MILK[:2], "210", *MILK[3:]]
    draft = preview(client, [updated])
    assert draft["rows"][0]["before"]["price_jpy"] == 198
    assert draft["rows"][0]["after"]["price_jpy"] == 210
    assert draft["needs_photo"] == 0
    result = commit(client, draft).json()
    assert (tmp_path / "backups" / result["backup_name"]).read_bytes() == before
    after = client.get("/api/products").json()
    assert len(after) == 2  # Missing rows in the import do not delete products.
    assert after[0]["id"] == product["id"]
    assert after[0]["image_name"] == product["image_name"]
    assert after[0]["created_at"] == product["created_at"]
    assert after[0]["price_jpy"] == 210
    assert client.post("/api/basket/quote", json={"items": [{"product_id": after[1]["id"], "quantity": 2}]}).json()["total_jpy"] == 240


def test_stale_preview_cannot_overwrite_intervening_edit(client):
    commit(client, preview(client, [MILK]))
    draft = preview(client, [[*MILK[:2], "210", *MILK[3:]]])
    product = client.get("/api/products").json()[0]
    client.patch(f"/api/products/{product['id']}", json={
        "jan_code": product["jan_code"], "name": product["name"], "price_jpy": 220,
        "tax_category": product["tax_category"], "category": product["category"],
    })
    assert commit(client, draft).status_code == 409
    assert client.get("/api/products").json()[0]["price_jpy"] == 220


@pytest.mark.parametrize("rows", [
    [MILK, MILK], [MILK, ["bad", *TEA[1:]]], [MILK, [*TEA[:2], "1.5", *TEA[3:]]],
    [MILK, [*TEA[:3], "1", TEA[4]]], [MILK, TEA[:-1]], [],
    [[*MILK[:2], "9" * 5000, *MILK[3:]]],
])
def test_invalid_rows_never_write_partial_catalog(client, rows):
    result = preview(client, rows)
    assert result["valid"] is False
    assert result["errors"]
    assert "token" not in result
    assert client.get("/api/products").json() == []


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp932"])
def test_supported_encodings_preserve_jan_and_japanese(encoding):
    values, detected = parse_csv(csv_bytes([MILK], encoding))
    assert values[0].jan_code == MILK[0]
    assert values[0].name == MILK[1]
    assert detected == ("cp932" if encoding == "cp932" else "utf-8-sig")


def test_internal_headers_allow_reordering_but_no_ambiguous_columns():
    values, _ = parse_csv(csv_bytes([["飲料", "reduced", "120", "お茶", "12345678"]], header=["category", "tax_category", "price_jpy", "name", "jan_code"]))
    assert values[0].jan_code == "12345678"
    for header in [FIELDS + ["割引"], FIELDS[:-1] + ["商品名"]]:
        with pytest.raises(ImportInvalid):
            parse_csv(csv_bytes([MILK], header=header))


def test_size_row_and_syntax_limits():
    with pytest.raises(ImportInvalid):
        parse_csv(b"x" * (MAX_CSV_BYTES + 1))
    with pytest.raises(ImportInvalid):
        parse_csv(csv_bytes([[f"{index:013d}", *MILK[1:]] for index in range(1001)]))
    with pytest.raises(ImportInvalid):
        parse_csv((",".join(FIELDS) + '\n"unterminated').encode())


def test_expired_and_evicted_drafts_cannot_commit(tmp_path, monkeypatch):
    drafts = ImportDrafts(Catalog(tmp_path))
    first = drafts.prepare(csv_bytes([MILK]))
    for _ in range(8):
        drafts.prepare(csv_bytes([TEA]))
    assert len(drafts.pending) == 8
    with pytest.raises(ValueError, match="expired"):
        drafts.commit(first["token"])
    last = drafts.prepare(csv_bytes([MILK]))
    expires = drafts.pending[last["token"]][0]
    monkeypatch.setattr("database.imports.time", SimpleNamespace(monotonic=lambda: expires + 1))
    with pytest.raises(ValueError, match="expired"):
        drafts.commit(last["token"])
    assert drafts.catalog.list() == []


def test_failed_catalog_write_preserves_original(tmp_path, monkeypatch):
    catalog = Catalog(tmp_path)
    drafts = ImportDrafts(catalog)
    drafts.commit(drafts.prepare(csv_bytes([MILK]))["token"])
    before = catalog.path.read_bytes()
    draft = drafts.prepare(csv_bytes([TEA]))
    def fail_write(products):
        raise OSError("simulated disk failure")
    monkeypatch.setattr(catalog, "_write", fail_write)
    with pytest.raises(OSError):
        drafts.commit(draft["token"])
    assert catalog.path.read_bytes() == before


def test_missing_photo_blocks_entire_recognition_request(tmp_path):
    store = Catalog(tmp_path)
    drafts = ImportDrafts(store)
    drafts.commit(drafts.prepare(csv_bytes([MILK]))["token"])
    provider = JevClient("test-only", transport=httpx.MockTransport(lambda request: pytest.fail("No partial-catalog request allowed")))
    with pytest.raises(RecognitionError, match="missing reference photos"):
        provider.recognize(b"frame", store.list(), store.images)


def test_invalid_photo_does_not_erase_existing_photo(client, photo):
    commit(client, preview(client, [MILK]))
    product = client.get("/api/products").json()[0]
    url = f"/api/products/{product['id']}/photo"
    client.put(url, files={"photo": ("milk.png", photo)})
    before = client.get(url).content
    assert client.put(url, files={"photo": ("bad.png", b"invalid")}).status_code == 422
    assert client.get(url).content == before


def test_template_has_only_headers_and_no_fake_goods(client):
    result = client.get("/api/catalog-template.csv")
    assert result.status_code == 200
    assert list(csv.reader(io.StringIO(result.content.decode("utf-8-sig")))) == [
        ["ITEM_JAN_CODE", "ITEM_NAME", "UNIT_PRICE", "TAX_CATEGORY", "ITEM_CATEGORY"]
    ]
    products, _ = parse_csv(result.content + "0490123456789,Milk,198,reduced,Dairy\r\n".encode())
    assert products[0].jan_code == "0490123456789"
    assert products[0].price_jpy == 198


def test_legacy_catalog_header_is_migrated_with_backup(tmp_path, photo, sign_in_admin):
    store = Catalog(tmp_path)
    product = store.create(ProductInput(jan_code="0490123456789", name="Milk", price_jpy=198,
                                        tax_category="reduced", category="Dairy"), photo)
    with store.path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=Catalog.legacy_fields)
        writer.writeheader()
        writer.writerow(product.model_dump())
    original = store.path.read_bytes()

    with TestClient(create_app(tmp_path), base_url="https://testserver") as client:
        sign_in_admin(client)
        assert client.get("/api/products").json() == [{**product.model_dump(), "photo_ready": True}]
        export = client.get("/api/catalog.csv").content.decode("utf-8-sig")
    expected = ["ID", "ITEM_JAN_CODE", "ITEM_NAME", "UNIT_PRICE", "TAX_CATEGORY",
                "ITEM_CATEGORY", "ITEM_IMAGE", "CREATED_AT"]
    assert next(csv.reader(io.StringIO(export))) == expected
    with store.path.open(encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == expected
    assert store.list() == [product]
    assert (store.images / product.image_name).read_bytes() == photo
    store.migrate_headers()
    backups = list((tmp_path / "backups").glob("*.csv"))
    assert len(backups) == 1 and backups[0].read_bytes() == original
