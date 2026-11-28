# Kagopita agent guide

Kagopita (カゴピタ) is a Japanese basket-checkout app. React + TypeScript + Vite and FastAPI share one origin. Account and product data use local CSV storage. Recognition is selectable between hosted TypeSafe Jev and local OpenJev.

## Read only the scope you need

- `web/frontend/AGENTS.md`: Japanese UI, camera, account and catalog screens.
- `web/AGENTS.md`: FastAPI endpoints, auth, permissions and image intake.
- `database/AGENTS.md`: product and member storage, CSV compatibility and imports.
- `jev/AGENTS.md`: providers, counts, outlines, pricing and evaluation.
- `tests/AGENTS.md`: Python regression tests.
- `openjev/AGENTS.md`: local upstream checkout only, if installed. The tracked Kagopita adapter is `jev/openjev.py`.

Read the relevant nested guide before editing. For UI-only work, use frontend API types first. Open backend or provider code only if the behavior crosses that boundary.

## Feature handoff

- Before switching to a distinct feature, update `docs/PROGRESS.md` in the current chat. Record status, key decisions, changed files and their purposes, remaining work, and what the next chat needs. Link to existing documentation for details.
- Start a separate chat for the new feature with: `Read docs/PROGRESS.md and the relevant AGENTS.md, then work on <feature>.` Keep related work for the same feature in its current chat.

## Project rules

- Follow the global MCP guide. Use CodeGraph or Serena for targeted navigation, and Context7 only for a relevant library question. Use `rg` for simple lookups.
- Preserve account permissions, tax-inclusive JPY pricing, and the user's selected model. Keep visible copy short and Japanese. Keep code, documentation and commit messages in English.
- Keep `.env`, private TLS material, local account/catalog data, and model files out of Git. Preserve other worktree changes. Commit, push or deploy when requested.
- Verify the changed scope. See `README.md` for setup and `docs/development-plan.md` for longer-term work when relevant.
