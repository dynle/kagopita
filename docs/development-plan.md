# Kagopita development plan

Baseline date: November 18, 2026. The five challenges below define the prototype’s research questions. Each phase advances when its prerequisites and acceptance criteria are met.

## Objective and assumptions

Estimate the contents and quantities of a shopping basket from an overhead camera and calculate the amount using the store’s product master. Jev is a paid API. The product registration and review interface prioritizes mobile web access. Camera hardware remains undecided. Python dependencies use a virtual environment, with separate jev, web and database directories.

The required master fields are JAN商品コード, 商品名, 販売価格, 税区分 and 部門・カテゴリー. A Jev account and key are pending. Treat 販売価格 as tax-inclusive provisionally and verify the POS definition of 税込・税抜 or reconcile against a receipt. The description 会計時の金額計算 alone does not settle the question. Payment and writes to the POS require separate scoping.

## 1. Measure occlusion first

Photograph the same verified basket in a single layer, with partial overlap, and with one unit completely hidden. Record which surfaces the camera can see and compare missed items by condition. A completely hidden item provides no visual evidence in a single overhead frame. A single-layer tray supplies a baseline for the full-basket objective.

If repeated misses make one camera inadequate, try asking the operator to spread out items, adding a side view, tracking items as they enter or leave, or using weight as a secondary signal. Test each alternative against its own failure modes, including remaining blind spots, lost tracks and similar product weights.

## 2. Count physical units and distinguish repeated observations

A JAN identifies a product type. Two cartons of the same milk must count as two units. Evaluate physical instances separately from SKU matches.

- Within one frame, distinguish duplicate candidates from separate units. Inspect boxes or masks when testing a detector and measure whether non-maximum suppression merges real units.
- Across frames, replace the estimate when reevaluating a stationary basket. Test stationary, rotated, added and removed items. Following individual units through time would require track IDs and entry/exit events.
- Across sessions, verify that starting a new customer, emptying the basket or removing a product clears the relevant prior state.

The web prototype replaces estimates per frame. It asks for boxes, proposes contours with GrabCut, and suppresses overlapping location labels. Suppressing a label does not change the quantity estimate. Instance counting and tracking still need physical validation.

## 3. Test similar and unfamiliar products

Group confusing SKUs such as different sizes, flavors, sugar-free variants, and old and new packaging. Build a confusion matrix using separate reference and evaluation photos. Include front, side and back views, rotation, different lighting, reflections and products missing from the catalog. Preserve an uncertain or unknown outcome. Offer another angle, a JAN scan or manual selection when the distinguishing detail is hard to see.

Compare Jev alone with detection or segmentation followed by Jev candidate selection. Use benchmark results to decide whether an additional model is justified.

## 4. Reuse the POS product master

Use JAN as the lookup key for the store’s name, price and available product images. Verify the POS export or API, image availability, access and reuse rights. Store prices and discounts come from the POS.

1. Inspect actual columns, UTF-8 or Shift-JIS encoding, leading zeros, tax and department codes, and duplicate rows.
2. Map fields and preview inserts, updates, errors and missing photos. An erroneous row blocks the import.
3. Merge by JAN, preserving photos and updating price, tax and category. Keep a backup and report the changes.
4. Link existing POS image files or accessible URLs after verifying they can be used. Products without images remain registered and appear in a photo queue.
5. In a later mobile workflow, scan the JAN to find the product and photograph only missing views. Make recognition readiness visible to the operator.

The common five-field CSV import already supports preview, bulk application, backup and photo attachment. The current catalog permits an empty image_name and checks whether the referenced file exists. Camera recognition requires photos for every catalog product. Actual POS column mappings, external images, multiple views and camera barcode scanning are pending. A future schema can separate product_master, product_images (view and source) and recognition_readiness.

## 5. Apply discounts to individual units

Obtain real discount labels and POS rules from the target store. Determine whether a barcode represents a product, percentage discount, fixed reduction, final price or coupon. If only one of two identical units has a sticker, apply the adjustment to that unit.

Record the original JAN, raw label text or code, adjustment type, target instance, validity conditions and confirmation status. Verify discount stacking, tax calculation order, rounding, competing labels, occlusion and removed or reapplied stickers against POS behavior. Prefer barcode decoding and use OCR or image interpretation to suggest candidates. An unclear sticker needs review before the amount can be finalized. Current calculations use regular prices. Add handling for suspected or unconfirmed discounts before testing discounted checkout.

## Phases and acceptance criteria

| Phase | Deliverable | Acceptance criterion |
|---|---|---|
| A. Data and setup | POS mapping, price and tax definitions, representative products and recorded camera placement | Confirm the five fields, JAN lookup, usable photos and agreed latency and error targets. |
| B. Master registration | CSV preview, validation and updates, missing-photo queue and individual capture | Reimport creates no duplicates and preserves prices, tax values, leading zeros and photos. |
| C. Recognition baseline | Reference photos for 5–10 products, annotated baskets and live Jev responses | Measure empty baskets, multiple units, similar SKUs and unknown products against ground truth. |
| D. Occlusion and duplicates | Results by overlap, stationary/add/remove sequences, sensor and tracking comparisons | Use agreed error criteria to decide whether to retain or supplement the overhead camera. |
| E. Discounts | Store label rules, unit-level adjustments and comparison with POS totals | Handle regular and discounted units of one JAN together and prevent confirmation of ambiguous prices. |
| F. Mobile, performance and operations | Physical iOS/Android tests, latency and cost report, database and authentication design | Meet agreed latency, error and budget targets and define operational scope. Confirm POS and payment requirements separately. |

A, B and ground-truth preparation can proceed before a key is available. B and C can overlap as materials become available. Live performance measurements require representative products and an active key.

## Metrics

Measure per-SKU precision and recall, confusion among similar SKUs, missing and excess physical units, exact quantity matches, exact basket contents and totals, and overcharge/undercharge counts and amounts. Include unknown-product detection, manual review and read failures. Report accuracy alongside the share of cases sent for review.

Break down results by occlusion and record capture-to-result p50/p95 latency, API requests, usage and actual cost. Exercise session resets, item removal, network errors, timeouts, backgrounding and resuming the app, and denied camera permission. Agree on numeric targets with the user. Fix the model version, reference photos, prompts and ground-truth version for comparisons. Keep tuning cases separate from final evaluation cases.

The still-image evaluator validates data offline and compares live SKU counts and totals with human annotations. It saves scenario results, error-inclusive accuracy, review signals, latency and reported tokens. Box/track ground truth and one-to-one SKU confusion assignments need separate evaluation. See the [evaluation guide](evaluation.md).

## Implementation and outstanding work

On the OpenJev feature branch, the web app and evaluation CLI use the local OpenJev System One API. The pilot supports seven reference products plus one basket image per request. The web app shows the estimated total and receipt details for each analyzed frame. Physical outlines and tracking require a separate location source. Start with three to five products and follow the [local testing instructions](../README.md#create-a-test-catalog-and-check-the-total).


The prototype includes virtual environment dependencies, the three project directories, all five product fields, photo registration and replacement, CSV storage and export, import previews and backups, stale-preview protection, manual totals, a multipart Jev adapter and per-frame replacement.

On November 19, 2026 the frontend moved to responsive React, TypeScript and Vite. It overlays the total, names, prices and candidate outlines on the analyzed frame and provides a key-free demo. Component tests and builds passed. Desktop browser appearance, phone cameras and physical recognition still need validation. The web flow can make one additional localization call after counting. The count-only CLI makes one request and cannot measure the web flow’s contour quality, full latency or cost.

Store-specific POS integration, barcode scans, POS image reuse, physical instance deduplication and tracking, discounts, cloud storage, production authentication and payments remain open.

## References

- [TypeSafe image API and multipart requests](https://docs.typesafe.ai/images)
- [TypeSafe Choice responses and probabilities](https://docs.typesafe.ai/primitives/choice)
- [GS1 Japan JAN structure](https://www.gs1jp.org/code/jan/procedure.html)
- [MDN camera permissions and secure contexts](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)
