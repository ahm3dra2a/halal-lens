# Halal Lens release roadmap

This is a proposed 10–14 week path to a limited production launch. It assumes one initial launch market and access to qualified halal reviewers. Without those, the schedule extends; the app must remain an explicitly experimental label reader.

## Phase 0: scope and baseline (weeks 1–2)

- Pick the first country/market, language set, target certifiers, and the religious authority or standards the product will represent.
- Recruit at least two qualified reviewers and agree on how disagreements are represented. Halal status is not a universal binary across all authorities.
- Freeze public-facing claims. Keep the current starter list marked unreviewed and the result language at `Likely halal`, `Needs review`, `Unverified`, or `Avoid`.
- Create a versioned gold set of real package labels with product variant, market, image, human-transcribed ingredients, visible mark, expiry, adjudicated evidence, and reviewer notes.
- Establish baseline field-level OCR, ingredient-match precision/recall, abstention rate, and critical false-safe rate before tuning.

**Exit gate:** signed scope, documented annotation policy, independent reviewers assigned, and a reproducible baseline evaluation set.

## Phase 1: reviewed ingredient evidence (weeks 2–5)

- Review every existing entry with qualified reviewers; remove unsupported rules and mark disputed interpretations as disputed instead of forcing a single status.
- Add source and decision provenance to every entry: source title and URL, quoted/traceable evidence, jurisdiction or standard, reviewer, review date, rationale, confidence, and next review date.
- Separate ingredient identity from source questions: for example, distinguish generic gelatin from verified fish, plant, or halal-slaughtered sources.
- Add missing high-impact categories only when supported by primary evidence: processing aids, enzymes, carriers/solvents, flavorings, emulsifiers, animal-derived vitamins, and multilingual aliases/transliterations.
- Version the dataset, validate required metadata in CI, and retain an audit trail for status changes.

**Exit gate:** no entry can be marked reviewed without complete provenance; disputed items produce `Needs review`; qualified reviewers sign off the initial market-specific dataset.

## Phase 2: certification evidence (weeks 4–7)

- Build a certifier directory by market from primary certifier sources. Confirm each registry's current URL, terms, coverage, and whether machine access is permitted; do not scrape or infer permission.
- Verify exact product/variant, manufacturer/site, certificate scope, issuer, market, and validity dates. A logo detected in a photo is only a visual signal, never proof of current certification.
- Add a manual verification path when a certifier has no reliable searchable registry. Store the source, retrieval time, and reviewer for each check.
- Add a refresh and expiry policy so stale certificate evidence becomes `Unverified` rather than silently remaining valid.

Potential primary-source starting points to validate during this phase: [IFANCA](https://ifanca.org/), [HMC](https://halalhmc.org/), [JAKIM's halal portal](https://www.halal.gov.my/), and [SANHA](https://sanha.org.za/). These links are leads, not evidence that any specific product is certified.

**Exit gate:** a documented, auditable verification path for every certifier supported at launch, including a safe manual fallback.

## Phase 3: classification and label quality (weeks 6–9)

- Measure the image reader separately from the rule engine. Preserve OCR uncertainty, ingredient ordering, qualifiers, nested ingredients, and the original label text for reviewer comparison.
- Add retake guidance and a manual correction/review step for low-confidence or consequential fields. Never turn unreadable text into an empty-but-clean ingredient list.
- Add a product-specific result path using barcode/GTIN plus market and package version; do not classify by brand name alone. Products and recipes vary by country and over time.
- Test adversarial and common labels, including potato chips with simple potato/oil/salt lists, flavored products, E120, E441, E471, mixed certifier signals, Arabic/Urdu, glare, small print, and old packaging.
- Keep exact matching high-precision. Fuzzy/AI matches must not independently assert `haram` or `Likely halal`; unresolved consequential matches abstain.

**Exit gate:** on a held-out, reviewer-adjudicated set, no critical explicit-haram case is returned as `Likely halal`; matching and OCR meet thresholds agreed in Phase 0; all uncertainty routes are exercised in automated tests.

## Phase 4: privacy, security, and operations (weeks 8–11)

- Publish what image/text is sent to Groq or Gemini, retention behavior, regional processing, and deletion policy. Collect only what is needed and make image retention opt-in.
- Keep API keys server-side, move production secrets to the deployment secret manager, add key rotation, and never log secrets or raw label photos by default.
- Add provider timeouts, rate-limit handling, retry/backoff, cost limits, provider health metrics, and a tested fallback that never upgrades confidence when a provider fails.
- Add structured audit events for dataset version, model/provider, evidence IDs, verdict, and abstention reason without sensitive image contents.
- Complete dependency/security review, accessibility review, backup/restore test, incident response runbook, and rollback plan.

**Exit gate:** privacy notice and retention controls approved; secrets and rate limits tested; monitoring, rollback, and incident ownership assigned.

## Phase 5: limited pilot and launch decision (weeks 12–14)

- Pilot in one market with a small invited cohort. Show evidence and uncertainty, collect corrections with consent, and route disagreements to reviewers.
- Review false positives and false negatives weekly. Pause the pilot if any critical false-safe pattern, stale certification result, or systematic OCR failure appears.
- Re-run the gold set after every model, prompt, rule, or reference-data change. Keep model outputs and rule decisions versioned for reproducibility.
- Launch only after reviewer sign-off, held-out acceptance gates, privacy/security gates, support ownership, and a public issue/correction path are all met.

**Exit gate:** written launch approval from product, engineering, privacy/security, and the qualified halal review owners. Otherwise remain in pilot or revert to label-reading-only mode.

## Data to add before production

1. A reviewed ingredient taxonomy with aliases, E-numbers, source-dependent conditions, jurisdiction/standard, primary citations, reviewer identity, version, confidence, and review date.
2. A product and certification evidence store keyed by GTIN, product variant, manufacturer/site, market, certifier, certificate scope/number, validity interval, evidence URL, and last-checked timestamp.
3. A disagreement model for differing certifier/scholar positions; do not flatten differences into one universal `halal` or `haram` label.
4. A labeled evaluation corpus with original images, transcribed text, confidence/quality labels, adjudication notes, package-market identity, and a clear license/consent record.
5. A correction and audit workflow that can retract stale evidence, explain why a result changed, and ship reviewed updates without losing history.
6. Separate food-safety and dietary attributes (expiry, allergens, vegan/vegetarian) from halal reasoning so that one is not presented as evidence for another.

## Release principle

The product succeeds by being trustworthy about what it cannot establish. An accurate `Unverified` result is preferable to a confident but unsupported answer. The current repository is a useful prototype, not a production-ready or religiously certified service.
