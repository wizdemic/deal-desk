// Talking to the Dealdesk API: one fetch wrapper, and the shapes of its responses.
// The shapes mirror the Pydantic models in backend/dealdesk/api/*.py; keep them in step.

export type Broker = { id: number; name: string; email: string };

export type Clock = {
  current_week: number; // the last week that has fully happened
  sim_now: string; // ISO time: 00:00 on the Monday after current_week
};

export type AdvanceResult = Clock & { released: Record<string, number> };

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

export type ChecklistItem = {
  key: string;
  label: string;
  status: "not_requested" | "requested" | "received" | "verified";
  requested_at: string | null;
  received_at: string | null;
  verified_at: string | null;
};

export type ListingCopy = {
  name: string;
  headline: string | null;
  hypothesis: string;
  started_at: string;
  ended_at: string | null; // null while it's the live version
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
  listing_copies: ListingCopy[];
  stage_history: StageChange[];
  recent_events: DealEvent[];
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
  method?: "GET" | "POST";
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
  if (Array.isArray(detail)) return detail.map((problem) => problem?.msg ?? "").join("; ");
  return null;
}
