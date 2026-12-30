# Pehchan decision-trace walkthroughs

Rendered directly from the measured shared-mode traces of the committed run.

## 1 · Early block — cross-channel signals confirm the takeover

- Event `e00131` at 2026-01-01T11:03:00Z · user `u050` · device agent · `device_enrol`
- Features: `{"city": "London", "country": "GB", "device_id": "dev-u050-x", "impossible_travel": true, "new_device": true}`
- Local rules: R-DEV-01 (+20); R-DEV-02 (+35); R-DEV-03 (+10) → local score **65**
- Meko `context_search` on datapack `signals`: query "risk signal user=u050 failed login burst password reset new device impossible travel payment new payee"
  - hit score=0.2806498471744829 id=045506eb-cf29-4802-84a2-3270ae40607b: user=u050 agent=support event=e00120 channel=support action=password_reset_request ts=2026-01-01T10:18:00Z rules=R-SUP-02,R-SUP-03,R-SUP-04 local_score=45 decision_at_save=step_up
  - hit score=0.27072797272720184 id=522ac07a-81fb-405a-b089-3df0e4db7428: user=u050 agent=login event=e00115 channel=login action=login_success_after_failures ts=2026-01-01T09:43:00Z rules=R-LOGIN-01,R-LOGIN-02,R-LOGIN-03,R-LOGIN-04 local_score=75 decision_at_save=step_up
- Meko `knowledgebase_search` on datapack `patterns`: query "impossible travel new device distant geography"
  - hit score=0.9997157743211718 id=4ad90655-ccf2-4618-947d-131f965c766d: Document: playbook
Section: Pehchan fraud playbook (synthetic knowledge base) > R-DEV-02 Impossible travel

A new device appearing in a distant geography within 2 hours of the user's known location is inconsistent with l
- Matched prior signals for this user: **2** · pattern match: **False**
- Final score **85** → decision **block**
- Memory saved: `user=u050 agent=device event=e00131 channel=device action=device_enrol ts=2026-01-01T11:03:00Z rules=R-DEV-01,R-DEV-02,R-DEV-03 local_score=65 decision_at_save=block` (id=f8418a71-434a-4214-bc88-dafe252dfb2b)
- Context tokens (est.): 196

_device agent local score 65 from ['R-DEV-01', 'R-DEV-02', 'R-DEV-03']. Meko signals search matched 2 prior signal(s) for user=u050: ['user=u050 agent=support event=e00120 channel=support action=password_reset_request ts=2026-01-01T10:18:00Z rules=R-SUP-02,R-SUP-03,R-SUP-04 local_score=45 decision_at_save=step_up', 'user=u050 agent=login event=e00115 channel=login action=login_success_after_failures ts=2026-01-01T09:43:00Z rules=R-LOGIN-01,R-LOGIN-02,R-LOGIN-03,R-LOGIN-04 local_score=75 decision_at_save=step_up']. Final score 85 -> block._

## 2 · Step-up instead of a blind reset

- Event `e00120` at 2026-01-01T10:18:00Z · user `u050` · support agent · `password_reset_request`
- Features: `{"channel_pref": "support_chat", "claimed_locked_out": true, "proof_strength": "weak"}`
- Local rules: R-SUP-02 (+20); R-SUP-03 (+15); R-SUP-04 (+10) → local score **45**
- Meko `context_search` on datapack `signals`: query "risk signal user=u050 failed login burst password reset new device impossible travel payment new payee"
  - hit score=0.27146254817639787 id=522ac07a-81fb-405a-b089-3df0e4db7428: user=u050 agent=login event=e00115 channel=login action=login_success_after_failures ts=2026-01-01T09:43:00Z rules=R-LOGIN-01,R-LOGIN-02,R-LOGIN-03,R-LOGIN-04 local_score=75 decision_at_save=step_up
- Meko `knowledgebase_search` on datapack `patterns`: query "password reset after login failures step up identity proofing"
  - hit score=0.9998548699493768 id=a30bcf52-49b3-4cce-8574-bbfd1c5b4a28: Document: playbook
Section: Pehchan fraud playbook (synthetic knowledge base) > R-SUP-01 Password reset after login failures

A password-reset request via support within 2 hours of a login-failure burst means the attacke
- Matched prior signals for this user: **1** · pattern match: **False**
- Final score **55** → decision **step_up**
- Memory saved: `user=u050 agent=support event=e00120 channel=support action=password_reset_request ts=2026-01-01T10:18:00Z rules=R-SUP-02,R-SUP-03,R-SUP-04 local_score=45 decision_at_save=step_up` (id=045506eb-cf29-4802-84a2-3270ae40607b)
- Context tokens (est.): 177

_support agent local score 45 from ['R-SUP-02', 'R-SUP-03', 'R-SUP-04']. Meko signals search matched 1 prior signal(s) for user=u050: ['user=u050 agent=login event=e00115 channel=login action=login_success_after_failures ts=2026-01-01T09:43:00Z rules=R-LOGIN-01,R-LOGIN-02,R-LOGIN-03,R-LOGIN-04 local_score=75 decision_at_save=step_up']. Final score 55 -> step_up._

## 3 · Legitimate-but-odd — allowed, with the trace to prove why

- Event `e00103` at 2026-01-01T08:47:00Z · user `u012` · support agent · `password_reset_request`
- Features: `{"channel_pref": "support_chat", "claimed_locked_out": true, "proof_strength": "medium"}`
- Local rules: R-SUP-02 (+20); R-SUP-03 (+5); R-SUP-04 (+10) → local score **35**
- Meko `context_search` on datapack `signals`: query "risk signal user=u012 failed login burst password reset new device impossible travel payment new payee"
  - (no hits)
- Matched prior signals for this user: **0** · pattern match: **False**
- Final score **35** → decision **allow**
- Memory saved: `user=u012 agent=support event=e00103 channel=support action=password_reset_request ts=2026-01-01T08:47:00Z rules=R-SUP-02,R-SUP-03,R-SUP-04 local_score=35 decision_at_save=allow` (id=38418ef5-1cc0-4df5-9453-224d10f77d9c)
- Context tokens (est.): 26

_support agent local score 35 from ['R-SUP-02', 'R-SUP-03', 'R-SUP-04']. Meko signals search matched 0 prior signal(s) for user=u012: []. Final score 35 -> allow._
