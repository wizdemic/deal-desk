// Worst-case data for the Deals table, shaped exactly like the API's DealRow.
// Every value is plausible for a brokerage, or the limit of its database column.

import type { Broker, DealRow } from "../../api";

/** The acting brokers: ids 1-3 so whichever one is remembered in the browser matches. */
export const WORST_BROKERS: Broker[] = [
  { id: 1, name: "Aleksandra Wiśniewska-Kowalczyk", email: "aleksandra@dealdesk.test" },
  { id: 2, name: "Jo", email: "jo@dealdesk.test" },
  { id: 3, name: "Christopher Alexander Montgomery III", email: "chris@dealdesk.test" },
];

const [ALEKSANDRA, JO, CHRISTOPHER] = WORST_BROKERS.map(({ id, name }) => ({ id, name }));

function row(id: number, fields: Partial<DealRow>): DealRow {
  return {
    id,
    slug: `worst-${id}`,
    name: "Bluepine Sync",
    business_model: "saas",
    stage: "live",
    asking_price: 280_000,
    owner: ALEKSANDRA,
    ndas: 9,
    offers: 0,
    passes: 1,
    last_activity_at: "2027-01-02T17:35:00Z",
    ...fields,
  };
}

// Failures spread across the first rows, as real data mixes them (sorted by name like the API).
export const WORST: DealRow[] = [
  row(1, {
    // A broker's full listing title: long, with an ampersand and a dash.
    name: "Copperleaf & Hollowbrook Specialty Coffee Roasters — Subscription Club with UK & EU Wholesale Accounts",
    business_model: "ecom",
    stage: "dd",
    asking_price: 12_500_000,
    owner: CHRISTOPHER,
    ndas: 1284,
    offers: 27,
    passes: 340,
  }),
  row(2, {
    name: "Ivy", // a real three-letter brand: a tiny click target
    business_model: "content",
    stage: "closed_lost",
    asking_price: null, // price not set yet
    owner: JO,
    ndas: 0,
    offers: 0,
    passes: 0,
    last_activity_at: null, // listed, never touched
  }),
  row(3, {
    name: "InvoiceFlowAutomationSuitePro", // one unbreakable CamelCase product name
    business_model: "saas",
    stage: "closed_won",
    asking_price: 9_999_999_999, // the Numeric(12,2) column's maximum
    ndas: 1,
    offers: 1,
    passes: 1,
    last_activity_at: "2026-11-30T09:00:00Z", // last year: "Mon 30 Nov" reads as the future
  }),
  row(4, {
    name: "Ærøskøbing Knitwear Co. — Đặng Thị Ngọc Hân's 王秀英 collaboration line",
    business_model: "ecom",
    stage: "onboarding",
    owner: CHRISTOPHER,
    last_activity_at: "2025-06-12T08:00:00Z", // stale for over a year
  }),
  row(5, {
    name: "🌿 Plant Journal",
    business_model: "agency",
    stage: "on_hold", // a stage the frontend doesn't know yet (added to the API later)
    asking_price: 0,
  }),
  row(6, {
    name: "<b>Bold</b> &amp; Brash Media", // markup in data: must render as literal text
    business_model: "content",
    stage: "withdrawn",
    owner: JO,
  }),
  row(7, {
    name: "Saltgrove Outdoor Trail Guides, Gear Reviews and Affiliate Newsletter Network: three sites sold together as one portfolio including an email list of 48,000 subscribers and a video channel",
    business_model: "content",
    stage: "loi",
    asking_price: 1_250_000,
    ndas: 312,
    offers: 4,
    passes: 1_090,
  }),
  row(8, { name: "Bluepine Sync", stage: "live" }), // identical names: two different deals
  row(9, { name: "Bluepine Sync", stage: "live", owner: JO, slug: "worst-9-other-sync" }),
];

export const ONE: DealRow[] = [row(1, { ndas: 1, offers: 1, passes: 1 })];

/** A large firm's book, unpaginated: the API returns every row. */
export const THOUSAND: DealRow[] = Array.from({ length: 1000 }, (_, i) =>
  row(i + 1, {
    name: `Portfolio deal ${String(i + 1).padStart(4, "0")}`,
    business_model: ["ecom", "saas", "content", "agency"][i % 4],
    stage: ["live", "live", "live", "loi", "dd", "withdrawn"][i % 6],
    asking_price: 100_000 + ((i * 37_000) % 400_000),
    owner: [ALEKSANDRA, JO, CHRISTOPHER][i % 3],
    ndas: (i * 7) % 60,
  }),
);
