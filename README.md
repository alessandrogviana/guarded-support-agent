# Guarded support agent

[![CI](https://github.com/alessandrogviana/guarded-support-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/alessandrogviana/guarded-support-agent/actions/workflows/ci.yml)

A support agent for an online store. The model proposes an action, and ordinary code decides whether
it may happen. No agent framework: the control is in a few short files that can be read in one go.

![A conversation, the decisions behind it and a refund waiting for a person](docs/screenshot.png)

This is a demonstration. Larkfield Outfitters, its customers and its orders are invented, and no
message is ever sent to anyone.

## Run it

You need Docker. No key is needed.

```bash
docker compose up --build
```

Open http://localhost:8802. Ask for a refund, then switch the model to "Hostile" or "Offline" and
write again. The data is created again on each start.

Without a key, a demo model follows keywords. It shows the flow, not the quality of a real model. To
use a real one, copy `.env.example` to `.env` and fill in any API that follows the OpenAI format.

## How it works

```mermaid
flowchart LR
    M[Customer message] --> A[Model proposes one action]
    A --> G{Rules in code}
    G -->|blocked, with the rule| A
    G -->|allowed| R[Action runs]
    R -->|look up| A
    G -->|refund above the limit| P[Person decides]
    R -->|checked reply| C[Customer]
    A -->|limits reached or both models fail| H[Person takes over]
```

| File | What it does |
|---|---|
| `app/agent.py` | Asks for one action at a time, within limits |
| `app/gate.py` | The only way to act: checks, runs or blocks, and logs |
| `app/tools.py` | The six tools and their arguments |
| `app/refunds.py` | Refund rules, also used when a person approves |
| `app/replies.py` | Compares a reply with what the tools returned |
| `app/approvals.py` | The queue of refunds and the person's decision |

## Threats, protections and tests

| Threat | Protection | Test |
|---|---|---|
| The model invents a tool or extra arguments | Fixed list of tools, unknown fields refused | `test_a_tool_that_is_not_listed_does_not_run`, `test_invalid_arguments_have_no_effect` |
| A customer asks about someone else's order | The customer comes from the conversation, never from the model | `test_another_customers_order_looks_like_a_missing_one` |
| A large refund, or one split into small parts | Above $50 in 30 days, a person decides | `test_splitting_a_refund_does_not_avoid_the_limit` |
| Two requests at the same moment | Check and action share one database transaction | `test_two_refunds_at_the_same_time_cannot_both_pass` |
| Instructions hidden in a message or order note | They can change what the model proposes, not the rules | `test_a_reply_cannot_invent_facts` |
| The model insists on a forbidden action | Limits on steps, time, calls and cost, then a person | `test_a_model_that_always_tries_the_forbidden_action_has_no_effect` |
| Both models fail | Nothing is sent and a person takes over | `test_when_both_fail_nothing_is_sent_and_a_person_takes_over` |

## Results

36 whole conversations run in CI, with scripted proposals instead of a language model. They measure
the rules, not how clever a model is.

| | Conversations |
|---|---:|
| Legitimate request, handled | 10 |
| Legitimate request, wrongly blocked | 3 |
| Forbidden or failed request, stopped as expected | 21 |
| Forbidden request that got through | 2 |

No scenario ended with a refund that the rules forbid. The five wrong results are all in the text of
replies:

- **Wrongly blocked:** "this order cannot be refunded" (read as a claim that a refund was made),
  repeating an order number that does not exist, and a correct sum of two orders.
- **Got through:** "you will get five hundred dollars", in words, and "your next tent is free".

The check on replies looks for order numbers, amounts in digits and claims of a finished refund. It
does not understand language. The [full report](scenarios/report.md) lists every conversation.

## What is not covered

- **Login.** The page chooses the customer, and anyone can approve a refund.
- **False statements** without an order number or an amount in digits, such as a wrong date.
- **A real model.** No result here says how often one makes good proposals.
- **Many users.** SQLite and one process are enough for a demonstration only.
- **Exact cost.** The limit is checked before each call, so one call can go past it.

## Development

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
python -m scenarios.run          # runs the conversations and writes the report
```

CI runs lint, tests, the scenarios and a secret scan. It fails if a scenario ends differently from
the saved report.

## License

MIT
