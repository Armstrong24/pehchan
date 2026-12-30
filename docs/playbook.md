# Pehchan fraud playbook (synthetic knowledge base)
## R-LOGIN-01 Credential stuffing burst
Three or more failed logins for one account within 15 minutes, followed by a success from a new device, is a strong takeover precursor.
## R-SUP-01 Password reset after login failures
A password-reset request via support within 2 hours of a login-failure burst means the attacker may be trying to convert a failed login into account control. Step up identity proofing instead of resetting on weak proof.
## R-DEV-02 Impossible travel
A new device appearing in a distant geography within 2 hours of the user's known location is inconsistent with legitimate travel unless corroborated.
## R-PAY-01 First payment to a new payee after account changes
A high-value first payment to a new payee shortly after a reset or device enrolment is the monetisation step of an account takeover. Hold and review.
## Pattern ATO-1
Confirmed pattern: login burst -> support reset -> new device/impossible travel -> first high-value payment to new payee. Signals in separate channels are each weak; together they are conclusive.
