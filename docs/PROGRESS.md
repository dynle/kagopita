# Kagopita progress

Application baseline on November 28, 2026: `main` at `a37c432` (member login and administrator access).

## Current implementation

- The Japanese web app supports signup, login, and a separate account screen with points and logout. Members can use checkout. Admins can also manage the product catalog and change the administrator signup password.
- The catalog supports product and photo registration and CSV import/export. Checkout supports manual quantities, photo upload, and a fullscreen camera with capture, reset, and retake. Recognition returns a reviewable total with estimated outlines when available.
- Both hosted TypeSafe Jev and Local OpenJev are selectable. The user reported that camera access worked on an iPhone and that hosted Jev returned a two-item result with both outlines in 0.8 s. An earlier OpenJev run took 36.2 s. These are separate spot checks.
- Verification on this baseline: Vite build passed, 10 frontend tests passed, and 90 Python tests passed. The suites use mock recognition. Starlette's TestClient and Node's local storage option emitted warnings.

## Decisions that affect the next change

- Use the catalog to price validated counts. Each capture replaces the previous estimate. One overhead frame can miss a fully hidden item, so the total remains reviewable.
- Account and catalog writes use local storage, and sessions live in memory. See [storage and backup](../README.md#storage-and-backup) before choosing deployment storage. Deployment is still open. If the API is hosted while OpenJev stays on the Mac, the API needs a connection to that Mac.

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
- Before public deployment, resolve persistent storage, production authentication, and access to Local OpenJev. Payments and points accrual/redemption are still unimplemented.
- Follow the [local setup](../README.md#run-locally) and the nearest `AGENTS.md` for the next feature. Start with a small test catalog and keep private images and runtime data local.
