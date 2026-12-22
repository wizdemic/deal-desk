# Dealdesk: MVP Specification

> Internal tool for business brokers on an online-business marketplace. It helps them spend their time on the buyers and deals most likely to close.
> Status: Draft v3 · Owner: Nigel · Updated: 2026-12-20 · No fixed timebox: built in slices, each change reviewed
> v2 change: **rules first, LLM optional.** The MVP runs without an LLM; an LLM extractor is an optional upgrade, kept only where an evaluation shows it earns its place (see §8 and ADR-001).
> v3 change: **campaign tracker and weekly round-up first, as a working slice with a React frontend.** Buyer qualification (F3), file imports and login move to later slices. No fixed timebox (see §10 and ADR-002).

---

## 1. Context and problem

Brokers on a marketplace for buying and selling online businesses each manage **18–20 live deals** at a time, sized **100K–500K**. The deals span e-commerce, SaaS, content sites and service agencies. The firm earns listing fees plus success fees at close, so **shorter sales cycles mean faster revenue**. Buyer prospecting is most of a broker's work.

The existing internal tool, "Advisor AI", automated the wrong things:

| Feature | Expected | What happened |
|---|---|---|
| Auto-messages to every NDA signer | Faster replies, more engagement | Buyers called it spam; more email notifications; trust fell; buyers moved off-platform (more work for brokers) |
| P&L Builder from bank statements | Financials ready faster | Buyers refused unverified numbers; brokers spent *more* time chasing financials |
| IM generator | Less time on decks | Not a bottleneck |

**Lesson:** in a trust-based sale, tools that speak *for* the broker hurt the deal. Tools that help the broker *decide* help it. AI added without first proving its value made things worse.

**Key observation:** high-quality buyers start the conversation themselves (they ask questions or request a call). The broker's job is to spot those buyers quickly, answer them quickly and well, and fix seller-side blockers before buyers lose interest.

## 2. Product principles (non-negotiable)

1. **Drafts, never sends.** Dealdesk never contacts buyers or sellers. It drafts; the broker sends from their own channel.
2. **Evidence over assertion.** Every score, tier, fact or suggestion links to the event, message or matched text it came from. No unexplained numbers.
3. **Claimed ≠ verified.** Automatically extracted facts start as *claimed*. Only a broker can mark them *verified*.
4. **Deterministic first; AI earns its place.** The core product runs on parsing, rules and templates. An LLM is added only for an input type where an evaluation shows a clear gain over rules.
5. **Fewer, better alerts.** Every next-step suggestion has to earn its place. Accept and dismiss rates are tracked as a quality signal.
6. **Nothing is lost.** Raw imports are always kept. Unparseable or uncertain items go to a review queue and are never guessed.

## 3. Users

- **Primary: broker.** Owns a portfolio of deals and does buyer prospecting. Several brokers share one firm-wide buyer pool.
- **Demo viewer** (portfolio audience): read-only access to a demo workspace.
- Out of scope: sellers, buyers and managers as logged-in users.

## 4. Goals and success metrics

| # | PRD goal | Metric | How it's captured | Target |
|---|---|---|---|---|
| S1 | Broker confidence in the next best step | Mean per-deal weekly pulse (1–5): "I know the next best step for this deal" | In-app pulse on each deal card in the weekly digest | Beats the baseline recorded at simulation start (old-workflow recollection); upward trend over 6–8 simulated weeks |
| S2 | Less switching between platforms, more prospecting | (a) Task time on 4 scripted benchmark tasks, old workflow vs Dealdesk; (b) prospecting touches logged per simulated week; (c) median time to log one off-platform touch | Manual timing sheet (`/docs/benchmarks.md`) plus counts from the event log | ≥40% lower median task time; touches/week does not fall; logging a touch takes ≤10 s |
| Guardrail | No return to spam | Outbound touches per buyer per week, firm-wide | Calculated from the event log | No buyer gets >2 firm touches/week without a warning shown |
| Quality | Next steps are useful | Accept rate of suggested next steps; dismissal reasons | NextStep status log | ≥50% accepted; dismissal reasons inform rule tuning |
| Quality | Extraction is accurate | Field-level precision/recall per extractor, per input type | Evaluation harness on the golden scenarios (§9) | Rule extractor: precision ≥0.9 on emails and chats. Recall is reported, with no target |

**Benchmark tasks (S2a):**
1. "Which buyers am I keeping waiting right now, across all deals?"
2. "Is buyer X worth a call for Deal Y, and why?"
3. "Did last week's listing headline change improve buyer-initiated contacts?"
4. "Deal Z just went under LOI. Which of its buyers fit my other live deals?"

The "old workflow" baseline uses a mock spreadsheet + CRM-notes export built from the same seed data.

## 5. Scope

### Delivery slices (v3)
The MVP is built as working slices, in this order. Each slice works end to end in the browser.

**Slice 1: campaign tracker + weekly round-up (first working version)**
- **F0 (part):** simulated clock, seed generator (writes events directly), quick-log (a short form since 2026-12-22; shorthand retired), due-diligence checklists, draft templates, and a broker switcher in place of login
- **F1: Campaign and copy tracker**, in full
- **F2: Weekly round-up and next steps**, with rules R1, R3, R5, R7 and R8 (see "F2 before F3 exists")
- **M (part):** confidence pulse in the digest, manual benchmark sheet
- **Frontend:** React + Vite + TypeScript (§8)

**Slice 2: buyer qualification + imports**
- **F3: Buyer qualification**, and with it rules R2, R4 and R6 (re-routing)
- **F0.4–F0.7:** file import, rule extractor, review queue, duplicate-buyer suggestions
- **M:** golden scenarios and the extraction evaluation harness (ADR-001)

**Slice 3: login and demo**
- **F0.1:** email and password login; demo mode and deployment (§8)

### Stretch (in priority order)
1. **LLM extractor** (local, via Ollama) behind the same `Extractor` interface, compared with the rule extractor on the golden set. Enabled per input type only if the evaluation passes the bar in ADR-001
2. Pass-reason classifier (TF-IDF + logistic regression) to replace keyword scoring
3. Calibration report (does tier A actually convert better?)
4. Full product-analytics instrumentation; multi-touch attribution; a "relationship owner" mode for buyers that more than one broker contacts

### Out of scope
- IM / deck generation and P&L generation (deliberately excluded; see §1)
- LLM-written outbound messages (drafts are templates the broker edits)
- Seller-facing portal; buyer-facing anything
- Mobile app (desktop web only)
- Sending messages of any kind
- **Live third-party integrations** (CRM, email, chat apps, video calls). *Decided (Q1):* the MVP uses file imports + quick-log only, behind an `Importer` interface so real connectors could be added later. See §5.1 for what this costs.

### 5.1 Known limitations from file-only import
| Limitation | Impact | Mitigation |
|---|---|---|
| Exporting/uploading is itself a platform switch | Biases S2 (switching time) in Dealdesk's favour if ignored | Benchmark timings **include** export + upload time; stated in the write-up |
| Data only as fresh as the last import | R1 ("buyers waiting on you") can be stale in real use; main real-world adoption risk | No effect in the simulation (sim clock); named as the first v2 priority |
| Sync edge cases not exercised (auth, rate limits, paging, edits/deletes, missed webhooks) | Prototype doesn't prove integration robustness | One-page integration design note: `docs/integrations.md` |
| Personal chat apps have no API for personal accounts | Can't be integrated even later | Structured capture (the log form + chat export) is the **long-term** design for this channel, not a stopgap |

**Integration-ready now (cheap):** every `Message` and `Event` stores `source_system` + `external_id` (email Message-ID, chat line hash, transcript cue id, CSV row key) with a unique index on `(source_system, external_id)`. Duplicate checks work per message, not just per file, so a future API sync is idempotent and won't create duplicates of imported data.

**Effort to add later, per channel:** email: medium (OAuth + incremental sync; production needs a provider security review) · video-call transcripts: medium (usually paid plans + webhooks) · CRM: medium (field mapping) · marketplace platform: low–medium (firm's own system) · personal chat apps: not feasible.

---

## 6. Feature specs

### F0. Foundation

#### F0.1 Workspace and auth
- Email and password login (bcrypt-hashed, session cookie). One role: `broker`.
- Dev-only **"Act as broker"** switcher in the header, to simulate colleagues. Disabled when `DEMO_MODE=true`.
- **Visibility: everything is shared firm-wide.** Every broker sees every buyer, transcript, note and event. Each record shows its author (`logged by Alex, sim-week 3`).
  - *Privacy note:* acceptable because all data is synthetic. A real deployment would need a data-retention policy and access audit under PDPA (see Q3).

#### F0.2 Simulated clock
- The seed data is a **timeline of events** with `occurred_at` set over an 8-week simulation.
- Admin control: **"Advance to week N"** releases the events with `occurred_at ≤ end of week N`, runs the rules, and generates that week's digest.
- Every timestamp in the app uses **sim time** (`now()` is injected, never `datetime.now()`).
- You can't go back in time. To reset, re-seed.
- Events entered by hand or imported are stamped with the current sim time unless the broker sets a past time.

#### F0.3 Logging form (quick-log)
A **Log** dialog opened from anywhere with `L` (or the header's Log button). It's a short form, nothing to learn: brokers found the shorthand below unintuitive (decided 2026-12-22, after trying a shorthand-free text composer and this form side by side).

| Field | Notes |
|---|---|
| Buyer | Search by name or company; the last option, "+ New buyer", creates one from what was typed (picking it is the confirmation). Refused if a buyer by that name exists |
| Deal | Searchable; the broker's own deals first |
| What happened | Note · Call · Message · Meeting · Question · NDA signed · Offer · Pass |
| Direction | Call, message, meeting only: to / from buyer, starting at "to buyer". Others are the buyer's doing (inbound) |
| About | Questions only: the diligence topic |
| Amount | Offers only: `250k`, `1.2m` or `250000` |
| Reason | Passes only: the pass reason |
| Channel, campaign | Folded away. Channel defaults to `phone` for calls, `platform` otherwise; the campaign links a self-reported touch (F1) |
| Note | Free text. Enter saves, Shift+Enter is a new line |

- Rules (the server checks all of them, `POST /api/log`): a buyer or a deal, or both; NDA, offer and pass need both; a note needs text and has no direction or channel; a type's own field (topic, amount, reason) is required for it and refused on any other type.
- Saved at the current sim time as the acting broker, with the form's version in the event payload.

**Retired from the UI: shorthand.** The parser and `POST /api/quicklog` stay in the backend for now (removed in a later cleanup); they share the form's defaults. For reference:

```
@daniel #acme-saas call in q:churn
@priya #petco pass:valuation "too pricey at 4x"
@sam #widgetco msg out via:whatsapp
```

#### F0.4 File import + rule-based extraction
- Supported: `.eml` / mbox email threads, chat export `.txt`, `.vtt` / `.txt` call transcripts, CSV (buyers, NDA list, listing-view counts, blast recipients).
- On upload the broker picks the **deal** (required, one dropdown). The importer can suggest one from a deal slug/alias found in the subject or body.
- Pipeline:
  1. Upload → store a `SourceDocument` (raw bytes, SHA-256 hash, type, uploader).
  2. **Deduplicate by hash.** Re-uploading the same file is a no-op and links to the existing doc.
  3. **Parse into `Message(sender, sent_at, text, line_ref, source_system, external_id)`** with deterministic parsers. Messages whose `(source_system, external_id)` already exists are skipped (per-message dedupe across overlapping exports):
     - Email: Python's `email` module (`From`, `To`, `Date`, `Subject`); strip quoted replies (`>` lines, "On … wrote:" blocks).
     - Chat export: one line regex `^\[?(date),? (time)\]? ?-? ?(name): (text)$`; lines that don't match continue the previous message.
     - Transcript: `webvtt-py` for cues; speaker from `<v Name>` tags or a `Name:` prefix.
     - CSV: column mapping screen (remembered per file layout).
  4. **Match senders to buyers/brokers** through `BuyerIdentity` (email, phone, chat name). Unmatched → review queue.
  5. **Run the `Extractor`** over the messages → `ProposedItem`s, each with its **matched text** and `line_ref`.
  6. Show the import result screen: proposed events and facts, grouped, accepted in bulk with one click. Items that are ambiguous or failed a check go to the **Review queue**.
- Small files are processed within the request. Imports over ~2 MB, or LLM runs (stretch), go through the job queue (§8).

#### F0.5 Rule extractor (default `Extractor`)
Plain functions run on each message. Every match records the exact text that triggered it.

| Detector | Logic | Output |
|---|---|---|
| Direction and response time | Sender is broker or buyer; timestamps | `inbound`/`outbound` events, reply latency |
| Buyer-initiated thread | First message in a thread for that deal is from the buyer (definition in F1) | `buyer_initiated` flag |
| Diligence question | Buyer message containing `?` + topic keyword list (`churn`, `mrr`, `cac`, `ltv`, `inventory`, `supplier`, `refund`, `traffic`, `seo`, `owner hours`, `staff`, `margin`, `ad spend`, …) | `diligence_question(topic)` |
| Meeting request | Phrases ("jump on a call", "hop on zoom", "meet the founder", "schedule") + `dateparser` for dates | `call_requested(date?)` |
| Offer / LOI | `offer`, `LOI`, `letter of intent` near a money amount | `offer(amount)` |
| Pass | Pass phrases ("we'll pass", "not for us", "going to step back") → reason by **keyword scoring** against the pass-reason taxonomy | `pass(reason, score)`; no keyword hit → `other` + review |
| Funds | Money regex (`$400k`, `400,000`, `0.4M`) **and** number words ("four hundred grand", via a word-to-number helper) within a context window of fund words (`cash`, `liquid`, `set aside`, `proof of funds`, `loan`, `investor`, `fund`) | `fact(funds, amount, financing_type)`, status *claimed* |
| Past acquisitions | Phrases ("I've bought", "acquired", "my portfolio", "previous acquisition") | `fact(past_acquisition)` claimed, needs review |
| Broker owes buyer | Broker message with commitment phrases ("I'll send", "will get you", "let me check") | `open_ask_on_broker` (feeds R1) |

- Detectors live in `extract/rules/` and are **versioned** (`rules_extractor.v1`). The extractor version is stored with every proposed item.
- Expect **high precision, uneven recall**: good on emails and chat, weaker on spoken transcripts. Missed signals are caught by the broker through quick-log. This recall gap is what the optional LLM extractor will be judged against (§8, ADR-001).

#### F0.6 Review queue
- Lists: unmatched senders, unparseable lines/files, pass messages with no reason match, past-acquisition claims, conflicting facts, possible duplicate buyers, and (stretch) LLM items that fail validation or the quote check.
- Actions per item: accept, edit + accept, reject, re-run with a newer extractor version.
- The badge count appears in the nav. Items never expire.

#### F0.7 Duplicate-buyer suggestions (entity resolution)
- Each buyer has several `BuyerIdentity` rows (platform account, emails, phones, chat handles, names).
- Candidate matching: exact email/phone match → **high-confidence suggestion**; normalised name trigram similarity (`pg_trgm`) ≥ threshold plus a shared deal or company → **medium**.
- **No automatic merges.** Merges are suggested only and a broker confirms. Merging moves identities, events and facts; the merge is logged and can be undone (unmerge restores from the merge record).

#### F0.8 Due-diligence checklists (seller side)
- Each deal gets a checklist from a **template for its business model**. Examples:
  - *E-commerce:* accountant-prepared P&L (24 mo), inventory report, supplier list + terms, platform/payment payouts, ad-account access, returns rate
  - *SaaS:* accountant-prepared P&L, MRR/churn/cohort export, payment-processor access, tech-stack + hosting list, customer concentration
  - *Content:* analytics access (24 mo), traffic sources split, revenue by affiliate/ad network, content production cost
  - *Agency:* client list + contract terms, client concentration, staff/contractor list, owner hours
- Item states: `not_requested → requested → received → verified`, with dates.
- An item that is `requested` with no `received` after N days is a **seller blocker** (feeds F2 and R3). Seller blockers can also be logged by hand on the deal page.
- A requested item or a blocker can name the **buyers waiting on it** (several per item). The round-up shows them next to the item, and next to each waiting buyer. Drafts to the seller count the buyers but never name them.
- Why it matters: this turns the PRD's "brokers chase financials" problem into a visible, trackable list instead of a hidden one.

#### F0.9 Draft templates
- Each rule that suggests outreach (R1, R2, R3, R4, R6) has a **Jinja template** with slots filled from the evidence (buyer name, deal, question topic, outstanding item, etc.).
- The firm's template gives the **suggested draft**. "My voice": the broker edits the message itself where it's shown, then copies it. Their words are saved on the step, kept apart from the suggestion (which the weekly sync re-renders), and they can go back to the suggestion at any time. Per-broker template versions (`DraftTemplate` with a broker) aren't built: brokers edit messages, not Jinja (decided 2026-12-22).
- Drafts are copied to the clipboard or opened in the broker's own email/chat client (`mailto:` / share link). They are never sent by Dealdesk.

### F1. Campaign and copy tracker

**Job to be done:** "When I change how I market a deal, I want to know whether it brought more *good* buyers forward, so I stop guessing."

#### Concepts
- **Campaign:** a marketing action for one deal. Types:
  - `listing_copy`: a version of the marketplace listing (headline, teaser, description). Only one is active per deal at a time.
  - `email_blast`: to a buyer segment (stores segment description + recipient list, imported by CSV).
  - `external_post`: LinkedIn, newsletter, forum, group.
  - `direct_outreach`: a hand-picked set of 1:1 contacts.
- **Hypothesis log:** creating a campaign or new copy version *requires* a short hypothesis: "Leading with 92% recurring revenue will lift buyer-initiated contacts from SaaS operators." Expected metric and direction are picked from a list.
- **Touch:** an event that links a buyer to a campaign (blast recipient, clicked/replied, self-reported source, or a campaign picked in the log form).

#### Funnel (per deal, per campaign or copy version)
`NDA signed → Buyer-initiated contact → Call held → Offer/LOI`
plus **pass-reason themes** (taxonomy below).

Definitions:
- **Buyer-initiated contact:** the buyer sends the first message of a thread on that deal, with no broker outbound to that buyer on that deal in the previous 7 days.
- **Window for listing copy:** an NDA belongs to the copy version that was active when it was signed. Downstream stages follow the NDA's version.
- Views → NDA is shown if view CSVs were imported, but it is **not** a headline metric (PRD: quality over volume).

#### Attribution
- For each buyer and deal, show **first touch and last touch side by side** ("First: LinkedIn post #2 · Last: Email blast 'SaaS ops Nov'").
- No weighted model in the MVP. The UI states: "Attribution is indicative; buyers often see several touches."

#### Before/after view (listing copy)
- Timeline with copy versions as bands. Funnel rates for each version, with **n** shown.
- Shows a **95% interval** (Wilson) for each rate. When intervals overlap or n < 15, show **"Not enough evidence yet"** instead of a winner.
- Confounder checklist the broker ticks when concluding: price changed? seasonal? another campaign ran at the same time?
- Conclusion field closes the loop on the hypothesis: `supported` / `not supported` / `inconclusive` + a note.

#### Pass-reason taxonomy
`valuation`, `financials_unverified`, `customer_concentration`, `supplier_dependence`, `owner_dependence`, `declining_trend`, `model_or_niche_fit`, `deal_size`, `timing`, `other`.
Each reason has a keyword list in `extract/rules/pass_reasons.yaml` (editable, versioned).

### F2. Weekly round-up and next steps

**Job to be done:** "On Monday, I want to know in 5 minutes where each of my deals stands and what to do first."

#### Generation
- Triggered by "Advance to week N" (or a manual "Generate now").
- Stored as an **immutable snapshot** (`Digest` with JSON payload + rule versions). Later data never rewrites old digests. A banner says "N events arrived late for this week" when that happens.
- Scope: deals owned by the viewing broker. The firm-wide buyer intel feeds in.
- All text in the digest comes from **templates** (e.g. "{{buyer}} asked about {{topic}} {{hours}}h ago and hasn't had a reply"). There is no generated prose.

#### Layout (top to bottom)
1. **Buyers waiting on you.** Unanswered buyer-initiated messages and requests, plus open broker commitments, across all deals. Sorted by wait time and buyer tier. Each one has a template draft reply showing the original question.
2. **Seller-side blockers.** Overdue checklist items (F0.8) and blockers logged by hand, each with its age and a template chase message.
3. **Per-deal cards** sorted by urgency score (rule-based: waiting buyers × tier weight + blocker age + stall). Each card shows:
   - Week delta: new NDAs, buyer-initiated contacts, calls, offers, passes (vs last week)
   - Checklist progress (e.g. 6/9 received, 4 verified)
   - Top 3 buyers by tier, with the reason for each
   - Pass-reason themes this week
   - Suggested next steps (≤3)
   - **Confidence pulse (1–5)**: "I know the next best step for this deal"
4. **Lower priority:** stalled deals, recurring objections, re-route opportunities.

#### Next-step rules (versioned, `rules/v1.py`)
| ID | Trigger | Suggested step |
|---|---|---|
| R1 | Buyer-initiated message or open broker commitment unanswered > 48 sim-hours | Reply (template draft) |
| R2 | Tier-A buyer-deal pair with no touch in 7 days | Call or check in (template draft) |
| R3 | Checklist item `requested` > 5 days, or seller blocker open > 5 days | Chase seller (template draft) |
| R4 | Tier-A/B candidate with funds only *claimed* | Ask for proof of funds (template draft) |
| R5 | ≥3 passes with the same reason on a deal in 21 days | Seller conversation about that issue (e.g. valuation, getting financials verified) |
| R6 | Deal moved to LOI / closed / withdrawn | Re-route its A/B buyers to matching live deals; keep a backup-offer list |
| R7 | No new NDA and no buyer-initiated contact in 14 days | Review listing copy (links to F1) |
| R8 | Buyer touched by the firm ≥2× this week | Collision warning; no suggestion to contact again |

- Each rule returns `Trigger(rule_id, deal_id, buyer_id?, evidence_ids, params)`. Wording and drafts are rendered from that rule's template.
- Step states: `proposed → accepted → done` or `dismissed` (with a reason: not relevant / already done / wrong data / bad timing) or `snoozed` (until sim date).
- When a step's trigger stops firing on its own (the buyer got a reply), an accepted step becomes `done` and a proposed or snoozed one becomes `resolved`, which the accept rate doesn't count.
- Dedupe: the same rule + deal + buyer is not proposed again while one is open or snoozed. After done or dismissed it can return only if the trigger fires again from a new event (evidence the closed step didn't list); after `resolved` it can return at once.

#### F2 before F3 exists (slice 1)
- R2, R4 and R6 stay off until F3 ships: they are defined by buyer tier or buy-box fit.
- "Buyers waiting on you" is sorted by wait time only.
- Deal cards show **most engaged buyers** (top 3 by a count from events: started the contact,
  diligence questions asked, call held) instead of "top 3 buyers by tier".

#### Today view (home)
- "Do now" queue: R1 items + accepted steps due today + review-queue count.
- Log button (and `L`) always in the header.
- Links to: this week's digest, Deals, Buyers, Campaigns.

### F3. Buyer qualification

**Job to be done:** "Before I spend an hour on a buyer, I want to know whether they're credible, a fit, and serious, and on what evidence."

#### Two layers
- **Buyer level (credibility):** applies across deals.
  - *Funds:* `verified` / `claimed` / `unknown` / `insufficient` (claimed or verified amount vs typical deal size)
  - *Financing:* cash / bank or government-backed loan / investor-backed / unknown
  - *Track record:* past acquisitions (claimed/verified); firm history: offers made, LOIs retraded, deals ghosted (from events)
- **Buyer–deal level (fit + engagement):**
  - *Buy-box fit:* business model, size range, niche, operator vs passive, compared with the deal's profile → `strong` / `partial` / `poor` / `unknown`. The buy-box is a **structured form** on the buyer profile (multi-select model, min/max size, niches, operator/passive), filled in by brokers.
  - *Engagement:* initiated contact? number of diligence questions and topics? call booked? reply latency? → `high` / `medium` / `low`

#### Tiers (deterministic, `qualification/v1.py`)
- **A:** funds verified, or claimed with a credible source · fit strong · engagement high
- **B:** funds claimed or verified · fit strong or partial · engagement ≥ medium
- **C:** any criterion unknown but none negative, or engagement low
- **Unqualified:** funds insufficient, or fit poor, or ghosted ≥2 firm deals in 90 days
- Negative firm history (retrades) caps a buyer at **B** and shows a warning.

#### UI
- **Buyer profile:** identities, buy-box form, facts (each with claimed/verified badge + source link + who logged it), firm-wide timeline across all brokers and deals, tier on each deal, contact-collision warning.
- **Deal → Buyers tab:** sortable by tier, then engagement recency. Each row shows the **why**: "A · funds verified (bank letter, wk2) · SaaS operator, 100–300K · asked 4 questions (churn, CAC) · call held wk3".
- Mark verified: broker records *how* (document seen / call / third party) and the date.

#### Re-routing (on deal end)
- Match the ended deal's A/B buyers against each live deal's profile on buy-box fit → list "3 A-tier buyers from *Deal X* fit *Deal Y*". Suggest only; never contact automatically.

---

## 7. Edge cases

| Area | Case | Behaviour |
|---|---|---|
| Import | Same file uploaded twice | Hash dedupe; no-op |
| Import | Chat export in a different date format (US vs UK, 12h vs 24h) | Parser tries known formats; if dates are ambiguous (e.g. 03/04), ask the broker once per file |
| Import | Multi-line messages / attachments ("<Media omitted>") | Continuation lines are joined to the previous message; attachments are logged as placeholders |
| Import | Email thread with quoted replies | Quoted text stripped so events aren't counted twice |
| Import | Transcript without speaker labels | Whole file goes to review: "assign speakers"; no extraction until assigned |
| Import | Sender not matched to any buyer | Review queue with "create buyer" or "link to existing" |
| Import | Message mentions 2 deals | Events go to the deal picked at upload; mentions of another deal's slug are flagged for review |
| Extraction | Money amount with no fund-context words | Ignored (avoids treating "$400k ARR" as funds) |
| Extraction | Pass message with no keyword match | Reason `other` + review item to pick a reason |
| Extraction | Extractor version changes | Old items keep their version; re-run per doc on request. No silent re-processing |
| Log form | A buyer who isn't in the list | Offered as "+ New buyer"; a name that already exists is refused, so one person never becomes two buyers |
| Identity | Two buyers share a company email domain | Domain alone never triggers a suggestion |
| Identity | Merge was wrong | Unmerge from the merge record |
| Facts | Two conflicting claims (e.g. $200K vs $400K) | Both shown; the newer one is primary; conflict flag on the profile |
| Facts | Verified fact later contradicted | Stays verified, gets a conflict flag; broker resolves |
| Qualification | Buyer has no data | Tier C with "unknown" criteria shown, not hidden |
| Qualification | Buy-box never filled | Fit `unknown`; prompt on the buyer profile and in R4/R2 drafts to ask |
| Checklist | Business model changes after onboarding | Checklist re-templated; received/verified items kept, new items added as `not_requested` |
| Digest | Broker has 0 live deals | Empty state with a re-route prompt for buyers from ended deals |
| Digest | Events arrive late for a past week | Old snapshot unchanged; late-data banner; counted in the current week |
| Digest | Nothing triggered | "Nothing urgent" state + pulse still asked |
| Next steps | Same trigger fires every week | Dedupe while open/snoozed; dismissed ones need a new triggering event |
| Collision | Two brokers pitch the same buyer | R8 warning on the profile and the draft screen; never blocks |
| Tracker | Two copy versions in one day | Allowed; versions under 3 days get a "too short to judge" label |
| Tracker | Blast recipient never seen before | Buyer created from the CSV; flagged for duplicate check |
| Deal | Deal reopens after LOI falls through | Stage back to Live; backup-offer list surfaced in the next digest |
| Clock | Manual log with a future sim time | Rejected |
| Demo | Viewer tries to write | All write endpoints return 403 in `DEMO_MODE`; UI hides write controls |

---

## 8. Architecture

```
React (Vite + TS + TanStack Query)
        │ REST/JSON
FastAPI (Pydantic v2) ──── Postgres 16 (SQLAlchemy 2 + Alembic, pg_trgm)
        │
        ├─ importers/  (email, chat, vtt, csv)  → Message[]
        ├─ extract/    Extractor interface
        │     ├─ RuleExtractor   (default, MVP)
        │     └─ LLMExtractor    (stretch) ──► jobs table ──► worker ──► Ollama
        ├─ rules/       next-step triggers (versioned)
        ├─ qualification/  tiers (versioned)
        └─ templates/   drafts + digest wording (Jinja)
```

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, pytest. Libraries: `email` (stdlib), `webvtt-py`, `dateparser`, `rapidfuzz` (typeahead/near matches), `jinja2`.
- **Extractor interface:**
  ```python
  class Extractor(Protocol):
      name: str          # "rules" | "llm"
      version: str       # e.g. "rules.v1", "llm.qwen7b.extract-v2"
      def extract(self, messages: list[Message], ctx: DealContext) -> list[ProposedItem]: ...

  class ProposedItem(BaseModel):
      kind: Literal["event", "fact", "open_ask", "blocker"]
      payload: dict
      matched_text: str      # must appear word for word in the source
      line_ref: str          # line number or mm:ss
      extractor: str
      needs_review: bool
  ```
  Everything after extraction (review queue, accept flow, claimed/verified, rules, tiers) **doesn't know or care which extractor** produced an item.
- **Extractor routing:** config per input type, e.g. `{email: rules, chat: rules, transcript: rules}`. Switching transcripts to `llm` is a config change, made only if ADR-001's bar is met.
- **Job queue:** a Postgres `jobs` table polled by a worker with `SELECT … FOR UPDATE SKIP LOCKED`. No Redis. Used for large imports and LLM runs. Jobs are idempotent: key = `(doc_hash, extractor_version)`.
- **Stretch: LLMExtractor.** Ollama, a ~7–8B instruct model with JSON/structured output. Output validated with Pydantic, plus the **word-for-word quote check** (`matched_text` must appear in the source; otherwise → review). Every output stores `model`, `prompt_version`, `input_hash`, `latency_ms`. Results are cached by idempotency key.
- **Frontend:** React + Vite + TypeScript, TanStack Query, React Router, a small component kit (e.g. shadcn/ui or Mantine), Recharts for funnels. The log form sends fields and the server checks them (the server is the source of truth).
- **Local dev:** `docker compose up` → postgres, api, web (+ worker). Ollama on the host only when testing the stretch extractor.
- **Demo deploy:** static frontend (e.g. Netlify/Vercel free tier) + API on a free-tier container host + hosted Postgres seeded from the generator. `DEMO_MODE=true`: read-only, **fully live** (rules need no LLM). If the LLM extractor is enabled for any input type, its results are pre-computed locally and served from cache. Plus a recorded walkthrough.

### Core data model (abridged)

```
Broker(id, name, email, password_hash)
Deal(id, owner_broker_id, name, slug, aliases[], business_model[ecom|saas|content|agency], asking_price, ttm_revenue, ttm_profit, stage[onboarding|live|loi|dd|closed_won|closed_lost|withdrawn], profile_json)
DealStageChange(deal_id, from, to, at, by)
Seller(id, deal_id, name, notes)
ChecklistTemplate(business_model, items_json, version)
ChecklistItem(id, deal_id, key, label, status[not_requested|requested|received|verified], requested_at, received_at, verified_at, note)
SellerBlocker(id, deal_id, kind, description, opened_at, resolved_at, source_ref)   -- logged by hand; overdue checklist items are derived
SellerRequest(id, buyer_id, checklist_item_id?, seller_blocker_id?, requested_at, logged_by_broker_id)   -- a buyer waiting on one item or blocker
Buyer(id, display_name, company, buybox_json, created_by)
BuyerIdentity(id, buyer_id, kind[platform|email|phone|chat|linkedin|name], value_normalised)
MergeRecord(id, survivor_id, merged_id, snapshot_json, by, at, undone_at)
SourceDocument(id, kind, sha256, raw, deal_id, uploaded_by, uploaded_at)
Extraction(id, doc_id, extractor, extractor_version, status[ok|partial|failed|needs_review], items_json, latency_ms)
Event(id, occurred_at[sim], ingested_at, broker_id, deal_id?, buyer_id?, channel, direction, type, note, pass_reason?, source_ref?, source_system?, external_id?, extraction_id?, campaign_id?)   -- unique(source_system, external_id)
Fact(id, buyer_id, kind[funds|financing|past_acquisition], value_json, status[claimed|verified|rejected], verified_how, source_ref, logged_by)
Campaign(id, deal_id, type, name, copy_json?, segment_json?, hypothesis, expected_metric, expected_direction, started_at, ended_at, conclusion, conclusion_note)
Touch(id, campaign_id, buyer_id, at, kind[sent|clicked|replied|self_reported])
Qualification(buyer_id, deal_id?, tier, criteria_json, evidence_ids, rules_version, computed_at)   -- derived, recomputable
NextStep(id, rule_id, rules_version, deal_id, buyer_id?, wording, draft, draft_edited?, draft_edited_at?, evidence_ids, status, dismiss_reason, snooze_until, created_at)
DraftTemplate(id, rule_id, broker_id?, body_jinja, version)   -- broker_id null = default
Digest(id, broker_id, sim_week, payload_json, rules_version, created_at)
ConfidencePulse(broker_id, deal_id, sim_week, score)
Job(id, kind, idempotency_key, payload, status, attempts, last_error, locked_at)
SimClock(singleton: current_week, current_time)
```

`Event` is **append-only**. Funnel metrics, engagement, attribution and digests are all *derived* from events. Corrections are new events (`type=correction`) or review actions, never in-place edits.

---

## 9. Seed data and evaluation harness

### Generator
`scripts/seed.py --seed 42 --weeks 8`
- 3 brokers (you + 2 fictional colleagues), ~20 deals for you and ~10 each for colleagues, spread across the 4 business models and 100K–500K.
- ~60 buyers with realistic buy-boxes, funds and history. ~15% deliberate duplicate identities across channels.
- An 8-week event timeline: NDAs, buyer-initiated threads, calls, passes with reasons, offers, checklist requests and receipts, 2 deals going to LOI, 1 withdrawn, 1 LOI falling through.
- The generator also **writes raw import files** (emails, chat exports, transcripts) for part of the timeline, so the import path is exercised, not just direct DB inserts.
- A fixed random seed means the same data every time, so the demo and tests are reproducible.
- **No real company, person or marketplace names.** The marketplace is called "the platform" or a fictional name.

### Golden scenarios (hand-written)
~10 scenarios written by Nigel from real-world experience (anonymised), each with **expected extractions** (`expected.json`) and **expected tier/next-step outputs**. Examples:
- Serious SaaS operator asks churn and CAC questions over email → tier A once funds are verified
- Buyer claims $1M cash on a call but ghosted 2 firm deals → capped / Unqualified
- E-com deal gets 3 "inventory cycle / financials unverified" passes → R5 fires
- Same buyer appears as a platform user, a Gmail address and a WhatsApp number → merge suggestion
- Spoken transcript: "we've put aside about four hundred grand, rest we'd finance" → tests recall on speech
- "$400k ARR" in a buyer message → must **not** become a funds fact

Each scenario covers at least one of: email, chat, transcript.

### Evaluation harness
`scripts/eval_extractors.py --extractor rules [--extractor llm]`
- Runs each extractor over the golden files and compares the output with `expected.json` field by field.
- Reports **precision, recall and F1 per input type and per item kind**, plus mean latency and (for LLM) quote-check failure rate.
- The output table is saved to `docs/eval/YYYY-MM-DD-<extractor>.md`, so results become evidence in ADR-001.
- Runs in CI (pytest) for the rule extractor, so changes to keyword lists can't quietly reduce precision.

---

## 10. Delivery plan

No fixed timebox (v3). Work proceeds slice by slice (§5), one reviewed change at a time, and
favours getting each piece right over speed. Slices 2 and 3 are planned in detail when slice 1
is done.

### Slice 1 build order

| # | Step | Done when |
|---|---|---|
| 0 | Repo, Docker Postgres, backend skeleton, all 23 models, initial migration, schema tests, baseline template, ADR-001 | ✅ Done (2026-12-20) |
| 1 | Sim clock service + API ("Advance to week N") | Advancing releases that week's events; time never goes backwards |
| 2 | Seed generator (`--seed 42 --weeks 8`): brokers, deals, buyers, checklists, campaigns and copy versions, 8-week timeline | Same output on every run; no real names |
| 3 | React app shell: layout, broker switcher, clock bar with Advance, Deals list + detail | Advance weeks 1–3 in the browser and see events land |
| 4 | Shorthand quick-log: parser, API, command bar | A touch logs in ≤10 s |
| 5 | F1 campaign tracker: API + pages | Funnel per copy version with n and intervals; a conclusion closes the hypothesis |
| 6 | F2: checklists, rules, next steps, drafts, digest, Today view, pulse | Accept, dismiss and snooze work; pulse is stored |

**Slice 1 exit check:** advance through all 8 simulated weeks in the browser. The tracker shows
a funnel per copy version, each week's digest lists waiting buyers, seller blockers and next
steps, and acting on a step changes what the next digest shows.

---

## 11. Open questions

- ~~**Q1:**~~ **Decided 2026-12-19:** live integrations are out of the MVP. File imports + quick-log behind an `Importer` interface; per-message `external_id` stored now. Costs in §5.1.
- **Q2:** If the LLM stretch goes ahead, which local model? Benchmark 2–3 candidates on the golden set (accuracy vs latency on your machine) and record the choice in ADR-001.
- **Q3:** Everything is shared firm-wide. For the case study, write up what you'd change for a real deployment (PDPA consent, retention, access logs).
- ~~**Q4:**~~ **Decided:** Nigel records the old-workflow confidence baseline (1–5 per deal, same wording as the pulse) in `docs/baseline.md` **before** simulated week 1, so hindsight doesn't skew it.
- ~~**Q5:**~~ **Decided 2026-12-22:** shorthand wasn't natural for brokers; the form is the way to log (F0.3). Still worth testing the form with 1–2 broker friends.

---

## 12. Decision records

Kept in `docs/decisions/NNN-title.md`: context → options → decision → consequences → how we'd know we were wrong.

### ADR-001 (seed): Rules first, LLM only where it earns its place
- **Context:** The previous tool's AI features (auto-messages, P&L Builder) reduced trust. Extracting structure from messy text is useful, but a local LLM adds setup work, latency, unpredictable output and made-up facts. The timebox is 3–4 weeks.
- **Options:** (a) LLM-first extraction; (b) rules only; (c) rules by default, LLM as an optional extractor behind the same interface, enabled per input type based on evidence.
- **Decision:** (c).
- **Bar for enabling the LLM on an input type:** on the golden set, recall improves by ≥0.2 over rules, precision stays ≥0.85 after the quote check, and median latency is ≤30 s per file on the dev machine.
- **Expected outcome (to test):** rules are enough for email and chat; transcripts are the likely candidate for the LLM.
- **How we'd know we were wrong:** brokers log many quick-log entries that repeat facts already in transcripts (rules missing them), or review-queue volume from transcripts stays high.

---

## Appendix A. Technical concepts for showing PM judgment

Each concept is a real implementation decision with a tradeoff tied to a product-management skill. Record each one as a short decision record (§12). Together these make your strongest portfolio artefact: they show you can reason about tradeoffs, not just ship.

| # | Concept | Where it shows up | Tradeoff to weigh | PM skill shown |
|---|---|---|---|---|
| 1 | **Rules vs LLM per input type, decided by evaluation** | `Extractor` interface, eval harness, ADR-001 | Recall gained vs precision, latency, cost, trust risk and maintenance; is the gain worth it *for this input type*? | **Deciding whether an AI feature earns its place**, with a pre-set bar instead of hype |
| 2 | **Structured capture vs inference** | Log form (shorthand tried and retired), buy-box form, DD checklists vs extraction | Data-entry effort for the broker vs accuracy and trust; where does each belong? | **Designing for user effort**: moving work to the cheapest reliable point |
| 3 | **Event sourcing / append-only log** vs CRUD tables | `Event` table; metrics derived from it | Auditability, and the ability to redefine metrics after the fact, vs query complexity and slower reads | **Metric design**: you can change the definition of "buyer-initiated" and recompute history honestly |
| 4 | **Entity resolution: precision vs recall** | Duplicate-buyer suggestions | A false merge (mixing two buyers' funds data, harming trust) vs a missed merge (split history). Pick the threshold by the *cost of each error*, measured on the seeded duplicates | **Choosing thresholds by business cost**, not by accuracy alone |
| 5 | **Small-sample inference** (Wilson intervals, or a Beta-Binomial Bayesian view) | Copy before/after | Showing "inconclusive" honestly vs giving brokers the clear answer they want; risk of false wins pushing bad copy | **Experimentation literacy**: knowing when *not* to call a result |
| 6 | **Keyword rules → small ML classifier** (TF-IDF + logistic regression for pass reasons) | Pass-reason detection | Editable, explainable keyword lists vs a model that generalises better but needs labelled data | **Build-vs-improve sequencing**: when a simple baseline is good enough |
| 7 | **Bitemporal data** (event time vs ingestion time) + immutable snapshots | Digest snapshots, late-arriving data | Freeze history (trustworthy, reproducible) vs recompute (accurate, but "the report changed under me") | **Stakeholder trust in reporting**: why finance and sales teams hate moving numbers |
| 8 | **Alert precision and notification budget** | Next-step rules, dedupe, accept/dismiss tracking | More rules = more coverage but more noise; this repeats the auto-message failure inside the tool | **Guardrail metrics and avoiding feature bloat**: accept rate as a north-star for suggestion quality |
| 9 | **Attribution models** | First/last touch | Simple and honest vs a sophisticated model that hides uncertainty; Goodhart's law if brokers optimise for the metric | **Metric gaming and choosing the right abstraction level** |
| 10 | **Rules vs learned scoring + calibration** | Qualification tiers | Explainable rules vs possibly more accurate ML; does tier A *actually* convert more? (calibration table, stretch) | **Explainability as a product requirement**, validating a model against outcomes |

**Suggested showcase format:** a case study with (1) the problem and evidence from the PRD, (2) the principles, (3) 3–4 decision records with real numbers (e.g. "rules reached 0.93 precision / 0.48 recall on transcripts; the LLM raised recall to 0.81 at 0.88 precision and 12 s per file, so it was enabled for transcripts only"), (4) the S1/S2 results, and (5) what you'd do next.
