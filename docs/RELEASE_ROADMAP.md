# Halal Lens production release plan

**Readiness decision: not production-ready.** This repository is a working prototype with useful fail-closed behavior, provider selection, image sanitation, CI tests, and a review-gated product evidence store. It does not yet have qualified, sourced halal rules, live certificate authentication, measured real-world classification accuracy, or a verified durable production database. Do not market the current result as a halal certification or authoritative religious ruling.

The schedule below is a realistic **14–22 week estimate for one launch market**, assuming qualified reviewers and a product owner are available. It is not a commitment: data access, authority review, and false-safe evaluation are the critical path. “All regions” is a later program of market-by-market launches, not one global toggle.

## Current flaws and risks

| Priority | Current gap | User/product risk | Required closure |
|---|---|---|---|
| P0 | `data/halal_knowledge.json` is explicitly unreviewed and has no per-entry citations, jurisdiction, or reviewer sign-off. Some entries express source-dependent or disputed issues as a single status. | A correct label read can still produce an unsupported halal/haram implication. | Qualified review, primary citations, jurisdictional interpretation, disagreement representation, and a versioned release dataset. |
| P0 | `TRUSTED_CERTS` and OCR decide whether a known logo name appears. There is no check of the actual product, certificate number/scope, manufacturer site, market, or current validity. | A printed, copied, expired, or irrelevant logo can support `Likely halal`. | Verify exact product/certificate through an official registry or a documented manual process. Until then, do not treat logo detection as product certification. |
| P0 | The country selector only keys product records. Ingredient rules and accepted certifiers are not region-specific. | The UI suggests worldwide support that the classifier does not provide. | Launch one defined market first; require local authority approval and source coverage before enabling each additional market. |
| P0 | There is no adjudicated real-label benchmark. Current tests primarily exercise synthetic/demo inputs and mocked providers. OCR returns no per-field confidence or correction flow. | False-safe rate, OCR failure rate, and actual Lay's/variant behavior are unknown. | Build a licensed, reviewer-adjudicated, held-out corpus; measure OCR and classification separately; abstain on consequential uncertainty. |
| P1 | The Chroma collection rebuild check compares only document count. Same-count edits to aliases or names can leave persisted vectors stale. | RAG can retrieve old candidates after knowledge-base updates. | Store a dataset/embedder content hash and rebuild or migrate the index when it changes. Add a same-count-change regression test. |
| P1 | The product store creates tables with `create_all`, but has no migrations, health/readiness check, backup/restore process, review queue, or deletion/retention tooling. Local `.env` currently has no `PRODUCT_DATABASE_URL`. | Supabase is not verified as connected; schema changes and evidence recovery are uncontrolled. | Provision managed PostgreSQL, add migrations, connection health checks, backups/restore tests, retention/deletion policy, and operational ownership. |
| P1 | Anyone with a barcode/market can submit pending evidence to configured PostgreSQL. There is no authentication, rate limiting, abuse control, or moderator UI; approvals happen through a maintainer import script. | Spam, database growth, and unreviewed data-management burden. | Keep submissions off until abuse controls and a protected review workflow exist; never promote submissions automatically into RAG. |
| P1 | Product lookup is not an automatic manufacturer/certifier website integration. It reads only manually imported records; the database does not currently hold certificate scope/status evidence. | Users may expect an entered barcode to search official records when it cannot. | Define source-specific integrations/permissions and evidence schemas. Clearly show “no verified record” when no exact result exists. |
| P1 | Groq/Gemini calls send image content to the selected provider. There is no complete production privacy/retention notice, model-change evaluation, per-user cost limit, or cross-provider fallback. | Privacy, cost, rate-limit, and model-regression exposure. | Approve disclosure/retention, set quotas and timeouts, record model versions, monitor failures, and rerun the gold set on changes. |
| P2 | `requirements.txt` uses open-ended minimum versions; CI currently runs one Python version and tests only. | Dependency/API drift can break deployment or introduce vulnerable packages. | Pin or lock a tested dependency set, define supported Python/Streamlit versions, and add security/dependency checks. |
| P2 | The remote Dev Container starts Streamlit with CORS and XSRF protections disabled. | Risky defaults if that server is exposed or reused outside its intended Codespaces context. | Remove those overrides and verify the normal protected configuration. |
| P2 | Camera capture depends on browser permission and can produce an image above the 1 MB limit. | Capture may be rejected on some devices; users need clear retake/compression guidance. | Test representative phones/browsers and resize client-side or provide explicit quality/size guidance without weakening server checks. |

## Release phases

### Phase 0: scope, governance, and freeze (weeks 1–2)

- Choose the first country, supported languages, target certifier(s), religious authority/standard, and exact meaning of every verdict.
- Recruit two qualified independent reviewers and an adjudicator. Define how disagreements, unknown sources, and updates are handled.
- Keep production promotion disabled. Show a clearly experimental label-reader experience until later gates pass.
- Establish privacy ownership, product owner, engineering owner, halal-data owner, support contact, and incident decision-maker.

**Exit gate:** signed market/authority scope, review policy, privacy data-flow map, and written verdict definitions. If no authority/reviewer is available, remain a label-reading tool and do not give halal-status conclusions.

### Phase 1: evidence model and reviewed knowledge base (weeks 2–6)

- Redesign each ingredient record to include identity/aliases, source-dependent conditions, status by named standard/jurisdiction, primary source title/URL, traceable rationale, reviewer(s), review date, version, confidence/limitations, and review expiry.
- Separate chemical/additive identity from halal interpretation. WHO JECFA and Codex GSFA can support identity, specifications, or permitted-use research; they do **not** certify an ingredient halal. Halal conclusions must cite the relevant competent authority/certifier and reviewer rationale.
- Review every current entry; remove unsupported aliases/rules and represent disagreements explicitly rather than flattening them into one universal status.
- Add CI validation that rejects a production dataset missing required provenance or containing an unreviewed entry marked production-eligible.
- Keep source and dataset versions attached to every result so a changed outcome can be explained and reproduced.

**Exit gate:** reviewers sign off the complete first-market dataset; every production-eligible entry has complete provenance; disputed/unknown cases abstain or show `Needs review`.

### Phase 2: classifier and OCR evidence qualification (weeks 4–9)

- Build a consented/licensed gold set of real package photos with exact GTIN, market, package/version/date, human transcription, certifier evidence, field-level OCR labels, and adjudicated decision/rationale. Keep training/tuning and held-out evaluation sets separate.
- Score vision extraction separately from ingredient identity matching and halal rules. Add per-field confidence, user correction/retake for consequential fields, ingredient ordering/qualifiers, nested ingredients, and explicit source uncertainty.
- Freeze a high-risk challenge set: plain and flavored potato chips (including multiple Lay's country variants), E120, E441, E471, gelatin sources, enzymes, flavor carriers, explicit haram ingredients, misleading logos, unreadable labels, and Arabic/Urdu.
- Add an evaluation report to CI for every model, prompt, knowledge, and rule change. Define numeric acceptance thresholds with reviewers before tuning; publish measured false-positive, false-negative, abstention, and OCR metrics, not just aggregate accuracy.
- Preserve the conservative distinction between `Unverified` and `Needs review`. A missing logo alone is not ingredient evidence; a detected logo alone is not certification evidence.

**Exit gate:** reviewers approve the held-out results; no high-risk challenge item is incorrectly returned as `Likely halal`; uncertainty and unreadability reliably abstain; no model or data update ships without regression results.

### Phase 3: official product/certificate evidence by market (weeks 6–11)

- For the first market, map official certifier registries and manufacturer product sources. Confirm access terms, scope, coverage, rate limits, and whether an API exists; do not scrape without permission.
- A manufacturer ingredient list can verify label/product facts, not halal status. A certifier source must establish the exact company/site/product scope, certificate ID, market, effective/expiry dates, and current status.
- Match product by GTIN plus market and package/version. Handle reformulations and stale/missing records by returning `Unverified`, not reusing an approximate brand match.
- Add source URL, retrieval time, record version, and validity period to every lookup result. Provide an auditable manual-review path where no permitted reliable API exists.
- Treat each new country as a separate readiness gate with local reviewer sign-off. Do not claim global coverage because a country appears in the selector.

**Exit gate:** exact-match verification works for each advertised certifier/market; source freshness and outage behavior are tested; the UI names the source and its verification timestamp.

### Phase 4: production data platform and security (weeks 8–13)

- Provision Supabase PostgreSQL with least-privilege credentials, SSL, migrations, backups, restore test, monitoring, and documented retention/deletion. Verify the Cloud secret with a startup/readiness check that never prints credentials.
- Add schema migrations instead of relying on `create_all`; make database outages degrade to `Unverified`/disabled product lookup without crashing the scan.
- Before enabling user evidence submissions, add authentication or abuse controls, rate limits, queue moderation, reviewer audit trail, data deletion, and a way to reject/report content. Keep contributed data out of RAG until a qualified approval step.
- Test image upload/camera paths, 1 MB limit, decoder/resource limits, provider timeouts, quota exhaustion, errors, secret rotation, and no-sensitive-data logging.
- Publish provider data handling, image retention/deletion, consent, privacy notice, support, and correction/appeal paths. Complete dependency scanning and fix the Dev Container CORS/XSRF overrides.

**Exit gate:** verified durable database connection and restore; migrations pass from empty and previous schema; submissions are protected; privacy/security owners sign off; provider outages never increase confidence.

### Phase 5: internal release and limited pilot (weeks 12–18)

- Run a staff-only release against the frozen evaluation set and real camera/browser/device matrix.
- Pilot with a small invited group in the single approved market. Log evidence IDs, rule/model/dataset versions, status, and abstention reason without retaining raw photos unless separately consented.
- Review every reported false-safe and disputed case. Pause the pilot for any critical false-safe pattern, expired/incorrect certificate, systematic OCR issue, data leak, or unresolved source mismatch.
- Measure real-world correction rate, abstention rate, provider cost/latency/error rate, product-record match rate, and support burden. Do not optimize the UI by suppressing uncertainty.

**Exit gate:** written approval from engineering, product, privacy/security, and the qualified halal review owners; runbook, rollback, support, and data-correction owner are active.

### Phase 6: public launch and regional expansion (weeks 18–22+)

- Launch only for the market, language, certifiers, and product categories that passed the earlier gates. Make exclusions visible.
- Roll out gradually with a kill switch for a provider, dataset version, certifier integration, or verdict class.
- Expand one market at a time: local review, source mapping, translated ingredient aliases, local gold set, performance gate, then explicit product coverage claim.

**Exit gate:** launch metrics stay within pre-agreed thresholds for the full pilot window; no unresolved critical incident; each new market has its own reviewer and evidence sign-off.

## First implementation backlog

1. **P0, halal-data owners:** select the first market and authority; stop describing the existing starter list as trusted/production data.
2. **P0, data/engineering:** add per-entry provenance and review status validation; create a frozen benchmark and reviewer workflow.
3. **P0, classifier:** prevent OCR logo-name presence from satisfying a product-level certification requirement; until registry evidence exists, keep results unverified or explicitly provisional.
4. **P0, ML/engineering:** add OCR confidence/correction and versioned regression evaluation, especially for product variants and high-risk ingredients.
5. **P1, platform:** provision Supabase, verify connectivity, add migrations, health check, safe DB-outage behavior, backups, and deletion/retention.
6. **P1, product/security:** protect or disable public submissions until authenticated moderation, rate limiting, and consent/retention controls are implemented.
7. **P1, RAG:** hash/version indexed content and rebuild Chroma when source data changes even if the document count is unchanged.
8. **P2, release engineering:** lock dependencies, broaden CI, add dependency/security scanning, and remove unsafe Dev Container flags.

## Production go/no-go checklist

- [ ] One launch market and governing authority are named; qualified reviewers have signed the policy and dataset.
- [ ] Every production rule is sourced, reviewed, versioned, and jurisdiction-scoped; no unreviewed starter entry can produce a production-safe result.
- [ ] Held-out OCR/classifier evaluation and high-risk challenge results meet reviewer-approved thresholds.
- [ ] A logo is not mistaken for an authenticated current certificate; exact product/market/scope and source freshness are checked or the result abstains.
- [ ] Supabase is verified, migrations and restore are tested, access is least-privilege, and DB outages fail safely.
- [ ] Public submissions are protected, moderated, deletable, and cannot train or change RAG without review.
- [ ] Privacy, provider data handling, image retention, support/appeals, incident response, monitoring, and rollback are ready.
- [ ] CI evaluates unit, UI, knowledge-schema, and frozen benchmark tests for the supported Python/Streamlit versions.
- [ ] Product claims and coverage statements match the markets and evidence sources actually supported.

**No-go today:** the knowledge base is unreviewed, certificate marks are not authenticated, no real-label benchmark exists, the region selector is not region-specific policy, and no Supabase connection is configured in the local environment. A production launch should wait for the P0 gates above.
