# ForensiScrape frontend

React + TypeScript + Vite. Talks to the Flask backend (`../backend`) on the same origin:
`/api/x` is `/x` on the backend, and `/socket.io` carries live progress.

**New here?** Read [docs/README.md](docs/README.md). The app shows the same texts at `/docs`.

```bash
npm ci
npm run dev                      # http://localhost:5173, proxies to localhost:5000
DEV_LOCAL=1 npm run dev          # the same, but reachable from this computer only
DEV_BACKEND_HOST=backend npm run dev
npm run build                    # type check + production build in dist/
npm run lint
npm test                         # unit tests
```

## Production

`Dockerfile` builds the app and serves it with nginx, as part of [`compose.yml`](../compose.yml) in the top folder.
`Dockerfile.dev` runs the Vite dev server: never expose it to the internet.

## Where things are

- `src/hooks/useScrapeJob.ts`: follows a scrape by polling. The socket only makes updates faster.
- `src/services/api.ts`: fetch wrapper; throws `ApiError` (`status` 0 means no answer). While the server updates its
  database, requests wait here and are sent again.
- `src/services/alerts.ts`: the one loop that asks for alerts. Call `refreshAlerts()` after something changed them.
- `src/services/limits.ts`: limits per user. Show a refused scrape or question with `refusal(error)`.
- `src/services/setupToken.ts`: the token of a setup link. Never store, log or send it in an address.
- `src/pages/Admin.tsx`: the area for administrators, one component for each page of the menu.
- `src/pages/Page.tsx`, `src/components/PageContent.tsx`: one saved page. Its text and source are shown as plain text, never as HTML.
- `src/components/SearchField.tsx`, `SearchResults.tsx`: the search in the header, `/pages?q=` and `/pages?site=`.
- `src/services/time.ts`: `timeText()` shows every time that somebody may compare, in local time and UTC.
- `src/services/removedPages.ts`: hidden pages and their deletion. A person types the number of pages; never fill it in or send it again
  by itself. Never show an administrator the title, address or content of a hidden page.
- `src/services/chatRequests.ts`, `src/components/ChatRequestCard.tsx`: scrapes and crawls asked for in the chat. Only the button of the card
  confirms one. Show the whole address before it, as text, and never confirm by Enter, a double click or a reload.
- `src/components/ConfirmDialog.tsx`: questions in a dialog, with the focus and errors handled.
- `src/components/RelatedSites.tsx`: possible mirrors and clones.
- `src/pages/ErrorPage.tsx`: the page for every error status. A page that cannot load its data returns
  `<ErrorPage error={failure} />`. `public/error.html` is for errors of nginx itself.
- `docs/`, `legal/`: the texts of `/docs`, `/policy` and `/privacy`. List a new docs page in `src/pages/Docs.tsx`.
  Update `legal/privacy.md` when the system stores or sends something new. Who runs it comes from `GET /about`.
- `src/pages`: one file per page. Routing is in `App.tsx`, by path. `src/services/routes.ts` has the titles, the guide for each page, and where older
  addresses are now: add a line to `movedTo()` when a page gets another address. Open a page with `go()` or `AppLink`.

Everything scraped is untrusted. Render it as text only, and never make it a link: offer Copy address.

`public/THIRD_PARTY_NOTICES.txt` holds the licences of what the build contains and ends up in `dist/`. After changing a dependency,
run `python scripts/third_party_notices.py frontend` in the root folder.

Rules for the whole project are in [CLAUDE.md](../CLAUDE.md); architecture, roadmap and technical debt in [backend/docs](../backend/docs).
