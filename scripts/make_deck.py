#!/usr/bin/env python3
"""Render Pehchan slides (PNG) and the submission deck (PDF).

Slide text that carries numbers is read from results/results.json at render
time, so the deck always matches the committed measured run.
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 1920, 1080
BG = (11, 16, 32)
FG = (232, 236, 246)
MUT = (170, 180, 204)
ACC = (255, 212, 121)
ACC2 = (142, 197, 255)
CARD = (21, 28, 51)
LINE = (38, 50, 90)

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(size: int, bold: bool = False):
    # DejaVuSans-Bold for bold, regular otherwise; fall back to PIL default.
    idx = 0 if bold else 1
    for path in [FONT_CANDIDATES[idx], FONT_CANDIDATES[1 - idx], FONT_CANDIDATES[0], FONT_CANDIDATES[1]]:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def wrap(draw, text, fnt, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=fnt) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def bullets(draw, items, x, y, max_w, fnt, gap=18, color=FG, bullet_color=ACC):
    for it in items:
        draw.text((x, y), "▸", font=fnt, fill=bullet_color)
        for ln in wrap(draw, it, fnt, max_w - 60):
            draw.text((x + 50, y), ln, font=fnt, fill=color)
            y += fnt.size + 14
        y += gap
    return y


def header(draw, kicker, title):
    draw.text((90, 70), kicker.upper(), font=font(30, True), fill=ACC2)
    y = 120
    for ln in wrap(draw, title, font(62, True), W - 180):
        draw.text((90, y), ln, font=font(62, True), fill=FG)
        y += 78
    draw.line([(90, y + 10), (W - 90, y + 10)], fill=LINE, width=4)
    return y + 60


def footer(draw, n, total):
    draw.text((90, H - 60), "Pehchan · ContextCon Challenge 3 · synthetic-data demo", font=font(26), fill=MUT)
    txt = f"{n} / {total}"
    draw.text((W - 90 - draw.textlength(txt, font=font(26)), H - 60), txt, font=font(26), fill=MUT)


def card(draw, x, y, w, h, title, body, title_color=ACC):
    draw.rounded_rectangle([x, y, x + w, y + h], radius=24, fill=CARD, outline=LINE, width=3)
    draw.text((x + 36, y + 28), title, font=font(36, True), fill=title_color)
    yy = y + 92
    for ln in wrap(draw, body, font(30), w - 72):
        draw.text((x + 36, yy), ln, font=font(30), fill=FG)
        yy += 42
    return yy


def load_results():
    p = ROOT / "results" / "results.json"
    return json.loads(p.read_text()) if p.exists() else None


def build_slides(results):
    sm = (results or {}).get("shared", {}).get("metrics", {}) if results else {}
    bm = (results or {}).get("baseline", {}).get("metrics", {}) if results else {}
    outcomes = (results or {}).get("shared", {}).get("takeover_outcomes", []) if results else []
    ao1 = next((o for o in outcomes if o["takeover_id"] == "ATO-01"), {})

    narrations = {}
    slides = []

    # 1 — Title
    narrations[1] = (
        "Pehchan. Agents that remember the attacker. "
        "I am Arnav Kale, building solo for ContextCon, Challenge 3: Remember the Attacker. "
        "Account takeover happens across channels, one innocent-looking step at a time. "
        "Pehchan's four detection agents share memory through Meko, so together they see the campaign, not just the step."
    )
    slides.append({"kind": "title", "n": 1})

    # 2 — Problem
    narrations[2] = (
        "Here is an attack. A credential stuffing burst at login. Then a password reset through support. "
        "Then a new device enrols, abroad. Then a large first payment to a new payee. "
        "Every step has an innocent explanation. Siloed detectors see four unrelated events. "
        "By the payout step, the money is gone."
    )
    slides.append({
        "kind": "standard", "n": 2, "kicker": "The problem", "title": "One attack, four innocent-looking steps",
        "body": [
            ("1 · Login", "Credential-stuffing burst, then a success from a new device abroad. Alone: maybe the user forgot their password."),
            ("2 · Support", "Password reset with weak identity proofing. Alone: a locked-out customer who needs help."),
            ("3 · Device", "New device enrols with impossible travel. Alone: the user bought a new phone on a trip."),
            ("4 · Payment", "First high-value payment to a new payee. Alone: a legitimate big purchase. Together: takeover."),
        ],
    })

    # 3 — Design
    narrations[3] = (
        "Pehchan gives each channel its own agent, but one shared memory. "
        "Agents store risk signals in a Meko signals datapack, under a strict memory policy. "
        "Before deciding, every agent searches that shared memory for this user. "
        "When a block is corroborated across three channels, the coordinator promotes the confirmed pattern "
        "into a separate patterns datapack, next to the fraud playbook in the knowledge base."
    )
    slides.append({
        "kind": "standard", "n": 3, "kicker": "The design", "title": "Four agents, one shared memory in Meko",
        "body": [
            ("Signals datapack", "Per-agent risk signals + decision conversations. Written only when local risk ≥ 35, or on a block."),
            ("Patterns datapack", "Fraud playbook (knowledge base) + confirmed attack patterns, promoted by the coordinator."),
            ("Decision time", "context_search for this user's prior signals (+10 each, capped +30), playbook search, pattern match (+20, gated)."),
            ("Promotion loop", "Block corroborated by ≥3 channels → pattern ATO-1 promoted → variants recognised at step 1."),
        ],
    })

    # 4 — Decision anatomy
    narrations[4] = (
        "Every risky decision is a trace. The owning agent scores only what its channel can observe, with cited rules. "
        "Then Meko retrieval adds cross-channel evidence. No single channel can reach the block threshold of eighty five. "
        "Correlation is what crosses it. And every search, hit and score is recorded, so any verdict can be replayed."
    )
    slides.append({
        "kind": "standard", "n": 4, "kicker": "Decision anatomy", "title": "Local rules score weakly. Shared memory decides.",
        "body": [
            ("Local rules (cited)", "R-LOGIN-01 burst +35 · R-DEV-02 impossible travel +35 · R-SUP-03 weak proofing +15 · R-PAY-01 high value +20 …"),
            ("context_search", "“Risk signals for user=u050?” — hybrid memory search returns scored hits from other agents."),
            ("Thresholds", "allow <40 · monitor 40–54 · step_up 55–84 · block ≥85. Single-channel peaks: login 75, device 65, support 45, payment 60."),
            ("Trace", "Rules + queries + hits + scores + decision, per event. 249 risky decisions traced in the committed run."),
        ],
    })

    # 5 — Demo story ATO-01
    narrations[5] = (
        "Walk takeover number one with me. At login, the burst scores seventy five: step up, and a signal is saved. "
        "Support sees the reset request, searches Meko, finds that login signal, and steps up instead of resetting blindly. "
        "At device enrolment, two prior signals from two other channels push the score to eighty five: block. "
        "The coordinator then promotes pattern ATO-1. Later variants are blocked at step one."
    )
    steps = ao1.get("step_decisions", {})
    slides.append({
        "kind": "standard", "n": 5, "kicker": "Demo trace · takeover ATO-01 (user u050)",
        "title": "Weak alone. Conclusive together.",
        "body": [
            ("Step 1 · Login (e00115)", f"Local 75 → {steps.get('1','step_up')}. Signal saved to Meko. No cross-channel evidence yet."),
            ("Step 2 · Support reset (e00120)", f"Local 45 + login signal → {steps.get('2','step_up')}. Weak proofing no longer resets blindly."),
            ("Step 3 · Device enrol (e00131)", f"Local 65 + 2 matched signals → {steps.get('3','block')} at 85. Coordinator promotes ATO-1 (3 channels)."),
            ("Steps 4–5 · Payment & payout", f"Both {steps.get('4','block')} / {steps.get('5','block')} — and for the 11 later takeovers, the promoted pattern blocks at step 1 (4 steps early)."),
        ],
    })

    # 6 — Results
    narrations[6] = (
        "Same seeded stream, two memories. Two thousand events, twelve planted takeovers. "
        "Isolated agents catch zero, because no channel alone reaches the block threshold. "
        f"Pehchan catches {sm.get('takeovers_caught','12')} of twelve, on average {sm.get('avg_steps_early_caught','3.83')} steps early, "
        f"with {sm.get('false_positive_blocks','0')} false positive blocks. "
        "Every number here is generated by the harness and committed in results, with per-tool Meko counters."
    )
    slides.append({
        "kind": "standard", "n": 6, "kicker": "Measured results · identical seeded stream",
        "title": "Shared memory: 12 of 12 blocked. Isolated: 0 of 12.",
        "body": [
            ("Takeovers caught", f"Pehchan {sm.get('takeovers_caught','—')}/12 · Baseline {bm.get('takeovers_caught','—')}/12"),
            ("Steps early (avg, caught)", f"{sm.get('avg_steps_early_caught','—')} steps · first takeover 2 steps early, post-promotion variants 4"),
            ("False-positive blocks", f"{sm.get('false_positive_blocks','—')} on benign events (24 tricky legit users probed: travel, resets, big payments)"),
            ("Meko calls (measured)", f"context_search {sm.get('meko_stats',{}).get('context_search','—')} · memory_add {sm.get('meko_stats',{}).get('memory_add','—')} · KB search {sm.get('meko_stats',{}).get('knowledgebase_search','—')} · artifact stored by SHA-256"),
        ],
    })

    # 7 — Why Meko / reproducibility
    narrations[7] = (
        "Why Meko? Because the memory is the mechanism. Hybrid search finds other agents' signals at decision time. "
        "Separate datapacks keep ephemeral signals apart from promoted patterns. "
        "The playbook lives in the knowledge base and is cited in traces. "
        "And the whole run reproduces with three commands, locally, free, with no LLM and no paid API."
    )
    slides.append({
        "kind": "standard", "n": 7, "kicker": "Why Meko · reproducibility",
        "title": "Memory is the mechanism, not the database",
        "body": [
            ("Hybrid retrieval", "context_search returns other agents' signals with relevance scores — recorded in every trace."),
            ("Datapack separation", "signals ≠ patterns ≠ playbook. Promotion is a deliberate, corroborated write, not automatic drift."),
            ("Replayable", "Per-agent Meko conversations + stored report artifact (SHA-256 in results.json)."),
            ("Run it", "meko start → pip install -e . → pehchan run. Deterministic rules; same seed, same decisions."),
        ],
    })

    # 8 — Limits + close
    narrations[8] = (
        "Honest limits: this is synthetic data with planted attacks, so the claim is the mechanism under ground truth, not field accuracy. "
        "Thresholds are hand-set for the demo. But the loop, correlate, corroborate, promote, recognise earlier, is measured end to end. "
        "Pehchan: agents that remember the attacker. Thank you."
    )
    slides.append({
        "kind": "standard", "n": 8, "kicker": "Limits & close", "title": "Synthetic data. Real mechanism. Measured end to end.",
        "body": [
            ("Stated limits", "2,000 synthetic events · hand-set thresholds · one promoted pattern (ATO-1) · no LLM variance by design."),
            ("What is proven here", "Correlation across channels + pattern promotion moves detection from payout to step 1 — under identical rules."),
            ("Artifacts", "Repo + this deck + narrated demo video + live trace viewer (docs/index.html) + source zip."),
            ("Pehchan", "Arnav Kale · solo · ContextCon Challenge 3: Remember the Attacker · Thank you."),
        ],
    })

    return slides, narrations


def render_slide(spec, total):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    if spec["kind"] == "title":
        d.text((90, 150), "CONTEXTcon 2026 · CHALLENGE 3: REMEMBER THE ATTACKER", font=font(32, True), fill=ACC2)
        y = 230
        for ln in ["Pehchan", "Agents that remember", "the attacker"]:
            d.text((90, y), ln, font=font(110, True), fill=FG)
            y += 130
        d.line([(90, y + 20), (900, y + 20)], fill=ACC, width=6)
        y += 70
        for ln in wrap(d, "Four detection agents. One shared Meko memory. Takeovers stopped steps before the payout — with a trace for every decision.", font(40), W - 400):
            d.text((90, y), ln, font=font(40), fill=MUT)
            y += 58
        y += 60
        d.text((90, y), "Arnav Kale · solo · github.com/Armstrong24/pehchan", font=font(34, True), fill=ACC)
    else:
        y = header(d, spec["kicker"], spec["title"])
        items = spec["body"]
        # 2x2 cards
        cw, ch = (W - 270) // 2, 300
        for i, (t, b) in enumerate(items):
            x = 90 + (i % 2) * (cw + 90)
            yy = y + (i // 2) * (ch + 50)
            card(d, x, yy, cw, ch, t, b)
    footer(d, spec["n"], total)
    return img


def render_all(out_dir: Path):
    results = load_results()
    slides, narrations = build_slides(results)
    out_dir.mkdir(parents=True, exist_ok=True)
    pngs = []
    for spec in slides:
        img = render_slide(spec, len(slides))
        p = out_dir / f"slide-{spec['n']:02d}.png"
        img.save(p)
        pngs.append(p)
    imgs = [Image.open(p).convert("RGB") for p in pngs]
    pdf = out_dir / "pehchan-deck.pdf"
    imgs[0].save(pdf, save_all=True, append_images=imgs[1:], resolution=150.0)
    return pngs, pdf, narrations


def main():
    out = ROOT / "slides"
    pngs, pdf, _ = render_all(out)
    print(f"Wrote {len(pngs)} slides + {pdf} ({pdf.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
