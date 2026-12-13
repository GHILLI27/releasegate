# v0.2.16
# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
from genlayer import *

import json
import re
import datetime

# ---------------------------------------------------------------------------
# ReleaseGate - pay-on-release escrow for open-source software.
#
# A funder locks GEN against one promise:
#     "PyPI package <name> version <x.y.z> is published on or before <deadline>".
# Validators independently read the official PyPI JSON record of that exact
# version and must agree on ONE normalised fact (the earliest upload time, or a
# fixed status word). The contract code - never an AI model - then compares that
# agreed time with the deadline and moves the money:
#     on time  -> beneficiary is paid
#     late / missing after the grace period / yanked -> funder is refunded
#     registry unreadable -> nothing happens, anyone can retry (no penalty)
# ---------------------------------------------------------------------------

PYPI_URL = "https://pypi.org/pypi/{pkg}/{ver}/json"

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
VER_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,49}$")

MAX_HORIZON = 365 * 86400
PREEXISTING_SKEW = 120  # seconds of clock tolerance


def iso_to_epoch(s: str) -> int:
    s = str(s).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return int(dt.timestamp())


def valid_package(name: str) -> bool:
    return isinstance(name, str) and NAME_RE.match(name) is not None


def valid_version(ver: str) -> bool:
    return isinstance(ver, str) and VER_RE.match(ver) is not None


def normalise_pypi(text: str, ver: str) -> str:
    """Turn the raw page text into ONE comparable string.

    Returns one of:
      "OK|<earliest upload epoch>"
      "YANKED"      - the version exists but was yanked
      "NOT_FOUND"   - the registry says this version does not exist
      "UNREADABLE"  - anything else (outage, odd page): never a verdict
    """
    if text is None:
        return "UNREADABLE"
    t = str(text).strip()
    data = None
    try:
        data = json.loads(t)
    except Exception:
        a = t.find("{")
        b = t.rfind("}")
        if a != -1 and b > a:
            try:
                data = json.loads(t[a:b + 1])
            except Exception:
                data = None
    if not isinstance(data, dict):
        low = t.lower()
        if "not found" in low and len(t) < 2000:
            return "NOT_FOUND"
        return "UNREADABLE"
    info = data.get("info")
    urls = data.get("urls")
    if not isinstance(info, dict) or not isinstance(urls, list):
        if str(data.get("message", "")).lower().startswith("not found"):
            return "NOT_FOUND"
        return "UNREADABLE"
    if str(info.get("version", "")) != ver:
        return "UNREADABLE"
    if len(urls) == 0:
        return "NOT_FOUND"
    times = []
    for u in urls:
        if not isinstance(u, dict):
            return "UNREADABLE"
        if u.get("yanked") is True:
            return "YANKED"
        ts = u.get("upload_time_iso_8601")
        if not isinstance(ts, str):
            return "UNREADABLE"
        try:
            times.append(iso_to_epoch(ts))
        except Exception:
            return "UNREADABLE"
    if info.get("yanked") is True:
        return "YANKED"
    return "OK|" + str(min(times))


def fetch_pypi(pkg: str, ver: str) -> str:
    """Read the registry and return one normalised string (see normalise_pypi)."""
    url = PYPI_URL.format(pkg=pkg, ver=ver)
    resp = None
    try:
        resp = gl.nondet.web.request(url, method="GET")
    except Exception:
        resp = None
    if resp is not None:
        try:
            status = int(resp.status)
        except Exception:
            return "UNREADABLE|NO_STATUS"
        if status == 404:
            return "NOT_FOUND"
        if status != 200:
            return "UNREADABLE|HTTP_" + str(status)
        body = resp.body
        if isinstance(body, (bytes, bytearray)):
            text = bytes(body).decode("utf-8", "replace")
        else:
            text = str(body)
        return normalise_pypi(text, ver)
    try:
        text = gl.nondet.web.render(url, mode="text")
    except Exception as e:
        m = str(e)
        if "404" in m:
            return "NOT_FOUND"
        return "UNREADABLE|" + type(e).__name__ + ":" + m[:80]
    return normalise_pypi(text, ver)


def decide(result: str, now: int, deadline: int, grace: int, created_at: int,
           allow_preexisting: bool) -> str:
    """Pure decision rule. Returns the action word the contract applies."""
    if result.startswith("UNREADABLE"):
        return "RETRY_UNREADABLE"
    if result.startswith("OK|"):
        published = int(result[3:])
        if (not allow_preexisting) and published < created_at - PREEXISTING_SKEW:
            return "REFUND_PREEXISTING"
        if published <= deadline:
            return "PAY"
        return "REFUND_LATE"
    # NOT_FOUND or YANKED: nothing valid is released
    if now > deadline + grace:
        return "REFUND_NOT_RELEASED"
    return "WAIT_NOT_RELEASED"


def to_address(x) -> "Address":
    """Accept an Address, a 0x hex string, or the integer form some UIs send."""
    if isinstance(x, Address):
        return x
    if isinstance(x, int):
        return Address(x.to_bytes(20, "big"))
    t = str(x).strip().strip('"').strip("'")
    if not re.match(r"^0[xX][0-9a-fA-F]{40}$", t):
        raise Exception("BAD_ADDRESS")
    return Address(t)


@gl.evm.contract_interface
class _Wallet:
    class View:
        pass

    class Write:
        pass


class ReleaseGate(gl.Contract):
    gates: TreeMap[str, str]
    gate_count: u256
    grace_seconds: u256
    demo_mode: bool

    def __init__(self, grace_seconds: int, demo_mode: bool):
        if grace_seconds < 60:
            raise Exception("GRACE_TOO_SHORT")
        self.gate_count = u256(0)
        self.grace_seconds = u256(grace_seconds)
        self.demo_mode = demo_mode

    # ----- helpers ---------------------------------------------------------

    def _now(self) -> int:
        s = None
        try:
            s = gl.message_raw["datetime"]
        except Exception:
            s = None
        if s is None:
            raise Exception("NO_CLOCK")
        return iso_to_epoch(str(s))

    def _pay(self, to_hex: str, amount: int):
        if amount <= 0:
            return
        to = Address(to_hex)
        try:
            _Wallet(to).emit_transfer(value=u256(amount))
            return
        except Exception:
            pass
        try:
            gl.get_contract_at(to).emit_transfer(value=u256(amount))
            return
        except Exception:
            pass
        gl.ContractAt(to).emit_transfer(value=u256(amount))

    def _load(self, gate_id: str) -> dict:
        if gate_id in self.gates:
            return json.loads(self.gates[gate_id])
        raise Exception("NO_SUCH_GATE")

    def _save(self, gate_id: str, g: dict):
        self.gates[gate_id] = json.dumps(g, sort_keys=True)

    # ----- write methods ---------------------------------------------------

    @gl.public.write.payable
    def create_gate(self, package: str, version: str, deadline: int,
                    beneficiary: str) -> str:
        if not valid_package(package):
            raise Exception("BAD_PACKAGE_NAME")
        if not valid_version(version):
            raise Exception("BAD_VERSION")
        value = int(gl.message.value)
        if value <= 0:
            raise Exception("NO_FUNDS")
        ben = to_address(beneficiary)
        now = self._now()
        if not bool(self.demo_mode):
            if deadline < now + 600:
                raise Exception("DEADLINE_TOO_SOON")
            if deadline > now + MAX_HORIZON:
                raise Exception("DEADLINE_TOO_FAR")
        funder = gl.message.sender_address
        gate_id = str(int(self.gate_count) + 1)
        self.gate_count = u256(int(self.gate_count) + 1)
        g = {
            "id": gate_id,
            "registry": "pypi",
            "package": package,
            "version": version,
            "deadline": int(deadline),
            "created_at": now,
            "amount": value,
            "funder": funder.as_hex,
            "beneficiary": ben.as_hex,
            "state": "OPEN",
            "published_at": 0,
            "checks": 0,
            "note": "",
            "last_read": "",
        }
        self._save(gate_id, g)
        return gate_id

    @gl.public.write
    def settle(self, gate_id: str) -> str:
        g = self._load(gate_id)
        if g["state"] != "OPEN":
            raise Exception("ALREADY_FINAL")
        package = g["package"]
        version = g["version"]

        def read_registry() -> str:
            return fetch_pypi(package, version)

        # Every validator reads the registry itself; they must all reach the
        # identical normalised string or the transaction is not accepted.
        result = gl.eq_principle.strict_eq(read_registry)

        now = self._now()
        action = decide(result, now, int(g["deadline"]), int(self.grace_seconds),
                        int(g["created_at"]), bool(self.demo_mode))

        if action == "RETRY_UNREADABLE" or action == "WAIT_NOT_RELEASED":
            g["checks"] = int(g["checks"]) + 1
            g["note"] = action
            g["last_read"] = result[:160]
            self._save(gate_id, g)
            return action

        if result.startswith("OK|"):
            g["published_at"] = int(result[3:])

        amount = int(g["amount"])
        if action == "PAY":
            g["state"] = "PAID"
            g["note"] = action
            self._save(gate_id, g)
            self._pay(g["beneficiary"], amount)
        else:
            g["state"] = "REFUNDED"
            g["note"] = action
            self._save(gate_id, g)
            self._pay(g["funder"], amount)
        return action

    # ----- views -----------------------------------------------------------

    @gl.public.view
    def get_gate(self, gate_id: str) -> str:
        if gate_id in self.gates:
            return self.gates[gate_id]
        return "NO_SUCH_GATE"

    @gl.public.view
    def get_count(self) -> int:
        return int(self.gate_count)

    @gl.public.view
    def get_config(self) -> str:
        return json.dumps({"grace_seconds": int(self.grace_seconds),
                           "demo_mode": bool(self.demo_mode),
                           "registry": "pypi"})

    @gl.public.view
    def is_released_on_time(self, gate_id: str) -> bool:
        if gate_id in self.gates:
            return json.loads(self.gates[gate_id])["state"] == "PAID"
        return False
