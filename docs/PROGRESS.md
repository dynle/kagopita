# Kagopita progress

## Public README demo

The [README demo](../README.md#demo) and `docs/demo/` show the ten-product
catalog. The deployed photo request returned HTTP 503 after Jev rejected
the input with HTTP 400. A direct replay confirmed `max_tokens_exceeded`.
A local run with the same photo, live catalog and hosted Jev 1.14 used
`TypeSafe-Danger-Zone-Long-Context: true` on count and location requests for
this demo only. Jev counted six items for ¥1,353 and flagged uncertainty.
Adding sliced cheese manually raised the seven-item total to ¥1,651.
The production client still uses default context. See the [provider limits](https://docs.typesafe.ai/models#long-context)
before changing the adapter. Keep original photos and credentials out of Git.

## Public release preparation

The shared signup route now requires owner approval. The pending table and
activation transaction live in `database/cloud.sql` and `database/cloud.py`.
`web/approvals.py` sends the owner link, `web/auth.py` gates signup, and
`web/frontend/src/Account.tsx` and `main.tsx` handle review and pending state.
The CSV bootstrap now requires explicit configuration in `database/accounts.py`.
The pending table is installed. The first production email attempts were
rejected because the sender domain was unverified. Verify delivery and
approval using the [deployment guide](vercel-deployment.md#signup-approval).
The [README](../README.md#project-management) links to the hosting, storage,
recognition and email dashboards. Local Finder shortcuts are ignored.

## Vercel deployment branch

- The recorded Vercel Hobby deployment used commit
  `30af2cbe07a312d6fcd278029a7cc7c77cdede88` on `deploy/vercel-supabase`,
  tagged `v0.1.0-vercel.1`.
- `app.py`, `vercel.json`, and `pyproject.toml` define the same-origin Vercel
  app and frontend build. `database/cloud.sql` and `database/cloud.py` provide
  hosted Postgres and private Storage. `database/migrate_cloud.py` initializes
  the hosted stores and copies local data without replacing existing records.
- `web/app.py`, `web/auth.py`, and `web/frontend/src/` enforce deployed
  restrictions. The Mac now shares the Supabase catalog, photos, and accounts
  with Vercel while retaining Local OpenJev. Legacy CSVs remain a migration
  source.
  `tests/test_cloud.py`
  checks cross-instance persistence, permissions, and daily limits against
  local Postgres with mocked external services. Verification passed with 94
  Python tests, 15 frontend tests, and a local Vercel production build.
- A second migration added zero rows or photos. The application connects
  through the transaction pooler with a schema-scoped role.
- Production checks passed for member signup, admin and member permissions,
  manual pricing, disabled OpenJev, and session, catalog, and CSV draft
  persistence across redeployment. The HTTPS camera preview worked with a
  simulated camera. Production smoke tests used temporary accounts and made
  no paid Jev requests. See the [deployment guide](vercel-deployment.md).

The local application baseline on November 28, 2026 was `main` at `a37c432`.

## Current implementation

- The Japanese web app supports signup, login, and a separate account screen with points and logout. Members can use checkout. Admins can also manage the product catalog and change the administrator signup password.
- The catalog supports product and photo registration and CSV import/export. Checkout supports manual quantities, photo upload, and a fullscreen camera with capture, reset, and retake. Recognition returns a reviewable total with estimated outlines when available.
- Both hosted TypeSafe Jev and Local OpenJev are selectable. The user reported that camera access worked on an iPhone and that hosted Jev returned a two-item result with both outlines in 0.8 s. An earlier OpenJev run took 36.2 s. These are separate spot checks.
- Verification on this baseline: Vite build passed, 10 frontend tests passed, and 90 Python tests passed. The suites use mock recognition. Starlette's TestClient and Node's local storage option emitted warnings.

## Decisions that affect the next change

- Use the catalog to price validated counts. Each capture replaces the previous estimate. One overhead frame can miss a fully hidden item, so the total remains reviewable.
- The Mac and Vercel share Supabase for account and catalog writes. See [storage and backup](../README.md#storage-and-backup). TypeSafe Jev usage counts are shared, and Local OpenJev runs on the Mac.

## Latest application changes

- `database/accounts.py`, `web/auth.py`, and `web/app.py`: account persistence, session handling, and permissions on catalog and checkout routes.
- `web/frontend/src/Account.tsx`, `AccountPage.tsx`, and `App.tsx` in the same directory: sign-in/signup UI, separate account view, and role-based navigation. The API client, types, messages, and styles support those flows.
- `tests/test_auth.py` and `web/frontend/src/App.test.tsx`: account and role regression coverage. Checkout and import tests use signed-in fixtures.

## Remaining work and resumption

### Checkout challenges

1. **Stacked products.** Early Jev testing looked promising when products remained at least partly visible from above. Measure recognition by degree of overlap, including cases with a fully hidden item.
2. **Duplicate detections.** During development, check that one physical item is counted once within a frame and that repeat captures do not add it again. Verify that two units of the same product still count as two.
3. **Similar packaging.** During development, measure how often visually similar products are confused with one another.
4. **Catalog onboarding.** Photographing every product would make initial setup time-consuming. Use the scanned barcode's JAN as a lookup key in the store's POS product master. Import the name, price, and existing photo when available. Take new photos for products without a usable reference image.
5. **Discount stickers.** Handling is undecided. Check how stores apply Japanese discount stickers and replacement barcodes, and how to apply the discount to the correct unit.
6. **Supermarket prepared foods (お惣菜).** The pricing source is undecided. Check how the store encodes or displays the selling price on each package.

### Validation and launch

- Build a labeled basket dataset to measure item counts, total accuracy, and latency. Use the [evaluation guide](evaluation.md) and [acceptance criteria](development-plan.md#phases-and-acceptance-criteria). The local count evaluator does not measure the full browser flow or outline quality.
- A real-device camera check on the production URL and a paid Jev spot check remain available for future validation. Payments and points accrual/redemption are still unimplemented.
- Follow the [local setup](../README.md#run-locally) and the nearest `AGENTS.md` for the next feature. Start with a small test catalog and keep private images and runtime data local.
