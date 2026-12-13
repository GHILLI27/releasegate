# ReleaseGate

Pay-on-release escrow for open-source software, as a single GenLayer Intelligent Contract.

A funder locks GEN against one checkable promise:

> PyPI package `<name>` version `<x.y.z>` is published on or before `<deadline>`.

When someone calls `settle`, every validator independently reads the official PyPI JSON
record of that exact version. They must agree on **one normalised fact**, and the contract
code (not an AI model) applies the deadline rule and moves the money.

| Registry result | Outcome |
|---|---|
| Earliest upload time <= deadline | beneficiary is paid |
| Earliest upload time > deadline | funder refunded (`REFUND_LATE`) |
| Version missing or yanked, grace period over | funder refunded (`REFUND_NOT_RELEASED`) |
| Version missing or yanked, still inside grace | nothing changes (`WAIT_NOT_RELEASED`), retry later |
| Registry unreadable / odd page / wrong version served | nothing changes (`RETRY_UNREADABLE`), no penalty ever |
| Version already existed before the gate was created | funder refunded (`REFUND_PREEXISTING`) - a bounty must pay for new work |

## Why consensus matters here

- `gl.eq_principle.strict_eq` is used on a normalised string (`OK|<epoch>`, `YANKED`,
  `NOT_FOUND`, `UNREADABLE`). Validators must match exactly, so a validator that sees a
  different publish time, or an outage the leader did not see, makes the round fail instead
  of paying the wrong person.
- Normalisation takes the **earliest** upload time among all files of the version, so a
  later extra wheel cannot move the time, and a yanked file is never counted as a release.
- The deadline comparison, grace logic and payouts live in pure code (`decide`), which is
  unit-tested without GenLayer (`tests/test_logic.py`).
- Only the official `pypi.org` domain is ever fetched; package and version strings are
  validated by regex, so no URL can be injected.

## State design

`gates: TreeMap[str, str]` (JSON per gate: package, version, deadline, created_at, amount,
funder, beneficiary, state, published_at, checks, note), `gate_count`, `grace_seconds`,
`demo_mode`. State is set to `PAID` / `REFUNDED` **before** the transfer is emitted, and a
final gate cannot be settled again.

## API

- `create_gate(package, version, deadline, beneficiary)` payable - `deadline` is unix seconds (UTC)
- `settle(gate_id)` - anyone can call it
- views: `get_gate`, `get_count`, `get_config`, `is_released_on_time`

Constructor: `ReleaseGate(grace_seconds, demo_mode)`. Studio deployment: see STUDIO_RESULTS.md.
Live: `86400, false` (deadline must be 10 min to 365 days ahead; pre-existing versions rejected).
Demo: `300, true` (any deadline allowed, pre-existing versions allowed, so real old PyPI
releases can be used for testing).

## Reuse

Other contracts can read `is_released_on_time(gate_id)` to release milestone payments, grants
or bounties only when software really shipped. The registry adapter (`normalise_pypi`) is the
only registry-specific piece; npm or crates adapters can be added the same way.

## Limits (honest)

PyPI only. A maintainer who deletes a release after payment is outside the contract's scope.
