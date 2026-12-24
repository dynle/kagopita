# Kagopita

## Project management

Sign in to the project’s provider accounts to use these dashboards.

| Service | Management links |
| --- | --- |
| Vercel | [Kagopita dashboard](https://vercel.com/dynle/kagopita) · [Team usage](https://vercel.com/dynle/~/usage) · [Deployments](https://vercel.com/dynle/kagopita/deployments) · [Runtime logs](https://vercel.com/dynle/kagopita/logs) |
| Supabase | [Accounts](https://supabase.com/dashboard/project/rygoxhdfnazbfoyzmblm/editor/17666?schema=kagopita) · [Pending signups](https://supabase.com/dashboard/project/rygoxhdfnazbfoyzmblm/editor/25624?schema=kagopita) · [Products](https://supabase.com/dashboard/project/rygoxhdfnazbfoyzmblm/editor/17657?schema=kagopita) |
| TypeSafe Jev | [Recognition usage](https://console.typesafe.ai/usage) |
| Resend | [Sent approval emails](https://resend.com/emails) · [API logs](https://resend.com/logs) |

## Demo

[Open Kagopita](https://kagopita.vercel.app/) to estimate a basket total from a photo. This walkthrough shows how to check Jev’s estimate and correct a missed item using the store’s tax-inclusive prices.

### 1. Sign in

Enter your login ID and password, then select **ログイン**. To request an account, select **会員登録**, fill in the form and choose **登録する**. You can sign in once the owner approves your request.

<img src="docs/demo/sign-in.png" width="320" alt="Kagopita sign-in form with empty login ID and password fields and a membership request button">

### 2. Choose a basket photo

On **お会計**, select **写真を選ぶ** to upload a JPEG or PNG. Recognition starts automatically. This example uses `IMG_4611.jpeg`. To take a new photo instead, select **カメラ起動**.

<img src="docs/demo/photo-controls.png" width="660" alt="Checkout controls with カメラ起動 on the left and 写真を選ぶ on the right">

### 3. Review Jev’s estimate

With the catalog expanded from six to ten products, **TypeSafe Jev counted six items for ¥1,353** in the same basket photo. The earlier run counted two items for ¥334.

The outline marks the pasta sauce. Check **商品明細** for the full list of counted items. **一部未確認** means some quantities still need review. In this run, the yellow notice flagged the sliced cheese (スライスチーズ), which was partly hidden beside the cola.

![Kagopita showing the outlined pasta sauce, a six-item Jev estimate of ¥1,353 and a warning to check the sliced cheese](docs/demo/basket-estimate.png)

> **Test setup** · The recognition screenshots come from a local run of Kagopita using the live catalog and hosted Jev with [long context](https://docs.typesafe.ai/models#long-context) enabled. On the Vercel site, the basket photo and ten reference photos exceeded Jev’s default token limit. If you see HTTP 400, enter the quantities manually.

### 4. Add the missed item and recalculate

Expand **数量を手入力** below the receipt. Keep the six quantities Jev filled in, change **スライスチーズ** from **0** to **1**, then select **合計を計算**. The receipt switches to **手入力の合計** and shows **¥1,651 including tax**.

| Enter one pack of sliced cheese | Check the seven-item receipt |
| --- | --- |
| <img src="docs/demo/quantities.png" width="300" alt="Quantity form with the six Jev items and one pack of sliced cheese entered on the last row"> | <img src="docs/demo/manual-total.png" width="314" alt="Seven-item receipt with sliced cheese at ¥298 and a tax-inclusive total of ¥1,651"> |

| Product | Quantity | Price including tax |
| --- | ---: | ---: |
| Natto (納豆) | 1 | ¥108 |
| Cola (コーラー) | 1 | ¥80 |
| Pasta sauce (パスタ) | 1 | ¥254 |
| Tissues (ティッシュ) | 1 | ¥198 |
| Bean sprouts (もやし) | 1 | ¥19 |
| Packaged rice (レトルトご飯) | 1 | ¥694 |
| **Jev estimate** | **6** | **¥1,353** |
| Sliced cheese (スライスチーズ), added by hand | 1 | ¥298 |
| **Corrected total** | **7** | **¥1,651** |

If the receipt starts empty, set each of the seven products above to one and leave the other three at zero. Check beneath overlapping packages before accepting the count. Kagopita does not process payments.

<details>
<summary>Administrator view · Browse all 10 products</summary>

Open **商品マスター** and scroll through **商品一覧** to compare the product photos and prices with the basket. Use **商品検索** to find a product by name or JAN code.

| First five products | Next five products |
| --- | --- |
| <img src="docs/demo/product-list.png" width="360" alt="First half of the ten-product catalog, from waffle to cola"> | <img src="docs/demo/more-products.png" width="360" alt="Second half of the catalog with pasta sauce, tissues, bean sprouts, packaged rice and sliced cheese"> |

</details>

## Project structure

```text
jev/                 Jev requests, response validation, evaluation and pricing
web/                 FastAPI server
  frontend/          Responsive React and TypeScript app built with Vite
  dist/              Generated frontend assets (ignored by Git)
database/            Product schema, Postgres storage, and CSV migration tools
  data/              Legacy CSV and photo migration source (ignored by Git)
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
test -f .env || cp .env.example .env
# Fill in the shared Supabase settings in .env if this is a new checkout.
python -m uvicorn web.app:create_app --factory --reload --env-file .env --no-proxy-headers --host 127.0.0.1 --port 8000
```

Open the [app](http://127.0.0.1:8000) to register products and enter quantities manually. FastAPI also serves [interactive API documentation](http://127.0.0.1:8000/docs). For frontend development, keep the backend on port 8000 and run `npm run dev --prefix web/frontend`. Vite serves the app locally on port 5173 and proxies API requests to the backend.

### Accounts

The Mac and Vercel use the same Supabase accounts. Sign in with your existing
account or use **会員登録 → 登録する** to request membership. The owner
receives a review link by email. After approval, sign in with your chosen
login ID and password. New members start at zero points. See
[signup configuration](docs/vercel-deployment.md#signup-approval) for setup.
Existing admins can manage the product catalog. Sessions last 12 hours.
Use HTTPS on other devices.

### Camera controls

Open **Check basket**, pick the recognition model, and select **Start camera**. Tap the white shutter button in the camera preview to capture and calculate. **Choose photo** accepts an existing image.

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
4. Photograph those two units with both packages visible. Use **Choose photo** or **Start camera** followed by the white shutter button. Compare the detected quantity, ¥396 expected total and any review notices. Then try one unit, an empty basket and two different products.
5. When the still-image cases work, enable **Continuous analysis** and add or remove an item. Each result replaces the previous estimate. The next frame is captured three seconds after the last response. This flow samples the camera and analyzes one still frame per request.

The backend sends the frame and reference photos only to the local OpenJev server. The analyzed frame shows the total, and the receipt lists product names, quantities and prices. OpenJev's count flow uses one request per frame. For separated products against a plain, evenly lit background, the app estimates silhouettes from the captured image and draws each in a different random color. It shows outlines when recognition reports a complete estimate and the number of visible regions matches the estimated unit count. The estimates carry no SKU assignment and do not affect pricing. Overlaps, busy backgrounds and objects cut off by the frame can suppress the overlay.

Kagopita sends `"samples": 1` to OpenJev by default to skip its automatic rereads. To make the setting explicit, add `KAGOPITA_OPENJEV_SAMPLES=1` to Kagopita's `.env` and restart Kagopita. Set it to `auto` to compare against OpenJev's default behavior. The OpenJev server itself can stay running.

### Compare with hosted TypeSafe Jev

Choose **TypeSafe Jev** or **Local OpenJev** beside the capture controls. The browser remembers its choice. New browsers use the server default, which is TypeSafe Jev unless `KAGOPITA_RECOGNIZER` overrides it. Configure `TYPESAFE_API_KEY` in the local `.env` for hosted recognition, or start the local OpenJev service for local recognition. Use **Refresh model status** after starting OpenJev. Hosted Jev sends the basket and reference photos to TypeSafe and incurs API usage. The evaluation CLI uses local OpenJev.

Set `KAGOPITA_JEV_OUTLINES=0` for a single count request when comparing latency with OpenJev. Use the same photos and catalog across both providers. Set it to `1` to enable an additional location request for confident positive counts. The app refines Jev's rectangular boxes into estimated contours where possible and displays dashed bounds otherwise. Ambiguous locations may be omitted. See [TypeSafe Box](https://docs.typesafe.ai/primitives/box).

### Live camera on a phone or tablet

Run this only on a trusted Wi-Fi network. Other devices on the network can reach the sign-in page.

After the one-time setup below, run `python3 run_local.py` from the project
root. The launcher starts HTTPS in the current terminal. Answer `y` to also
start OpenJev in a split pane beside the current Herdr or VS Code terminal.
Answer `n` or press Enter to start only the web app. The default Wi-Fi IP is
`192.168.1.5`. Pass a different IP with `python3 run_local.py <Mac-Wi-Fi-IP>`
when the address changes. Stop each server with Ctrl+C in its own terminal.

For VS Code, open the Kagopita folder and install the local terminal extension
once. Package it from the project root with
`(cd scripts/vscode-terminal && npx --yes @vscode/vsce package --no-dependencies --out /tmp/kagopita-local-terminal.vsix)`
and select **Extensions → Install from VSIX**. If VS Code prompts you to
reload, reload the window once. The launcher also works in an existing
integrated terminal.

1. Connect the Mac and the test device to the same Wi-Fi. On the Mac, find the IPv4 address in **System Settings → Wi-Fi → Details → TCP/IP**.
2. Install mkcert with `brew install mkcert`. From the Kagopita root, build the frontend and run the HTTPS launcher. Replace the example IP with your Mac's Wi-Fi address.

   ```sh
   npm run build --prefix web/frontend
   bash scripts/mobile-https.sh 192.168.1.23
   ```

3. Transfer **only** the generated public certificate `.local-tls/Kagopita-Local-CA.cer` to the test device, for example by AirDrop. Keep the CA private key and server key on the Mac. The launcher uses a Kagopita-specific local CA and leaves the Mac's trust store alone.
4. On **iPhone/iPad**, open the certificate, install the downloaded profile under **Settings → General → VPN & Device Management**, then enable full trust for that certificate under **Settings → General → About → Certificate Trust Settings**. See [Apple's certificate trust instructions](https://support.apple.com/en-us/102390). On **Android**, install the file as a **CA certificate** in system security settings. The menu location varies by device and managed-device policy.
5. Open the printed `https://<Mac-IP>:8443` address in Safari or Chrome. The connection must be trusted without a certificate warning. Open **Check basket → Start camera** and grant access. With OpenJev running and one to seven products with reference photos registered, tap the white shutter button.

The desktop app can continue to use `http://127.0.0.1:8000` and OpenJev stays on `http://127.0.0.1:8080`. The HTTPS server serves both the web app and its API on port 8443. Both Mac entry points share the Supabase catalog and accounts with Vercel.

If the Wi-Fi address changes, restart the launcher with the new address. It issues a certificate for the new IP using the same CA. If the page loads but the camera does not start, check browser and operating-system camera permissions. On plain HTTP, use **Choose photo**. See [browser camera access requirements](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia).

## Product master

| CSV header | Field | Rules |
|---|---|---|
| `ID` | Record ID | Generated at registration. |
| `ITEM_JAN_CODE` | 商品JANコード | Unique string of 8 or 13 digits. Preserve leading zeros. |
| `ITEM_NAME` | 商品名称 | Required, up to 120 characters. |
| `UNIT_PRICE` | 単価 | Required, nonnegative integer in yen. |
| `TAX_CATEGORY` | 税区分 | standard, reduced or exempt. |
| `ITEM_CATEGORY` | 部門・カテゴリー | Required, up to 80 characters. |
| `ITEM_IMAGE` | イメージ名称 | Stored filename. Upload a JPEG or PNG up to 8 MB. CSV imports can leave it empty. |
| `CREATED_AT` | Creation time | Generated at registration. |

These headers describe the legacy migration source and the admin CSV export. Product IDs, JANs, photos and timestamps are preserved during migration.

The catalog also stores an internal ID and creation time. JAN validation checks digits and length only. Department and category share one field pending confirmation of the POS schema.

Prices are provisionally treated as tax-inclusive. The description 会計時の金額計算 alone does not establish this. Verify the POS 税込・税抜 definition or compare a receipt. The app stores and displays the tax category and sums unit price times quantity without adding tax again. Discounts and goods sold by weight still require pricing rules.

## Import products from CSV

1. Download the five-field template from the catalog. It contains headers only.
2. Map POS columns to the template. Use UTF-8 with optional BOM or CP932 (Windows Shift-JIS), up to 2 MB and 1,000 products. Column order may vary.
3. Preview the import to inspect new, updated, unchanged and missing-photo counts and the before/after values. Previewing does not modify the catalog.
4. Apply the reviewed changes. Matching JANs retain their ID, creation time and photo. Products absent from the file remain in the catalog. An invalid row blocks the entire import.
5. Filter for missing photos and attach them individually. Existing photos can also be replaced. Products without photos support manual pricing. Camera recognition requires reference photos for the full experimental catalog.

Use the five headers in the template. Older Japanese and API field names are also accepted. Extra and duplicate columns are rejected. Tax values must be 標準税率, 軽減税率, 非課税 or the corresponding API values. Explicitly map POS-specific values such as 1, 2 or 8% before import. Enter prices as whole yen without symbols, separators or decimals. Keep JANs as text.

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

The Mac and Vercel store products and accounts in Supabase and product photos
in a private Supabase Storage bucket. Product photos are normalized to JPEG,
with EXIF stripped. The checkout does not save basket frames to disk.
The old CSV files under `database/data/` are a migration source.

To view live rows, sign in to the Supabase dashboard and select the
`kagopita` schema in the Table Editor. Use the Kagopita admin screen to
manage products and attach photos.

The admin CSV export provides a spreadsheet snapshot. It preserves leading zeros
and omits the images. Use the separate CSV import template for bulk changes
and keep a snapshot before editing many products.

## Verification

```sh
source .venv/bin/activate
npm run build --prefix web/frontend
npm test --prefix web/frontend
pytest -q
```

Tests use temporary storage and mock HTTP responses without paid API calls. On November 19, 2026, 83 Python tests and seven React tests passed, along with TypeScript checks and the Vite build. Coverage includes partial estimates, stale responses after mode changes, location validation and contour extraction from a synthetic image. The local server and built assets were checked. Browser visual review and physical phone testing remain pending. Starlette’s test client emitted an httpx deprecation warning.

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
