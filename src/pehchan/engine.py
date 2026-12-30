"""Pehchan detection engine: four channel agents + coordinator.

Shared mode (the Pehchan design)
--------------------------------
Each agent scores only what its own channel can observe (deterministic
rules with rule IDs). Before deciding on a risky event it asks Meko:

1. ``context_search`` in the *signals* datapack — "what risk signals exist
   for this user?" Hits naming this user are matched cross-channel signals
   (+10 each, capped +30).
2. ``context_search`` in the *patterns* datapack (once a pattern has been
   promoted) and ``knowledgebase_search`` over the uploaded fraud playbook
   for corroborating rules (+20 for a confirmed-pattern match, rule R-PAT-01).

Agents persist a memory only under the memory policy (local score >= 35, or
a block), and log every risky decision to their own Meko conversation.
When a block is corroborated by signals from >= 3 distinct channels, the
coordinator promotes the confirmed pattern into the patterns datapack, so
later (variant) takeovers are recognised earlier. The full run report is
stored back into Meko with ``artifact_put``.

Baseline mode (no shared memory)
--------------------------------
Identical agents, rules and thresholds, but each agent sees only its own
channel: no Meko calls, no cross-channel bonus, no pattern promotion.
The harness runs both modes over the identical seeded stream.

Ground truth (`takeover_id` / `takeover_step`) is used only to score
outcomes after decisions are made. Scoring functions never read it.
"""
from __future__ import annotations

import json
import re

AGENTS = ["login", "device", "support", "payment"]
BLOCK_AT = 85
STEP_UP_AT = 55
MONITOR_AT = 40
SEARCH_AT = 20          # local score at/above which Meko is consulted
SAVE_AT = 35            # memory policy: persist signals at/above this
KB_SEARCH_AT = 40
PATTERN_BONUS = 20
SIGNAL_BONUS_EACH = 10
SIGNAL_BONUS_CAP = 30

PATTERN_TEXT = (
    "PATTERN ATO-1 confirmed account takeover: credential-stuffing login burst "
    "then support password reset with weak proofing, then new-device enrolment "
    "with impossible travel, then first high-value payment to a new payee. "
    "Each signal alone is explainable; together across channels they confirm takeover."
)


def local_score(event: dict) -> tuple[int, list[dict]]:
    """Deterministic per-channel rules. Returns (score, fired rules)."""
    f = event["features"]
    ch = event["channel"]
    score = 0
    rules: list[dict] = []

    def add(rule: str, pts: int, desc: str):
        nonlocal score
        score += pts
        rules.append({"rule": rule, "points": pts, "detail": desc})

    if ch == "login":
        fails = int(f.get("failed_logins_15m", 0))
        if fails >= 3:
            add("R-LOGIN-01", 35, f"{fails} failed logins within 15 minutes (credential-stuffing burst)")
        elif fails == 2:
            add("R-LOGIN-01", 12, "2 failed logins within 15 minutes")
        if f.get("success_after_failures"):
            add("R-LOGIN-02", 15, "successful login immediately after a failure burst")
        if f.get("new_device"):
            add("R-LOGIN-03", 15, "login from a new device")
        if f.get("country") and f.get("country") != "IN":
            add("R-LOGIN-04", 10, f"login from foreign geography {f.get('city')} {f.get('country')}")
    elif ch == "device":
        if f.get("new_device"):
            add("R-DEV-01", 20, "new device enrolment")
        if f.get("impossible_travel"):
            add("R-DEV-02", 35, "impossible travel: new device far from the user's home geography within 2 hours")
        if f.get("country") and f.get("country") != "IN":
            add("R-DEV-03", 10, f"device activity in foreign geography {f.get('city')} {f.get('country')}")
    elif ch == "support":
        if event["action"] == "password_reset_request":
            add("R-SUP-02", 20, "password reset requested via support")
        if f.get("proof_strength") == "weak":
            add("R-SUP-03", 15, "identity proofing weak")
        elif f.get("proof_strength") == "medium":
            add("R-SUP-03", 5, "identity proofing medium")
        if f.get("claimed_locked_out"):
            add("R-SUP-04", 10, "caller claims account lockout")
    elif ch == "payment":
        amt = int(f.get("amount_inr", 0))
        if f.get("new_payee"):
            add("R-PAY-02", 25, "first payment to a new payee")
        if amt >= 50000:
            add("R-PAY-01", 20, f"high-value amount INR {amt:,}")
        elif amt >= 20000:
            add("R-PAY-01", 8, f"amount INR {amt:,}")
        if f.get("hours_since_account_change") is not None and int(f["hours_since_account_change"]) <= 6:
            add("R-PAY-03", 15, "payment within 6 hours of an account change (reset / device enrolment)")
        if event["action"] == "payout_execute":
            add("R-PAY-04", 10, "payout execution following payee setup")
    return min(score, 100), rules


def decide(score: int) -> str:
    if score >= BLOCK_AT:
        return "block"
    if score >= STEP_UP_AT:
        return "step_up"
    if score >= MONITOR_AT:
        return "monitor"
    return "allow"


def _hits_from_context(res: dict, bucket: str = "memory") -> list[dict]:
    """Normalise a context_search reply into [{id, score, text}]."""
    out = []
    results = (res or {}).get("results", {}) if isinstance(res, dict) else {}
    if isinstance(results, dict):
        for h in results.get(bucket, []) or []:
            if isinstance(h, dict):
                out.append({
                    "id": h.get("id"),
                    "score": h.get("score", h.get("raw_similarity_score")),
                    "text": h.get("memory") or h.get("chunk_text") or "",
                })
    return out


def _hits_from_kb(res: dict) -> list[dict]:
    out = []
    for h in (res or {}).get("results", []) or []:
        if isinstance(h, dict):
            out.append({
                "id": h.get("id") or h.get("document_id"),
                "score": h.get("rerank_score", h.get("distance")),
                "text": h.get("chunk_text", ""),
            })
    return out


def _agent_of_signal_text(text: str) -> str | None:
    m = re.search(r"agent=(\w+)", text or "")
    return m.group(1) if m else None


class Engine:
    """Runs one mode over the stream. Shared mode uses a Meko client."""

    def __init__(self, mode: str, client=None, playbook_path: str | None = None, run_suffix: str = "dev"):
        if mode not in ("shared", "baseline"):
            raise ValueError(mode)
        self.mode = mode
        self.client = client
        self.playbook_path = playbook_path
        self.run_suffix = run_suffix
        self.traces: list[dict] = []
        self.decisions: dict[str, str] = {}
        self.signals_saved = 0
        self.patterns_saved = 0
        self.pattern_promoted = False
        self.promotions: list[dict] = []
        self.datapacks: dict = {}
        self.conversations: dict[str, str] = {}
        self.kb_upload = None
        self.shadow_signals: list[str] = []  # baseline isolated memory (unshared)

    # -- Meko plumbing (shared mode only) -----------------------------------
    def _setup_meko(self):
        c = self.client
        self.datapacks["signals"] = c.ensure_datapack(f"pehchan-signals-{self.run_suffix}")
        self.datapacks["patterns"] = c.ensure_datapack(f"pehchan-patterns-{self.run_suffix}")
        sig_id = self.datapacks["signals"]["datapack_id"]
        pat_id = self.datapacks["patterns"]["datapack_id"]
        for agent in AGENTS + ["coordinator"]:
            self.conversations[("signals", agent)] = c.create_conversation(sig_id, f"{agent}:pehchan")
        self.conversations[("patterns", "coordinator")] = c.create_conversation(pat_id, "coordinator:pehchan")
        if self.playbook_path:
            self.kb_upload = c.knowledgebase_upload_file(
                self.playbook_path,
                self.conversations[("patterns", "coordinator")],
                "coordinator:pehchan",
                pat_id,
            )

    def _sig_dp(self):
        return self.datapacks["signals"]["datapack_id"]

    def _pat_dp(self):
        return self.datapacks["patterns"]["datapack_id"]

    def _search_signals(self, event: dict, agent: str) -> tuple[list[dict], str]:
        query = (
            f"risk signal user={event['user_id']} failed login burst password reset "
            f"new device impossible travel payment new payee"
        )
        res = self.client.context_search(
            query,
            self.conversations[("signals", agent)],
            f"{agent}:pehchan",
            self._sig_dp(),
            limit=8,
        )
        hits = [h for h in _hits_from_context(res, "memory") if f"user={event['user_id']}" in h["text"]]
        return hits, query

    def _search_patterns(self, event: dict, agent: str) -> tuple[list[dict], str]:
        query = "ATO-1 confirmed account takeover pattern login burst reset new device payment"
        res = self.client.context_search(
            query,
            self.conversations[("patterns", "coordinator")],
            f"{agent}:pehchan",
            self._pat_dp(),
            limit=4,
        )
        hits = [h for h in _hits_from_context(res, "memory") if "ATO-1" in h["text"]]
        return hits, query

    def _search_playbook(self, event: dict, agent: str) -> tuple[list[dict], str]:
        queries = {
            "login": "credential stuffing burst failed logins new device",
            "support": "password reset after login failures step up identity proofing",
            "device": "impossible travel new device distant geography",
            "payment": "first payment to a new payee after account changes hold review",
        }
        query = queries.get(event["channel"], "account takeover")
        res = self.client.knowledgebase_search(
            query,
            self.conversations[("patterns", "coordinator")],
            f"{agent}:pehchan",
            self._pat_dp(),
            limit=2,
        )
        return _hits_from_kb(res), query

    def _save_signal(self, event: dict, agent: str, rules: list[dict], local: int, decision: str) -> dict:
        rule_ids = ",".join(r["rule"] for r in rules)
        text = (
            f"user={event['user_id']} agent={agent} event={event['event_id']} channel={event['channel']} "
            f"action={event['action']} ts={event['ts']} rules={rule_ids} local_score={local} decision_at_save={decision}"
        )
        if self.mode == "shared":
            res = self.client.memory_add(
                text,
                self.conversations[("signals", agent)],
                f"{agent}:pehchan",
                self._sig_dp(),
                metadata={
                    "user_id": event["user_id"],
                    "agent": agent,
                    "event_id": event["event_id"],
                    "channel": event["channel"],
                    "risk_score": local,
                },
            )
            self.signals_saved += 1
            first = (res.get("results") or [{}])[0] if isinstance(res, dict) else {}
            return {"memory_id": first.get("id"), "text": text}
        self.shadow_signals.append(text)
        self.signals_saved += 1
        return {"memory_id": None, "text": text}

    def _log_conversation(self, event: dict, agent: str, decision: str, score: int, matched: int, pattern: bool):
        if self.mode != "shared":
            return
        msg = (
            f"Decision event={event['event_id']} user={event['user_id']} agent={agent} "
            f"action={event['action']} score={score} matched_signals={matched} pattern_match={pattern} -> {decision}"
        )
        self.client.add_conversation_message(
            self.conversations[("signals", agent)], f"{agent}:pehchan", self._sig_dp(), msg
        )

    def _maybe_promote(self, event: dict):
        """Coordinator: promote ATO-1 once a block is corroborated by >=3 channels."""
        if self.mode != "shared" or self.pattern_promoted:
            return
        # Ask Meko which distinct agents have signalled for this user.
        query = f"risk signal user={event['user_id']}"
        res = self.client.context_search(
            query,
            self.conversations[("signals", "coordinator")],
            "coordinator:pehchan",
            self._sig_dp(),
            limit=10,
        )
        hits = [h for h in _hits_from_context(res, "memory") if f"user={event['user_id']}" in h["text"]]
        channels = {_agent_of_signal_text(h["text"]) for h in hits} - {None}
        if len(channels) >= 3:
            res2 = self.client.memory_add(
                PATTERN_TEXT,
                self.conversations[("patterns", "coordinator")],
                "coordinator:pehchan",
                self._pat_dp(),
                metadata={"pattern_id": "ATO-1", "source_user": event["user_id"], "source_event": event["event_id"]},
            )
            self.patterns_saved += 1
            self.pattern_promoted = True
            first = (res2.get("results") or [{}])[0] if isinstance(res2, dict) else {}
            self.promotions.append({
                "pattern_id": "ATO-1",
                "memory_id": first.get("id"),
                "trigger_event": event["event_id"],
                "trigger_user": event["user_id"],
                "corroborating_agents": sorted(channels),
            })
            self.client.add_conversation_message(
                self.conversations[("patterns", "coordinator")],
                "coordinator:pehchan",
                self._pat_dp(),
                f"Promoted confirmed pattern ATO-1 after block at event={event['event_id']} user={event['user_id']} agents={sorted(channels)}",
            )

    # -- main loop ------------------------------------------------------------
    def run(self, events: list[dict], takeovers: list[dict]) -> dict:
        if self.mode == "shared":
            if self.client is None:
                raise ValueError("shared mode requires a Meko client")
            self._setup_meko()

        for event in events:
            agent = event["channel"]
            local, rules = local_score(event)
            matched: list[dict] = []
            pattern_hits: list[dict] = []
            kb_hits: list[dict] = []
            searches: list[dict] = []
            shared_score = local
            pattern_match = False

            if self.mode == "shared" and local >= SEARCH_AT:
                matched, q = self._search_signals(event, agent)
                searches.append({"tool": "context_search", "datapack": "signals", "query": q,
                                 "hits": matched, "user_matched": len(matched)})
                shared_score += min(SIGNAL_BONUS_CAP, SIGNAL_BONUS_EACH * len(matched))
                if local >= KB_SEARCH_AT:
                    kb_hits, q2 = self._search_playbook(event, agent)
                    searches.append({"tool": "knowledgebase_search", "datapack": "patterns", "query": q2,
                                     "hits": kb_hits})
                if self.pattern_promoted and local >= 35:
                    pattern_hits, q3 = self._search_patterns(event, agent)
                    # R-PAT-01 gate: pattern bonus needs either an existing
                    # cross-channel signal for this user, or the classic
                    # login-burst shape in this very event.
                    f = event["features"]
                    classic_burst = (
                        agent == "login"
                        and int(f.get("failed_logins_15m", 0)) >= 3
                        and bool(f.get("success_after_failures"))
                        and bool(f.get("new_device"))
                    )
                    pattern_match = bool(pattern_hits) and (len(matched) >= 1 or classic_burst)
                    searches.append({"tool": "context_search", "datapack": "patterns", "query": q3,
                                     "hits": pattern_hits, "pattern_applied": pattern_match})
                    if pattern_match:
                        shared_score += PATTERN_BONUS
                shared_score = min(shared_score, 100)

            final_score = shared_score if self.mode == "shared" else local
            decision = decide(final_score)
            self.decisions[event["event_id"]] = decision

            saved = None
            if local >= SAVE_AT or decision == "block":
                if self.mode == "shared" or local >= SAVE_AT:
                    saved = self._save_signal(event, agent, rules, local, decision)
                    if self.mode == "shared":
                        self._log_conversation(event, agent, decision, final_score, len(matched), pattern_match)

            if decision == "block" and self.mode == "shared":
                self._maybe_promote(event)

            if local >= SEARCH_AT or final_score >= MONITOR_AT:
                ctx_chars = sum(len(s.get("query", "")) for s in searches) + sum(
                    len(h["text"]) for s in searches for h in s.get("hits", [])
                )
                matched_texts = [h["text"] for h in matched]
                expl = (
                    f"{agent} agent local score {local} from {[r['rule'] for r in rules]}. "
                )
                if self.mode == "shared":
                    expl += f"Meko signals search matched {len(matched)} prior signal(s) for user={event['user_id']}: {matched_texts}. "
                    if pattern_match:
                        expl += "Confirmed pattern ATO-1 matched in the patterns datapack (R-PAT-01). "
                else:
                    expl += "Baseline: no shared memory consulted, so no cross-channel correlation is possible. "
                expl += f"Final score {final_score} -> {decision}."
                self.traces.append({
                    "mode": self.mode,
                    "event_id": event["event_id"],
                    "ts": event["ts"],
                    "t_min": event["t_min"],
                    "user_id": event["user_id"],
                    "agent": agent,
                    "action": event["action"],
                    "features": event["features"],
                    "local_score": local,
                    "local_rules": rules,
                    "searches": searches,
                    "matched_user_signals": len(matched),
                    "pattern_match": pattern_match,
                    "final_score": final_score,
                    "decision": decision,
                    "saved_memory": saved,
                    "context_tokens_est": -(-ctx_chars // 4),
                    "explanation": expl,
                    # scoring labels (never used by agents)
                    "takeover_id": event.get("takeover_id"),
                    "takeover_step": event.get("takeover_step"),
                    "is_takeover_step": bool(event.get("is_takeover_step")),
                })

        return self._report(events, takeovers)

    def _report(self, events: list[dict], takeovers: list[dict]) -> dict:
        ev_by_id = {e["event_id"]: e for e in events}
        outcomes = []
        for tk in takeovers:
            steps = [e for e in events if e.get("takeover_id") == tk["takeover_id"]]
            block_steps = [
                e["takeover_step"] for e in steps
                if self.decisions.get(e["event_id"]) == "block"
            ]
            first_block = min(block_steps) if block_steps else None
            caught = first_block is not None
            outcomes.append({
                "takeover_id": tk["takeover_id"],
                "user_id": tk["user_id"],
                "pattern": tk["pattern"],
                "caught_before_payout": caught,
                "first_block_step": first_block,
                "steps_early": (tk["payout_step"] - first_block) if caught else None,
                "step_decisions": {e["takeover_step"]: self.decisions.get(e["event_id"]) for e in steps},
            })
        caught_list = [o for o in outcomes if o["caught_before_payout"]]
        fp_blocks = [
            t for t in self.traces
            if t["decision"] == "block" and not t["is_takeover_step"]
        ]
        benign_step_ups = [
            t for t in self.traces
            if t["decision"] in ("step_up", "block") and not t["is_takeover_step"]
        ]
        ctx_total = sum(t["context_tokens_est"] for t in self.traces)
        metrics = {
            "mode": self.mode,
            "events_processed": len(events),
            "risky_decisions": len(self.traces),
            "decisions": {
                d: sum(1 for v in self.decisions.values() if v == d)
                for d in ("allow", "monitor", "step_up", "block")
            },
            "takeovers_total": len(takeovers),
            "takeovers_caught": len(caught_list),
            "avg_steps_early_caught": (
                round(sum(o["steps_early"] for o in caught_list) / len(caught_list), 2)
                if caught_list else None
            ),
            "false_positive_blocks": len(fp_blocks),
            "false_positive_block_events": [t["event_id"] for t in fp_blocks],
            "benign_step_ups_or_blocks": len(benign_step_ups),
            "signals_saved": self.signals_saved,
            "pattern_memories_saved": self.patterns_saved,
            "pattern_promotions": len(self.promotions),
            "context_tokens_est_total_risky": ctx_total,
            "avg_context_tokens_est_per_risky_decision": (
                round(ctx_total / len(self.traces), 1) if self.traces else 0
            ),
            "meko_stats": dict(self.client.stats) if (self.mode == "shared" and self.client) else {},
            "datapacks": {
                k: {"name": v.get("datapack_name"), "id": v.get("datapack_id")}
                for k, v in self.datapacks.items()
            },
            "pattern_promotion_events": self.promotions,
        }
        return {
            "mode": self.mode,
            "metrics": metrics,
            "takeover_outcomes": outcomes,
            "traces": self.traces,
        }

    def store_report_artifact(self, report: dict) -> dict | None:
        if self.mode != "shared" or self.client is None:
            return None
        payload = {
            "metrics": report["metrics"],
            "takeover_outcomes": report["takeover_outcomes"],
        }
        artifact = self.client.artifact_put(
            "pehchan-run-summary.json",
            json.dumps(payload, indent=2).encode(),
            "application/json",
            self.conversations[("patterns", "coordinator")],
            "coordinator:pehchan",
            self._pat_dp(),
        )
        # Refresh counters so the committed metrics include this artifact_put.
        report["metrics"]["meko_stats"] = dict(self.client.stats)
        return artifact


def hero_traces(report: dict) -> dict:
    """Pick the three walkthrough traces from measured traces (not hand-written)."""
    traces = report["traces"]
    tk = [t for t in traces if t["is_takeover_step"]]
    benign = [t for t in traces if not t["is_takeover_step"]]
    early_block = next(
        (t for t in tk if t["decision"] == "block" and t.get("takeover_step") in (3, 4)
         and t["matched_user_signals"] >= 2),
        next((t for t in tk if t["decision"] == "block" and t.get("takeover_step") not in (None, 5)), None),
    )
    step_up = next(
        (t for t in tk if t["decision"] == "step_up" and t["agent"] == "support"),
        next((t for t in tk if t["decision"] == "step_up"), None),
    )
    legit_candidates = [t for t in benign if t["decision"] == "allow" and t["matched_user_signals"] == 0]
    legit_candidates.sort(key=lambda t: t["local_score"], reverse=True)
    legit_allow = legit_candidates[0] if legit_candidates else None
    return {"early_block": early_block, "step_up": step_up, "legit_allow": legit_allow}
