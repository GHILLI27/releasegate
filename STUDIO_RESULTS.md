# ReleaseGate - Studio test results (GenLayer Studio, studio.genlayer.com)

Contracts (same source file `contract/release_gate.py`):

| Mode | Constructor | Address |
|---|---|---|
| DEMO | `grace_seconds=300, demo_mode=true` | `0x36c186b7551c2F5239799d28815dEc281e099318` |
| LIVE | `grace_seconds=86400, demo_mode=false` | `0xb405b5FFdd0345AB4e83e9907731eBe4b5C19bCC` |

All tests were run on the DEMO contract (demo mode allows real, already-released PyPI
versions and short deadlines so every branch can be exercised in minutes).
Funder: `0xaeD00d6312a143c0871D9c1fbeF1550C8Ff14813`.
Beneficiary: `0x2db8d357E9576CC4dDB20E9136963F1d18d30102`. 1 GEN locked per gate.

| Test | Gate | Input | Expected | Result | Evidence |
|---|---|---|---|---|---|
| A - on time | 1 | six 1.16.0, deadline 1620259200 | `PAY`, state PAID, published_at 1620224297 | passed | evidence/A_paid.png |
| B - late | 3 | six 1.16.0, deadline 1619827200 | `REFUND_LATE`, state REFUNDED | passed | evidence/B_late_refund.png |
| C1 - not released, inside grace | 4 | six 99.99.99, deadline = now+600s | `WAIT_NOT_RELEASED`, state OPEN, last_read NOT_FOUND | passed | evidence/C1_wait.png |
| C2 - not released, grace over | 4 | same gate, settled after deadline+300s | `REFUND_NOT_RELEASED` | passed | evidence/C2_refund.png |
| D - settle twice | 1 | settle on a final gate | `ALREADY_FINAL` error | passed | evidence/D_already_final.png |
| E - bad package name | - | package `../x` | `BAD_PACKAGE_NAME` error | passed | evidence/E_bad_name.png |

Notes
- Validators read `https://pypi.org/pypi/<package>/<version>/json` and must agree on one
  normalised string (`OK|<epoch>`, `NOT_FOUND`, `YANKED`, `UNREADABLE`). The contract code,
  not a model, compares it with the deadline.
- An HTTP 404 from PyPI is treated as `NOT_FOUND`; any other failure is `UNREADABLE`, which
  never moves money (`RETRY_UNREADABLE`).
- Pure-logic unit tests (no GenLayer needed): `python tests/test_logic.py`.
