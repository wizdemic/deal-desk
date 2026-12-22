# Golden scenarios

Real input files (chat exports, emails), and what a careful broker would log from them. The
evaluation harness runs the extractor over each one and scores what it proposes against what's
expected here (SPEC §9).

Two sets:

- `dev/`: written alongside the detectors and tuned against. Its score flatters them.
- `held_out/`: written by Nigel, from what brokers really get, without looking at the detectors'
  word lists. Nobody tunes against it, and Claude never reads it. Its score is the honest one,
  and the precision bar (0.9) is checked on it.

Every name, company, address and number must be made up (CLAUDE.md). Use `.example` email
domains and phone numbers from fiction ranges, like `+44 7700 900123`.

## One folder per scenario

```
held_out/
  chat-agency-buyer-goes-quiet/
    chat.txt          a WhatsApp export, as a phone writes it
    scenario.json     who's who, and what should be found
  email-saas-offer-thread/
    01-question.eml   email files, read in name order
    02-reply.eml
    scenario.json
```

A folder has either `chat.txt` or `.eml` files, never both. An email may carry one attachment.

## scenario.json

```json
{
  "title": "One line: what happens in this conversation",
  "roles": {"Jordan Hale": "broker", "Marcus Bell": "buyer"},
  "day_first": true,
  "checklist": [{"key": "supplier_list", "label": "Supplier list and terms"}],
  "expected": [
    {"line": 3, "kind": "diligence_question", "fields": {"topic": "refunds"}},
    {"line": 5, "kind": "broker_promise", "fields": {"due": "2027-01-13"},
     "note": "sent Monday; 'by Wednesday' is the 13th"}
  ],
  "traps": [
    {"line": 7, "note": "'I'll pass this to my partner' is not passing on the deal"}
  ]
}
```

- `roles`: every sender, as the chat names them or by email address, is `broker`, `buyer`,
  `seller` or `other`.
- `day_first`: chats only. `true` for 22/12/2026, `false` for 12/22/26.
- `checklist`: the deal's checklist items, when a scenario has attachments. Keys are the
  seeded ones (below).
- `expected`: everything a careful broker would log, one entry per item. `line` is the line a
  chat message starts on, counting from 1 and including system notices. For emails, use
  `"email": "02-reply.eml"` instead.
- `fields`: only the ones you're sure of. A field left out isn't scored, so leave out what's
  genuinely ambiguous and say why in `note`.
- `traps`: messages where something looks like an item but isn't. They're scored like any
  other message (anything found there that isn't expected is a false positive). The note says
  what a detector could get wrong there and why it would be wrong.

**Write what's true, not what you think the tool will find.** A question asked without a
question mark is still a question. "I'll pass it on" is not a pass.

## Kinds and their fields

| kind | who | fields |
|---|---|---|
| `diligence_question` | buyer | `topic` |
| `call_requested` | buyer | `date`: the day asked for, if any |
| `offer` | buyer | `amount` (dollars, a number), `loi` (true/false) |
| `pass` | buyer | `reason` |
| `broker_promise` | broker | `due`: the date it's due, if one is given |
| `buyer_promise` | buyer | `due` |
| `funds` | buyer | `amount`, `financing_type` |
| `past_acquisition` | buyer | none |
| `reply_channel_request` | buyer | `channel`, `address` |
| `document` | seller or broker, with an attachment | `item` (a checklist key), `direction` |

- Dates are `YYYY-MM-DD`, read from when the message was sent. "By Friday" sent on Wednesday
  13 January 2027 is `2027-01-15`. "End of week" is Friday, and "early next week" is Monday.
- `topic`: `churn`, `revenue`, `profit`, `financials`, `cac`, `ltv`, `ad spend`, `traffic`,
  `seo`, `conversion`, `inventory`, `supplier`, `refunds`, `customers`, `owner hours`,
  `staff`, `growth`, `tech`, `contracts`, `legal`. Pick the main one, or leave `topic` out.
- `reason`: `valuation`, `financials_unverified`, `customer_concentration`,
  `supplier_dependence`, `owner_dependence`, `declining_trend`, `model_or_niche_fit`,
  `deal_size`, `timing`, `other`.
- `financing_type`: `cash`, `loan`, `investor`, or `mixed` (more than one).
- `channel`: `email`, `whatsapp` or `platform`. `address` is the email address in lowercase, or
  the phone number as digits with its country-code plus (`+447700900123`).
- `direction`: `received` from the seller, `sent` by the broker.
- Checklist keys: `pnl_24m` (every deal); ecommerce `inventory_report`, `supplier_list`,
  `payout_reports`, `ad_account_access`, `returns_rate`; SaaS `mrr_churn_cohorts`,
  `payment_processor_access`, `tech_stack`, `customer_concentration`; content
  `analytics_access`, `traffic_sources`, `revenue_by_network`, `content_cost`; agency
  `client_contracts`, `client_concentration`, `staff_list`, `owner_hours`.
  The labels are in `dealdesk/seed/catalog.py`.

## A worked example

`held_out/chat-agency-quiet-buyer/chat.txt`:

```
02/02/2027, 10:01 - Sam Reyes: Hi, saw the listing for the design agency. How many hours a week does the owner still put in?
02/02/2027, 10:40 - Jordan Hale: About 15, mostly on sales calls. I'll ask her for the time log and send it by Thursday.
02/02/2027, 10:41 - Jordan Hale: Owner hours log.pdf (file attached)
That's last month's, the rest to follow.
09/02/2027, 16:12 - Sam Reyes: Sorry for the slow reply. We'd be at 180k, cash, if the top client is on a contract.
```

`held_out/chat-agency-quiet-buyer/scenario.json`:

```json
{
  "title": "Agency buyer asks about the owner, goes quiet, comes back with a number",
  "roles": {"Jordan Hale": "broker", "Sam Reyes": "buyer"},
  "day_first": true,
  "checklist": [{"key": "owner_hours", "label": "Owner hours"}],
  "expected": [
    {"line": 1, "kind": "diligence_question", "fields": {"topic": "owner hours"}},
    {"line": 2, "kind": "broker_promise", "fields": {"due": "2027-02-04"},
     "note": "sent Tuesday; 'by Thursday' is the 4th"},
    {"line": 3, "kind": "document", "fields": {"item": "owner_hours", "direction": "sent"}},
    {"line": 5, "kind": "offer", "fields": {"amount": 180000},
     "note": "conditional on the contract, but a number on the table"},
    {"line": 5, "kind": "funds", "fields": {"financing_type": "cash"},
     "note": "'cash' says how, not how much: amount left out"}
  ],
  "traps": [
    {"line": 2, "note": "'about 15' is an answer, not a question or an amount"}
  ]
}
```

Aim for 4 or more scenarios, both chats and emails. Include at least one quoted email reply,
and a few messages that look like something they aren't. Then run the test:
`PYTHONPATH=. .venv/bin/pytest tests/test_golden.py`. It refuses a scenario with a typo and
says which.
