import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from database.catalog import Catalog
from database.models import ProductInput
from web.app import create_app

VALUES = {"name": "牛乳 1L", "price_jpy": 198, "jan_code": "0490123456789", "tax_category": "reduced", "category": "食品 / 乳製品"}


@pytest.fixture
def photo():
    output = io.BytesIO()
    image = Image.new("RGB", (40, 30), "green")
    exif = Image.Exif()
    exif[270] = "private metadata"
    image.save(output, "JPEG", exif=exif)
    return output.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch, sign_in_admin):
    monkeypatch.setenv("KAGOPITA_RECOGNIZER", "openjev")
    monkeypatch.setenv("KAGOPITA_OPENJEV_URL", "")
    return sign_in_admin(TestClient(create_app(tmp_path), base_url="https://testserver"))


def register(client, photo, **overrides):
    return client.post("/api/products", data={**VALUES, **overrides}, files={"photo": ("milk.jpg", photo, "image/jpeg")})


def test_registration_persistence_edit_and_quote(client, photo, tmp_path):
    created = register(client, photo)
    assert created.status_code == 201
    product = created.json()
    persisted = Catalog(tmp_path).list()[0]
    assert persisted.jan_code == VALUES["jan_code"]
    assert persisted.tax_category == "reduced"
    assert persisted.category == VALUES["category"]
    image = client.get(f"/api/products/{product['id']}/photo")
    assert image.status_code == 200
    with Image.open(io.BytesIO(image.content)) as normalized:
        assert not normalized.getexif()
    edited = client.patch(f"/api/products/{product['id']}", json={**VALUES, "price_jpy": 210})
    assert edited.status_code == 200
    quote = client.post("/api/basket/quote", json={"items": [{"product_id": product["id"], "quantity": 2}, {"product_id": product["id"], "quantity": 1}]})
    assert quote.json()["total_jpy"] == 630
    assert quote.json()["items"][0]["quantity"] == 3
    assert quote.json()["items"][0]["tax_category"] == "reduced"


@pytest.mark.parametrize("values", [
    {"price_jpy": "-1"}, {"price_jpy": "1.5"}, {"price_jpy": "1e3"}, {"price_jpy": "10000001"},
    {"price_jpy": "NaN"}, {"price_jpy": "１２３"}, {"jan_code": "123"}, {"jan_code": "abcdefgh"},
    {"tax_category": "unknown"}, {"category": " "}, {"name": " "},
])
def test_invalid_product_fields(client, photo, values):
    assert register(client, photo, **values).status_code == 422
    assert client.get("/api/products").json() == []


def test_duplicate_jan_and_bad_photos(client, photo):
    assert register(client, photo).status_code == 201
    assert register(client, photo).status_code == 422
    assert register(client, b"not a photo", jan_code="12345678").status_code == 422
    assert len(client.get("/api/products").json()) == 1


@pytest.mark.parametrize("quantity", [-1, 0, 1.5, True, 100, "2"])
def test_invalid_quantities(client, quantity):
    assert client.post("/api/basket/quote", json={"items": [{"product_id": "unknown", "quantity": quantity}]}).status_code == 422


def test_unknown_product_and_duplicate_overflow(client, photo):
    assert client.post("/api/basket/quote", json={"items": [{"product_id": "unknown", "quantity": 1}]}).status_code == 422
    product = register(client, photo).json()
    assert client.post("/api/basket/quote", json={"items": [{"product_id": product["id"], "quantity": 50}] * 2}).status_code == 422
    assert client.post("/api/basket/quote", json={"items": []}).json()["total_jpy"] == 0


def test_export_escapes_formulas_preserves_leading_zero(client, photo):
    register(client, photo, name="=HYPERLINK(1)", category="+123")
    result = client.get("/api/catalog.csv")
    assert "'=HYPERLINK(1)" in result.text
    assert "'0490123456789" in result.text
    assert "'+123" in result.text
    assert client.get("/api/products").json()[0]["name"] == "=HYPERLINK(1)"


def test_disabled_openjev_does_not_fake_recognition(client, photo):
    register(client, photo)
    assert client.get("/api/status").json()["recognition_configured"] is False
    for _ in range(2):
        result = client.post("/api/basket/recognize", files={"photo": ("basket.jpg", photo, "image/jpeg")})
        assert result.status_code == 503
        assert "KAGOPITA_OPENJEV_URL" in result.json()["detail"]
        assert "total_jpy" not in result.json()


def test_cross_origin_write_rejected(client, photo):
    result = client.post("/api/products", headers={"Origin": "https://other.example"}, data=VALUES, files={"photo": ("x.jpg", photo)})
    assert result.status_code == 403
    assert client.get("/api/products").json() == []


def test_parallel_catalog_writes_preserve_all_rows(tmp_path, photo):
    catalog = Catalog(tmp_path)
    def create(index):
        return catalog.create(ProductInput(**{**VALUES, "jan_code": f"{index:013d}"}), photo)
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(create, range(12)))
    assert {p.id for p in catalog.list()} == {p.id for p in records}


def test_ui_assets_served(client):
    assert client.get("/").status_code == 200
    import re
    html = client.get("/").text
    assert '<div id="root"></div>' in html
    assets = re.findall(r'(?:src|href)="(/assets/[^\"]+)"', html)
    assert any(path.endswith(".js") for path in assets)
    assert any(path.endswith(".css") for path in assets)
    for path in assets:
        assert client.get(path).status_code == 200


def test_openjev_capture_uses_local_json_api_and_catalog_price(tmp_path, photo, monkeypatch, sign_in_admin):
    import base64
    import json

    import httpx

    from jev.openjev import OpenJevClient

    requests = []

    def respond(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"models": []})
        requests.append(request)
        assert str(request.url) == "http://127.0.0.1:8080/v1/systemone"
        assert "authorization" not in request.headers
        body = json.loads(request.content)
        assert body["model"] == "openjev-latest"
        assert body["samples"] == 1
        assert len(body["images"]) == 2
        assert body["images"][0] != body["images"][1]
        for image in body["images"]:
            prefix, encoded = image.split(",", 1)
            assert prefix == "data:image/jpeg;base64"
            assert base64.b64decode(encoded, validate=True).startswith(b"\xff\xd8")
        assert '"basket_photo": "image 1"' in body["state"]
        assert '"reference": "image 2"' in body["state"]
        assert "price_jpy" not in body["state"]
        answers = {
            key: {
                "type": "choice",
                "choice": choice,
                "confidence": 1,
                "probabilities": {option: float(option == choice) for option in question["criteria"]},
            }
            for key, question in body["questions"].items()
            for choice in ["clear" if key == "visibility" else "2"]
        }
        return httpx.Response(200, json={"model": body["model"], "answers": answers})

    provider = OpenJevClient("http://127.0.0.1:8080", transport=httpx.MockTransport(respond))
    monkeypatch.setenv("KAGOPITA_RECOGNIZER", "jev")
    monkeypatch.setattr("web.app.openjev_from_env", lambda: provider)
    with TestClient(create_app(tmp_path), base_url="https://testserver") as client:
        sign_in_admin(client)
        status = client.get("/api/status").json()
        assert status["recognition_provider"] == "jev"
        assert status["recognition_models"]["openjev"]["available"] is True
        assert status["recognition_models"]["openjev"]["max_products"] == 7
        assert register(client, photo).status_code == 201
        output = io.BytesIO()
        basket = Image.new("RGB", (240, 160), "white")
        draw = ImageDraw.Draw(basket)
        draw.rectangle((23, 34, 78, 118), fill="darkblue")
        draw.rectangle((143, 34, 198, 118), fill="darkblue")
        basket.save(output, "JPEG")
        result = client.post("/api/basket/recognize", data={"provider": "openjev"},
                             files={"photo": ("basket.jpg", output.getvalue(), "image/jpeg")})
    assert result.status_code == 200
    quote = result.json()
    assert quote["source"] == "openjev"
    assert quote["total_jpy"] == 396
    assert quote["items"][0]["quantity"] == 2
    assert quote["detections"] == []
    assert len(quote["item_outlines"]) == 2
    assert len(requests) == 1


@pytest.mark.parametrize("outlines", ["0", "1"])
def test_hosted_jev_selection_sets_localization_and_requires_key(tmp_path, photo, monkeypatch, outlines, sign_in_admin):
    from jev.client import JevClient

    monkeypatch.setenv("KAGOPITA_RECOGNIZER", "jev")
    monkeypatch.setenv("KAGOPITA_JEV_OUTLINES", outlines)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    configured = []

    def capture_config(key, model, *, localize):
        configured.append(localize)
        return JevClient(key, model, localize=localize)

    monkeypatch.setattr("web.app.JevClient", capture_config)
    with TestClient(create_app(tmp_path), base_url="https://testserver") as client:
        sign_in_admin(client)
        status = client.get("/api/status").json()
        assert status["recognition_provider"] == "jev"
        assert status["recognition_configured"] is False
        result = client.post("/api/basket/recognize", files={"photo": ("basket.jpg", photo, "image/jpeg")})
        assert result.status_code == 503
        assert "TYPESAFE_API_KEY" in result.json()["detail"]
    assert configured == [outlines == "1"]
