import io
import json
from pathlib import Path

import pytest
from PIL import Image

from database.catalog import Catalog
from database.models import BasketLine, ProductInput
from jev.client import RecognitionError, parse_result
from jev.evaluate import main
from jev.evaluation import EvaluationCase, execute_evaluation, failure_case, prepare_evaluation, score_case, summarize

JAN = "0490123456789"
OTHER = "12345678"


def picture(color):
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buffer, "JPEG")
    return buffer.getvalue()


def case(case_id="basket", quantity=2, total=240, **updates):
    return EvaluationCase.model_validate({"id": case_id, "image": f"{case_id}.jpg", "scenarios": ["single_layer"],
        "items": [{"jan_code": JAN, "quantity": quantity}] if quantity else [],
        "expected_total_jpy": total, "expect_review": False, **updates})


@pytest.fixture
def setup(tmp_path):
    catalog = Catalog(tmp_path / "catalog")
    product = catalog.create(ProductInput(name="お茶", jan_code=JAN, price_jpy=120,
                                         tax_category="reduced", category="飲料"), picture("green"))
    cases = [case(), case("overlap", 1, 120, scenarios=["overlap"], expect_review=True)]
    (tmp_path / "basket.jpg").write_bytes(picture("blue"))
    (tmp_path / "overlap.jpg").write_bytes(picture("red"))
    manifest = tmp_path / "dataset.json"
    manifest.write_text(json.dumps({"schema_version": 1, "name": "Unit test fixtures; not real recognition", "cases": [c.model_dump() for c in cases]}), encoding="utf-8")
    return catalog, product, manifest


def decision(product, quantity=2, review=False):
    return {"items": [BasketLine(product_id=product.id, quantity=quantity)] if quantity else [],
            "model": "fixture-model", "complete_estimate": not review,
            "needs_review": True, "review_reasons": ["uncertain"] if review else [], "usage": None}


def test_failure_stays_in_exact_match_denominator(setup):
    _, product, _ = setup
    rows = [score_case(case(), decision(product), [product], 10),
            failure_case(case("failure", expect_review=True), RecognitionError("timeout"), 1000)]
    report = summarize(rows)
    assert report["attempted"] == 2
    assert report["basket_exact_rate"] == .5
    assert report["total_exact_rate"] == .5
    assert report["per_sku"][JAN]["missed_units_including_errors"] == 2
    assert report["per_sku"][JAN]["presence_recall"] == .5
    assert report["latency_ms_all_attempts"] == {"p50": 10, "p95": 1000}
    assert report["reported_input_tokens"] is None
    assert report["usage_complete"] is False


def test_equal_price_does_not_hide_wrong_product(setup):
    _, product, _ = setup
    truth = case(items=[{"jan_code": OTHER, "quantity": 2}], scenarios=["unknown"], expect_review=True)
    row = score_case(truth, decision(product), [product], 20)
    summary = summarize([row])
    assert summary["total_exact_rate"] == 1
    assert summary["basket_exact_rate"] == 0
    assert summary["incorrect_clear_count"] == 1
    assert summary["unexpected_clear_count"] == 1
    assert summary["per_sku"][OTHER]["presence_fn"] == 1
    assert summary["per_sku"][JAN]["presence_fp"] == 1


def test_overcount_undercount_and_review_are_separate(setup):
    _, product, _ = setup
    rows = [score_case(case(), decision(product, 3), [product], 20),
            score_case(case("under", expect_review=True), decision(product, 1, review=True), [product], 30)]
    report = summarize(rows)
    assert report["overcharge_jpy"] == 120
    assert report["undercharge_jpy"] == 120
    assert report["mean_absolute_total_error_jpy_successful_only"] == 120
    assert report["model_review_rate_all_attempts"] == .5
    assert report["review_detection_rate_including_errors_as_misses"] == 1
    assert report["per_sku"][JAN]["excess_units"] == 1


@pytest.mark.parametrize("edit", [
    lambda body: body["cases"].append(body["cases"][0]),
    lambda body: body["cases"][0].update(image="../outside.jpg"),
    lambda body: body["cases"][0].update(items=[{"jan_code": OTHER, "quantity": 1}]),
    lambda body: body["cases"][0].update(expected_total_jpy=True),
    lambda body: body["cases"][0].update(expect_review="false"),
    lambda body: body["cases"][0].update(items=[{"jan_code": JAN, "quantity": 1}] * 2),
])
def test_preflight_rejects_ambiguous_truth_and_paths(setup, edit):
    catalog, _, manifest = setup
    body = json.loads(manifest.read_text())
    edit(body)
    manifest.write_text(json.dumps(body))
    with pytest.raises(ValueError):
        prepare_evaluation(manifest, catalog.directory)


def test_reference_leakage_and_repeated_images_are_rejected(setup):
    catalog, product, manifest = setup
    path = manifest.parent / "basket.jpg"
    path.write_bytes((catalog.images / product.image_name).read_bytes())
    with pytest.raises(ValueError, match="reference photo"):
        prepare_evaluation(manifest, catalog.directory)
    path.write_bytes((manifest.parent / "overlap.jpg").read_bytes())
    with pytest.raises(ValueError, match="same photo"):
        prepare_evaluation(manifest, catalog.directory)


def test_recorded_run_preserves_inputs_and_error_rows(setup, tmp_path):
    catalog, product, manifest = setup
    prepared = prepare_evaluation(manifest, catalog.directory)
    class Provider:
        model = "fixture-model"
        calls = 0
        def recognize(self, frame, products, images):
            self.calls += 1
            assert images.parent.parent == tmp_path / "run"
            if self.calls == 2:
                raise RecognitionError("test timeout")
            return decision(product)
    report = execute_evaluation(prepared, Provider(), tmp_path / "run", source="test_fixture")
    assert report["source"] == "test_fixture"
    assert report["status"] == "completed"
    assert report["summary"]["errors"] == 1
    assert report["by_scenario"]["overlap"]["basket_exact_rate"] == 0
    records = [json.loads(line) for line in (tmp_path / "run/results.jsonl").read_text().splitlines()]
    assert len(records) == 2
    assert records[1]["status"] == "error"
    run = json.loads((tmp_path / "run/run.json").read_text())
    assert run["calls_started"] == run["attempted_cases"] == 2
    assert run["source_image_sha256"]
    # Snapshotted data can be preflighted without relying on the original catalog.
    copied = prepare_evaluation(tmp_path / "run/dataset.json", tmp_path / "run/catalog")
    assert copied.products[0].price_jpy == 120
    with pytest.raises(FileExistsError):
        execute_evaluation(prepared, Provider(), tmp_path / "run", source="test_fixture")


def test_interrupt_keeps_partial_results_and_inflight_call_count(setup, tmp_path):
    catalog, product, manifest = setup
    class Provider:
        model = "fixture-model"
        calls = 0
        def recognize(self, *args):
            self.calls += 1
            if self.calls == 2:
                raise KeyboardInterrupt()
            return decision(product)
    with pytest.raises(KeyboardInterrupt):
        execute_evaluation(prepare_evaluation(manifest, catalog.directory), Provider(), tmp_path / "partial", source="test_fixture")
    report = json.loads((tmp_path / "partial/report.json").read_text())
    assert report["status"] == "interrupted"
    assert report["calls_started"] == 2
    assert report["summary"]["attempted"] == 1
    assert report["planned_cases"] == 2


def test_cli_validate_never_connects_and_live_requires_explicit_flags(setup, tmp_path, monkeypatch, capsys):
    catalog, _, manifest = setup
    def no_client(*args, **kwargs):
        pytest.fail("Validation must not instantiate a live API client")
    monkeypatch.setattr("jev.evaluate.openjev_from_env", no_client)
    args = [str(manifest), "--data-dir", str(catalog.directory)]
    assert main(["validate", *args]) == 0
    assert json.loads(capsys.readouterr().out)["api_calls"] == 0
    with pytest.raises(SystemExit) as error:
        main(["run", *args, "--output", str(tmp_path / "unused")])
    assert error.value.code == 2
    with pytest.raises(SystemExit):
        main(["run", *args, "--live", "--max-calls", "1", "--output", str(tmp_path / "unused")])
    assert not (tmp_path / "unused").exists()


def test_usage_is_optional_not_invented(setup):
    _, product, _ = setup
    def answer(choice, options):
        return {"type": "choice", "choice": choice, "confidence": 1,
                "probabilities": {option: int(option == choice) for option in options}}
    result = {"model": "fixture-model", "answers": {
        "visibility": answer("clear", ["clear", "review"]),
        product.id: answer("0", [*map(str, range(11)), "uncertain"]),
    }}
    assert parse_result(result, [product])["usage"] is None
    result["usage"] = {"input_tokens": 100, "output_tokens": 25}
    assert parse_result(result, [product])["usage"]["input_tokens"] == 100
    result["usage"]["input_tokens"] = True
    assert parse_result(result, [product])["usage"] is None
