# Meko usage in Pehchan — exact surface

Local open-source Meko (Apache-2.0) run as a single binary; no account, no
cloud key, no paid tier. Verified against Meko 1.20261215.0 on Linux x64.

## Setup used

```sh
curl -fsSL https://mekodata.ai/install.sh | sh -s -- --no-service
export PATH="$HOME/.local/bin:$PATH"
meko start        # MCP + REST on http://127.0.0.1:7777
meko token        # bearer token for the local server (held in memory only)
```

## MCP tools actually called (via `src/pehchan/meko_client.py`)

| Tool | Where | Purpose in Pehchan |
|---|---|---|
*suffix* and `pehchan-patterns-<suffix>` datapacks (`meko-cli` is only a fallback for creation) |
| `conversation_create` | signals (×5), patterns (×1) | One conversation per agent; the coordinator also owns the patterns conversation |
| `conversation_add_message` | signals, patterns | Every risky decision logged by its agent; pattern promotions logged by the coordinator |
| `memory_add` | signals: risk signals (policy-gated) · patterns: promoted ATO-1 | Durable cross-agent facts, written verbatim with structured metadata (user, agent, event, channel, score) |
| `context_search` | signals + patterns | Decision-time retrieval: prior signals for the user, and confirmed-pattern matches. Buckets kept separate; relevance (`score`) recorded in traces |
| `knowledgebase_upload_file` | patterns | Uploads `docs/playbook.md` once per run for rule citation |
| `knowledgebase_search` | patterns | Hybrid semantic+keyword search of the playbook at decision time (local ≥ 40) |
| `artifact_put` | patterns | Stores `pehchan-run-summary.json`; its SHA-256 content hash is committed in `results/results.json` |

Transport: MCP over streamable HTTP (`POST /mcp`, JSON-RPC 2.0,
`protocolVersion 2025-03-26`, `Authorization: Bearer …`). Per-call counters
are kept by the client and published in the metrics — judges can recount
every call from `results/results.json`.

## Deliberately not used (and why)

- **Self-learning tools** (`selflearning_*`): only registered where a
  deployment enables them; Pehchan's promotion loop is explicit and
  auditable instead of automatic.
- **`memory_search` directly**: `context_search` already returns the memory
  bucket with scores, in parallel with knowledge-base and conversation
  buckets — one call, separate buckets, exactly the retrieval shape the
  agents need.
- **Meko Cloud / API keys**: the local open-source server is free for this
  use and keeps the demo reproducible offline after install. The same tool
  names and datapack model apply on Cloud (one shared MCP endpoint,
  `datapack_id` per call).
- **LLM extraction / summarisation**: none. Signal texts are written by the
  agents' templates; detection is deterministic, so results reproduce.

## Data model inside Meko

- **Signal memory** (signals datapack): one line —
  `user=u050 agent=login event=e00115 channel=login action=… ts=… rules=R-LOGIN-01,… local_score=75 decision_at_save=step_up`
  plus metadata `{user_id, agent, event_id, channel, risk_score}`.
  No ground-truth labels are ever written to Meko.
- **Pattern memory** (patterns datapack): the ATO-1 description with
  `{pattern_id, source_user, source_event}` metadata, written once when the
  coordinator corroborates a block across ≥3 agents.
- **Conversations**: per-agent decision logs, greppable and replayable in
  Meko's own UI (`meko ui`).

## Fallbacks in code

`MekoClient.ensure_datapack` tries MCP `datapack_create`, then `meko-cli
create_datapack`. If Meko is not running, shared mode fails fast with
install instructions; `--baseline-only` still runs and reproduces the
control arm. Nothing silently degrades to a fake memory.
