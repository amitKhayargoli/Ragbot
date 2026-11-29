# Implementation Plan: Multi-Tenant AI Customer Support Platform

This file is the implementation checklist and current source of truth for the repository.

## Ground rules

- Self-hosted and open source only. No hosted services, no subscriptions.
- Modular monolith: one FastAPI codebase, two processes (API and worker).
- PostgreSQL with pgvector is the only database. Two Redis instances: queue and rate limits (`noeviction`), cache (LRU).
- Staff auth is built in (Argon2id, TOTP, rotating refresh tokens). Customers are anonymous sessions.
- LLM is local, behind the OpenAI-compatible API. Embeddings run on CPU and are fixed independently of the LLM.
- Tenant isolation, spend caps and citation validation are never cut.
- Work one phase at a time. A phase is done only when its exit gate passes.

## Decisions already made

| Topic | Decision |
| --- | --- |
| Product shape | Multi-tenant, with a single-organisation mode as a setting |
| Dashboard | React, Vite, Material UI, static files served by Nginx (no Next.js) |
| Widget | Preact, under 50 KB compressed JS; loader under 5 KB |
| LLM now | 4B-class model at Q4 on the RTX 4050 laptop (6 GB), served by Ollama |
| LLM later | Larger model on the server (more than 8 GB VRAM), still Ollama first, same API, config change; move to vLLM only if real queueing appears |
| Storage | MinIO (S3-compatible), presigned direct uploads |
| CI | Forgejo or Gitea with a self-hosted runner |
| Availability target | 99.5% for the MVP topology |

## Open items (answer before the phase that needs them)

- [ ] Confirm the laptop GPU is the 6 GB RTX 4050 and note system RAM (before Phase 5)
- [ ] Exact GPU and RAM on the server, once access is granted (before the LLM swap)
- [ ] Is email delivery needed? Default: no, Owners copy invitation and reset links (before Phase 2)
- [ ] Languages at launch. Default: English only (before Phase 4)
- [ ] Confirm capacity assumptions before Phase 5

## Phase 1: Foundation

- [x] Create the monorepo layout: `apps/dashboard`, `apps/chat-widget`, `sdks/web`, `packages/bridge-protocol`, `backend`, `scripts`
- [x] Backend skeleton: FastAPI, settings module, uv, Ruff, Pytest, strict typing
- [x] Local development commands for FastAPI, dashboard, widget, lint, type checks, tests, builds, and size checks
- [x] SQLAlchemy async, asyncpg, Alembic configuration; set `statement_cache_size=0` for future PgBouncer use
- [x] Dashboard and widget skeletons build and run directly with Vite
- [x] Structured logging with request IDs; Prometheus metrics endpoint; OpenTelemetry wiring
- [x] CI pipeline: format, lint, type check, unit tests, and frontend/package builds
- [x] CI check that fails when the web SDK exceeds 5 KB or the widget exceeds 50 KB compressed
- [x] Defer Docker, Nginx, PostgreSQL/pgvector runtime, PgBouncer, Redis, MinIO, migrations, worker runtime, and container builds until infrastructure setup

**Partial setup gate:** dashboard, widget, backend, package checks, and size checks pass locally. Full stack exit gate remains pending until infrastructure setup.

## Phase 2: Identity and tenancy

- [ ] Tables: organizations, users, organization_members, invitations, auth_refresh_tokens, auth_tokens, audit_logs, support_access_grants
- [ ] Registration, login, password reset, TOTP MFA, lockout with backoff
- [ ] 10-minute access JWTs with key rotation; single-use hashed refresh tokens with reuse detection
- [ ] Owner and Admin roles and the permission matrix, enforced in code
- [ ] Invitations: single-use hashed token, 7-day expiry, email-bound
- [ ] `X-Organization-Id` handling with a membership check on every request
- [ ] Row-Level Security on every tenant table; `SET LOCAL app.org_id` per transaction
- [ ] Application database role without `BYPASSRLS`; a second narrow role for login and operator paths
- [ ] Composite foreign keys `(organization_id, id)` on all child tables
- [ ] Platform operator routes with time-limited tenant access grants
- [ ] Cross-tenant test suite in CI

**Exit gate:** isolation tests pass; zero cross-tenant reads; a query with no tenant set returns zero rows.

## Phase 3: Chatbots and knowledge bases

- [ ] Tables: chatbots, chatbot_versions, chatbot_knowledge_bases, knowledge_bases, website_sources, deployments, deployment_knowledge_bases, documents, document_versions, usage_limits, outbox
- [ ] Chatbot CRUD, draft configuration, publish creates an immutable version, rollback
- [ ] Knowledge base CRUD with `knowledge_version`
- [ ] Knowledge-base authorisation rule: chatbot set, narrowed by deployment, active only, error if empty
- [ ] Presigned upload URL, `complete` call, duplicate detection by file hash within a tenant
- [ ] Website-source CRUD, crawl/recrawl/status/discovered-page APIs, canonical URL uniqueness, and page-to-source linkage
- [ ] Default spend caps seeded for every new organisation and deployment
- [ ] Audit log entries for all admin actions

**Exit gate:** publish and rollback work; uploads land in MinIO; the authorisation rule has unit tests.

## Phase 4: Ingestion

- [ ] Taskiq worker with outbox relay; jobs keyed on `document_version_id`
- [ ] File validation: magic bytes, size, page count, encryption, corruption
- [ ] ClamAV scan and rejection of PDFs with active content
- [ ] Classifier: simple, complex, scanned (complex and scanned fail clearly until Phase 4b)
- [ ] pypdfium2 extraction in worker processes
- [ ] Firecrawl Local sidecar integration over loopback: pinned version, `FIRECRAWL_CLOUD=off`, sitemap-first bounded same-origin crawl, local HTML/Markdown extraction, manual recrawl
- [ ] SSRF protection after DNS resolution and redirects; robots.txt, HTTP/HTTPS-only URLs, no credentials/cookies, MIME/size/time/page/depth/concurrency/host-rate limits
- [ ] MinIO page snapshots, canonical URL and content-hash deduplication, changed/new page versions, and missing-page deactivation only after a successful crawl
- [ ] Structure-aware chunking: 400 to 800 tokens, 50 to 100 overlap, headings and page ranges kept
- [ ] Local embedding model on CPU; batched embedding; bulk insert with `is_active = false`
- [ ] Atomic activation transaction: swap active version, flip chunk flags, bump `knowledge_version`
- [ ] Retries (3, with backoff), per-tenant concurrency cap, memory and time limits
- [ ] Delete makes content inactive at once; physical purge runs later
- [ ] Embedding sets table and cutover process

**Exit gate:** replace and delete are atomic under test; a failed website crawl leaves the previous active content; a successful recrawl atomically activates changed pages and deactivates missing pages; a worker crash mid-job leaves no half-active document.

## Phase 4b: Heavy parsing (can slip)

- [ ] Separate worker image with Docling and OCR
- [ ] Fixtures for scanned pages, tables and multi-column layouts

**Exit gate:** fixtures ingest within size and time limits.

## Phase 5: RAG

- [ ] Query builder with conversation context and approved page or screen context
- [ ] Vector search with iterative HNSW scan and exact-search fallback below the chunk threshold
- [ ] Keyword search with GIN full-text index and `pg_trgm` for identifiers and error codes
- [ ] Reciprocal Rank Fusion, plus a tag-match list when `context_tags` exist
- [ ] Context builder that fits the context limit (history first, then chunks)
- [ ] Prompt with trusted instructions separated from retrieved content
- [ ] Numbered chunks, `[n]` markers mapped to real citations on the server
- [ ] Fallback and clarification behaviour
- [ ] Evaluation harness and labelled dataset (answerable, unanswerable, ambiguous, follow-up, identifiers, tables, injection)
- [ ] Filtered-search benchmark with one large tenant and many small ones

**Exit gate:** retrieval, groundedness, citation, fallback, injection, and tenant-isolation gates pass.

## Phase 6: Chat and streaming

- [ ] LLM adapter: OpenAI-compatible, timeouts, circuit breaker, health check
- [ ] Concurrency limiter with a short queue and a per-organisation share
- [ ] public_sessions, conversations, messages, message_citations, feedback, escalations
- [ ] SSE over POST with idempotency keys, heartbeats, cancellation, interrupted-message handling
- [ ] Spend caps enforced on every request, with alerts at 50%, 80% and 100%
- [ ] Rate limits in Redis; self-hosted proof-of-work challenge for suspicious traffic
- [ ] Playground with draft and published switch and retrieval inspection
- [ ] Run `llama-bench` and the load test; record real latency, tokens per second, and updated performance targets

**Exit gate:** a spend cap stops generation within one request in the load test; targets updated from measurements.

## Phase 7: Web widget

- [ ] Preact chat UI with theme tokens only; sanitised markdown; model images blocked; link allowlist
- [ ] Web SDK: `init`, `open`, `close`, `setContext`, `destroy`; lazy iframe; SPA navigation handling
- [ ] `postMessage` origin and schema validation
- [ ] Per-deployment `frame-ancestors` header on the iframe document
- [ ] Busy, retry and interrupted-message states in the UI
- [ ] Accessibility: keyboard, focus handling, `aria-live`, reduced motion
- [ ] `opencli browser` tests on desktop and mobile viewports

**Exit gate:** Lighthouse loss of 3 points or less and CLS under 0.01 on the test page; accessibility checks pass.

## Phase 8: Flutter SDK (deferred post-MVP)

- [ ] Extend the bridge protocol as JSON Schema; generate Dart types
- [ ] Flutter package: launcher, bottom sheet, WebView restricted to the widget origin
- [ ] Screen context passing, safe areas, keyboard handling, back navigation, theme mapping
- [ ] Contract tests against the schema; device tests on one Android and one iOS target

**Exit gate:** contract and device tests pass.

## Phase 9: Dashboard and analytics

- [ ] Overview, chatbots, knowledge bases, website sources, documents, deployments, conversations, team, settings
- [ ] Conversation list and detail with citations and escalation status
- [ ] Usage and cost, feedback, unanswered questions (from `outcome = 'fallback'`)
- [ ] Website source form, crawl status, discovered-page list, errors, and manual recrawl
- [ ] Audit log view; usage limit editor
- [ ] Light and dark mode; accessible colour contrast

**Exit gate:** acceptance criteria 1 to 10 demonstrated end to end.

## Phase 10: Hardening

- [ ] Full security suite: object-level authorisation, session tampering, enumeration, origin spoofing, malicious PDFs, crawler SSRF/DNS rebinding/redirects/robots/oversized responses, injection, rate-limit bypass, cache isolation
- [ ] Load tests: sessions, streams, uploads, crawler saturation, per-tenant fairness, worker saturation, pool exhaustion
- [ ] `EXPLAIN ANALYZE` on all hot queries; index review
- [ ] Backups, restore drill, retention worker, deletion requests
- [ ] Deployment guide and recovery notes
- [ ] Prometheus, Grafana and Loki dashboards and alerts

**Exit gate:** every numeric gate and acceptance criterion 11 pass.

## Cut order if the schedule slips

1. Phase 4b (Docling and OCR)
2. Deployment-level knowledge-base narrowing in the UI
3. Strict-context mode
4. Chatbot rollback UI
5. Optional crawler depth controls and per-page selection

## LLM swap checklist (when server access arrives)

1. Load the new model on the server and confirm the OpenAI-compatible API answers.
2. Set `LLM_BASE_URL`, `LLM_MODEL`, context limit and concurrency limit.
3. Raise `RETRIEVED_CHUNKS_MAX` only after the evaluation set passes at the current value.
4. Run the evaluation set and compare with the previous model's stored results.
5. Run the load test at the new concurrency limit; record time to first token and tokens per second.
6. Record the measured performance targets.
7. Switch a test chatbot first; keep the old model for one week.

## Main risks

| Risk | Mitigation |
| --- | --- |
| Local model is slow or low quality on 6 GB | Small chunk count, short context, concurrency cap, clear busy state; swap when the server arrives |
| Self-built auth has flaws | Maintained libraries only, security review before Phase 3, auth tests in CI |
| Filtered vector search loses recall | Iterative scans, exact fallback, skewed-tenant benchmark as a Phase 5 gate |
| Widget grows past its budget | CI size check on every change |
| Scope is large for the MVP | Respect the cut order; never cut isolation, spend caps or citation validation |
| Laptop throttles under load | Treat laptop numbers as a floor; re-measure on the server |

## First week

1. Create the repo and Compose stack (Phase 1).
2. Get CI and size checks running.
3. Confirm the laptop GPU and RAM, install Ollama, and measure speed on a 4B Q4 model (`llama-bench` from llama.cpp, or Ollama's `--verbose` timings) to get a real baseline.
4. Start the Phase 2 schema and the cross-tenant test suite together.
