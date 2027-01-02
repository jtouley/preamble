# /// script
# requires-python = "==3.13.*"
# dependencies = [
#   "wine-registry @ git+https://github.com/jtouley/wine-registry@ede1edf43f959cc7cfa2f6b3d09842b688dd7b98",
# ]
# ///
# fmt: off
# ruff: noqa: E401, E701, E702, E731, I001, S101, S603, S607
"""What wine-registry's paid-API client guarantees, judged from files on disk and requests seen.

The wheel holds neither config/ nor contracts/, so both are read (only) from a checkout of the same
commit, named by WINE_REGISTRY_CHECKOUT. The transport is injected; the client takes no clock or
sleep, so settings.utcnow and time.sleep are patched. Synthetic data, made-up key, no sockets.
"""
import json, os, subprocess, sys, tempfile, time, traceback
from datetime import timedelta; from pathlib import Path
import httpx
from _report import Report
from wine_registry import settings
CHECKOUT = Path(os.environ.get("WINE_REGISTRY_CHECKOUT", "../wine-registry")).resolve()
settings.CONFIG, settings.CONTRACTS = CHECKOUT / "config", CHECKOUT / "contracts"
from wine_registry.enrichment import vivino  # noqa: E402  (contracts binds CONTRACTS on import)
from wine_registry.lake import Lake  # noqa: E402
def offline(event: str, args: tuple) -> None:
    if event in ("socket.connect", "socket.getaddrinfo"): raise RuntimeError("no network here")
sys.addaudithook(offline)
KEY = os.environ["FIRECRAWL_API_KEY"] = "fc-invented/made+up0000"
REAL_SLEEP, NOW, ASK = time.sleep, settings.utcnow, "products/search"
slept: list[float] = []; vivino.time.sleep = slept.append
OK = {"success": True, "capability": ASK, "creditsCost": 5, "data": {"results": []}}
def client(root: Path, answer=None) -> vivino.Client:
    """A client on a fake service; `answer` is a Response or a function. Requests are in `.seen`."""
    seen = []
    def serve(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if callable(answer): return answer(request)
        return answer or httpx.Response(200, json=OK)
    made = vivino.Client(Lake(root), transport=httpx.MockTransport(serve)); made.seen = seen
    return made
def ask(c: vivino.Client) -> tuple[str, str]:
    """The outcome's name, and everything a terminal could show of it."""
    try:
        c.call(ASK, {"query": "invented"}); return "answered", ""
    except vivino.VivinoError as e:
        return type(e).__name__, "".join(traceback.format_exception(e))
def child(mode: str, root: Path) -> None:
    def serve(request: httpx.Request) -> httpx.Response:
        with (root / "requests.log").open("a") as log: log.write("1\n")
        if mode == "kill": os._exit(9)
        REAL_SLEEP(1.5)
        return httpx.Response(200, json=OK)
    c = client(root, serve); (root / f"ready{os.getpid()}").touch()
    while mode == "race" and not (root / "go").exists(): REAL_SLEEP(0.01)
    ask(c)
def spawn(mode: str, root: Path) -> subprocess.Popen:
    root.mkdir(exist_ok=True)
    return subprocess.Popen([sys.executable, __file__, mode, str(root)])
def sent(*roots: Path) -> int:
    return sum(len((root / "requests.log").read_text().split()) for root in set(roots))
def intent_and_kill(add, new) -> None:
    root, found = new("intent"), {}
    def peek(request):
        found.update(json.loads((root / ".build" / "vivino.asked").read_text()))
        return httpx.Response(200, json=OK)
    ask(client(root, peek))
    add("1 intent on disk before send", found.get("response_json", {}).get("why") == "lost",
        "vivino.asked is readable during the request; no fsync on it (stored answers are fsynced)")
    root = new("kill")
    code, before_sent = spawn("kill", root).wait(), sent(root)
    later = client(root)
    before, said, after = later.month_credits, ask(later)[0], later.month_credits
    add("2 killed after send: next run", not later.seen and after == 5,
        f"exit {code}, {before_sent} sent; a new client shows {before:g} credits until it tries a paid "
        f"call, then {after:g}; {said}; {len(later.seen)} requests")
    settings.utcnow = lambda: NOW() + timedelta(days=2)
    again = client(root); ask(again)
    add("2 killed after send: run 2 days later", not again.seen,
        f"{len(again.seen)} request, no warning: ask_again_after_days.lost=1 buys it again")
    settings.utcnow = NOW
    root = new("kill_month")
    spawn("kill", root).wait()
    settings.utcnow = lambda: NOW() + timedelta(days=40)
    ask(client(root))
    months = sorted(line["fetched_at"][:7] for line in Lake(root).rows(vivino.TABLE))
    settings.utcnow = NOW
    add("2 killed after send: credit in the month sent", f"{NOW():%Y-%m}" in months,
        f"settled with the settling run's time: sent {NOW():%Y-%m}, booked {months[0]}")
def budget_race_reuse(add, new) -> None:
    root, options = new("budget"), {"query": "earlier", "ship_to": "US"}
    row = {"lookup_id": vivino._lookup_id(ASK, options), "capability": ASK, "options_json": options}
    row |= {"outcome": vivino.ANSWERED, "response_json": {"results": []}, "fetched_at": NOW()}
    Lake(root).append(vivino.TABLE, [row | {"credits_used": settings.config("vivino")["monthly_credits"]}])
    c = client(root); said = ask(c)[0]
    add("3 spent budget", said == "BudgetSpent" and not c.seen, f"{said}, {len(c.seen)} requests")
    for name, dirs in (("one lake", ["race", "race"]), ("two lakes", ["a", "b"])):
        roots = [new(d) for d in dirs]
        procs = [spawn("race", root) for root in roots]
        while sum(len(list(root.glob("ready*"))) for root in set(roots)) < 2: REAL_SLEEP(0.01)
        for root in roots: (root / "go").touch()
        assert [p.wait() for p in procs] == [0, 0]
        add(f"4 two processes, same item, {name}", sent(*roots) == 1,
            f"{sent(*roots)} paid request(s); the guard is an flock in the lake folder, on one machine")
    root = new("reuse")
    ask(client(root)); c = client(root); said = ask(c)[0]
    add("5 stored answer reused", said == "answered" and not c.seen, f"{len(c.seen)} requests")
def errors_and_key(add, new) -> None:
    cases = (429, "2", 2), (429, None, 2), (429, "3600", 1), (500, None, 1), (503, "2", 1)
    for status, after, want in cases:
        name, before = f"{status} Retry-After {after}", len(slept); root = new(name)
        c = client(root, httpx.Response(status, headers={"Retry-After": after} if after else {}, json={}))
        said = ask(c)[0]
        waits = [round(s) for s in slept[before:] if s >= 1]
        add(f"6 {name}", len(c.seen) == want,
            f"{len(c.seen)} request(s), waits {waits}s, {said}, {c.month_credits:g} credits counted, "
            f"{len(list(Lake(root).rows(vivino.TABLE)))} stored line(s)")
    def broken(request): raise httpx.ReadError(f"Bearer {KEY}")
    slashed = KEY.replace("/", "\\/")  # as some JSON writers escape it
    escaped = json.dumps(OK | {"data": {"results": [], "echo": KEY}}).replace(KEY, slashed)
    for name, answer in (
        ("500 quoting it", httpx.Response(500, text=KEY)),
        ("401 quoting it", httpx.Response(401, json={"error": KEY})),
        ("transport error quoting it", broken),
        ("200 quoting it", httpx.Response(200, text=f"<p>{KEY}</p>")),
        ("200 quoting it JSON-escaped (\\/)", httpx.Response(200, text=escaped)),
    ):
        root = new(f"key {len(name)}")
        message = ask(client(root, answer))[1]
        held = sum(any(k.encode() in p.read_bytes() for k in (KEY, slashed))
                   for p in root.rglob("*") if p.is_file())
        add(f"7 key after {name}", KEY not in message and not held,
            f"in message: {KEY in message}; files holding it: {held}")
NOT_REUSABLE = {
    "endpoint, body, auth": "POSTs {alexandria:{provider,capability,options}} to one URL, Bearer only",
    "price": "one flat credits_per_call from vivino.yaml; actual cost read from creditsCost",
    "answers": "success/error envelope, wine_id/results shapes, Firecrawl terms and status meanings",
    "storage": "table raw_vivino_lookups and its contract, wine_id column, vivino.asked file name",
    "settings": "Client() loads config 'vivino' itself, adds ship_to, takes no clock or sleep",
    "rate limit": "pacing is per Client object, not shared between processes (read, not measured)",
}
def main() -> None:
    head = subprocess.check_output(["git", "-C", CHECKOUT, "rev-parse", "HEAD"], text=True).strip()
    assert head.startswith("ede1edf43f959cc7"), "the checkout is not the pinned commit"
    report, tmp = Report("spend", "wine-registry", "httpx"), Path(tempfile.mkdtemp())
    add = lambda check, ok, why: report.add("wine-registry vivino.Client", check, ok, why)
    new = lambda name: (tmp / name).resolve()
    for group in (intent_and_kill, budget_race_reuse, errors_and_key): group(add, new)
    for part, why in NOT_REUSABLE.items(): add(f"8 not reusable: {part}", None, why)
    report.save()
if __name__ == "__main__":
    child(sys.argv[1], Path(sys.argv[2])) if len(sys.argv) > 1 else main()
