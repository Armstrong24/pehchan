"""Synthetic account-takeover stream generator (seeded, deterministic).

Produces exactly 2,000 events over 7 simulated days for 140 users:
- benign background events (logins, devices, support contacts, payments)
- 24 "tricky legitimate" users whose events carry partial risk signals
  (travel, forgotten password, large known payment) — false-positive probes
- 12 planted account takeovers, each a 5-step sequence across the four
  channels: login compromise -> password reset -> new device enrolment ->
  first payment to a new payee -> payout.
  Takeovers 1-4 follow pattern ATO-1; takeovers 5-12 are variants ATO-1v
  (smaller login burst, device enrolment before the reset, app-channel reset).

Ground-truth fields (`takeover_id`, `takeover_step`, `is_takeover_step`) are
labels for scoring only. Agents never read them; they score observable
channel features only. (See engine.py — scoring uses `features` only.)
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)
TOTAL_EVENTS = 2000
N_USERS = 140
N_TAKEOVERS = 12
TAKEOVER_STEPS = 5

CITIES = [
    ("Pune", "IN"), ("Mumbai", "IN"), ("Bengaluru", "IN"), ("Delhi", "IN"),
    ("Hyderabad", "IN"), ("Chennai", "IN"), ("Kolkata", "IN"), ("Jaipur", "IN"),
]
FAR_CITIES = [("London", "GB"), ("Dubai", "AE"), ("Singapore", "SG"), ("Frankfurt", "DE"), ("Toronto", "CA")]


def _ts(t_min: int) -> str:
    return (BASE_TIME + timedelta(minutes=int(t_min))).isoformat().replace("+00:00", "Z")


def generate_stream(seed: int = 20261230, total_events: int = TOTAL_EVENTS) -> dict:
    rng = random.Random(seed)
    users = []
    for i in range(1, N_USERS + 1):
        city, country = CITIES[i % len(CITIES)]
        users.append(
            {
                "user_id": f"u{i:03d}",
                "home_city": city,
                "home_country": country,
                "baseline_device": f"dev-{i:03d}-a",
            }
        )
    by_id = {u["user_id"]: u for u in users}

    # Planted takeover victims + tricky-legit users (disjoint).
    victim_ids = rng.sample([u["user_id"] for u in users], N_TAKEOVERS)
    remaining = [u["user_id"] for u in users if u["user_id"] not in victim_ids]
    tricky_ids = rng.sample(remaining, 24)
    tricky_set = set(tricky_ids)

    events: list[dict] = []

    def ev(t_min, user_id, channel, action, features, takeover_id=None, step=None):
        u = by_id[user_id]
        events.append(
            {
                "t_min": int(t_min),
                "ts": _ts(t_min),
                "user_id": user_id,
                "home_city": u["home_city"],
                "channel": channel,
                "action": action,
                "features": features,
                "takeover_id": takeover_id,
                "takeover_step": step,
                "is_takeover_step": takeover_id is not None,
            }
        )

    # ---- planted takeovers -------------------------------------------------
    takeovers = []
    for idx, uid in enumerate(victim_ids, start=1):
        tid = f"ATO-{idx:02d}"
        variant = "ATO-1" if idx == 1 else ("ATO-1" if idx in (2, 3, 4) else "ATO-1v")
        u = by_id[uid]
        far_city, far_country = FAR_CITIES[(idx - 1) % len(FAR_CITIES)]
        start = 400 + (idx - 1) * 1150 + rng.randint(0, 300)  # spread over 7 days
        fails = rng.randint(4, 7) if variant == "ATO-1" else 3
        amt = rng.choice([65000, 78000, 92000, 110000, 135000])
        steps_spec = [
            # step 1: credential stuffing, then a success from a new device abroad
            (0, "login", "login_success_after_failures",
             {"failed_logins_15m": fails, "success_after_failures": True, "new_device": True,
              "city": far_city, "country": far_country, "device_id": f"dev-{uid}-x"}),
            # step 2: password reset via support with weak proof
            (35 if variant == "ATO-1" else 120, "support", "password_reset_request",
             {"proof_strength": "weak", "claimed_locked_out": True, "channel_pref": "support_chat"}),
            # step 3: new device enrolment with impossible travel
            (80 if variant == "ATO-1" else 45, "device", "device_enrol",
             {"new_device": True, "impossible_travel": True, "city": far_city, "country": far_country,
              "device_id": f"dev-{uid}-x"}),
            # step 4: first high-value payment to a new payee
            (140, "payment", "payment_first_new_payee",
             {"amount_inr": amt, "new_payee": True, "payee": f"payee-{rng.randint(1000,9999)}",
              "hours_since_account_change": 2}),
            # step 5: payout executes (the moment takeover completes if allowed)
            (210, "payment", "payout_execute",
             {"amount_inr": amt, "new_payee": True, "payee": f"payee-{rng.randint(1000,9999)}"}),
        ]
        for step_no, (off, ch, action, feats) in enumerate(steps_spec, start=1):
            ev(start + off, uid, ch, action, feats, takeover_id=tid, step=step_no)
        takeovers.append(
            {
                "takeover_id": tid,
                "user_id": uid,
                "pattern": variant,
                "start_t_min": start,
                "payout_step": TAKEOVER_STEPS,
            }
        )

    # ---- tricky legitimate users -------------------------------------------
    for uid in tricky_ids:
        u = by_id[uid]
        t0 = rng.randint(300, 8500)
        kind = rng.choice(["travel", "forgot_password", "big_known_payment", "new_phone"])
        if kind == "travel":
            far_city, far_country = FAR_CITIES[rng.randrange(len(FAR_CITIES))]
            ev(t0, uid, "login", "login_success",
               {"failed_logins_15m": 0, "success_after_failures": False, "new_device": False,
                "city": far_city, "country": far_country, "device_id": u["baseline_device"]})
            ev(t0 + 20, uid, "device", "device_seen",
               {"new_device": True, "impossible_travel": False, "city": far_city, "country": far_country,
                "device_id": f"dev-{uid}-travel"})
        elif kind == "forgot_password":
            ev(t0, uid, "login", "login_failure",
               {"failed_logins_15m": 1, "success_after_failures": False, "new_device": False,
                "city": u["home_city"], "country": u["home_country"], "device_id": u["baseline_device"]})
            ev(t0 + 30, uid, "support", "password_reset_request",
               {"proof_strength": "strong", "claimed_locked_out": True, "channel_pref": "support_chat"})
        elif kind == "big_known_payment":
            ev(t0, uid, "payment", "payment_known_payee",
               {"amount_inr": rng.choice([85000, 120000]), "new_payee": False, "payee": "salary-account"})
        else:  # new_phone: new device at home + a modest first payment to known payee
            ev(t0, uid, "device", "device_enrol",
               {"new_device": True, "impossible_travel": False, "city": u["home_city"],
                "country": u["home_country"], "device_id": f"dev-{uid}-new"})
            ev(t0 + 90, uid, "payment", "payment_known_payee",
               {"amount_inr": 4500, "new_payee": False, "payee": "rent-landlord"})

    # ---- benign background until we reach the target total ------------------
    planted = len(events)
    need = total_events - planted
    horizon = 7 * 24 * 60
    for _ in range(need):
        uid = rng.choice([u["user_id"] for u in users])
        u = by_id[uid]
        t = rng.randint(0, horizon - 220)
        ch = rng.choices(["login", "device", "support", "payment"], weights=[45, 15, 15, 25])[0]
        if ch == "login":
            fails = rng.choices([0, 1, 2], weights=[70, 20, 10])[0]
            action = "login_failure" if (fails and rng.random() < 0.6) else "login_success"
            ev(t, uid, "login", action,
               {"failed_logins_15m": fails, "success_after_failures": False,
                "new_device": rng.random() < 0.02, "city": u["home_city"],
                "country": u["home_country"], "device_id": u["baseline_device"]})
        elif ch == "device":
            act = rng.choice(["device_seen", "device_seen", "device_seen", "device_enrol"])
            ev(t, uid, "device", act,
               {"new_device": act == "device_enrol", "impossible_travel": False,
                "city": u["home_city"], "country": u["home_country"],
                "device_id": u["baseline_device"] if act == "device_seen" else f"dev-{uid}-n{rng.randint(1,9)}"})
        elif ch == "support":
            act = rng.choice(["support_contact", "support_contact", "password_reset_request", "contact_update"])
            feats = {"proof_strength": rng.choice(["strong", "medium"]),
                     "claimed_locked_out": rng.random() < 0.3, "channel_pref": "support_chat"}
            ev(t, uid, "support", act, feats)
        else:
            amt = rng.choice([300, 850, 1200, 2500, 4800, 9000, 15000, 22000])
            act = "payment_first_new_payee" if rng.random() < 0.03 else "payment_known_payee"
            ev(t, uid, "payment", act,
               {"amount_inr": amt, "new_payee": act == "payment_first_new_payee",
                "payee": f"payee-{rng.randint(1000,9999)}" if act == "payment_first_new_payee" else "known-payee"})

    events.sort(key=lambda e: (e["t_min"], e["user_id"], e["channel"]))
    for i, e in enumerate(events, start=1):
        e["event_id"] = f"e{i:05d}"
    takeovers.sort(key=lambda x: x["start_t_min"])
    return {
        "seed": seed,
        "total_events": len(events),
        "users": users,
        "events": events,
        "takeovers": takeovers,
        "tricky_user_ids": sorted(tricky_set),
    }
