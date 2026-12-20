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

const DOLLARS = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

/** "Mon 4 Jan 2027" */
export function simDate(iso: string): string {
  return SIM_DATE.format(new Date(iso));
}

/** "Mon 4 Jan", for dates that are clearly this year */
export function simDay(iso: string): string {
  return SIM_DAY.format(new Date(iso));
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
