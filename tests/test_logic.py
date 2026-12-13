"""Plain-Python tests for ReleaseGate's pure logic (no GenLayer needed).
Run:  python tests/test_logic.py
"""
import sys, types, os, json

fake = types.ModuleType("genlayer")
class _Any:
    def __init__(self, *a, **k): pass
    def __call__(self, *a, **k): return self
    def __getattr__(self, n): return _Any()
    def __class_getitem__(cls, k): return cls
class _Resp:
    def __init__(self, status, body): self.status, self.body = status, body
class _Web:
    mode = None
    def request(self, url, method="GET"):
        m = _Web.mode
        if m == "noapi": raise AttributeError("no request")
        return m
    def render(self, url, mode="text"):
        if isinstance(_Web.render_result, Exception): raise _Web.render_result
        return _Web.render_result
_Web.render_result = ""
_web = _Web()
fake.__dict__["gl"] = types.SimpleNamespace(nondet=types.SimpleNamespace(web=_web),
    Contract=object, evm=types.SimpleNamespace(contract_interface=lambda c: c),
    public=types.SimpleNamespace(write=types.SimpleNamespace(payable=lambda f: f), view=lambda f: f))
fake.gl.public.write = (lambda f: f)
fake.gl.public.write.payable = lambda f: f
class _Addr:
    def __init__(self, v): self.v = v
fake.TreeMap = _Any; fake.u256 = int; fake.Address = _Addr
sys.modules["genlayer"] = fake
src = open(os.path.join(os.path.dirname(__file__), "..", "contract", "release_gate.py")).read()
ns = {}
exec(compile(src, "release_gate.py", "exec"), ns)
nv, dec, ie = ns["normalise_pypi"], ns["decide"], ns["iso_to_epoch"]

def page(ver="1.0.0", files=None, yanked=False):
    files = files if files is not None else [{"upload_time_iso_8601": "2021-05-05T14:18:18.379524Z", "yanked": False}]
    return json.dumps({"info": {"version": ver, "yanked": yanked}, "urls": files})

E = 1620224298  # 2021-05-05T14:18:18Z
assert ie("2021-05-05T14:18:18.379524Z") == E
assert nv(page(), "1.0.0") == "OK|%d" % E
assert nv(page(files=[{"upload_time_iso_8601": "2021-05-06T00:00:00Z", "yanked": False},
                      {"upload_time_iso_8601": "2021-05-05T14:18:18Z", "yanked": False}]), "1.0.0") == "OK|%d" % E
assert nv(page(files=[{"upload_time_iso_8601": "2021-05-05T14:18:18Z", "yanked": True}]), "1.0.0") == "YANKED"
assert nv(page(yanked=True), "1.0.0") == "YANKED"
assert nv(page(files=[]), "1.0.0") == "NOT_FOUND"
assert nv('{"message": "Not Found"}', "1.0.0") == "NOT_FOUND"
assert nv("404 Not Found", "1.0.0") == "NOT_FOUND"
assert nv("", "1.0.0") == "UNREADABLE"
assert nv("<html>captcha</html>", "1.0.0") == "UNREADABLE"
assert nv(page(ver="2.0.0"), "1.0.0") == "UNREADABLE"          # wrong version served
assert nv(None, "1.0.0") == "UNREADABLE"
assert nv("text before " + page() + " after", "1.0.0") == "OK|%d" % E

D = 1620300000
OKT = "OK|%d" % E
assert dec(OKT, E + 10, D, 3600, E - 100, False) == "PAY"
assert dec("OK|%d" % (D + 1), D + 5, D, 3600, E - 100, False) == "REFUND_LATE"
assert dec("OK|%d" % D, D + 5, D, 3600, E - 100, False) == "PAY"                # exactly on deadline
assert dec(OKT, E + 10, D, 3600, E + 5000, False) == "REFUND_PREEXISTING"
assert dec(OKT, E + 10, D, 3600, E + 5000, True) == "PAY"                       # demo mode
assert dec("NOT_FOUND", D - 5, D, 3600, E, False) == "WAIT_NOT_RELEASED"
assert dec("NOT_FOUND", D + 3600, D, 3600, E, False) == "WAIT_NOT_RELEASED"      # not yet past grace
assert dec("NOT_FOUND", D + 3601, D, 3600, E, False) == "REFUND_NOT_RELEASED"
assert dec("YANKED", D + 3601, D, 3600, E, False) == "REFUND_NOT_RELEASED"
assert dec("YANKED", D - 1, D, 3600, E, False) == "WAIT_NOT_RELEASED"
assert dec("UNREADABLE", D + 99999, D, 3600, E, False) == "RETRY_UNREADABLE"     # outage never refunds
v, p = ns["valid_version"], ns["valid_package"]
assert p("six") and p("my-pkg_2.x") and not p("../x") and not p("a/b") and not p("") and not p("a b")
assert v("1.16.0") and v("2.0.0rc1") and not v("1/2") and not v("") and not v("1 2")
fp = ns["fetch_pypi"]
_Web.mode = _Resp(404, b'{"message": "Not Found"}');            assert fp("six", "1.0.0") == "NOT_FOUND"
_Web.mode = _Resp(200, page().encode());                         assert fp("six", "1.0.0") == "OK|%d" % E
_Web.mode = _Resp(503, b"down");                                 assert fp("six", "1.0.0") == "UNREADABLE|HTTP_503"
_Web.mode = _Resp(200, b"<html>captcha</html>");                 assert fp("six", "1.0.0") == "UNREADABLE"
_Web.mode = "noapi"; _Web.render_result = page();                assert fp("six", "1.0.0") == "OK|%d" % E
_Web.render_result = Exception("HTTP 404 returned");             assert fp("six", "1.0.0") == "NOT_FOUND"
_Web.render_result = Exception("timeout");                       assert fp("six", "1.0.0").startswith("UNREADABLE|")
assert dec("UNREADABLE|HTTP_503", D + 99999, D, 3600, E, False) == "RETRY_UNREADABLE"
ta = ns["to_address"]
assert ta("0x2db8d357E9576CC4dDB20E9136963F1d18d30102").v.startswith("0x2db8")
assert ta('"0x2db8d357E9576CC4dDB20E9136963F1d18d30102"').v.startswith("0x2db8")
assert isinstance(ta(261026332410663995724369225944198172648204861698).v, bytes)
for bad in ["", "0x12", "hello"]:
    try: ta(bad); raise SystemExit("should fail")
    except Exception as e: assert str(e) == "BAD_ADDRESS"
print("ALL LOGIC TESTS PASSED")
