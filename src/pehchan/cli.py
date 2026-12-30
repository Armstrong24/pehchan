"""Pehchan CLI.

    pehchan run [--out DIR] [--seed N] [--suffix X] [--baseline-only] [--shared-only]

Shared mode needs a running local Meko (see README). Baseline mode needs
nothing. Both modes run over the identical seeded stream.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .data_gen import generate_stream
from .engine import Engine
from .report import demo_html, metrics_markdown, walkthroughs_markdown


def _repo_root() -> Path:
    # src/pehchan/cli.py -> repo root is two levels above src/
    return Path(__file__).resolve().parents[2]


def run(args) -> int:
    root = Path(args.out).resolve() if args.out else _repo_root()
    stream = generate_stream(seed=args.seed)
    meta = {
        "seed": stream["seed"],
        "total_events": stream["total_events"],
        "n_users": len(stream["users"]),
        "n_takeovers": len(stream["takeovers"]),
        "n_tricky": len(stream["tricky_user_ids"]),
    }
    print(f"Stream: {meta['total_events']} events, {meta['n_takeovers']} planted takeovers (seed {args.seed})")

    baseline = None
    shared = None
    artifact = None

    if not args.shared_only:
        eng = Engine("baseline")
        baseline = eng.run(stream["events"], stream["takeovers"])
        m = baseline["metrics"]
        print(f"Baseline : caught {m['takeovers_caught']}/{m['takeovers_total']} · "
              f"false-positive blocks {m['false_positive_blocks']} · signals saved (isolated) {m['signals_saved']}")

    if not args.baseline_only:
        from .meko_client import MekoClient, MekoUnavailable, new_run_suffix

        suffix = args.suffix or new_run_suffix()
        try:
            client = MekoClient()
        except MekoUnavailable as e:
            print(f"ERROR: shared mode needs local Meko. {e}", file=sys.stderr)
            print("Hint: `pehchan run --baseline-only` runs without Meko.", file=sys.stderr)
            return 2
        print(f"Meko server: {client.server_info} (run suffix {suffix})")
        playbook = root / "docs" / "playbook.md"
        eng = Engine("shared", client=client, playbook_path=str(playbook), run_suffix=suffix)
        shared = eng.run(stream["events"], stream["takeovers"])
        artifact = eng.store_report_artifact(shared)
        m = shared["metrics"]
        print(f"Shared   : caught {m['takeovers_caught']}/{m['takeovers_total']} · "
              f"avg steps early {m['avg_steps_early_caught']} · false-positive blocks {m['false_positive_blocks']} · "
              f"signals saved {m['signals_saved']} · pattern promotions {m['pattern_promotions']}")
        print(f"Meko calls: {json.dumps(m.get('meko_stats', {}), sort_keys=True)}")
        if artifact:
            print(f"Report stored in Meko patterns datapack as artifact sha256={artifact.get('content_hash')}")

    results_dir = root / "results"
    docs_dir = root / "docs"
    results_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "stream": meta,
        "shared": ({"metrics": shared["metrics"], "takeover_outcomes": shared["takeover_outcomes"]} if shared else None),
        "baseline": ({"metrics": baseline["metrics"], "takeover_outcomes": baseline["takeover_outcomes"]} if baseline else None),
        "meko_report_artifact": artifact,
    }
    (results_dir / "results.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")

    traces_payload = {
        "shared": shared["traces"] if shared else [],
        "baseline": baseline["traces"] if baseline else [],
    }
    (results_dir / "traces.json").write_text(json.dumps(traces_payload, indent=2, sort_keys=True) + "\n")

    (docs_dir / "metrics.md").write_text(metrics_markdown(meta, shared, baseline))
    if shared:
        (docs_dir / "walkthroughs.md").write_text(walkthroughs_markdown(shared))
    (docs_dir / "index.html").write_text(demo_html(meta, shared, baseline))

    print(f"Wrote {results_dir/'results.json'}")
    print(f"Wrote {results_dir/'traces.json'}")
    print(f"Wrote {docs_dir/'metrics.md'} and demo page {docs_dir/'index.html'}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pehchan", description="Pehchan — agents that remember the attacker")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="generate the stream and run baseline + shared (Meko) modes")
    r.add_argument("--out", default=None, help="repo root to write results/docs into (default: package repo root)")
    r.add_argument("--seed", type=int, default=20261230)
    r.add_argument("--suffix", default=None, help="datapack name suffix for this run (default: random)")
    r.add_argument("--baseline-only", action="store_true", help="skip Meko shared mode")
    r.add_argument("--shared-only", action="store_true", help="skip baseline mode")
    r.set_defaults(func=run)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
