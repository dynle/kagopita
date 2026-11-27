"""Reproducible basket evaluation with independent, manually recorded ground truth."""

import hashlib
import json
import math
import os
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from database.catalog import Catalog
from database.models import Product
from jev.client import MAX_PRODUCTS, MIN_CONFIDENCE, MIN_PROBABILITY, RecognitionError
from jev.pricing import price_basket
from web.images import MAX_UPLOAD_BYTES, normalize_image


class TruthItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    jan_code: str = Field(pattern=r"^(?:[0-9]{8}|[0-9]{13})$")
    quantity: StrictInt = Field(ge=1, le=99)


class EvaluationCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    image: str = Field(min_length=1)
    scenarios: list[Literal["empty", "single_layer", "overlap", "hidden", "similar_skus",
                            "duplicates", "unknown", "discount", "quantity_limit"]] = Field(min_length=1)
    items: list[TruthItem] = Field(max_length=100)
    expected_total_jpy: StrictInt = Field(ge=0)
    expect_review: StrictBool

    @model_validator(mode="after")
    def validate_truth(self):
        if len({item.jan_code for item in self.items}) != len(self.items):
            raise ValueError("Combine quantities for the same JAN in a single ground-truth entry.")
        if len(set(self.scenarios)) != len(self.scenarios):
            raise ValueError("Scenario tags must be unique.")
        if "empty" in self.scenarios and (self.items or self.expected_total_jpy != 0):
            raise ValueError("An empty basket must have no items and a total of zero.")
        return self


class EvaluationSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    name: str = Field(min_length=1, max_length=120)
    cases: list[EvaluationCase] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError("Evaluation case IDs must be unique.")
        return self


@dataclass
class PreparedEvaluation:
    dataset: EvaluationSet
    manifest_hash: str
    products: list[Product]
    references: dict[str, bytes]
    frames: dict[str, bytes]
    source_hashes: dict[str, str]


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def read_image(path: Path) -> bytes:
    with path.open("rb") as handle:
        content = handle.read(MAX_UPLOAD_BYTES + 1)
    # Both file size and decoded image constraints match the mobile endpoint.
    normalize_image(content)
    return content


def prepare_evaluation(manifest: Path, data_dir: Path) -> PreparedEvaluation:
    """Validate the entire run before making any API call or creating output."""
    with manifest.open("rb") as handle:
        content = handle.read(2 * 1024 * 1024 + 1)
    if len(content) > 2 * 1024 * 1024:
        raise ValueError("The evaluation manifest must be 2 MB or smaller.")
    dataset = EvaluationSet.model_validate_json(content)
    if not (data_dir / "products.csv").is_file():
        raise ValueError("Register a product catalog first.")
    products = Catalog(data_dir).list()
    if not 1 <= len(products) <= MAX_PRODUCTS:
        raise ValueError(f"The evaluation adapter requires 1 to{MAX_PRODUCTS} registered products.")
    references = {}
    prohibited_hashes = set()
    for product in products:
        if not product.image_name:
            raise ValueError(f"{product.jan_code}: Missing reference photo.")
        reference = read_image(data_dir / "images" / product.image_name)
        references[product.image_name] = reference
        prohibited_hashes.update((digest(reference), digest(normalize_image(reference))))
    frames, source_hashes, seen = {}, {}, set()
    known_jans = {product.jan_code for product in products}
    root = manifest.resolve().parent
    for case in dataset.cases:
        path = (root / case.image).resolve()
        if Path(case.image).is_absolute() or not path.is_relative_to(root):
            raise ValueError(f"{case.id}: The image must use a relative path inside the manifest directory.")
        if {item.jan_code for item in case.items} - known_jans and "unknown" not in case.scenarios:
            raise ValueError(f"{case.id}: Unknown JAN. Check for a typo or add the unknown tag.")
        raw = read_image(path)
        frame = normalize_image(raw)
        hashes = {digest(raw), digest(frame)}
        if hashes & prohibited_hashes:
            raise ValueError(f"{case.id}: A reference photo cannot be reused as a basket evaluation image.")
        if hashes & seen:
            raise ValueError(f"{case.id}: Another case uses the same photo. Use an independently captured image.")
        seen.update(hashes)
        frames[case.id] = frame
        source_hashes[case.id] = digest(raw)
    return PreparedEvaluation(dataset, digest(content), products, references, frames, source_hashes)


def score_case(case: EvaluationCase, decision: dict, products: list[Product], elapsed_ms: float) -> dict:
    quote = price_basket(decision["items"], products)
    truth = {item.jan_code: item.quantity for item in case.items}
    predicted = {item["jan_code"]: item["quantity"] for item in quote["items"]}
    review = not decision["complete_estimate"]
    return {"case_id": case.id, "scenarios": case.scenarios, "status": "ok",
            "truth": truth, "predicted": predicted, "expected_total_jpy": case.expected_total_jpy,
            "predicted_total_jpy": quote["total_jpy"], "basket_exact": truth == predicted,
            "total_exact": quote["total_jpy"] == case.expected_total_jpy,
            "expect_review": case.expect_review, "model_flagged_review": review,
            "review_reasons": decision["review_reasons"], "elapsed_ms": elapsed_ms,
            "model": decision["model"], "usage": decision.get("usage")}


def failure_case(case: EvaluationCase, error: RecognitionError, elapsed_ms: float) -> dict:
    return {"case_id": case.id, "scenarios": case.scenarios, "status": "error",
            "truth": {item.jan_code: item.quantity for item in case.items}, "predicted": None,
            "expected_total_jpy": case.expected_total_jpy, "predicted_total_jpy": None,
            "basket_exact": False, "total_exact": False, "expect_review": case.expect_review,
            "model_flagged_review": None, "elapsed_ms": elapsed_ms, "model": None,
            "usage": None, "error": str(error)}


def fraction(numerator: int, denominator: int):
    return numerator / denominator if denominator else None


def percentile(values: list[float], proportion: float):
    # Nearest-rank percentile; None represents an empty sample, never zero latency.
    return sorted(values)[max(0, math.ceil(len(values) * proportion) - 1)] if values else None


def summarize(rows: list[dict]) -> dict:
    """All attempts remain in the denominator, including failed requests."""
    count = len(rows)
    ok = [row for row in rows if row["status"] == "ok"]
    exact = sum(row["basket_exact"] for row in rows)
    total_exact = sum(row["total_exact"] for row in rows)
    both_exact = sum(row["basket_exact"] and row["total_exact"] for row in rows)
    flagged = sum(row["model_flagged_review"] is True for row in rows)
    clear = [row for row in ok if not row["model_flagged_review"]]
    expected_review = [row for row in rows if row["expect_review"]]
    differences = [row["predicted_total_jpy"] - row["expected_total_jpy"] for row in ok]
    jans = sorted({jan for row in rows for jan in {*row["truth"], *(row["predicted"] or {})}})
    by_sku = {}
    for jan in jans:
        tp = fp = fn = missed = extra = matched = 0
        for row in rows:
            true_count = row["truth"].get(jan, 0)
            predicted_count = (row["predicted"] or {}).get(jan, 0)
            tp += int(true_count > 0 and predicted_count > 0)
            fp += int(true_count == 0 and predicted_count > 0)
            fn += int(true_count > 0 and predicted_count == 0)
            missed += max(0, true_count - predicted_count)
            extra += max(0, predicted_count - true_count)
            matched += int(row["status"] == "ok" and true_count == predicted_count)
        by_sku[jan] = {"presence_tp": tp, "presence_fp": fp, "presence_fn": fn,
                       "presence_precision": fraction(tp, tp + fp), "presence_recall": fraction(tp, tp + fn),
                       "count_exact_rate_all_cases": fraction(matched, count),
                       "missed_units_including_errors": missed, "excess_units": extra}
    usage_rows = [row["usage"] for row in rows if row.get("usage") is not None]
    return {
        "attempted": count, "successful_responses": len(ok), "errors": count - len(ok),
        "basket_exact_count": exact, "basket_exact_rate": fraction(exact, count),
        "total_exact_count": total_exact, "total_exact_rate": fraction(total_exact, count),
        "basket_and_total_exact_rate": fraction(both_exact, count),
        "model_review_count": flagged, "model_review_rate_all_attempts": fraction(flagged, count),
        "needs_human_or_retry_rate": fraction(flagged + count - len(ok), count),
        "expected_review_cases": len(expected_review),
        "review_detection_rate_including_errors_as_misses": fraction(
            sum(row["model_flagged_review"] is True for row in expected_review), len(expected_review)),
        "unexpected_clear_count": sum(row["expect_review"] for row in clear),
        "incorrect_clear_count": sum(not (row["basket_exact"] and row["total_exact"]) for row in clear),
        "overcharge_cases": sum(value > 0 for value in differences),
        "undercharge_cases": sum(value < 0 for value in differences),
        "overcharge_jpy": sum(max(value, 0) for value in differences),
        "undercharge_jpy": sum(max(-value, 0) for value in differences),
        "mean_absolute_total_error_jpy_successful_only": (sum(abs(value) for value in differences) / len(differences)) if differences else None,
        "latency_ms_all_attempts": {"p50": percentile([r["elapsed_ms"] for r in rows], .5),
                                    "p95": percentile([r["elapsed_ms"] for r in rows], .95)},
        "usage_reported_cases": len(usage_rows), "usage_complete": count > 0 and len(usage_rows) == count,
        "reported_input_tokens": sum(usage["input_tokens"] for usage in usage_rows) if usage_rows else None,
        "reported_output_tokens": sum(usage["output_tokens"] for usage in usage_rows) if usage_rows else None,
        "per_sku": by_sku,
    }


def save_json(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def execute_evaluation(prepared: PreparedEvaluation, provider, output: Path, *, source: Literal["live_api", "test_fixture"]) -> dict:
    """Freeze inputs, stream each result to disk, and preserve interrupted runs."""
    output.mkdir(parents=True, exist_ok=False)
    snapshot = Catalog(output / "catalog")
    snapshot._write(prepared.products)
    references = snapshot.images
    for name, image in prepared.references.items():
        (references / name).write_bytes(image)
    frames = output / "frames"
    frames.mkdir()
    for name, image in prepared.frames.items():
        (frames / f"{name}.jpg").write_bytes(image)
    products_json = [product.model_dump() for product in prepared.products]
    save_json(output / "catalog.json", products_json)
    snapshot_dataset = prepared.dataset.model_dump()
    for case in snapshot_dataset["cases"]:
        case["image"] = f"frames/{case['id']}.jpg"
    save_json(output / "dataset.json", snapshot_dataset)
    metadata = {
        "source": source, "status": "running", "started_at": datetime.now(timezone.utc).isoformat(),
        "planned_cases": len(prepared.dataset.cases), "dataset_sha256": prepared.manifest_hash,
        "catalog_sha256": digest(json.dumps(products_json, sort_keys=True).encode()),
        "source_image_sha256": prepared.source_hashes,
        "sent_frame_sha256": {name: digest(image) for name, image in prepared.frames.items()},
        "reference_image_sha256": {name: digest(image) for name, image in prepared.references.items()},
        "confidence_threshold": MIN_CONFIDENCE, "probability_threshold": MIN_PROBABILITY,
        "requested_model": provider.model,
        "calls_started": 0,
        "implementation_sha256": {
            str(path.name): digest(path.read_bytes()) for path in
            [Path(__file__), Path(__file__).with_name("client.py"), Path(__file__).with_name("pricing.py"),
             Path(__file__).parent.parent / "web" / "images.py"]
        },
    }
    save_json(output / "run.json", metadata)
    rows = []
    try:
        with (output / "results.jsonl").open("x", encoding="utf-8") as handle:
            for case in prepared.dataset.cases:
                metadata["calls_started"] += 1
                save_json(output / "run.json", metadata)
                started = time.monotonic()
                try:
                    decision = provider.recognize(prepared.frames[case.id], prepared.products, references)
                    row = score_case(case, decision, prepared.products, (time.monotonic() - started) * 1000)
                except RecognitionError as exc:
                    row = failure_case(case, exc, (time.monotonic() - started) * 1000)
                handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
                rows.append(row)
        metadata["status"] = "completed"
    finally:
        if metadata["status"] == "running":
            metadata["status"] = "interrupted"
        metadata["finished_at"] = datetime.now(timezone.utc).isoformat()
        metadata["attempted_cases"] = len(rows)
        metadata["model_counts"] = dict(Counter(row["model"] for row in rows if row["model"]))
        save_json(output / "run.json", metadata)
        report = {"source": source, "status": metadata["status"], "planned_cases": len(prepared.dataset.cases),
                  "calls_started": metadata["calls_started"],
                  "summary": summarize(rows),
                  "by_scenario": {scenario: summarize([row for row in rows if scenario in row["scenarios"]])
                                  for scenario in sorted({s for case in prepared.dataset.cases for s in case.scenarios})}}
        save_json(output / "report.json", report)
    return report
