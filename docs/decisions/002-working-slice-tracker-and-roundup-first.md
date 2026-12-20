# ADR-002: Ship the campaign tracker and weekly round-up first, as a working slice

- **Status:** Accepted
- **Date:** 2026-12-20
- **Decided by:** Nigel
- **Related:** SPEC.md §5, §6 (F2), §10; ADR-001

## Context

The original plan built layer by layer over a 3–4 week timebox: the full schema, then seed data,
imports and extraction, then all three features, then the frontend. After the schema was done,
nothing was usable yet, and most features depended on several layers that didn't exist.

The PRD lists three features in order: (1) the campaign and copy tracker, (2) the weekly
round-up with next steps, (3) buyer qualification.

## Options considered

| Option | For | Against |
|---|---|---|
| **(a) Keep building layer by layer** | Follows the spec as written; each layer complete before the next | Nothing to click or test with brokers for a long time; risk of building layers the features don't need |
| **(b) Working slice of F1 + F2, server-rendered pages** | Fastest to a clickable app; one Python project | Differs from the spec's stack; weaker portfolio signal for frontend work |
| **(c) Working slice of F1 + F2, React + Vite + TypeScript** | Clickable app with the spec's intended stack; F1 and F2 can be tried with brokers early (Q5) | A second project and toolchain to learn before anything is clickable |

## Decision

**Option (c).** Build F1 and F2 end to end first, with a React frontend. Data comes from the seed
generator and shorthand quick-log. Buyer qualification (F3), file imports with rule extraction,
and login are deferred to later slices. The delivery timebox is removed: work proceeds one
reviewed change at a time, favouring accuracy over speed.

## Consequences

- R2, R4 and R6 are off until F3 ships, because they need buyer tiers or buy-box fit.
- "Buyers waiting on you" is sorted by wait time only; deal cards show most-engaged buyers
  instead of top buyers by tier.
- The ADR-001 evaluation (golden scenarios, harness) moves to slice 2, with file imports.
- The schema already holds every table, so later slices add features, not structural rework.
- Without passwords, slice 1 runs only on a local machine; demo deployment waits for slice 3.

## How we'd know we were wrong

- The weekly round-up feels empty or untrustworthy without tiers, so brokers can't act on it.
- Quick-log alone is too slow to keep data current, so the digest is stale even in the simulation.
- The React setup takes so long that a server-rendered first version would have taught more,
  sooner.
