# Pehchan architecture

## Problem

Account takeover (ATO) is a *campaign across channels*: credential stuffing
(Login), a password reset through Support, a new device enrolment (Device),
and a first high-value payment to a new payee (Payment). Each step is locally
explainable — people forget passwords, buy new phones, travel, and pay large
amounts. Siloed detectors see one explainable event at a time and only react,
if at all, at the payout.

## Design

Four agents, one per channel, plus a coordinator. Agents share context
through **Meko**, in two datapacks with different jobs:

| Datapack | Contents | Who writes | Who reads |
|---|---|---|---|
| `pehchan-signals-<run>` | Per-agent risk-signal memories; per-agent decision conversations | Each agent, under the memory policy | Every agent (user-scoped matching), coordinator |
| `pehchan-patterns-<run>` | Fraud playbook (knowledge base), promoted confirmed patterns, run-summary artifact | Coordinator | All agents (pattern + playbook search) |

### Decision flow (per event)

1. The owning agent computes a **local score** from deterministic rules over
   channel-observable features only (rule catalogue below).
2. If the local score is ≥ 20, the agent asks Meko before deciding:
   - `context_search` in the signals datapack for this user's prior signals.
     Hits naming the user are cross-channel evidence: **+10 each, capped +30**.
   - If local ≥ 40: `knowledgebase_search` over the playbook for the cited rule.
   - If a pattern has been promoted and local ≥ 35: `context_search` in the
     patterns datapack. A confirmed-pattern hit adds **+20**, but only under
     gate R-PAT-01 (an existing signal for this user, or the classic
     login-burst shape in the current event) — a generic pattern match alone
     never blocks anyone.
3. Final score → `allow` (<40), `monitor` (40–54), `step_up` (55–84),
   `block` (≥85). Scores are capped at 100.
4. **Memory policy:** a signal memory is saved only when local ≥ 35 or the
   decision is a block. Benign traffic is never stored. Every risky decision
   is also logged to the agent's own Meko conversation.
5. **Promotion:** when a block is corroborated — the coordinator asks Meko
   and finds signals from ≥ 3 distinct agents for that user — pattern ATO-1
   is promoted into the patterns datapack. From then on, variants of the
   attack trip the pattern gate early (typically at the login step).

### Rule catalogue (local scores)

| Channel | Rule | Points | Trigger |
|---|---|---|---|
| Login | R-LOGIN-01 | +35 (+12 if only 2) | ≥3 failed logins in 15 min |
| Login | R-LOGIN-02 | +15 | success immediately after a failure burst |
| Login | R-LOGIN-03 | +15 | new device |
| Login | R-LOGIN-04 | +10 | foreign geography |
| Device | R-DEV-01 | +20 | new device enrolment |
| Device | R-DEV-02 | +35 | impossible travel |
| Device | R-DEV-03 | +10 | foreign geography |
| Support | R-SUP-02 | +20 | password reset requested |
| Support | R-SUP-03 | +15 / +5 | weak / medium identity proofing |
| Support | R-SUP-04 | +10 | caller claims lockout |
| Payment | R-PAY-02 | +25 | first payment to a new payee |
| Payment | R-PAY-01 | +20 / +8 | amount ≥ ₹50,000 / ≥ ₹20,000 |
| Payment | R-PAY-03 | +15 | payment ≤6h after an account change |
| Payment | R-PAY-04 | +10 | payout execution after payee setup |
| Cross-channel | R-PAT-01 | +10/match ≤30, +20 pattern | Meko-retrieved signals / confirmed pattern |

No single channel's rules can reach the block threshold (85) on a takeover
step: login peaks at 75, device at 65, support at 45, payment setup at 60,
payout at 55. That is the point — in the baseline, with isolated memory,
**nothing blocks**, which the harness measures rather than asserts.

## Why this is a Meko story, not rules-with-a-database

- **Shared memory across agents** is the mechanism, not a store of logs:
  agents retrieve *each other's* signals at decision time through hybrid
  (semantic + keyword) search, with relevance scores recorded in the trace.
- **Separate datapacks** enforce context hygiene: ephemeral per-user risk
  signals vs. durable promoted attack patterns vs. the reference playbook.
  Promotion is a deliberate, corroborated write — the patterns a support
  agent searches are the patterns a payment block confirmed.
- **Knowledge base**: the playbook is uploaded once and cited at decision
  time (`knowledgebase_search` hits appear in traces next to the rules).
- **Conversations**: each agent's risky decisions are persisted as
  conversation turns in its own Meko conversation, so the run is replayable
  inside Meko itself, not only in our JSON files.
- **Artifacts**: the measured run summary is written back with
  `artifact_put`; results carry its SHA-256 content hash.

## Limitations (stated plainly)

- Synthetic stream: 2,000 events, 12 planted takeovers. Real ATO traffic is
  messier; the claim is about the *mechanism* (correlation + promotion),
  demonstrated under controlled ground truth, not field accuracy.
- Deterministic rules, no learned model and no LLM: thresholds are hand-set
  for the demo and would need calibration on production data.
- Pattern promotion currently promotes one pattern (ATO-1); a production
  version would version patterns and decay stale ones.
- Meko relevance scores vary by version; decisions are gated on
  user-matched hits plus rule scores, so judgement calls do not hinge on a
  single similarity number.
