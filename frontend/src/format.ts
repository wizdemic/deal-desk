// How values are shown: money, sim dates, and labels for stages and business models.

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

export const CHECKLIST_STATUSES: Record<string, { label: string; color: string }> = {
  not_requested: { label: "Not requested", color: "gray" },
  requested: { label: "Requested", color: "orange" },
  received: { label: "Received", color: "blue" },
  verified: { label: "Verified", color: "green" },
};
