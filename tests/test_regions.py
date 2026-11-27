import io
import json
from email import policy
from email.parser import BytesParser

import httpx
import pytest
from PIL import Image, ImageDraw

from database.catalog import Catalog
from database.models import ProductInput
from jev.client import JevClient
from jev.regions import build_detections, extract_contour, read_box


def circle_photo():
    image = Image.new("RGB", (240, 160), "white")
    ImageDraw.Draw(image).ellipse((70, 30, 170, 130), fill="green")
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


BOX = {"left": .25, "right": .75, "top": .12, "bottom": .88}


def test_contour_tracks_silhouette_not_just_rectangle():
    polygon = extract_contour(circle_photo(), BOX)
    assert polygon and len(polygon) > 4
    assert min(p["x"] for p in polygon) == pytest.approx(70/240, abs=.03)
    assert max(p["x"] for p in polygon) == pytest.approx(170/240, abs=.03)
    assert all(0 <= p["x"] <= 1 and 0 <= p["y"] <= 1 for p in polygon)


@pytest.mark.parametrize("answer", [None, {}, {"type":"box","confidence":.2,"box":BOX},
    {"type":"box","confidence":True,"box":BOX},
    {"type":"box","confidence":1,"box":{**BOX,"left":float("nan")}},
    {"type":"box","confidence":1,"box":{**BOX,"bottom":2}},
    {"type":"box","confidence":1,"box":{**BOX,"right":0}}])
def test_malformed_or_uncertain_boxes_are_not_drawn(answer):
    assert read_box(answer) is None


def make_product(tmp_path):
    store = Catalog(tmp_path)
    p = store.create(ProductInput(jan_code="12345678",name="Tea",price_jpy=128,tax_category="reduced",category="飲料"),circle_photo())
    return store, p


def test_duplicate_boxes_and_absence_do_not_create_duplicate_outlines(tmp_path):
    _, product = make_product(tmp_path)
    result = {"answers": {}}
    for id in ("one", "two", "absent"):
        result["answers"][f"box_{id}"] = {"type":"box","confidence":.99,"box":BOX}
        result["answers"][f"visible_{id}"] = {"type":"noul","noul":0 if id=="absent" else .99}
    detected, warnings = build_detections(circle_photo(),result,[(id,product) for id in ("one","two","absent")])
    assert len(detected) == 1
    assert len(warnings) == 2
    assert detected[0]["unit_price_jpy"] == 128
    assert detected[0]["geometry"] == "contour"


def test_localization_uses_second_request_and_database_price(tmp_path):
    store, product = make_product(tmp_path)
    calls = []
    def transport(request):
        mime = BytesParser(policy=policy.default).parsebytes(f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()+request.read())
        body = json.loads(next(p for p in mime.iter_parts() if p.get_param("name",header="content-disposition")=="request").get_payload(decode=True))
        calls.append(body)
        if len(calls)==1:
            answer = {"type":"choice","choice":"1","confidence":1,"probabilities":{str(n):int(n==1) for n in range(11)}}
            answer["probabilities"]["uncertain"]=0
            return httpx.Response(200,json={"model":"jev-1.14.0","answers":{product.id:answer,"visibility":{"type":"choice","choice":"clear","confidence":1,"probabilities":{"clear":1,"review":0}}},"usage":{"input_tokens":100,"output_tokens":10}})
        answers = {key: {"type":"box","box":BOX,"confidence":.99} if value["type"]=="box" else {"type":"noul","noul":.99} for key,value in body["questions"].items()}
        return httpx.Response(200,json={"model":"jev-1.14.0","answers":answers,"usage":{"input_tokens":200,"output_tokens":20}})
    result = JevClient("fixture-key",transport=httpx.MockTransport(transport),localize=True).recognize(circle_photo(),[product],store.images)
    assert len(calls)==2
    assert result["items"][0].quantity==1
    assert result["detections"][0]["name"]==product.name
    assert result["detections"][0]["unit_price_jpy"]==128
    assert result["usage"]=={"input_tokens":300,"output_tokens":30}
    assert "price_jpy" not in json.dumps(calls)
