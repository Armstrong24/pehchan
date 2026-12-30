# Pehchan — agents that remember the attacker

**ContextCon 2026 · Challenge 3: Remember the Attacker · solo entry by Arnav Kale**

Account takeover rarely announces itself in one place. A credential-stuffing
burst here, a "helpful" password reset there, a new device, then money leaves.
Each signal alone has an innocent explanation — which is why channel-siloed
detection misses the attack until the payout.

**Pehchan** gives four detection agents a shared, persistent memory through
[Meko by YugabyteDB](https://mekodata.ai):

- **Login, Device, Support and Payment agents** each score only what their own
  channel can observe, using deterministic, cited rules.
- Before deciding on any risky event, an agent runs Meko `context_search` in a
  shared **signals datapack**: *"what risk signals already exist for this user?"*
  Cross-channel matches raise the score — three weak signals in three channels
  are no longer three unrelated coincidences.
- Agents persist a memory **only** under a written memory policy (local score
  ≥ 35, or a block), and log every risky decision to their own Meko conversation.
- When a block is corroborated by signals from ≥ 3 distinct channels, the
  coordinator **promotes the confirmed pattern** (ATO-1) into a separate
  **patterns datapack**, alongside an uploaded fraud playbook in the knowledge
  base. Later variants of the attack are then recognised a step earlier.
- Every risky decision is a **decision trace**: local rules, the exact Meko
  queries, the hits with relevance scores, and the final decision — enough for
  an analyst (or a judge) to replay any verdict.
- The run report is stored back into Meko with `artifact_put`.

The harness runs the **identical seeded stream** twice: Pehchan with shared
Meko memory, and a baseline where the same agents have isolated memory and
cannot correlate. Measured results are in [`docs/metrics.md`](docs/metrics.md)
(generated, never hand-edited) and [`results/results.json`](results/results.json).

## Quick start

Requirements: Python 3.10+ and a local Meko server (free, open-source,
no account, no paid APIs anywhere in this project).

```sh
# 1. Install and start local Meko (Linux x64/arm64 or macOS Apple Silicon)
curl -fsSL https://mekodata.ai/install.sh | sh -s -- --no-service
export PATH="$HOME/.local/bin:$PATH"
meko start            # serves MCP + REST on http://127.0.0.1:7777
meko status           # wait until the context engine row shows ready

# 2. Install and run Pehchan
pip install -e .
pehchan run           # baseline + shared runs; writes results/ and docs/
```

No Meko handy? The baseline runs alone and the committed measured results are
already in `results/`:

```sh
pehchan run --baseline-only
python -m unittest discover -s tests -v
```

Each `pehchan run` creates **fresh** datapacks
Each `pehchan run` creates **fresh** datapacks
(`pehchan-signals-<suffix>` and `pehchan-patterns-<suffix>`), uploads
`docs/playbook.md` to the patterns knowledge base, and stores the final
report back as a Meko artifact. Datapack ids and per-tool call counters are
recorded in `results/results.json`.

## Demo

- Static decision-trace viewer: `docs/index.html`
  (also published via GitHub Pages — see repository Settings ▸ Pages)
- Narrated walkthrough video: see the GitHub release linked from the
  Hackathon submission, and `scripts/make_video.py` to regenerate it locally.
- Slide deck: `slides/pehchan-deck.pdf` (`scripts/make_deck.py`)

## How it works

```
login event ──► LoginAgent ──local rules──► context_search(signals) ──┐
device enrol ─► DeviceAgent ─local rules──► context_search(signals) ─┤
reset request ► SupportAgent─local rules──► context_search(signals+KB)┤
payment ──────► PaymentAgent─local rules──► context_search(signals) ─┤
                                                                      ▼
                                              coordinator score = local
                                                + cross-channel matches (≤+30)
                                                + confirmed-pattern match (+20)
                                                                      ▼
                                    allow / monitor / step_up / block  (+ trace)
                                                                      │
                    block corroborated by ≥3 channels ──► promote ATO-1
                                        into the patterns datapack
```

Rule catalogue, thresholds and the memory policy are documented in
[`docs/architecture.md`](docs/architecture.md); the exact Meko surface used —
and what was deliberately *not* used — is in
[`docs/meko-usage.md`](docs/meko-usage.md).

## Synthetic data & honesty notes

- 2,000 seeded events, 140 users, 7 simulated days; 12 planted 5-step
  takeovers (4 canonical ATO-1, 8 variants ATO-1v) and 24 tricky-legitimate
  probe users (travel, forgotten password, large known payment, new phone).
- Ground-truth labels are used **only** to score outcomes after decisions;
  agent scoring reads observable channel features only.
- Detection is deterministic rules + Meko retrieval. No LLM is called, so
  there is no model variance: re-running with the same seed reproduces the
  same decisions (Meko relevance scores may vary marginally by version).
- "Context tokens" are estimated as retrieved-text characters ÷ 4 and are
  labelled as estimates everywhere they appear.

## Repository layout

```
src/pehchan/
  data_gen.py    seeded synthetic stream + ground truth
  engine.py      four agents, coordinator, scoring, traces, promotion
  meko_client.py minimal local-Meko MCP client (stdlib only)
  report.py      metrics / walkthroughs / demo-page generation
  cli.py         `pehchan run` harness (baseline vs shared)
docs/            playbook (KB seed), architecture, meko-usage, generated metrics + demo
results/         measured results.json + traces.json from the committed run
scripts/         deck (PDF) and video generators
tests/           generator + engine tests (in-memory fake Meko)
```

## Author

Arnav Kale — [LinkedIn](https://www.linkedin.com/in/arnav-kale-801a93379) ·
GitHub [@Armstrong24](https://github.com/Armstrong24)

Built solo for ContextCon 2026 (hosted by YugabyteDB). Meko is used under its
open-source local licence; this project is not affiliated with YugabyteDB.
