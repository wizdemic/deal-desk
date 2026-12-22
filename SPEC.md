# Dealdesk: MVP Specification

> Internal tool for business brokers on an online-business marketplace. It helps them spend their time on the buyers and deals most likely to close.
> Status: Draft v4 · Owner: Nigel · Updated: 2026-12-22 · No fixed timebox: built in slices, each change reviewed
> v2 change: **rules first, LLM optional.** The MVP runs without an LLM; an LLM extractor is an optional upgrade, kept only where an evaluation shows it earns its place (see §8 and ADR-001).
> v3 change: **campaign tracker and weekly round-up first, as a working slice with a React frontend.** Buyer qualification (F3), file imports and login move to later slices. No fixed timebox (see §10 and ADR-002).
> v4 change: **live sources, call summaries and sending.** Slice 2 adds a simulated marketplace chat, real email (one provider, a test mailbox), simulated call transcripts with structured call summaries, and chat-export import. The broker can send a reviewed message from Dealdesk on the channel the buyer used; Dealdesk still never sends on its own (principle 1, ADR-003).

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

1. **The broker sends; Dealdesk never sends on its own.** Every outgoing message is one broker click on a message they have read and could edit. Nothing is sent by a rule, on a schedule or in bulk. *Changed 2026-12-22 from "drafts, never sends": the old tool failed by speaking for brokers, not by saving them a copy and paste (ADR-003).*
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
| S1 | Broker confidence in the next best step | Mean per-deal weekly pulse (1–5): "I know the next best step for this deal" | In-app pulse on the 5 most urgent deal cards in each weekly digest, compared with the baseline for the same deals | Beats the baseline recorded at simulation start (old-workflow recollection); upward trend over 6–8 simulated weeks |
| S2 | Less switching between platforms, more prospecting | (a) Task time on 4 scripted benchmark tasks, old workflow vs Dealdesk; (b) prospecting touches logged per simulated week; (c) median time to log one off-platform touch | Manual timing sheet (`/docs/benchmarks.md`) plus counts from the event log | ≥40% lower median task time; touches/week does not fall; logging a touch takes ≤10 s |
| Guardrail | No return to spam | Outbound touches per buyer per week, firm-wide | Calculated from the event log | No buyer gets >2 firm touches/week without a warning shown |
| Quality | Next steps are useful | Accept rate of suggested next steps; dismissal reasons | NextStep status log | ≥50% accepted; dismissal reasons inform rule tuning |
| Guardrail | Sends stay the broker's own | Share of sends edited from the suggested draft; firm touches per buyer per week | `OutboundMessage` and the event log | Reported weekly, no target; a falling edit rate is a warning sign (ADR-003) |
| Quality | Extraction is accurate | Field-level precision/recall per extractor, per input type | Evaluation harness on the golden scenarios (§9) | Rule extractor: precision ≥0.9 on emails and chats. Recall is reported, with no target |

**Benchmark tasks (S2a):**
1. "Which buyers am I keeping waiting right now, across all deals?"
2. "Is buyer X worth a call for Deal Y, and why?"
3. "Did last week's listing headline change improve buyer-initiated contacts?"
4. "Deal Z just went under LOI. Which of its buyers fit my other live deals?"

The "old workflow" baseline uses a mock spreadsheet + CRM-notes export built from the same seed data.

## 5. Scope

### Delivery slices (v4)
The MVP is built as working slices, in this order. Each slice works end to end in the browser.

**Slice 1: campaign tracker + weekly round-up (first working version)**
- **F0 (part):** simulated clock, seed generator (writes events directly), quick-log (a short form since 2026-12-22; shorthand retired), due-diligence checklists, draft templates, and a broker switcher in place of login
- **F1: Campaign and copy tracker**, in full
- **F2: Weekly round-up and next steps**, with rules R1, R3, R5, R7 and R8 (see "F2 before F3 exists")
- **M (part):** confidence pulse in the digest, manual benchmark sheet
- **Frontend:** React + Vite + TypeScript (§8)

**Slice 2: live sources, call summaries and sending** (build order in §10)
- **F0.4–F0.7:** importers (files and live sources), rule extractor, review queue, duplicate-buyer suggestions
- **F0.10: Live sources:** the simulated marketplace and real email
- **F0.11: Reply channel and sending**
- **F4: Call summaries and follow-ups** from transcripts, with rules R9 and R10
- **M:** golden scenarios and the extraction evaluation harness (ADR-001)
- **F3: Buyer qualification**, with rules R2, R4 and R6, placed last (it needs extracted facts; Q7)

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
- Automatic, scheduled or bulk sending of any kind (principle 1)
- Sending into personal chat apps: there is no API for personal accounts, so the broker gets a hand-off link instead (F0.11)
- **Live integrations beyond slice 2's:** CRM, a real marketplace connection, real video-call platforms. Slice 2 builds one real connector (email) and simulates the marketplace and transcripts behind the same `Importer` interface (Q1, revised 2026-12-22). See §5.1.

### 5.1 Sources: live, simulated and file-based
| Source | In slice 2 | How Dealdesk reads it | How the broker replies | Limits |
|---|---|---|---|---|
| Marketplace chat ("the platform") | **Simulated**: a separate dev app (F0.10) | Webhook per message, plus catch-up polling | Sent through the platform's API | A real firm would connect its own system: low–medium effort |
| Email | **Real**: Gmail, a test mailbox (F0.10) | OAuth, read-only scope, incremental sync | Sent from the broker's mailbox, in the buyer's thread | Testing mode only (≤100 named test users); production needs the provider's security review; test sign-ins may expire weekly |
| Personal chat app (WhatsApp) | **File**: chat export `.txt` (F0.4) | Upload | Hand-off link: opens the chat with the text filled in; the broker presses send | No API for personal accounts; only as fresh as the last export; 1:1 chats only, exported without media |
| Video call transcripts | **Simulated**: `.vtt` files delivered like a platform's "transcript ready" webhook (F4) | Webhook with the file, or upload | Follow-ups go to the buyer's reply channel | Real platforms need paid plans |
| Email files, CSV | **File** (F0.4) | Upload | n/a | |

**Integration-ready now (cheap):** every `Message` and `Event` stores `source_system` + `external_id` (platform message id, email Message-ID, chat line hash, transcript cue id, CSV row key) with a unique index on `(source_system, external_id)`. Duplicate checks work per message, not just per file, so live syncs, webhook retries and overlapping imports never create duplicates.

**What the sources still cost:**
- Benchmark timings **include** export and upload time for file-based sources, stated in the write-up (S2).
- Sync edge cases exercised by the simulated platform: missed webhooks (caught by polling), retries and double deliveries (de-duplicated by external id), out-of-order delivery, deleted messages. Expired sign-ins and rate limits are exercised by the real email connector. Design note: `docs/integrations.md`.
- Personal chat apps stay capture-based (log form + export) for the long term; this is the design for that channel, not a stopgap.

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
@priya #larkfield pass:valuation "too pricey at 4x"
@sam #widgetco msg out via:whatsapp
```

#### F0.4 Importers: files and live sources
- **One pipeline for every source.** File uploads, platform webhooks, email sync and transcript deliveries all go through the `Importer` interface, which produces `Message`s; steps 3–6 below are shared. A live source skips the upload and deal pick: the deal comes from the source (listing id, email label or subject alias, meeting title), else the review queue.
- Supported files: `.eml` / mbox email threads, chat export `.txt`, `.vtt` / `.txt` call transcripts, CSV (buyers, NDA list, listing-view counts, blast recipients).
- On upload the broker picks the **deal** (required, one dropdown). The importer can suggest one from a deal slug/alias found in the subject or body.
- Pipeline:
  1. Upload → store a `SourceDocument` (raw bytes, SHA-256 hash, type, uploader).
  2. **Deduplicate by hash.** Re-uploading the same file is a no-op and links to the existing doc.
  3. **Parse into `Message(sender, sent_at, text, line_ref, source_system, external_id)`** with deterministic parsers. Messages whose `(source_system, external_id)` already exists are skipped (per-message dedupe across overlapping exports):
     - Email: Python's `email` module (`From`, `To`, `Date`, `Subject`); the plain-text part, else the HTML part with its tags removed; strip quoted replies ("On … wrote:", even wrapped over two or three lines; "-----Original Message-----"; a "From: … Sent:" header block; a long underline; `>` lines) and the signature after "-- ". The parser is built (`importers/email_file.py`, slice 2 step 2, used by the golden files); importing email arrives with step 6.
     - Chat export: one line regex `^\[?(date),? (time)\]? ?-? ?(name): (text)$`, covering both phone formats (`22/12/2026, 14:05 - Dana: …` and `[22/12/2026, 14:05:12] Dana: …`); lines that don't match continue the previous message. Attachment markers (`<Media omitted>`, `<attached: file>`, `file (file attached)`) become attachment placeholders with the file name.
     - Transcript: `webvtt-py` for cues; speaker from `<v Name>` tags or a `Name:` prefix.
     - CSV: column mapping screen (remembered per file layout).
  4. **Match senders to buyers, sellers and brokers** through `BuyerIdentity` (platform account, email, phone, chat name) and the seller's email or phone. Unmatched → review queue. (File imports ask first, in the preview: see "Chat export import" below.)
  4a. **Attachments** are stored as `SourceDocument`s linked to their message (file only, never parsed in slice 2), so the extractor can match their names (F0.5).
  5. **Run the `Extractor`** over the messages → `ProposedItem`s, each with its **matched text** and `line_ref`.
  6. Show the import result screen: proposed events and facts, grouped, accepted in bulk with one click. Items that are ambiguous or failed a check go to the **Review queue**.
- Small files are processed within the request. Imports over ~2 MB, or LLM runs (stretch), go through the job queue (§8).

**Chat export import (built in slice 2, step 1).** From a deal's page, "Import chat":
- **Preview first, nothing written.** The broker picks the `.txt`; Dealdesk shows the message count, the date range, how many are new (an earlier, overlapping export may hold the rest), how many are dated after the sim's now, and any unreadable lines. If every date reads both ways (03/04), it asks "day or month first?" once and reads the file again. The same file again (by hash) says where and when it went, and importing changes nothing.
- **The broker says who each sender is:** you, a buyer (an existing one, or a new one by name), not a buyer, or decide later. Dealdesk fills in what it knows: "you" when the sender is the broker's full or first name, a buyer only when exactly one current buyer has that phone number (digits only), chat name or name. Two candidates are a guess, so no suggestion. Each answer is remembered as a `BuyerIdentity` (`phone` or `chat`), so the next export of the chat matches by itself.
- **1:1 chats only.** With two buyers in one chat, a reply has no single recipient (F0.11), so a file with more than one buyer is refused; the others can be marked "not a buyer". Sellers are "not a buyer" until `Seller` identities exist.
- **What's written:** the `SourceDocument`; every new `Message` as written in the file (a `line_ref`, the sender's label, `external_id` = a hash of sender, time, text and attachment); and one `message` event per message from the broker or the buyer, on WhatsApp, outbound or inbound, at the time it was sent. Events store the parser and importer versions (`chat_export.v1`, `chat_import.v1`). Imported inbound messages count like any other: an unanswered one can raise R1.
- **What goes to review (F0.6):** a sender left for later (their messages and yours wait, with no events, until answered), messages dated after the sim's now (file times are read as sim time, UTC), and unreadable lines (the file is kept as it was).
- **Limits for now:** `.txt` only (a `.zip` export with media isn't read yet; the extractor already matches attachment names, so it can come with the wiring step), 2 MB (sent as base64 in JSON, so no form-upload dependency), no extraction yet: the extractor is built (step 2) but doesn't run on imports until the wiring step before step 3 (§10).

#### F0.5 Rule extractor (default `Extractor`)
Plain functions run on each message. Every match records the exact text that triggered it.

| Detector | Logic | Output |
|---|---|---|
| Direction and response time | Sender is broker or buyer; timestamps | `inbound`/`outbound` events, reply latency |
| Buyer-initiated thread | First message in a thread for that deal is from the buyer (definition in F1) | `buyer_initiated` flag |
| Diligence question | Buyer sentence that is asked (ends in `?`, or opens like a question: "can you", "what's", "I'd like to understand") + topic keyword list (`churn`, `mrr`, `cac`, `ltv`, `inventory`, `supplier`, `refund`, `traffic`, `seo`, `owner hours`, `staff`, `margin`, `ad spend`, …) | `diligence_question(topic)`, the first topic named |
| Meeting request | Phrases ("jump on a call", "hop on a video call", "meet the founder", "schedule") + `dateparser` for dates | `call_requested(date?)` |
| Offer / LOI | Offer words (`offer`, "would the seller take", `LOI`, `letter of intent`) in the same sentence as a buyer's amount, within 60 characters; never a measure of the business ("$38k MRR", "revenue of $1.2m") | `offer(amount, loi)`; a range is offered at its low end, for review |
| Pass | Pass phrases ("we'll pass", "not for us", "going to step back"), not handing on ("I'll pass it on", "pass this to my partner") → reason by **keyword scoring** against the pass-reason taxonomy | `pass(reason, score)`; no keyword hit or a tie → `other` + review |
| Funds | Money regex (`$400k`, `400,000`, `0.4M`) **and** number words ("four hundred grand", via a word-to-number helper) within a context window of fund words (`cash`, `liquid`, `set aside`, `proof of funds`, `loan`, `investor`, `fund`), nearer than any offer word; a ruled-out fund word ("no outside financing") doesn't count | `fact(funds, amount, financing_type)`, status *claimed*; financing `cash`, `loan`, `investor` or `mixed` |
| Past acquisitions | Phrases ("I've bought", "we acquired", "my portfolio", "previous acquisition"), or "we bought" with a business after it ("we bought a scheduling tool", not "we bought ads") | `fact(past_acquisition)` claimed, needs review |
| Promise (either side) | Commitment phrases from the broker ("I'll send", "will get you", "let me check", "I'll walk you through") or the buyer ("I'll send proof of funds", "I'll come back to you by Friday", "an LOI to follow by end of week") + a due date; a buyer's "I'll get back to you" and anything "to follow" count only with a date; a question is never a promise | Broker: `open_ask_on_broker(what, due?)` (feeds R1, or R9 when said on a call). Buyer: `buyer_promise(what, due?)` (feeds R10) |
| Reply-channel request | Buyer message asking to move channel ("email me at", "send it to my email", "WhatsApp me", "reply here") + the address if given (an email in lowercase; a phone as digits with its country-code plus) | `reply_channel_request(channel, address?)`, proposed; the broker confirms (F0.11) |
| Attachment | File name matched against checklist item labels and aliases ("P&L", "cohort", "inventory") | From the seller: checklist item `received` (proposed). From the broker to a buyer: `sent_document(item)`, which keeps a matching broker promise |
| Intent signals | Phrase lists per signal (offer talk, funds stated, documents asked, pass phrases), used by the call summary (F4) | `intent_signal(kind, matched_text)` |

- Detectors live in `extract/rules/` and are **versioned** (`rules_extractor.v2`). The extractor version is stored with every proposed item.
- **Dates** ("by Friday", "end of week", "early next week") are read from when the message was sent, never the real clock or the sim's now. Common idioms are read by Dealdesk's own rules (end of week = Friday, early next week = Monday, end of month = its last day); the rest go to `dateparser`, preferring future dates.

**Built in slice 2, step 2.** Nine detectors (question, call request, offer, pass, promise, funds, past acquisition, reply-channel request, document) in `extract/rules/`, each a plain function over one message, aiming for precision over recall. Every item quotes its message word for word, and the **quote check** sends any item whose quote isn't in its message (or attachment name) to review, whichever extractor made it. Not built yet: direction and buyer-initiated (the importers already know them), and intent signals (step 3). The extractor doesn't run on imports yet: proposals reach the broker after the wiring step (§10).
- Expect **high precision, uneven recall**: good on emails and chat, weaker on spoken transcripts. Missed signals are caught by the broker through quick-log. This recall gap is what the optional LLM extractor will be judged against (§8, ADR-001).

#### F0.6 Review queue
- Lists: unmatched senders, unparseable lines/files, pass messages with no reason match, past-acquisition claims, conflicting facts, possible duplicate buyers, and (stretch) LLM items that fail validation or the quote check.
- Actions per item: accept, edit + accept, reject, re-run with a newer extractor version.
- The badge count appears in the nav. Items never expire.
- **Built in slice 2, step 1** (chat imports), three kinds, each with its own answer:
  - *Who is this sender?* Shows their first messages. Answer: a buyer (existing or new), or not a buyer. Answering makes the waiting events for both sides of the chat.
  - *Messages dated after now.* Keep them once the clock has passed the latest (then they become events), or drop them (they stay stored, with no events).
  - *Lines that couldn't be read.* Dismiss once looked at.
- Every answer records who gave it, when (sim time) and what it was. A closed item can't be answered again. The list shows the acting broker's deals, or the firm's; the count shows in the header and on Today.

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
- A draft is sent from Dealdesk on the buyer's reply channel (F0.11), or copied to the clipboard. It never goes out without the broker's click.

#### F0.10 Live sources
**The platform (simulated marketplace).** A separate dev-only app (`sim/platform/`, its own process and database schema) that stands in for the marketplace. It shares no code or tables with Dealdesk; the two talk only over HTTP, so the connection is built the way it would be for a real platform.
- Listings (one per deal listed on the platform), each with one chat room per buyer. Messages can carry attachments.
- A chat page where you play a buyer or the seller: type messages, sign an NDA, attach files.
- **Playback:** with `seed.py --live-platform`, the platform part of each storyline is written as the platform's script instead of straight into Dealdesk. Playing week N delivers that week's messages in order, spread over minutes at a chosen speed (e.g. one sim day per 10 s), each stamped with its scripted sim time.
- **Delivery:** a webhook `POST /api/ingest/platform` per message, signed with a shared secret (HMAC in `X-Platform-Signature`) and retried with backoff. Dealdesk also polls the platform's `GET /messages?since=<cursor>` every minute, to catch anything a webhook missed.
- **Mapping:** listing id → deal (stored on the deal); sender account → buyer through `BuyerIdentity(kind=platform)`; unknown accounts → review queue. Message id is the `external_id`.
- **Sending:** the platform's `POST /rooms/{id}/messages`, as the broker's account. The platform echoes the sent message back through the webhook; Dealdesk skips it as a duplicate.
- **Fault switches** on the platform: drop a webhook, deliver twice, deliver out of order, delete a message. They exercise the edge cases in §5.1 and §7.

**Email (real: Gmail).** Each broker connects their own mailbox (OAuth).
- Scopes: read-only and send, nothing else. Tokens stored encrypted, the key from the environment.
- First sync: the last 60 days of qualifying threads. After that: incremental from the last history id, polled every minute (push notifications later, if needed).
- **Only deal mail is read into Dealdesk.** A thread qualifies if a participant matches a buyer's or seller's email, or it carries a `Dealdesk` label. Nothing else is stored. Deal: the label `Dealdesk/<deal-slug>`, else a deal alias in the subject, else review.
- Quoted replies are stripped (F0.4). Message-ID is the `external_id`.
- **Time:** mail arrives in real time but the app runs on sim time. Ingested mail is stamped with the current sim time (F0.2); the real sent time is kept on the message.
- For the project: a dedicated test mailbox, with emails sent from fictional buyers' test addresses. No real buyer data.
- Testing mode only. If a sign-in expires, a banner asks the broker to reconnect; sync resumes from the last history id, so nothing is lost.

**Names in code.** Two integration adapters may use real product names: the Gmail importer and sender, and the WhatsApp chat-export importer and hand-off link (under `importers/` and `senders/`). They are the only places in code that may (exception approved 2026-12-22). The marketplace is never named: it stays "the platform". Transcripts are "video call transcripts".

#### F0.11 Reply channel and sending
**Job to be done:** "When a buyer asks me something, I want to answer where they asked, without leaving Dealdesk."
- **Reply channel**, one per buyer and deal: where Dealdesk sends replies.
  - Default: the channel of the buyer's latest inbound message on that deal (platform, email or chat app). A call doesn't change it.
  - **The buyer's request wins.** When the extractor finds a channel request ("email me at dana@…"), the step shows it: "Dana asked to move to email. Switch?" The broker confirms (principle 3). After that, a new message on another channel doesn't move it back until the buyer asks again.
  - The broker can set it on the deal page's buyer panel, or change it for one message in the composer.
  - Shown on every draft: "Reply on: Email (dana@…) · Dana asked on 12 Feb", linking to the quote.
- **Composer:** the draft (suggested or the broker's own words, F0.9), the reply channel, the recipient and **Send**. Email replies go into the buyer's existing thread; platform replies into the listing's chat room.
- **Send:** one click, then 5 seconds to undo before it goes out. On success Dealdesk logs an outbound `message` event with the provider's message id as `external_id`, which clears the R1 step at once; the sync's copy of the same message is skipped later.
- **WhatsApp (no API for personal accounts):** the button reads "Open in WhatsApp". Its click-to-chat link opens the buyer's chat with the text filled in (needs their phone number); the broker presses send there. Logged as outbound when clicked, marked `handed_off` because Dealdesk can't confirm it went. No number → copy only.
- **Failure:** the draft stays, an error says why (signed out, no address, provider error), nothing is logged. Never retried silently.
- **Guardrails:** the R8 collision warning and the "more than 2 firm touches this week" warning show in the composer; they never block. In demo mode Send is hidden.
- Only the acting broker's own connected accounts can send. A broker with no mailbox connected gets copy and `mailto:` for email.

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
The round-up is a **review, not a to-do list**: each thing appears once, as one line, with no step buttons. Drafts and actions are on Today; a line whose step has been dealt with since is greyed ("handled since").

1. **Buyers waiting on you.** Unanswered buyer-initiated messages and requests, plus open broker commitments, across all deals. Sorted by wait time and buyer tier. The draft reply is on Today.
2. **Seller items overdue.** One line per overdue checklist item (F0.8) or blocker logged by hand, with its age and the buyers waiting on it. The chase draft is on Today.
3. **Per-deal cards** sorted by urgency score (rule-based: waiting buyers × tier weight + blocker age + stall). The card says why it's high in words ("2 buyers waiting · seller item 12 days overdue"), not the score. Each card shows:
   - Week delta: new NDAs, buyer-initiated contacts, calls, offers, passes (vs last week)
   - Checklist progress (e.g. 6/9 received, 4 verified)
   - Top 3 buyers by tier, with the reason for each
   - Pass-reason themes this week
   - How many of its steps are open on Today, linking there
   - **Confidence pulse (1–5)**: "I know the next best step for this deal", on the 5 most urgent cards only. Asked on every card (about 20 a week), it gets clicked through rather than answered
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
| R9 | A call ended with promises from the broker (slice 2, `rules/v2`) | One step per promise, due on the date said, else in 2 sim-days; kept by a matching outbound message or `sent_document` (F4). These promises feed R9 instead of R1, so they aren't suggested twice |
| R10 | A buyer promise is past its due date (slice 2, `rules/v2`) | Friendly nudge (template draft) |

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
- **The work list:** every open step, suggested or taken on, in three groups: buyers waiting (R1; call follow-ups, R9, in slice 2), chase the seller (R3, R5), other suggestions. Taken-on steps first, then the longest wait. Snoozed steps stay out until their date.
- One compact row per step: who and what, the deal, days waited (orange after 14), and one main action: **Reply** or **Write to seller** opens the draft under the row (a `[placeholder]` is selected, and Copy warns while one is left); otherwise **I'll do it**. Then **Done**, and a "⋯" menu for snooze and dismiss.
- A summary line counts each group; with nothing open it says "Nothing needs you right now."
- When imports left something to review, a line under the summary gives the count and links to the queue. Log button (and `L`) always in the header.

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

### F4. Call summaries and follow-ups

**Job to be done:** "After a call, I want to know what the buyer wants, what I promised and what to do next, without listening again."

#### Input
- Video call transcripts (`.vtt`) delivered the way a video-call platform does it: a "transcript ready" webhook (`POST /api/ingest/transcript`) with meeting id, title, start time, participants (name, email) and the file. Simulated in slice 2: the seed writes 8–10 fictional transcripts into the storylines, delivered by playback. Transcripts can also be uploaded (F0.4).
- Matching: participants by email → buyer or broker; else speaker names from `<v Name>` tags; deal from a deal alias in the meeting title, else review. No speaker labels → "assign speakers" review (§7).
- Each cue id is the `external_id`; `line_ref` is the cue's `mm:ss`.

#### Summary (structured, from the rule extractor)
Shown on the call in the deal's activity and on the buyer's panel. Every line links to the moment it came from (principle 2). No generated prose (principle 4).
1. **Buyer intent:** one label, with the quotes that set it.

   | Label | Signals (any one sets it; a higher row wins) |
   |---|---|
   | Stepping back | Pass phrases ("not for us", "we'll step back"), or a strong objection with no follow-up asked |
   | Ready to offer | Offer or LOI talk, a price or structure proposed, "how do we move forward" |
   | Serious, still checking | Funds stated, ≥2 diligence questions, documents or a second call asked for |
   | Exploring | General questions only |
   | Not clear | No signal: review item, the broker picks |

   Conflicting signals (e.g. offer talk and a pass phrase) show both, flagged "Mixed signals". The label is *claimed*; the broker can change it (a `correction` event). Labels and their rules are versioned (`intent.v1`), stored with each summary.
2. **What was covered:** diligence topics asked, funds mentioned (claimed facts, F3), objections (pass-reason taxonomy), another call requested.
3. **Promises:** the broker's ("I'll send the cohort export by Friday") and the buyer's ("I'll send proof of funds next week"), with due dates when said.
4. **Next steps:** each one says who, what and why, e.g. "Send the cohort export to Dana: you promised on the 12 Feb call (14:32), due Fri 14 Feb". Each has **Follow up**, which opens the composer (F0.11) with a draft on the buyer's reply channel. Broker promises become R9 steps; buyer promises are watched by R10.

#### LLM version (ADR-001)
A prose summary, and better recall on speech, are the expected use for the LLM extractor. It runs behind the same interface, must pass the quote check, and is switched on for transcripts only if it beats the rules on the golden transcripts by ADR-001's bar. Until then, summaries are structured only.

## 7. Edge cases

| Area | Case | Behaviour |
|---|---|---|
| Import | Same file uploaded twice | Hash dedupe; no-op |
| Import | Chat export in a different date format (US vs UK, 12h vs 24h) | Parser tries known formats; if dates are ambiguous (e.g. 03/04), ask the broker once per file |
| Import | Multi-line messages / attachments ("<Media omitted>") | Continuation lines are joined to the previous message; attachments are logged as placeholders |
| Import | Email thread with quoted replies | Quoted text stripped so events aren't counted twice |
| Import | Transcript without speaker labels | Whole file goes to review: "assign speakers"; no extraction until assigned |
| Import | Sender not matched to any buyer | Asked in the preview: an existing buyer, a new buyer, not a buyer, or decide later (review queue) |
| Import | The same chat exported again later, overlapping the first | Only messages not already stored are added (per-message external id) |
| Import | Group chat (two or more buyers) | Refused for now: 1:1 chats only; the other senders can be marked "not a buyer" |
| Import | Messages dated after the sim's now | Stored, held in review; they become events only once the clock has passed them |
| Import | Chat export with media (`.zip`) | Not yet: export without media; the file names of attachments in a `.txt` export are kept and matched (F0.5) |
| Import | Message mentions 2 deals | Events go to the deal picked at upload; mentions of another deal's slug are flagged for review |
| Extraction | Money amount with no fund-context words | Ignored (avoids treating "$400k ARR" as funds) |
| Extraction | A fund word ruled out ("no outside financing needed") | Not counted as a financing type; the nearest fund word that is claimed is used |
| Extraction | "I'll pass it on" / "I'll pass this to my partner" | Not a pass |
| Extraction | A date relative to when it was said ("by Friday") | Read from the message's sent time; a question ("Shall I send it Friday?") is never a promise |
| Extraction | A quote that isn't in its message | The item goes to review (quote check), whichever extractor made it |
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
| Reply channel | Buyer writes on two channels the same day | The latest inbound wins, unless a confirmed buyer request set the channel |
| Reply channel | Buyer asks for email but gives no address and none is known | The proposal asks the broker for the address; until then, reply on the current channel |
| Sending | Provider refuses the send, or the broker is signed out | Draft kept, error shown, nothing logged |
| Sending | The sync later pulls in a message the broker sent from Dealdesk | Skipped by external id |
| Sending | Chat-app hand-off clicked but never sent | Logged as `handed_off`; the broker can mark it not sent (a `correction` event) |
| Live source | Webhook missed | Picked up by the next catch-up poll |
| Live source | Same message delivered twice, or out of order | De-duplicated by external id; shown in sent-time order |
| Live source | Message deleted on the platform | Event kept; a `correction` event marks it removed |
| Email | Thread includes someone who isn't a buyer or seller | Shown as "other participant"; never created as a buyer |
| Transcript | Broker promise with no due date | Due in 2 sim-days |
| Transcript | Mixed intent signals | Both shown, flagged "Mixed signals" |
| Demo | Viewer tries to write | All write endpoints return 403 in `DEMO_MODE`; UI hides write controls |

---

## 8. Architecture

```
React (Vite + TS + TanStack Query)
        │ REST/JSON
FastAPI (Pydantic v2) ──── Postgres 16 (SQLAlchemy 2 + Alembic, pg_trgm)
        │
        ├─ importers/  (email files, chat export, vtt, csv, platform, email provider)  → Message[]
        ├─ senders/    (platform, email provider, chat-app hand-off link)
        ├─ extract/    Extractor interface
        │     ├─ RuleExtractor   (default, MVP)
        │     └─ LLMExtractor    (stretch) ──► jobs table ──► worker ──► Ollama
        ├─ rules/       next-step triggers (versioned)
        ├─ qualification/  tiers (versioned)
        ├─ summaries/   call summaries + intent (versioned)
        └─ templates/   drafts + digest wording (Jinja)

sim/platform/  (dev only: the simulated marketplace, its own process; talks to the API only over HTTP)
```

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, pytest. Libraries: `email` (stdlib), `webvtt-py`, `dateparser`, `rapidfuzz` (typeahead/near matches), `jinja2`. Slice 2 also needs an HTTP client (`httpx`), the email provider's OAuth library and `cryptography` (token encryption); each is proposed for approval when its step starts.
- **Extractor interface:**
  ```python
  class Extractor(Protocol):
      name: str          # "rules" | "llm"
      version: str       # e.g. "rules_extractor.v2", "llm.qwen7b.extract-v2"
      def extract(self, messages: list[InputMessage], ctx: DealContext) -> list[ProposedItem]: ...

  class ProposedItem(BaseModel):
      kind: ItemKind         # diligence_question, call_requested, offer, pass, broker_promise,
                             # buyer_promise, funds, past_acquisition, reply_channel_request, document
      payload: dict          # what the kind needs: {"topic": "churn"}, {"amount": 230000}
      matched_text: str      # must appear word for word in the source
      line_ref: str          # "line 12", an email's file or id, or mm:ss
      extractor: str
      needs_review: bool
  ```
  `InputMessage(line_ref, role, sent_at, text, attachment?)` is what importers and golden files turn their messages into, so extractors and their evaluation never need the database. Each kind becomes an event, a fact or a step when accepted.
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
Seller(id, deal_id, name, notes, email?, phone?)   -- slice 2: to match seller mail and files
ChecklistTemplate(business_model, items_json, version)
ChecklistItem(id, deal_id, key, label, status[not_requested|requested|received|verified], requested_at, received_at, verified_at, note)
SellerBlocker(id, deal_id, kind, description, opened_at, resolved_at, source_ref)   -- logged by hand; overdue checklist items are derived
SellerRequest(id, buyer_id, checklist_item_id?, seller_blocker_id?, requested_at, logged_by_broker_id)   -- a buyer waiting on one item or blocker
Buyer(id, display_name, company, buybox_json, created_by)
BuyerIdentity(id, buyer_id, kind[platform|email|phone|chat|linkedin|name], value_normalised)
MergeRecord(id, survivor_id, merged_id, snapshot_json, by, at, undone_at)
SourceDocument(id, kind, sha256, raw, deal_id, uploaded_by, uploaded_at)
Message(id, doc_id, line_ref, sender_label, sent_at, text, attachment?, source_system, external_id, event_id?)   -- as written in the file; unique(source_system, external_id); at most one event per message
ReviewItem(id, kind[unmatched_sender|future_messages|unreadable_lines], status[open|done|dismissed], doc_id?, deal_id?, payload_json, created_at, resolved_at?, resolved_by?, resolution_json?)   -- slice 2; more kinds arrive with the extractor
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
-- slice 2
Connection(id, broker_id, provider, account, token_encrypted, cursor, status[ok|expired|revoked], connected_at)
ReplyChannel(buyer_id, deal_id, channel, address, set_by[default|buyer_request|broker], evidence_event_id?, set_at)   -- current value, derived from events
OutboundMessage(id, broker_id, buyer_id, deal_id, step_id?, channel, address, body, edited_from_suggestion, status[sent|handed_off|failed], external_id?, error?, sent_at[sim], sent_at_real)
CallSummary(id, event_id, intent, intent_evidence_json, items_json, extractor_version, intent_version)
SimClock(singleton: current_week, current_time)
```

New event types in slice 2: `buyer_promise`, `sent_document`, `reply_channel_set`. `Event` is **append-only**. Funnel metrics, engagement, attribution and digests are all *derived* from events. Corrections are new events (`type=correction`) or review actions, never in-place edits.

---

## 9. Seed data and evaluation harness

### Generator
`scripts/seed.py --seed 42 --weeks 8`
- 3 brokers (you + 2 fictional colleagues), ~20 deals for you and ~10 each for colleagues, spread across the 4 business models and 100K–500K.
- ~60 buyers with realistic buy-boxes, funds and history. ~15% deliberate duplicate identities across channels.
- An 8-week event timeline: NDAs, buyer-initiated threads, calls, passes with reasons, offers, checklist requests and receipts, 2 deals going to LOI, 1 withdrawn, 1 LOI falling through.
- The generator also **writes raw import files** (emails, chat exports, transcripts) for part of the timeline, so the import path is exercised, not just direct DB inserts.
- A fixed random seed means the same data every time, so the demo and tests are reproducible.
- **Slice 2:** `--live-platform` writes platform-channel events as the simulated platform's playback script instead of straight into the database (default seeding is unchanged, so tests stay stable). 8–10 fictional call transcripts are written into the storylines, delivered as "transcript ready" webhooks.
- **No real company, person or marketplace names.** The marketplace is called "the platform" or a fictional name.

### Golden scenarios (hand-written)
Real input files (a chat export, or `.eml` emails) and what a careful broker would log from them, one folder each under `backend/golden/`, with a `scenario.json`: who's who, the checklist, the expected items (message, kind, the fields that must match) and traps (messages that look like an item but aren't). `golden/README.md` has the format and a worked example. Loading is strict: a typo (an unknown kind, a line with no message) refuses the scenario instead of scoring the extractor wrong.

Two sets (built in slice 2, step 2):
- **dev** (6 scenarios, 3 chat, 3 email, written with the detectors): tuned against, so its score flatters them.
- **held_out** (4 or more, written by Nigel from real-world experience, anonymised, without looking at the detectors): never tuned against, and Claude never reads it. The precision bar is checked here.

Expected tier and next-step outputs join when F3 and the rule changes need them. Scenarios to cover over time:
- Serious SaaS operator asks churn and CAC questions over email → tier A once funds are verified
- Buyer claims $1M cash on a call but ghosted 2 firm deals → capped / Unqualified
- E-com deal gets 3 "inventory cycle / financials unverified" passes → R5 fires
- Same buyer appears as a platform user, a Gmail address and a WhatsApp number → merge suggestion
- Spoken transcript: "we've put aside about four hundred grand, rest we'd finance" → tests recall on speech
- "$400k ARR" in a buyer message → must **not** become a funds fact
- Buyer on the platform writes "can you email me the P&L at …" → reply-channel request proposed; the reply goes by email
- Call transcript: broker says "I'll send the cohort export by Friday", buyer asks about LOI terms → R9 step due Friday; intent "Ready to offer"

Each scenario covers at least one of: email, chat, transcript, platform message.

### Evaluation harness
`python scripts/eval_extractors.py [--extractor rules] [--set dev|held_out] [--no-save]` (built in slice 2, step 2; an `llm` extractor joins if it's built)
- Runs the extractor over each set and pairs its proposals with the expected items, one to one: same message, same kind, every listed field equal. A paired proposal is a hit, an unpaired one a false positive, an unpaired expectation a miss. A right kind with a wrong field is both, marked "wrong field". Proposals sent to review count like any other.
- Reports **precision, recall and F1 per input type and per item kind**, how many went to review, and mean extraction time (later, for LLM: quote-check failures).
- The report is saved to `docs/eval/YYYY-MM-DD-<extractor version>.md`, so results become evidence in ADR-001. The dev set lists every wrong and missed item; **the held-out set is numbers only**, so reading the report can't tune to it.
- Runs in CI as pytest: rule precision ≥0.9 on chats and on emails in the held-out set (skipped until the set exists), and the same floor on the dev set, so changes to keyword lists can't quietly reduce precision.
- **Results so far (dev set):** v1 had precision 0.82 on chats and 0.85 on emails (recall 0.74); after tuning, `rules_extractor.v2` has 1.00 and 0.93. On the seed's 687 messages, v2 proposes the same items as v1. The held-out score is still to come.

---

## 10. Delivery plan

No fixed timebox (v3). Work proceeds slice by slice (§5), one reviewed change at a time, and
favours getting each piece right over speed. Slice 2 is planned below; slice 3 when slice 2 is
done.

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
steps, and acting on a step changes what the next digest shows. ✅ Done (2026-12-22).

### Slice 2 build order

| # | Step | Done when |
|---|---|---|
| 1 | Importer core + chat-export import + review queue (F0.4, F0.6) | A chat export imports with senders matched or asked; a sender left for later lands in review; importing it again adds nothing |
| 2 | Rule extractor + golden scenarios + evaluation harness (F0.5, §9) | Precision ≥0.9 on email and chat golden files, checked in CI. Built (2026-12-23); the bar waits for the held-out set |
| 2½ | Run the extractor on imports | Planned before step 3. An imported message already has a `message` event, and a second, typed event would count the contact twice (F1 funnel) and confuse R1; likely one event per message, typed by what the extractor found, with the rest proposed |
| 3 | Transcripts, call summaries, R9 and R10 (F4) | A delivered transcript shows intent, promises and next steps, each linked to its timestamp; Follow up opens a draft |
| 4 | Reply channel + composer (F0.11), with chat-app hand-off and copy | Replying from a step logs the outbound event and clears it; a buyer's channel request can be confirmed |
| 5 | Simulated platform: listings, chat page, playback, webhook ingest, sending back (F0.10) | Playing a week puts buyer messages on Today within seconds; a reply sent from Dealdesk shows in the platform chat; dropped and doubled webhooks lose or double nothing |
| 6 | Real email: connect, sync, send (F0.10) | A test buyer's email shows as waiting; the reply lands in their thread; reconnecting after an expired sign-in resumes the sync |
| 7 | F3 buyer qualification, with R2, R4, R6 | Planned in detail when reached |

**Slice 2 exit check:** play all 8 simulated weeks with live playback. Buyer messages arrive from
the platform, email and chat exports; calls produce summaries with follow-ups; each reply goes
out from Dealdesk on the buyer's reply channel; Today and the digests reflect all of it.

---

## 11. Open questions

- ~~**Q1:**~~ **Decided 2026-12-19, revised 2026-12-22:** slice 2 adds live sources behind the `Importer` interface: a simulated marketplace and real email (one provider, a test mailbox). Transcripts are simulated; personal chat apps stay file-based. See §5.1 and ADR-003.
- **Q2:** If the LLM stretch goes ahead, which local model? Benchmark 2–3 candidates on the golden set (accuracy vs latency on your machine) and record the choice in ADR-001.
- **Q3:** Everything is shared firm-wide. For the case study, write up what you'd change for a real deployment (PDPA consent, retention, access logs, and consent to record calls). Real mailbox access is limited to deal mail (F0.10), but a deployment would still need a retention policy for it.
- ~~**Q4:**~~ **Decided:** Nigel records the old-workflow confidence baseline (1–5 per deal, same wording as the pulse) in `docs/baseline.md` **before** simulated week 1, so hindsight doesn't skew it.
- ~~**Q5:**~~ **Decided 2026-12-22:** shorthand wasn't natural for brokers; the form is the way to log (F0.3). Still worth testing the form with 1–2 broker friends.
- ~~**Q6:**~~ **Decided 2026-12-22:** the names exception covers the WhatsApp adapter as well as Gmail's, so the hand-off opens the buyer's chat directly. The marketplace stays unnamed.
- ~~**Q7:**~~ **Decided 2026-12-22:** F3 stays last in slice 2, after the live sources.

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

### ADR-003 (seed): The broker sends from Dealdesk, on the buyer's channel
- **Context:** Switching between apps to reply is the cost S2 measures, and a copied draft still needs the switch. Principle 1 banned sending because the old tool's auto-messages hurt trust.
- **Options:** (a) drafts only (copy, or open the broker's own client); (b) the broker sends from Dealdesk, on the channel the buyer used, one reviewed message at a time; (c) automatic sends for routine replies.
- **Decision:** (b). The old tool failed by speaking for the broker, so (c) stays out. Every send is one broker click on a message they saw, with 5 seconds to undo.
- **Consequences:** real integrations are needed (Q1 revised); every send is logged, so the spam guardrail becomes exact; production would need the email provider's review; personal chat apps get a hand-off link, not a send.
- **How we'd know we were wrong:** buyers push back on volume or tone; firm touches per buyer per week rise; brokers send suggested drafts unedited at a high and rising rate.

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
| 11 | **Where automation stops: draft, send, or send on its own** | Composer, ADR-003 | Time saved for the broker vs the trust lost when a tool speaks for them | **Drawing the automation line from user evidence**, and guarding it with a metric |

**Suggested showcase format:** a case study with (1) the problem and evidence from the PRD, (2) the principles, (3) 3–4 decision records with real numbers (e.g. "rules reached 0.93 precision / 0.48 recall on transcripts; the LLM raised recall to 0.81 at 0.88 precision and 12 s per file, so it was enabled for transcripts only"), (4) the S1/S2 results, and (5) what you'd do next.
