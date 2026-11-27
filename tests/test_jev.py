import json
from email import policy
from email.parser import BytesParser

import httpx
import pytest

from database.catalog import Catalog
from database.models import ProductInput
from jev.client import JevClient, RecognitionError, parse_result
from jev.pricing import price_basket


@pytest.fixture
def catalog(tmp_path):
    store = Catalog(tmp_path)
    store.create(ProductInput(name="お茶", price_jpy=120, jan_code="4900000000000", tax_category="reduced", category="飲料"), b"reference-image")
    return store


def answer(choice, options, confidence=1.0):
    return {"type": "choice", "choice": choice, "confidence": confidence,
            "probabilities": {key: float(key == choice) for key in options}}


def result_for(products, quantity="2", confidence=1.0, visibility="clear"):
    return {"model": "jev-1.14.0", "answers": {
        "visibility": answer(visibility, ["clear", "review"]),
        **{product.id: answer(quantity, [*map(str, range(11)), "uncertain"], confidence) for product in products},
    }}


def test_multipart_contract_and_server_pricing(catalog):
    products = catalog.list()
    calls = []
    def transport(request):
        calls.append(request)
        assert str(request.url) == "https://api.typesafe.ai/v1/systemone"
        assert request.headers["Authorization"] == "Bearer test-only-key"
        assert request.headers["TypeSafe-Danger-Zone-Images"] == "true"
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode() + request.read())
        parts = {part.get_param("name", header="content-disposition"): part.get_payload(decode=True) for part in message.iter_parts()}
        body = json.loads(parts["request"])
        assert body["model"] == "jev-1.14.0"
        assert parts["frame"] == b"basket-frame"
        assert parts[products[0].id] == b"reference-image"
        assert len(body["assets"]) == 2
        assert body["questions"][products[0].id]["criteria"]["uncertain"]
        assert "price_jpy" not in json.dumps(body)
        return httpx.Response(200, json=result_for(products))
    provider = JevClient("test-only-key", transport=httpx.MockTransport(transport))
    decision = provider.recognize(b"basket-frame", products, catalog.images)
    assert len(calls) == 1
    assert decision["needs_review"] is True
    assert decision["complete_estimate"] is True
    assert price_basket(decision["items"], products)["total_jpy"] == 240


@pytest.mark.parametrize("quantity,confidence,visibility", [("uncertain", 1, "clear"), ("0", .2, "clear"), ("2", 1, "review")])
def test_uncertain_absence_and_occlusion_flag_partial_total(catalog, quantity, confidence, visibility):
    decision = parse_result(result_for(catalog.list(), quantity, confidence, visibility), catalog.list())
    assert decision["needs_review"] is True
    assert decision["complete_estimate"] is False
    assert decision["review_reasons"]


@pytest.mark.parametrize("corruption", ["missing", "out_of_range", "nan", "boolean", "bad_distribution", "bad_choice"])
def test_malformed_model_output_never_yields_quote(catalog, corruption):
    products = catalog.list()
    result = result_for(products)
    item = result["answers"][products[0].id]
    if corruption == "missing": del result["answers"][products[0].id]
    elif corruption == "out_of_range": item["confidence"] = 1.1
    elif corruption == "nan": item["confidence"] = float("nan")
    elif corruption == "boolean": item["confidence"] = True
    elif corruption == "bad_distribution": item["probabilities"]["0"] = 1
    elif corruption == "bad_choice": item["choice"] = "11"
    with pytest.raises(RecognitionError):
        parse_result(result, products)


@pytest.mark.parametrize("status", [401, 429, 500])
def test_provider_errors_do_not_leak_body(catalog, status):
    provider = JevClient("test-key", transport=httpx.MockTransport(lambda request: httpx.Response(status, text="private upstream content")))
    with pytest.raises(RecognitionError) as error:
        provider.recognize(b"frame", catalog.list(), catalog.images)
    assert str(status) in str(error.value)
    assert "private upstream content" not in str(error.value)


def test_catalog_limit_is_explicit_not_silent_truncation(catalog):
    provider = JevClient("test-key", transport=httpx.MockTransport(lambda request: pytest.fail("Must not call API")))
    with pytest.raises(RecognitionError, match="20"):
        provider.recognize(b"frame", catalog.list() * 21, catalog.images)
