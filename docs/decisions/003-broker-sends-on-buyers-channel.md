# ADR-003: The broker sends from Dealdesk, on the buyer's channel

- **Status:** Accepted
- **Date:** 2026-12-22
- **Decided by:** Nigel
- **Related:** SPEC.md §2 (principle 1), §5.1, F0.10, F0.11, F4; Q1, Q6; ADR-001

## Context

Principle 1 used to be "Drafts, never sends". It came from the PRD: the old tool's
auto-messages to every NDA signer felt like spam, trust fell, and buyers moved off the platform.

Slice 1 showed the cost of that rule. A broker answering a buyer copies the draft, switches to
the marketplace, email or WhatsApp, finds the conversation, pastes and sends. That switching is
exactly what S2 measures. Buyers write on several channels, so the broker also has to remember
where each one asked.

## Options considered

| Option | For | Against |
|---|---|---|
| **(a) Drafts only** (copy, or open the broker's own client) | No integrations; no risk of Dealdesk speaking for the broker | The switch between apps stays, so the S2 gain is capped |
| **(b) The broker sends from Dealdesk**, on the channel the buyer used, one reviewed message at a time | Removes the switch; every send is logged, so the spam guardrail becomes exact | Needs real integrations and a provider review for production; WhatsApp has no API for personal accounts |
| **(c) Automatic sends** for routine replies | The most time saved | Repeats the old tool's failure: the tool speaking for the broker |

## Decision

**Option (b).** The old tool failed because it spoke for brokers, not because it saved them a
copy and paste. So:

- Every send is one broker click on a message they have read and could edit, with 5 seconds to undo.
- Nothing is sent by a rule, on a schedule or in bulk. Option (c) stays out of scope.
- Replies go to the buyer's reply channel: the channel of their latest message, unless they ask
  for another and the broker confirms it.
- WhatsApp gets a hand-off instead of a send: "Open in WhatsApp" opens the buyer's chat with the
  text filled in, and the broker presses send there.

Principle 1 now reads: "The broker sends; Dealdesk never sends on its own."

## Consequences

- Q1 is revised. Slice 2 adds live sources: a simulated marketplace and real Gmail on a test
  mailbox. Transcripts are simulated; WhatsApp stays file-based.
- The names rule gets one exception: the Gmail and WhatsApp adapters may use the products' real
  names. The marketplace is never named.
- Sends are stored (`OutboundMessage`), including whether the broker edited the suggested draft.
- Production use would need Google's security review for Gmail's restricted scope.
- WhatsApp hand-offs can't be confirmed, so they are logged as `handed_off`, not `sent`.

## How we'd know we were wrong

- Buyers push back on message volume or tone.
- Firm touches per buyer per week rise after sending ships.
- Brokers send suggested drafts unedited at a high and rising rate: the tool is speaking for
  them again, just with an extra click.
