# Kagopita physical basket evaluation

Measure whether predicted products, unit counts and estimated totals match a real basket. The CLI makes one count-and-price request per image. Its metrics exclude the web app’s additional localization call and GrabCut contours. Physical accuracy has yet to be measured with live Jev responses and real photos. Solid-color images and fixed responses in tests exercise the evaluator.

## 1. Prepare the trial

Start with 5–10 products from one store and register their master data and reference photos. The adapter supports up to 20 products. Include easily distinguished items and similar SKUs, such as different flavors or sizes of the same brand.

Keep photos, store prices, annotations and responses under the Git-ignored evaluation-data directory.

```text
evaluation-data/
  pilot/
    dataset.json
    frames/
      empty.jpg
      clear-01.jpg
      overlap-01.jpg
      hidden-01.jpg
      similar-01.jpg
      duplicates-01.jpg
      unknown-01.jpg
```

Count each basket manually, including completely hidden units. Record a tax-inclusive total checked against the POS or by a person. Fix the annotations before viewing predictions. Use distinct basket photos for each case and separate photos for catalog references.

| Scenario | Capture condition | What to measure |
|---|---|---|
| empty | Empty basket | False product detections |
| single_layer | All products in one layer | Baseline identification and counts |
| overlap | Partially overlapping products | Missed partially visible units |
| hidden | One completely hidden product | Incorrect certainty with missing evidence |
| similar_skus | Similar sizes or flavors | Confusion between JANs |
| duplicates | Multiple units of the same JAN | Under- and overcounting |
| unknown | Item outside the catalog | Forced match to a registered product |
| discount | Discount sticker on just one unit | Difference between regular-price estimate and actual total |
| quantity_limit | At least 11 units of one SKU | Behavior beyond the count limit |

Take independent captures across angles, lighting, arrangements and basket sessions. Separate prompt-tuning or training material from the final test set to avoid inflating accuracy with near-identical views.

## 2. Write the ground-truth JSON

Replace these illustrative JANs, prices and paths with actual store values. Enter expected_total_jpy independently of the current catalog so incorrect prices and unsupported discounts remain measurable.

```json
{
  "schema_version": 1,
  "name": "First overhead camera trial",
  "cases": [
    {
      "id": "empty",
      "image": "frames/empty.jpg",
      "scenarios": ["empty"],
      "items": [],
      "expected_total_jpy": 0,
      "expect_review": false
    },
    {
      "id": "two-milk",
      "image": "frames/duplicates-01.jpg",
      "scenarios": ["single_layer", "duplicates"],
      "items": [{"jan_code": "4901234567894", "quantity": 2}],
      "expected_total_jpy": 396,
      "expect_review": false
    }
  ]
}
```

- `id` is a unique identifier of 1–64 letters, digits, underscores or hyphens.
- `image` is relative to the JSON directory. Parent traversal and symlinks pointing outside that directory are rejected.
- `scenarios` contains one or more tags from the table. A case contributes to every tagged group, so group sizes can sum to more than the total number of cases.
- `items` lists actual units. Use one entry with quantity 2 for two units sharing a JAN. Quantities are integers from 1 to 99. Use an empty array for an empty basket.
- `expected_total_jpy` is a human-verified tax-inclusive total in whole yen, zero or greater.
- `expect_review` records whether a human expects an uncertainty signal for this scene, for example because of occlusion, an unknown product or a discount. Staff review of all checkout results is a separate product policy.

A dataset contains 1–100 cases and the JSON file may be up to 2 MB. A JAN absent from the catalog requires the unknown tag. Check the original code before tagging an unfamiliar JAN. Ground truth may include 11 or more units, which tests behavior beyond the model question’s maximum of ten.

## 3. Validate offline

```sh
source .venv/bin/activate
python -m jev.evaluate validate evaluation-data/pilot/dataset.json
```

Add `--data-dir <path>` for a different catalog directory. Validation runs without creating an API client. It checks JSON structure, duplicate IDs and JANs, paths, reference photo availability, JPEG/PNG format, the 8 MB upload limit, image dimensions, and catalog membership or the unknown tag. It checks for duplicate evaluation images and direct reuse of reference photos using raw and normalized image hashes.

Hashes can miss crops, recompression and small alterations. Verify independence of the photos, their contents and real prices manually.

## 4. Run live evaluation

Set TYPESAFE_API_KEY in a local .env file or the environment. Environment variables take precedence. The live command sends basket and reference photos to TypeSafe and incurs API usage. The guide was prepared without a live call.

```sh
python -m jev.evaluate run evaluation-data/pilot/dataset.json \
  --live --max-calls 10 --output evaluation-data/runs/pilot-01
```

The default call limit is ten. If the dataset exceeds the limit, execution stops before sending any requests. Check the full case count before increasing the limit. Each case uses one request without automatic retry. The limit counts requests and does not cap monetary charges.

Choose a new output directory. The runner validates all inputs and snapshots photos and prices before sending cases sequentially. It excludes the API key from result files.

The runner continues after API errors and exits with code 1 if any occurred. Input or configuration errors return code 2. An interruption such as Ctrl+C preserves completed cases and records the run status. Check calls_started, planned_cases and status before interpreting partial results. The output cannot establish whether an in-flight request was billed when interrupted. Rerunning starts new paid requests.

## 5. Interpret results

```text
pilot-01/
  run.json          Run status, started/completed calls, model and input/code hashes
  dataset.json      Ground truth with paths to snapshot images
  catalog.json      Human-readable catalog snapshot
  catalog/
    products.csv    Product master for repeat evaluation
    images/         Reference images sent to the API
  frames/           Normalized basket photos sent to the API
  results.jsonl     Case results and errors, flushed after each case
  report.json       Overall and per-scenario metrics
```

The source field distinguishes live_api runs from injected test_fixture responses. A completed status means all planned attempts finished. Inspect errors and accuracy separately. Rates in an interrupted report describe only finished attempts.

| Metric | Interpretation |
|---|---|
| basket_exact_rate | Exact JAN and quantity matches divided by all finished attempts. API errors count as failures. Count agreement is assessed even when review was requested. |
| total_exact_rate | Fraction matching the verified total. Wrong products may share a price, so also examine basket_and_total_exact_rate. |
| per_sku | Presence precision/recall, per-case quantity agreement, missing units and excess units. Errors produce no predictions and therefore miss any actual units. Quantity agreement includes cases where the SKU was absent. |
| model_review_rate_all_attempts | Share of attempts returning complete_estimate false. The product’s needs_review flag is always true. |
| unexpected_clear_count | Human expected review but the model returned no uncertainty signal. |
| incorrect_clear_count | Contents or total were wrong without a model uncertainty signal. |
| overcharge/undercharge | Counts and amounts above or below ground truth for responses received. Errors are recorded separately and have no invented zero total. |
| latency_ms_all_attempts | Nearest-rank p50/p95 time from evaluator invocation of recognition to a result or error. Phone capture and upload time are excluded. |
| usage_* | Input and output tokens reported by the provider. Missing usage on any response or error sets usage_complete false. Check provider records for actual charges, including possible charges after communication failures. |

To repeat a baseline, use the saved dataset.json, pass the saved catalog with --data-dir and choose a new output directory. Results may vary across calls even with the same model version. Compare all cases, including errors, review frequency and results by occlusion.

The evaluator measures per-SKU counts in still images. Evaluating track IDs, duplicate boxes for one physical instance or a matrix of individual SKU substitutions requires additional instance-level annotations and metrics. Counts alone cannot identify which box was duplicated.
