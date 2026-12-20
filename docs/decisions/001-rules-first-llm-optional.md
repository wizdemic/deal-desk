# ADR-001: Rules first, LLM only where it earns its place

- **Status:** Accepted
- **Date:** 2026-12-19
- **Decided by:** Nigel
- **Related:** SPEC.md §2 (principle 4), §8 (Extractor interface), §9 (evaluation harness),
  Appendix A #1
- **Note:** schedule references below (timebox, "Week 2") were replaced by slices in ADR-002;
  the decision itself is unchanged.

## Context

The previous internal tool's AI features (auto-messages to every NDA signer, and a P&L builder
working from bank statements) reduced buyer trust and created more work for brokers.

Turning messy emails, chat exports and call transcripts into structured events and facts is
still valuable. But a local LLM brings setup work, latency, unpredictable output and invented
facts. The project has a 3–4 week timebox.

## Options considered

| Option | For | Against |
|---|---|---|
| **(a) LLM-first extraction** | Best chance of catching signals in messy speech; less rule-writing | Invented facts repeat the P&L Builder's trust failure; slow; hard to test; a hosted demo can't run a local model |
| **(b) Rules only** | Predictable, explainable, fast, testable in CI | Weak recall on spoken transcripts; missed signals must be logged by hand |
| **(c) Rules by default; LLM as an optional extractor behind the same interface, enabled per input type only on evidence** | Keeps (b)'s trust; tests (a)'s gain only where it might matter | A second extractor to maintain if enabled; needs golden scenarios and an evaluation harness |

## Decision

**Option (c).** Both extractors implement the same `Extractor` interface and return the same
`ProposedItem`s, each with its word-for-word matched text and extractor version. Everything
downstream (review queue, claimed/verified, rules, tiers) doesn't know which extractor produced
an item. Routing is configured per input type, and the default is rules for every type.

### Bar for enabling the LLM on an input type

On the golden scenarios (SPEC §9), compared with the rule extractor on the same input type, **all
three** must hold:

1. Recall improves by **≥ 0.2**.
2. Precision stays **≥ 0.85** after the word-for-word quote check.
3. Median latency is **≤ 30 s per file** on the dev machine.

This bar was set before any results existed, so it can't be moved to fit them.

## Consequences

- The MVP needs no LLM, and the public demo can run fully live.
- Weeks 1–4 don't depend on model setup. The LLM extractor is the first stretch goal.
- Week 2 must deliver the golden scenarios and the evaluation harness, because this decision
  depends on them.
- On transcripts, a recall gap is accepted for now. Brokers cover missed signals with quick-log.

## Expected outcome (to test)

Rules are enough for email and chat. Transcripts are the likely candidate for the LLM.

## How we'd know we were wrong

- Brokers log many quick-log entries that repeat facts already present in imported transcripts
  (the rules are missing them).
- Review-queue volume from transcripts stays high.

## Results

_Filled in from the evaluation reports in `docs/eval/` as they are produced._

| Input type | Extractor | Precision | Recall | F1 | Median latency | Decision |
|---|---|---|---|---|---|---|
| email | rules.v1 | | | | | |
| chat | rules.v1 | | | | | |
| transcript | rules.v1 | | | | | |
