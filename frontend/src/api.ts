// Talking to the Dealdesk API: one fetch wrapper, and the shapes of its responses.
// The shapes mirror the Pydantic models in backend/dealdesk/api/*.py; keep them in step.

export type Broker = { id: number; name: string; email: string };

export type Clock = {
  current_week: number; // the last week that has fully happened
  sim_now: string; // ISO time: 00:00 on the Monday after current_week
};

export type AdvanceResult = Clock & {
  released: Record<string, number>; // scripted changes applied, by kind
  steps: Record<string, number>; // next steps created, refreshed, woken, resolved, done
  digests: number; // weekly digests frozen
};

export type Person = { id: number; name: string };

export type DealRow = {
  id: number;
  slug: string;
  name: string;
  business_model: string;
  stage: string;
  asking_price: number | null;
  owner: Person;
  ndas: number;
  offers: number;
  passes: number;
  last_activity_at: string | null; // when the latest event on the deal happened
};

export type ChecklistStatus = "not_requested" | "requested" | "received" | "verified";

export type ChecklistItem = {
  key: string;
  label: string;
  status: ChecklistStatus;
  requested_at: string | null;
  received_at: string | null;
  verified_at: string | null;
  wanted_by: Person[]; // buyers waiting on it
};

export type ListingCopy = {
  name: string;
  headline: string | null;
  hypothesis: string;
  started_at: string;
  ended_at: string | null; // null while it's the live version
};

export type BlockerKind = "financials" | "documents" | "access" | "seller_responsiveness" | "other";

export type Blocker = {
  id: number;
  kind: BlockerKind;
  description: string;
  opened_at: string;
  resolved_at: string | null; // null while open
  logged_by: Person;
  wanted_by: Person[]; // buyers waiting on it
};

export type StageChange = { from_stage: string | null; to_stage: string; at: string; by: Person };

export type DealEvent = {
  id: number;
  occurred_at: string;
  week: number; // sim week it happened in; 0 means before the simulation started
  late: boolean; // arrived after the week it happened in had ended
  type: string;
  channel: string | null;
  direction: "inbound" | "outbound" | null;
  buyer: Person | null;
  logged_by: Person;
  note: string | null;
  pass_reason: string | null;
  details: Record<string, unknown>;
};

export type Deal = {
  id: number;
  slug: string;
  name: string;
  niche: string | null;
  business_model: string;
  stage: string;
  asking_price: number | null;
  ttm_revenue: number | null;
  ttm_profit: number | null;
  owner: Person;
  checklist: { total: number; received: number; verified: number; items: ChecklistItem[] };
  blockers: Blocker[]; // open ones first (oldest first), then resolved (newest first)
  listing_copies: ListingCopy[];
  stage_history: StageChange[];
  recent_events: DealEvent[];
};

type TokenKind =
  | "buyer"
  | "deal"
  | "type"
  | "direction"
  | "channel"
  | "topic"
  | "campaign"
  | "note"
  | "unknown";

export type QuickLogToken = {
  text: string;
  start: number; // character offsets in the typed line
  end: number;
  kind: TokenKind;
  value: string | null;
  problem: string | null;
};

export type QuickLogMatch = {
  typed: string;
  status: "found" | "ambiguous" | "new" | "not_found";
  id: number | null;
  label: string | null;
  candidates: { id: number; label: string; handle: string }[];
};

export type QuickLogPreview = {
  tokens: QuickLogToken[];
  buyer: QuickLogMatch | null;
  deal: QuickLogMatch | null;
  campaign: QuickLogMatch | null;
  entry: {
    type: string | null;
    direction: "inbound" | "outbound" | null;
    channel: string | null;
    topic: string | null;
    amount: number | null;
    pass_reason: string | null;
    note: string | null;
  };
  problems: string[]; // what stops saving
  creates_buyer: boolean; // saving needs create_buyer: true
  ok: boolean;
};

export type QuickLogSaved = { event_id: number; buyer: Person | null; created_buyer: boolean };

// The log form (POST /log): what happened, as picked. A left-out direction or channel takes the
// type's default on the server (the shorthand's defaults).
export type LogType =
  | "note"
  | "call"
  | "message"
  | "meeting"
  | "diligence_question"
  | "nda_signed"
  | "offer"
  | "pass";
export type Channel = "platform" | "email" | "whatsapp" | "phone" | "linkedin" | "other";
export type LogInput = {
  type: LogType;
  buyer_id?: number;
  new_buyer?: string; // a buyer to create, by name, instead of buyer_id
  deal?: string; // slug
  direction?: "inbound" | "outbound";
  channel?: Channel;
  topic?: string; // questions
  amount?: number; // offers, whole dollars
  pass_reason?: string; // passes
  campaign_id?: number;
  note?: string;
};
export type LogSaved = QuickLogSaved; // the same reply as the shorthand's

export type BuyerOption = { id: number; name: string; company: string | null }; // GET /buyers

// --- F1 campaign tracker (backend/dealdesk/api/tracker.py) ---

export type CampaignType =
  "listing_copy" | "email_blast" | "external_post" | "direct_outreach";
export type FunnelMetric =
  "nda_signed" | "buyer_initiated_contact" | "call_held" | "offer";
export type ExpectedDirection = "increase" | "decrease";
export type Conclusion = "supported" | "not_supported" | "inconclusive";

export type Confounders = {
  price_changed: boolean;
  seasonal: boolean;
  overlapping_campaign: boolean; // another campaign ran at the same time
};

export type Campaign = {
  id: number;
  type: CampaignType;
  name: string;
  handle: string; // what quick-log takes after camp:
  headline: string | null;
  teaser: string | null;
  description: string | null;
  segment: string | null; // who an email blast went to
  hypothesis: string;
  expected_metric: FunnelMetric;
  expected_direction: ExpectedDirection;
  started_at: string;
  ended_at: string | null;
  // baseline: a deal's first copy version, nothing to compare with; open: awaiting a conclusion
  status: "baseline" | "open" | "concluded";
  conclusion: Conclusion | null;
  conclusion_note: string | null;
  confounders: Confounders;
  created_by: Person;
};

export type FunnelStage = {
  metric: FunnelMetric;
  count: number;
  rate: number | null; // share of n (0-1); null when n is 0
  low: number | null; // 95% Wilson interval
  high: number | null;
};

export type Funnel = {
  n: number; // NDAs (copy versions) or buyers touched (other campaigns)
  stages: FunnelStage[];
  pass_reasons: { reason: string; count: number }[]; // most common first
};

export type Verdict =
  | "too_short" // a version ran under 3 days
  | "not_a_rate" // NDA hypotheses: compare NDAs per week, no interval
  | "not_enough_evidence" // n < 15 in either version, or the intervals overlap
  | "clearly_higher"
  | "clearly_lower";

export type CopyVersion = {
  campaign: Campaign;
  live_days: number;
  too_short: boolean;
  ndas_per_week: number;
  funnel: Funnel;
  vs_previous: {
    metric: FunnelMetric;
    verdict: Verdict;
    as_expected: boolean | null; // a clear change in the hypothesis's direction
  } | null; // null for the first version
};

export type Touch = { campaign_id: number; campaign_name: string; at: string };

export type NdaWeek = {
  week: number; // sim week; 0 and -1 are the history weeks before week 1
  starts_at: string;
  ndas: { campaign_id: number | null; count: number }[]; // per copy version; zeros left out
};

export type Tracker = {
  funnel_version: number;
  now: string; // the sim time the numbers were computed at
  copy_versions: CopyVersion[]; // oldest first
  unattributed_ndas: number;
  ndas_by_week: NdaWeek[]; // every week from the first copy version (or NDA) to now
  campaigns: { campaign: Campaign; funnel: Funnel }[]; // every other campaign, oldest first
  attribution: { buyer: Person; first: Touch; last: Touch }[];
};

export type CampaignRow = Campaign & {
  deal_slug: string;
  deal_name: string;
  owner: Person;
};

export type CampaignInput = {
  type: CampaignType;
  name: string;
  hypothesis: string;
  expected_metric: FunnelMetric;
  expected_direction: ExpectedDirection;
  copy?: { headline: string; teaser?: string; description?: string }; // listing copy only
  segment?: string; // email blast only
  recipient_buyer_ids?: number[]; // email blast or direct outreach
};

export type ConclusionInput = {
  conclusion: Conclusion;
  note?: string;
  confounders: Confounders;
};

// --- F2 next steps and weekly digest (backend/dealdesk/api/steps.py, digests.py) ---

export type RuleId = "R1" | "R2" | "R3" | "R4" | "R5" | "R6" | "R7" | "R8";
export type StepStatus = "proposed" | "accepted" | "done" | "dismissed" | "snoozed" | "resolved";
export type DismissReason = "not_relevant" | "already_done" | "wrong_data" | "bad_timing";

export type Step = {
  id: number;
  rule_id: RuleId;
  rules_version: string;
  deal: { slug: string; name: string };
  buyer: Person | null;
  wording: string;
  draft: string | null; // the suggested message; null for R7 and R8
  draft_edited: string | null; // the broker's own words for it, once saved
  draft_edited_at: string | null;
  evidence: { kind: "event" | "checklist_item" | "seller_blocker" | "touch"; id: number }[];
  status: StepStatus;
  dismiss_reason: DismissReason | null;
  snooze_until: string | null;
  since: string | null; // when the oldest event behind it happened: a wait's start
  created_at: string; // when Dealdesk proposed it
  status_changed_at: string | null;
};

export type StepInput =
  | { status: "proposed" | "accepted" | "done" }
  | { status: "dismissed"; dismiss_reason: DismissReason }
  | { status: "snoozed"; snooze_until: string }; // a date, "2027-01-25"

type DealRef = { slug: string; name: string };

export type WeekCounts = {
  ndas: number;
  contacts: number; // buyer-initiated
  calls: number;
  offers: number;
  passes: number;
};

export type PassTheme = { reason: string; count: number };

export type DealCard = {
  deal: DealRef;
  stage: string;
  urgency: { score: number; waiting: number; oldest_seller_days: number; stalled: boolean };
  this_week: WeekCounts;
  last_week: WeekCounts;
  checklist: { total: number; received: number; verified: number };
  engaged: { buyer: Person; contacts: number; questions: number; calls: number }[];
  pass_themes: PassTheme[]; // passes that arrived this week, most common first
  steps: { id: number; rule_id: RuleId; wording: string; status: StepStatus }[]; // as frozen
};

export type DigestPayload = {
  digest_version: string;
  urgency_version: string;
  week: number;
  now: string;
  waiting: {
    deal: DealRef;
    buyer: Person;
    waiting_for: "reply" | "promise";
    asked: string;
    since: string;
    hours: number;
    note: string | null;
    topic: string | null;
    wording: string;
    draft: string;
    step_id: number | null;
    also_waiting_on: string[]; // items and blockers this buyer awaits from the seller
  }[]; // longest wait first
  seller: {
    deal: DealRef;
    items: { label: string; days: number; buyers: string[] }[]; // buyers waiting on each
    blockers: { description: string; days: number; buyers: string[] }[];
    wording: string;
    draft: string;
    step_id: number | null;
  }[]; // oldest first
  deals: DealCard[]; // most urgent first
  stalled: { deal: DealRef; quiet_days: number; wording: string }[];
  objections: { deal: DealRef; reasons: PassTheme[]; wording: string; draft: string }[];
};

export type DigestRow = { week: number; created_at: string };

export type Digest = DigestRow & {
  rules_version: string;
  late_events: number; // happened this week, arrived after the digest was made
  pulse_open: boolean; // the latest week: the pulse can still be answered
  pulses: Record<string, number>; // deal slug -> 1-5
  payload: DigestPayload;
};

// --- chat imports and the review queue (backend/dealdesk/api/imports.py, review.py) ---

// Who a chat's sender is. "buyer" names an existing buyer, "new_buyer" creates one.
export type SenderRole = "you" | "buyer" | "new_buyer" | "skip" | "later";

export type ChatFile = {
  filename: string;
  content_base64: string;
  day_first?: boolean; // only once the preview has asked
};

export type ChatPreview = {
  filename: string;
  needs_date_order: boolean; // every date reads both ways: ask, then preview again
  already_imported: { deal: string | null; uploaded_at: string } | null; // this very file
  messages: number;
  new_messages: number; // not already brought in by an earlier, overlapping export
  future_messages: number; // dated after the sim's now: they go to review
  first_at: string | null;
  last_at: string | null;
  senders: {
    label: string;
    messages: number;
    is_phone: boolean;
    suggested: "you" | "buyer" | null; // recognised by Dealdesk
    buyer: Person | null; // the recognised buyer
  }[]; // most messages first
  problems: string[]; // lines that couldn't be read: they go to review
};

export type SenderAnswer = {
  label: string;
  role: SenderRole;
  buyer_id?: number; // with "buyer"
  new_buyer_name?: string; // with "new_buyer"
};

export type ChatImported = {
  duplicate: boolean; // the same file was imported before: nothing was written
  messages: number;
  events: number; // added to the deal's activity
  review: ReviewKind[]; // what went to the review queue
  new_buyer: Person | null;
};

export type ReviewKind = "unmatched_sender" | "future_messages" | "unreadable_lines";

export type ReviewItem = {
  id: number;
  kind: ReviewKind;
  deal: DealRef;
  filename: string;
  created_at: string;
  sender_label: string | null; // unmatched_sender: who to identify
  is_phone: boolean | null;
  buyer: Person | null; // future_messages: the chat's buyer, once known
  messages: number; // how many messages the item is about
  latest_at: string | null; // future_messages: the clock must pass this to keep them
  sample: { sender: string; sent_at: string; text: string; attachment: string | null }[];
  problems: string[]; // unreadable_lines
};

/** The API answered with an error status; `message` is its explanation. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Options = {
  brokerId?: number; // sent as X-Broker-Id: who is acting (stands in for login)
  method?: "GET" | "POST" | "PUT";
  body?: unknown; // sent as JSON
};

/** Call `/api{path}` and return the JSON reply, or throw an ApiError. */
export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const headers = new Headers();
  if (options.brokerId !== undefined) headers.set("X-Broker-Id", String(options.brokerId));
  if (options.body !== undefined) headers.set("Content-Type", "application/json");

  const response = await fetch(`/api${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (!response.ok) {
    const reply = await response.json().catch(() => null);
    throw new ApiError(response.status, explain(reply) ?? response.statusText);
  }
  return (await response.json()) as T;
}

/** FastAPI errors carry `detail`: a sentence from us, or a list of validation problems. */
function explain(reply: unknown): string | null {
  if (typeof reply !== "object" || reply === null || !("detail" in reply)) return null;
  const { detail } = reply;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // Pydantic prefixes our own validation sentences with "Value error, ": drop it.
    const clean = (problem: { msg?: unknown }) =>
      String(problem?.msg ?? "").replace(/^Value error, /, "");
    return detail.map(clean).join("; ");
  }
  return null;
}
