# FastAPI scope

- Own `app.py`, `auth.py`, and `images.py`: HTTP contracts, session/role checks, origin checks, model selection and image normalization. For React work, see `frontend/AGENTS.md`.
- Start with the affected endpoint and its caller. Use `../database/AGENTS.md` or `../jev/AGENTS.md` only when changing the storage or provider boundary.
- Keep auth and admin restrictions server-side. Members can check out; only admins manage products and the master password. Never expose credentials or hashes in responses or logs.
- The frontend and API share an origin. Keep desktop localhost and trusted mobile HTTPS working. Maintain the one-worker constraint while using local CSV and in-memory sessions.
- Verify the relevant API tests from the repo root with `.venv/bin/python -m pytest -q tests/<file>.py`.
