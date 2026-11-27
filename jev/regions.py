"""Experimental box-to-contour refinement; no learned segmentation weights."""

import math

import cv2
import numpy as np


def valid_number(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1


def read_box(answer: dict) -> dict | None:
    try:
        if answer["type"] != "box" or not valid_number(answer["confidence"]) or answer["confidence"] < .8:
            return None
        box = {key: answer["box"][key] for key in ("left", "right", "top", "bottom")}
        if not all(valid_number(value) for value in box.values()):
            return None
        if box["left"] >= box["right"] or box["top"] >= box["bottom"]:
            return None
        return box
    except (KeyError, TypeError):
        return None


def intersection_over_union(a: dict, b: dict) -> float:
    overlap = max(0, min(a["right"], b["right"])-max(a["left"], b["left"])) * max(0, min(a["bottom"], b["bottom"])-max(a["top"], b["top"]))
    area_a = (a["right"]-a["left"])*(a["bottom"]-a["top"])
    area_b = (b["right"]-b["left"])*(b["bottom"]-b["top"])
    return overlap / (area_a + area_b - overlap)


def extract_contour(frame: bytes, box: dict) -> list[dict] | None:
    """GrabCut within a padded box, simplified to a normalized polygon.

    It can fail on clutter, transparent packaging, occlusion or similar colors.
    A failure returns None; the UI shows an explicitly dashed bounding box.
    """
    image = cv2.imdecode(np.frombuffer(frame, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None
    height, width = image.shape[:2]
    scale = min(1., 480 / max(height, width))
    image = cv2.resize(image, (max(2, round(width*scale)), max(2, round(height*scale))))
    height, width = image.shape[:2]
    left, top = max(1, int(box["left"]*width)-3), max(1, int(box["top"]*height)-3)
    right, bottom = min(width-1, math.ceil(box["right"]*width)+3), min(height-1, math.ceil(box["bottom"]*height)+3)
    if right-left < 5 or bottom-top < 5:
        return None
    mask = np.zeros((height, width), dtype=np.uint8)
    try:
        cv2.grabCut(image, mask, (left, top, right-left, bottom-top),
                    np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64), 2, cv2.GC_INIT_WITH_RECT)
        foreground = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
        contours, _ = cv2.findContours(foreground, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None
        contour = max(contours, key=cv2.contourArea)
        if cv2.contourArea(contour) < .08*(right-left)*(bottom-top):
            return None
        polygon = cv2.approxPolyDP(contour, .004*cv2.arcLength(contour, True), True)
        if not 3 <= len(polygon) <= 128:
            return None
        return [{"x": round(float(point[0][0])/width, 5), "y": round(float(point[0][1])/height, 5)} for point in polygon]
    except cv2.error:
        return None


def build_detections(frame: bytes, result: dict, targets: list[tuple]) -> tuple[list[dict], list[str]]:
    detections, warnings = [], []
    answers = result.get("answers", {}) if isinstance(result, dict) else {}
    if not isinstance(answers, dict):
        answers = {}
    for instance_id, product in targets:
        answer = answers.get(f"box_{instance_id}", {})
        presence = answers.get(f"visible_{instance_id}", {})
        box = read_box(answer)
        visible = presence.get("noul") if isinstance(presence, dict) else None
        if not box or not isinstance(presence, dict) or presence.get("type") != "noul" or not valid_number(visible) or visible < .9:
            warnings.append(f"{product.name}: Location omitted because it is uncertain.")
            continue
        if any(intersection_over_union(box, previous["box"]) >= .85 for previous in detections):
            warnings.append(f"{product.name}: Overlapping locations returned. Duplicate outline omitted.")
            continue
        polygon = extract_contour(frame, box)
        detections.append({"instance_id": instance_id, "product_id": product.id,
                           "name": product.name, "unit_price_jpy": product.price_jpy,
                           "box": box, "polygon": polygon, "geometry": "contour" if polygon else "box",
                           "confidence": answer["confidence"]})
    return detections, warnings


def estimate_foreground_outlines(frame: bytes, expected_count: int) -> list[list[dict]]:
    """Find separated silhouettes on a uniform background without assigning SKU labels."""
    if expected_count <= 0:
        return []

    try:
        image = cv2.imdecode(np.frombuffer(frame, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            return []
        height, width = image.shape[:2]
        scale = min(1.0, 480 / max(height, width))
        width, height = round(width * scale), round(height * scale)
        if min(width, height) < 16:
            return []

        resized = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
        lab = cv2.cvtColor(resized, cv2.COLOR_BGR2LAB).astype(np.float32)
        border = np.concatenate((lab[0], lab[-1], lab[1:-1, 0], lab[1:-1, -1]))
        background = np.median(border, axis=0)
        border_variation = np.percentile(np.linalg.norm(border - background, axis=1), 90)
        if border_variation > 18:
            return []

        distance = np.linalg.norm(lab - background, axis=2)
        mask = (distance > max(18, border_variation + 8)).astype(np.uint8) * 255
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        outlines = []
        area = width * height
        for contour in contours:
            if cv2.contourArea(contour) < area * 0.002:
                continue
            x, y, w, h = cv2.boundingRect(contour)
            if x == 0 or y == 0 or x + w == width or y + h == height:
                return []
            polygon = cv2.approxPolyDP(contour, 0.004 * cv2.arcLength(contour, True), True)
            if not 3 <= len(polygon) <= 128:
                return []
            outlines.append([
                {"x": round(float(px) / width, 5), "y": round(float(py) / height, 5)}
                for px, py in polygon.reshape(-1, 2)
            ])
        return outlines if len(outlines) == expected_count else []
    except cv2.error:
        return []
