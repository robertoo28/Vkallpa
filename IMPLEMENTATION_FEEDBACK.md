# Implementation Feedback

This is living documentation for implementation feedback, reviewer notes, and
operational lessons that should make future stories faster and less error-prone.

Before starting a new implementation, read this file after `AGENTS.md` and
`JIRA.MD`. When a reviewer comment, CI failure, manual test issue, or delivery
friction reveals a reusable lesson, append a short entry here.

## How to Update

Use this format for new entries:

```md
### YYYY-MM-DD - KAN-XX - Short topic
- Context: What happened or what was reviewed.
- Feedback: The reusable lesson.
- Action next time: The concrete behavior to apply in future work.
```

Keep entries concise and practical. Prefer durable patterns over one-off
debugging notes.

## Entries

### 2026-05-22 - KAN-21 - Jira delivery workflow
- Context: The story required implementation to finish only after PR creation
  and Jira transition to review.
- Feedback: `JIRA.MD` is part of the delivery contract, not just background
  reading.
- Action next time: Assign the epic, story, and subtasks to Roberto Alvarado
  before active work; move story and subtasks to `En curso` while implementing;
  after PR creation, comment the PR on the epic and move story/subtasks to
  `En revision`.

### 2026-05-22 - KAN-21 - GitHub reviewer limitation
- Context: The PR was authored by `robertoo28`, which is Roberto Alvarado.
  GitHub rejected requesting review from the PR author.
- Feedback: The repo rule says to add Roberto Alvarado as reviewer, but GitHub
  cannot request review from the author of the same PR.
- Action next time: Request Roberto as reviewer when he is not the PR author.
  If he is the author, assign the PR to `robertoo28`, mention the GitHub
  limitation in the final delivery note, and continue without blocking the PR.

### 2026-05-22 - KAN-21 - Manual verification fallback
- Context: The in-app browser connection failed during visual verification.
  Backend, frontend, Mongo, and API checks were still available locally.
- Feedback: Manual testing should continue through another realistic path when
  a preferred browser tool is unavailable.
- Action next time: For frontend/API stories, try Browser first. If it is
  unavailable, run the local services, exercise the relevant API/UI route with
  realistic data, and clearly report the fallback used.

### 2026-05-22 - KAN-21 - Local services for data-source flows
- Context: Manual sync validation needed a live MongoDB, backend, and frontend.
- Feedback: Data-source flows are easier to verify with `docker compose up -d
  mongo`, `uv run uvicorn backend.app.main:app`, and `npm run dev`.
- Action next time: Check ports `27017`, `8000`, and `5173` before starting
  services. Reuse existing services when they are already running, and avoid
  leaving verification blocked by a missing local database.

### 2026-05-22 - KAN-21 - Existing untracked documentation
- Context: Several `Documentation/` files were already untracked before the
  implementation started.
- Feedback: Those files were unrelated to the story and should not be included
  accidentally in feature commits.
- Action next time: Check `git status --short --branch` before staging. Stage
  only files related to the current story, and call out pre-existing untracked
  files in the delivery summary when relevant.

### 2026-05-22 - KAN-22 - Frontend verification hygiene
- Context: Existing local services were already bound to the usual ports and
  served stale code, and Vite generated `frontend/.vite/` during manual checks.
- Feedback: Manual verification can accidentally hit an old backend or make
  ESLint scan generated Vite cache files.
- Action next time: Start story-specific verification servers on alternate
  ports when needed, point the frontend explicitly at that API, and remove
  `frontend/.vite/` before running frontend lint.

### 2026-05-22 - KAN-23 - Browser verification fallback
- Context: The in-app Browser runtime was present but rejected the trusted
  bridge during dashboard verification.
- Feedback: Frontend manual QA can still be realistic without the Browser
  plugin when local Chrome is available.
- Action next time: Keep using Browser first. If it cannot connect, start a
  story-scoped backend/frontend pair and drive local Chrome through the debug
  protocol to verify login, route rendering, chart counts, and desktop/mobile
  layout.

### 2026-05-22 - KAN-24 - Mailpit verification
- Context: Merge verification needed to confirm that the local email server
  still worked, but Docker services were not running initially.
- Feedback: Email functionality needs a Mailpit smoke test, not just backend
  unit coverage or an open SMTP port.
- Action next time: Start `docker compose up -d mailpit`, confirm port `1025`
  and UI/API port `8025`, then send one SMTP smoke message and verify it
  appears in Mailpit before delivery.

### 2026-05-23 - Enedis onboarding - Docker fallback
- Context: Manual Enedis verification needed MongoDB, but Docker Desktop was
  not available on the local machine.
- Feedback: Data-source onboarding can still be validated realistically with a
  TestClient smoke using mongomock when local Docker is unavailable.
- Action next time: Try `docker compose up -d mongo` first; if the Docker
  engine is unavailable, run a manual API smoke that creates an Enedis tenant
  and verifies PRMs, generated consumption, buildings, and date ranges.

### 2026-05-22 - Documentation - Screenshot table layout
- Context: Thesis screenshots with long user emails and role labels made table
  columns look tight during document capture.
- Feedback: Documentation screenshots expose responsive table issues that may
  not appear in API or unit checks.
- Action next time: Before capturing UI evidence, test realistic long text in
  tables and adjust wrapping, column width, or overflow behavior so screenshots
  remain readable.

### 2026-05-24 - Test coverage - Rebase before Cypress assertions
- Context: The remote feature branch advanced with French UI copy while Cypress
  component and e2e tests were being added locally.
- Feedback: Text-based Cypress assertions can become stale when a shared branch
  receives UI copy changes before delivery.
- Action next time: Fetch and rebase before final Cypress verification, then
  align visible-text assertions with the current UI language or prefer stable
  selectors where the product already provides them.

### 2026-05-25 - Cypress E2E - Stable editable row keys
- Context: The Enedis PRM input kept only the first typed digit during Cypress
  E2E because the editable PRM value was also used as the React row key.
- Feedback: Inputs inside dynamic rows should not use editable field values as
  React keys; re-mounting breaks typing, focus, and realistic browser flows.
- Action next time: Use stable IDs for dynamic row keys, or fall back to the
  row index only when the list is local UI state and has no persisted ID.

### 2026-05-27 - Monitoring resample - Numeric aggregation
- Context: Calendar and boxplot endpoints failed when a dataframe included
  datetime metadata columns and Pandas tried to sum every column during daily
  resampling.
- Feedback: Resampling should aggregate the specific numeric series required
  by the response instead of summing the whole dataframe.
- Action next time: For Pandas resample/groupby code, select target numeric
  columns explicitly and add regression coverage with non-numeric metadata.
### 2026-05-26 - Chart loading skeletons - Visual QA fallback
- Context: Docker was unavailable during frontend visual verification, so the
  full backend login and data flow could not run locally.
- Feedback: UI-only loading states can still be visually checked by mounting
  the real component and CSS in a temporary Vite-served harness.
- Action next time: Use the temporary harness only for manual verification,
  remove it before delivery, and still run lint, build, and component tests.

### 2026-05-28 - KAN-25 - Leaflet navigation stability
- Context: Cypress caught a Leaflet `_leaflet_pos` error when the dashboard map
  was remounted quickly between E2E visits.
- Feedback: Leaflet zoom/fade transitions can outlive a React route teardown in
  fast headless navigation.
- Action next time: Disable map animations for dashboard Leaflet widgets, use
  non-image markers, and keep an E2E that visits the route more than once.

### 2026-05-27 - Enedis summaries - Non-Excel building IDs
- Context: Accueil showed an empty summary for Enedis tenants because the
  summary loaded only blobs ending in `.xlsx`, while Enedis repositories expose
  building IDs such as `campus-a`.
- Feedback: Tenant-scoped summary services should detect `is_enedis_repo`
  before filtering by Excel extensions.
- Action next time: Reuse the Enedis repository contract and labels in summary
  code, then cover the API with a tenant sync regression test.

### 2026-05-27 - Parc immobilier - Enedis chart payloads
- Context: Parc immobilier rendered empty Plotly charts for Enedis tenants
  because `/dashboard-multi/summary` returned empty chart arrays after filtering
  out non-`.xlsx` building IDs.
- Feedback: Enedis chart summaries need source-specific classification instead
  of applying Excel filename heuristics to building IDs.
- Action next time: For Enedis summaries, keep the building label as the chart
  dimension, use electricity/general-consumption buckets unless richer metadata
  exists, and verify the real route response after sync.

### 2026-05-28 - KAN-24 - Reactive dashboard filters
- Context: Parc immobilier filters update summary, KPIs, and trends in parallel,
  so a Cypress assertion can accidentally inspect an intermediate request.
- Feedback: Reactive filter tests should assert the final persisted state after
  reload, or explicitly drain intermediate requests after each user action.
- Action next time: Alias wildcard analytics endpoints, reuse a shared query
  builder in the UI, and verify session persistence as part of the E2E.

### 2026-05-28 - Enedis mock - Data Fair Excel samples
- Context: Realistic Enedis mock curves needed public Excel data without
  downloading millions of rows into the repository.
- Feedback: Enedis Open Data now exposes Data Fair endpoints where XLSX exports
  are practical when bounded with `size=10000` and sorted by `-horodate`.
- Action next time: Download small, sorted Excel samples for offline fixtures,
  document the source URL, and parse columns by normalized names instead of
  hard-coding accented headers.

### 2026-05-29 - Enedis reference population - Ignored source workbooks
- Context: The real Enedis population workbooks live under `Documentation/`,
  which is ignored by Git and unavailable to CI by default.
- Feedback: Runtime loaders can use the local real workbooks, but regression
  tests should generate compact workbook fixtures instead of depending on
  ignored local files.
- Action next time: Keep Excel population tests self-contained with temporary
  `.xlsx` files, and make the production loader fall back gracefully when local
  reference workbooks are absent.

### 2026-05-29 - Data source config - Read-only response fields
- Context: Saving an Enedis data source from the UI returned `422` because the
  form posted the full API response, including read-only fields such as `id`,
  `last_sync_at`, and `created_at`.
- Feedback: Strict request schemas reject persisted response metadata.
- Action next time: Build PUT/PATCH payloads from explicit editable fields, and
  cover response-to-request form flows with a regression test.

### 2026-05-29 - Enedis mock - Generated child counters
- Context: Accueil needed Enedis mock data to look like Blob-imported data with
  building parents and zone/counter children, without double-counting analytics.
- Feedback: Hierarchical sources should keep permission and dashboard filters on
  stable parent building IDs, then expose child counters through summary-specific
  listing and parent mapping contracts.
- Action next time: Add generated child rows with distinct measure types, and
  keep `/buildings` parent-only unless the consuming feature explicitly needs
  children.

### 2026-06-08 - KAN-26 - Parallel worktree cwd hygiene
- Context: After closing a previous branch, the new KAN-26 implementation used a
  sibling worktree based on updated `main`.
- Feedback: Patch tools can still target the original cwd when multiple
  worktrees are open.
- Action next time: Run `git status --short --branch` in the intended worktree
  immediately before applying patches, then use explicit paths when moving
  between branches.

### 2026-06-08 - KAN-26 - Onboarding-triggered ML training
- Context: The first implementation exposed tenant Isolation Forest training as
  a manual endpoint, then the story clarified that a newly created Enedis tenant
  should train from the seeded data immediately.
- Feedback: Derived tenant artifacts that depend on onboarding seed data should
  hook into the onboarding transaction when the data is available.
- Action next time: Keep the manual endpoint for retraining, but trigger the
  initial artifact build from tenant creation and return a non-blocking status
  payload when downstream storage or data readiness fails.

### 2026-06-08 - KAN-27 - API-backed screen smoke fixtures
- Context: Replacing the Anomalies placeholder with a real screen made the
  existing route smoke test depend on the new `/anomalies` API.
- Feedback: Any placeholder-to-real-screen migration needs a shared Cypress
  fixture/stub before the smoke suite is rerun.
- Action next time: Add the screen-specific API stub alongside the page E2E,
  then register it in the global smoke setup in the same change.

### 2026-06-09 - KAN-29 - Scrollable grids in panels
- Context: The alerts rule table had an internal horizontal scroller, but the
  parent grid panel still expanded the whole page on desktop.
- Feedback: CSS grid children with wide tables need `min-width: 0` on the main
  content, page, and panel containers so overflow stays local.
- Action next time: For new table-heavy React screens, check page-level
  `scrollWidth` in desktop and mobile visual QA, not just table styling.

### 2026-06-09 - KAN-29 - Protected route manual QA fallback
- Context: Docker Desktop was unavailable while manually checking a protected
  frontend route that needed `/auth/me`, tenant, alert, and notification APIs.
- Feedback: Cypress covers the route, but manual Browser QA can still exercise
  the live UI by running a temporary local mock API with realistic responses.
- Action next time: When Mongo/Docker is unavailable, use a short-lived mock API
  for protected frontend visual checks and stop the mock server after QA.

### 2026-06-25 - OAuth login - Cypress context stubs
- Context: A Login component test helper aliased default context stubs and then
  individual tests overrode those stubs, so assertions watched stale aliases.
- Feedback: Shared mount helpers should not alias default stubs that a test may
  replace.
- Action next time: Alias only the per-test stub being asserted, or have the
  helper return its stubs explicitly.

### 2026-06-27 - KAN-30 - ML pipeline fixtures
- Context: The training-to-scoring regression needed new records after model
  training and a deterministic anomaly pattern.
- Feedback: Energy records can collide on timestamp/site uniqueness, and a
  single extreme point may not be flagged by the trained Isolation Forest.
- Action next time: Use distinct scoring timestamps and a clearly shifted
  scoring run when validating the real trained model end-to-end.

### 2026-06-27 - KAN-35 - Demo seed performance
- Context: The first demo dataset seeder reused the full Enedis mock sync path,
  which made a two-day mongomock regression slow because it exercised
  downstream hooks that were not needed for fixture generation.
- Feedback: Demo fixtures should use deterministic seeders sized for repeatable
  setup instead of production ingestion flows when the story only needs demo
  data availability.
- Action next time: Generate high-volume demo records through a dedicated
  idempotent seeder, and keep production sync coverage on narrow regression
  scenarios.

### 2026-07-19 - Azure deployment - Provider registration polling
- Context: `az provider register --wait` continued waiting after DocumentDB was
  already reported as registered, delaying the first subscription deployment.
- Feedback: Sequential CLI waits make first-time Azure setup slow and opaque.
- Action next time: Start required provider registrations together, poll their
  registration states with an explicit deadline, and continue only when all are
  registered.

### 2026-07-19 - Azure deployment - Secret arguments on Windows
- Context: The Windows `az.cmd` launcher reparsed an in-memory MongoDB URI at
  ampersands while saving it to Key Vault, which exposed partial CLI output and
  returned a failure after creating the secret.
- Feedback: Secret-bearing arguments must bypass command-shell launchers that
  can reinterpret URI metacharacters.
- Action next time: Invoke Azure CLI through its bundled Python executable,
  suppress successful command output, and rotate any value that reaches logs.

### 2026-07-19 - Azure deployment - Rotated bootstrap credentials
- Context: An idempotent deployment generated a new temporary password, but
  database initialization preserved the existing administrator's old hash.
- Feedback: Rotating a secret store value does not synchronize dependent data,
  and App Service may temporarily cache an older Key Vault reference version.
- Action next time: Upsert the sole bootstrap administrator during controlled
  seeding and explicitly refresh App Service Key Vault references after writes.

### 2026-07-19 - Azure deployment - Complete App Service settings
- Context: A later backend Bicep deployment replaced App Service settings that
  the frontend deployment had added for private Blob access.
- Feedback: App Service `appSettings` are declarative as a complete collection,
  so split deployments can accidentally remove each other's keys.
- Action next time: Declare shared runtime settings in every template that owns
  the App Service and verify required setting names after each redeployment.
