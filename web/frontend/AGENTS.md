# React frontend scope

- Own `src/`, `index.html` and Vite config. Start with `App.tsx` for navigation; `Basket.tsx` and `Overlay.tsx` for camera/results; `Catalog.tsx` for products; `Account.tsx` and `AccountPage.tsx` for accounts.
- Use `api.ts`, `types.ts` and `messages.ts` as the integration boundary. Read FastAPI/provider internals only when the API contract or behavior changes.
- Keep copy short and Japanese. Retain provider names `TypeSafe Jev` and `Local OpenJev`, and existing Japanese catalog labels. Preserve keyboard access, visible focus and usable phone/tablet layouts.
- Camera: open fullscreen immediately; minimize leaves the stream on; capture returns to scrollable results; reset returns to live view. Preserve the selected model and never silently switch providers.
- Verify with `npm run build --prefix web/frontend` and `npm test --prefix web/frontend` from the repo root.
