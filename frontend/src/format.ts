// How values are shown: money, sim dates, and labels for stages and business models.

import type {
  BlockerKind,
  CampaignType,
  Channel,
  ChecklistStatus,
  Conclusion,
  DismissReason,
  FunnelMetric,
  LogType,
} from "./api";

const SIM_DATE = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC", // sim times are UTC; don't shift them into the browser's zone
});

const SIM_DAY = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

const SIM_DAY_TIME = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

const SIM_DATE_TIME = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

const COUNT = new Intl.NumberFormat("en-US");

const DOLLARS = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

/** "Mon 4 Jan 2027" */
export function simDate(iso: string): string {
  return SIM_DATE.format(new Date(iso));
}

/**
 * "Mon 4 Jan", or "Mon, 30 Nov 2026" when the date falls in a different year from `now`
 * (the sim clock's time). Without `now` the year is never shown.
 */
export function simDay(iso: string, now?: string): string {
  const date = new Date(iso);
  return (otherYear(date, now) ? SIM_DATE : SIM_DAY).format(date);
}

/** "Tue 5 Jan, 14:00", or "Mon, 28 Dec 2026, 09:00" in a different year from `now` */
export function simDayTime(iso: string, now?: string): string {
  const date = new Date(iso);
  return (otherYear(date, now) ? SIM_DATE_TIME : SIM_DAY_TIME).format(date);
}

function otherYear(date: Date, now: string | undefined): boolean {
  return now !== undefined && date.getUTCFullYear() !== new Date(now).getUTCFullYear();
}

/** "1,284" */
export function count(n: number): string {
  return COUNT.format(n);
}

/** A share as a whole percentage: 0.6 -> "60%" */
export function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

/** "$280,000", or "–" when unknown */
export function money(amount: number | null): string {
  return amount === null ? "–" : DOLLARS.format(amount);
}

export const STAGES: Record<string, { label: string; color: string }> = {
  onboarding: { label: "Onboarding", color: "yellow" },
  live: { label: "Live", color: "green" },
  loi: { label: "LOI", color: "blue" },
  dd: { label: "Due diligence", color: "violet" },
  closed_won: { label: "Closed (sold)", color: "teal" },
  closed_lost: { label: "Closed (lost)", color: "red" },
  withdrawn: { label: "Withdrawn", color: "gray" },
};

export const MODELS: Record<string, string> = {
  ecom: "E-commerce",
  saas: "SaaS",
  content: "Content",
  agency: "Agency",
};

export const EVENT_TYPES: Record<string, string> = {
  nda_signed: "NDA signed",
  message: "Message",
  call: "Call",
  meeting: "Meeting",
  diligence_question: "Diligence question",
  call_requested: "Call requested",
  offer: "Offer",
  pass: "Pass",
  open_ask_on_broker: "Broker promised",
  note: "Note",
  correction: "Correction",
};

// Typed by their unions, so a missing label fails the type-check and forms can list them all.
export const METRICS: Record<FunnelMetric, string> = {
  nda_signed: "NDA signed",
  buyer_initiated_contact: "Buyer-initiated contact",
  call_held: "Call held",
  offer: "Offer / LOI",
};

export const CAMPAIGN_TYPES: Record<CampaignType, string> = {
  listing_copy: "Listing copy",
  email_blast: "Email blast",
  external_post: "External post",
  direct_outreach: "Direct outreach",
};

export const CONCLUSIONS: Record<Conclusion, { label: string; color: string }> = {
  supported: { label: "Supported", color: "green" },
  not_supported: { label: "Not supported", color: "red" },
  inconclusive: { label: "Inconclusive", color: "gray" },
};

export const CHANNELS: Record<Channel, string> = {
  platform: "Platform",
  email: "Email",
  whatsapp: "WhatsApp",
  phone: "Phone",
  linkedin: "LinkedIn",
  other: "Other",
};

// The log form's type buttons, in the order brokers meet them in a deal.
export const LOG_TYPES: { value: LogType; label: string }[] = [
  { value: "note", label: "Note" },
  { value: "call", label: "Call" },
  { value: "message", label: "Message" },
  { value: "meeting", label: "Meeting" },
  { value: "diligence_question", label: "Question" },
  { value: "nda_signed", label: "NDA signed" },
  { value: "offer", label: "Offer" },
  { value: "pass", label: "Pass" },
];

export const PASS_REASONS: Record<string, string> = {
  valuation: "valuation",
  financials_unverified: "financials unverified",
  customer_concentration: "customer concentration",
  supplier_dependence: "supplier dependence",
  owner_dependence: "owner dependence",
  declining_trend: "declining trend",
  model_or_niche_fit: "model or niche fit",
  deal_size: "deal size",
  timing: "timing",
  other: "other",
};

export const BLOCKER_KINDS: Record<BlockerKind, string> = {
  financials: "Financials",
  documents: "Documents",
  access: "Access",
  seller_responsiveness: "Seller unresponsive",
  other: "Other",
};

export const CHECKLIST_STATUSES: Record<ChecklistStatus, { label: string; color: string }> = {
  not_requested: { label: "Not requested", color: "gray" },
  requested: { label: "Requested", color: "orange" },
  received: { label: "Received", color: "blue" },
  verified: { label: "Verified", color: "green" },
};

// --- next steps (F2) ---

/** What each rule is about, in a few words: a step's label next to its wording. */
export const DISMISS_REASONS: Record<DismissReason, string> = {
  not_relevant: "Not relevant",
  already_done: "Already done",
  wrong_data: "Wrong data",
  bad_timing: "Bad timing",
};

/** The calendar date `days` after a sim time, as the API takes it: "2027-01-25". */
export function simDatePlus(iso: string, days: number): string {
  const date = new Date(iso);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** Figures that line up in columns and never break across lines. */
export const FIGURE = { fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" } as const;

/** Whole days from `earlier` to `now` (both ISO times, e.g. an event and the sim clock). */
export function daysBetween(earlier: string, now: string): number {
  return Math.max(0, Math.floor((Date.parse(now) - Date.parse(earlier)) / 86_400_000));
}

/** "1 day", "55 days" */
export function days(n: number): string {
  return `${n} ${n === 1 ? "day" : "days"}`;
}

/** Waiting or quiet for longer than this many days is shown in orange: worth a look. */
export const STALE_DAYS = 14;
