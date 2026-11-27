# Kagopita

Kagopita uses a camera to estimate which products are in a shopping basket and how many units it contains. It calculates the estimated total using prices from the store’s product master.

The local prototype supports product and photo registration, CSV import and export, manual quantity entry, and repeated camera capture using a local OpenJev server. Live recognition accuracy and physical phone cameras still need testing. Payment and production authentication are outside the current implementation. See the [development plan](docs/development-plan.md) for the research questions and acceptance criteria.

## Project structure

```text
jev/                 Jev requests, response validation, evaluation and pricing
web/                 FastAPI server
  frontend/          Responsive React and TypeScript app built with Vite
  dist/              Generated frontend assets (ignored by Git)
database/            Product schema and CSV store
  data/              Local catalog and product photos (ignored by Git)
tests/               Storage, pricing, validation and Jev contract tests
docs/                Development plan and evaluation guide
.env.example         Server environment settings
pyproject.toml       Python package and dependency declarations
requirements.lock    Exact versions used in the verified environment
```

## Run locally

Build the frontend with Node.js, then start the server from the repository root. Python 3.11 or later is required. The verified environment used Python 3.12 and a virtual environment.

```sh
npm ci --prefix web/frontend
npm run build --prefix web/frontend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
cp .env.example .env
python -m uvicorn web.app:create_app --factory --reload --env-file .env --host 127.0.0.1 --port 8000
```

Open the [app](http://127.0.0.1:8000) to register products and enter quantities manually. FastAPI also serves [interactive API documentation](http://127.0.0.1:8000/docs). For frontend development, keep the backend on port 8000 and run `npm run dev --prefix web/frontend`. Vite serves the app locally on port 5173 and proxies API requests to the backend.

### Camera and demo

Use the demo button above the camera, then the button below the sample basket to display three products, outlines, names, prices and a ¥574 total. The illustration and coordinates are fixed. The demo runs without a key or API calls and clears its results when you return to camera mode.

### Start OpenJev on an Apple Silicon Mac

Install the upstream server in a separate directory and virtual environment. The first start downloads the DiffusionGemma weights. The 4-bit model needs about 16 GB just to load, plus working memory. Use a small catalog on a 32 GB Mac and close memory-heavy apps if needed. See the [upstream Apple Silicon setup](https://github.com/razorback16/openjev#apple-silicon).

```sh
git clone https://github.com/razorback16/openjev.git
cd openjev
git checkout b4339c6
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[mlx]'
OPENJEV_BACKEND=mlx OPENJEV_MLX_CACHE_LIMIT_GB=4 python -m openjev
```

Keep OpenJev running on loopback port 8080. In another terminal, check that the vision model is listed with `curl --fail http://127.0.0.1:8080/v1/models`. Then start Kagopita from its own project root using the commands above. Its default OpenJev URL and model are `http://127.0.0.1:8080` and `openjev-latest`. Set `OPENJEV_API_KEY` in Kagopita's local environment only if the local model server requires the same token. The app status shows configuration. A successful capture verifies inference.

### Create a test catalog and check the total

1. Open **Product catalog** and register three to five products, each with its own reference photo. Use a unique 8- or 13-digit JAN and a known tax-inclusive yen price. Alternatively import the five-field CSV and attach the missing photos afterward.
2. The first save or applied import creates `database/data/products.csv` automatically. Product photos are saved under `database/data/images/`. For a separate pilot catalog, set `KAGOPITA_DATA_DIR=database/data/pilot` before starting the server. Both paths stay outside Git.
3. Open **Check basket**. Enter two units of a ¥198 product and use **Calculate from quantities**. Confirm that the total is ¥396.
4. Photograph those two units with both packages visible. Use **Choose photo** or **Start camera** followed by **Capture and calculate**. Compare the detected quantity, ¥396 expected total and any review notices. Then try one unit, an empty basket and two different products.
5. When the still-image cases work, enable **Continuous analysis** and add or remove an item. Each result replaces the previous estimate. The next frame is captured three seconds after the last response. This flow samples the camera and analyzes one still frame per request.

The backend sends the frame and reference photos only to the local OpenJev server. The analyzed frame shows the total, and the receipt lists product names, quantities and prices. OpenJev's count flow uses one request per frame. The simulated demo continues to show sample outlines.

### Phones

On a phone, localhost refers to the phone itself. To access the computer’s server on a trusted network, bind it with `--host 0.0.0.0` and use the computer’s LAN address. Other devices on that network can then modify products and use the API. Keep this prototype off the public internet.

Live camera access requires HTTPS or localhost. On a plain HTTP LAN address, use the photo input or configure HTTPS with a certificate the phone trusts. JPEG and PNG are supported. Convert HEIC images before uploading. When using an HTTPS proxy, ensure the browser and server see matching origins. See [MDN camera access](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia).

## Product master

| POS field | API or CSV field | Rules |
|---|---|---|
| JAN商品コード | `jan_code` | Unique string of 8 or 13 digits. Preserve leading zeros. |
| 商品名 | `name` | Required, up to 120 characters. |
| 販売価格 | `price_jpy` | Required, nonnegative integer in yen. |
| 税区分 | `tax_category` | standard, reduced or exempt. |
| 部門・カテゴリー | `category` | Required, up to 80 characters. Enter text or choose a suggestion. |
| Product photo | `image_name` | Required for manual registration. CSV imports can leave it empty. JPEG or PNG up to 8 MB. |

The catalog also stores an internal ID and creation time. JAN validation checks digits and length only. Department and category share one field pending confirmation of the POS schema.

Prices are provisionally treated as tax-inclusive. The description 会計時の金額計算 alone does not establish this. Verify the POS 税込・税抜 definition or compare a receipt. The app stores and displays the tax category and sums unit price times quantity without adding tax again. Discounts and goods sold by weight still require pricing rules.

## Import products from CSV

1. Download the five-field template from the catalog. It contains headers only.
2. Map POS columns to the template. Use UTF-8 with optional BOM or CP932 (Windows Shift-JIS), up to 2 MB and 1,000 products. Column order may vary.
3. Preview the import to inspect new, updated, unchanged and missing-photo counts and the before/after values. Previewing does not modify the catalog.
4. Apply the reviewed changes. Matching JANs retain their ID, creation time and photo. Products absent from the file remain in the catalog. An invalid row blocks the entire import.
5. Filter for missing photos and attach them individually. Existing photos can also be replaced. Products without photos support manual pricing. Camera recognition requires reference photos for the full experimental catalog.

Use the five Japanese headers above or their API names. Extra and duplicate columns are rejected. Tax values must be 標準税率, 軽減税率, 非課税 or the corresponding API values. Explicitly map POS-specific values such as 1, 2 or 8% before import. Enter prices as whole yen without symbols, separators or decimals. Keep JANs as text.

The server holds up to eight previews for ten minutes. Restarting clears them. Changes to any catalog entry or photo invalidate an older preview. Importing the same values again leaves matching entries unchanged.

| Endpoint | Purpose |
|---|---|
| GET /api/catalog-template.csv | Download the template. |
| POST /api/catalog/import/preview | Upload multipart field `file`. Invalid previews return `valid: false` and row errors. |
| POST /api/catalog/import/commit | Submit form field `token` to apply the exact rows held by the server. |
| PUT /api/products/{id}/photo | Upload multipart field `photo`. |

## Recognition limits

OpenJev estimates quantities for up to seven catalog products (one basket image plus seven reference images), from zero to ten units per product. The catalog supplies all prices. Manual entries allow up to 99 units per product, including merged entries with the same ID.

Uncertain counts, unfamiliar products or suspected occlusion can produce a partial estimate. High confidence cannot establish that nothing is hidden. Every result sets `needs_review` to true. A true `complete_estimate` means the response contained no uncertainty flags. Each frame replaces the previous estimate. Duplicate detections within one frame and multiple real units of the same product require evaluation.

## Storage and backup

Products are stored in `database/data/products.csv` and photos in `database/data/images/`. The server corrects orientation, scales the longest edge to at most 1280 pixels, converts photos to JPEG and removes EXIF metadata. The web checkout does not save basket frames to disk.

CSV writes use atomic replacement and a process-local lock. Run **one Uvicorn worker**. Multiple workers or servers require a transactional database. Stop the server before editing the CSV directly.

The CSV export is for spreadsheet viewing. Some values have an apostrophe prefix to preserve leading zeros and prevent formula execution. It includes internal columns and photo filenames, uses a different format from the import template, and omits the images. Back up the entire data directory for recovery.

Before a bulk import changes an existing catalog, the server saves its previous contents to `database/data/backups/products-<unique-id>.csv`. Replacing a photo retains older files so backup references still work. To restore, stop the server, copy the chosen backup to `products.csv` and retain the images directory. Old photos and backups require manual cleanup. Single-product edits do not create separate CSV backups.

## Verification

```sh
source .venv/bin/activate
npm run build --prefix web/frontend
npm test --prefix web/frontend
pytest -q
```

Tests use temporary storage and mock HTTP responses without paid API calls. On November 19, 2026, 83 Python tests and seven React tests passed, along with TypeScript checks and the Vite build. Coverage includes demo totals and outlines, partial estimates, stale responses after mode changes, location validation and contour extraction from a synthetic image. The local server and built assets were checked. Browser visual review and physical phone testing remain pending. Starlette’s test client emitted an httpx deprecation warning.

The dependency audit at that time reported six high-severity development-tool entries related to picomatch, including dependent packages. Version 4.0.7 was then the latest published version and still affected. Recheck the Vite/Vitest toolchain when a fix is available.

## Physical basket evaluation

Prepare photos and verified JANs, quantities and totals using the [evaluation guide](docs/evaluation.md). Validation runs without a key. A live run sends photos to the local OpenJev server.

```sh
python -m jev.evaluate validate evaluation-data/pilot/dataset.json
python -m jev.evaluate run evaluation-data/pilot/dataset.json --live --max-calls 10 --output evaluation-data/runs/pilot-01
```

The evaluator measures basket contents and totals separately, includes API errors in its denominator, and preserves photos, catalog, model and code provenance locally. No physical dataset or live accuracy results have been recorded.

## Technology

The frontend uses React, TypeScript and Vite and the backend uses FastAPI. The responsive web app covers registration, updates, CSV imports and photo attachment. Offline PWA support and a native React Native app remain outside the implementation.

The jev directory contains the OpenJev JSON adapter, shared question construction and response validation, and the original TypeSafe adapter used by legacy contract tests. The app and evaluation CLI use OpenJev. See the [upstream API contract](https://github.com/razorback16/openjev#api).
