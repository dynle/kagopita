# Python test scope

- Use temporary data directories, mock provider HTTP and synthetic images. Create test accounts through the shared fixtures. Keep real accounts, catalog data, secrets and inference calls out of tests.
- Match the test to the change: `test_auth.py` for sessions and admin access; `test_checkout.py` for HTTP checkout; `test_imports.py` for CSV; `test_jev.py` and `test_regions.py` for provider contracts and outlines; `test_evaluation.py` for evaluation.
- Run the affected tests first. Build Vite assets before tests that serve the frontend. Add a new case when it catches a regression existing tests miss.
