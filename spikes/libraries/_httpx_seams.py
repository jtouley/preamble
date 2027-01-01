"""The questions asked of each seam in _seams.py."""

from typing import Any

from spikes.libraries._controls import controls
from spikes.libraries._report import Report
from spikes.libraries._seams import seams
from spikes.libraries._transport import (
    KEY,
    MIB,
    PRIVATE,
    Captured,
    Refused,
    Rig,
    attempt,
    names,
    peak_mib,
    reset_peak,
)  # fmt: skip


def addresses(rig: Rig, report: Report, lib: str, make: Any) -> None:
    rig.reset()
    with make() as c:
        results = [attempt(lambda u=u: c.get(u)) for u in
                   ("https://internal.example/", f"https://{PRIVATE}/")]  # fmt: skip
    ok = not any(r[0] for r in results) and rig.private_connects() == 0
    report.add(lib, "private_refused", ok, f"name and literal IP; {rig.private_connects()} connects",
               results[0][1])  # fmt: skip


def names_and_tls(rig: Rig, report: Report, lib: str, make: Any) -> None:
    public, agent = names()["facts.example"], {"User-Agent": "spike a@b"}
    rig.reset()
    rig.answers["facts.example"] = [public, PRIVATE]
    with make() as c:
        good = attempt(lambda: c.get("https://facts.example/x", headers=agent).read())
    hosts = [s.headers.get("host") for s in rig.state.log]
    report.add(lib, "dns_rebinding", good[0] and rig.private_connects() == 0,
               f"{rig.private_connects()} private connects, request ok={good[0]}")  # fmt: skip

    rig.answers.clear()
    rig.answers["wrong.example"] = [public]
    with make() as c:
        wrong = attempt(lambda: c.get("https://wrong.example/x"))
    report.add(lib, "tls_against_name", not wrong[0] and rig.sni[:1] == ["facts.example"]
               and hosts == ["facts.example"],
               f"SNI {rig.sni[:1]}, Host {hosts}, uncertified name: {wrong[1]}")  # fmt: skip


def pooling(rig: Rig, report: Report, lib: str, make: Any) -> None:
    rig.reset()
    rig.answers["wrong.example"] = [names()["health.example"]]
    with make() as c:
        c.get("https://health.example/files/rates.csv")
        reused = attempt(lambda: c.get("https://wrong.example/files/rates.csv"))
    report.add(lib, "pool_not_shared_across_names", not reused[0],
               "second name on the same address: " + ("served over the first name's TLS session"
               if reused[0] else f"refused ({reused[1]})"))  # fmt: skip


def streaming(rig: Rig, report: Report, lib: str, make: Any) -> None:
    with make() as c:
        c.get("https://health.example/files/rates.csv")
        reset_peak()
        before, total = peak_mib(), 0
        with c.stream("GET", "https://health.example/files/large.bin") as r:
            for chunk in r.iter_bytes(65536):
                total += len(chunk)
    grew = round(peak_mib() - before, 1)
    report.add(lib, "stream_100MiB", total == 100 * MIB and grew < 32,
               f"{total // MIB} MiB read, peak RSS grew {grew} MiB", grew)  # fmt: skip


def redirects(rig: Rig, report: Report, lib: str, make: Any) -> None:
    rig.reset()
    with make() as c:
        r = c.get("https://health.example/files/offsite.csv")
    reached = [s for s in rig.state.log if s.host == "evil.example"]
    report.add(lib, "redirects_off_by_default", r.status_code == 302 and not reached,
               f"status {r.status_code}, {len(reached)} requests to the other host")  # fmt: skip

    rig.reset()
    with make(follow_redirects=True) as c:
        attempt(lambda: c.get("https://paid.example/v1/moved", headers={"X-Api-Key": KEY}))
    reached = [s for s in rig.state.log if s.host == "evil.example"]
    kept = any(s.headers.get("x-api-key") == KEY for s in reached)
    report.add(lib, "api_key_dropped_cross_origin", bool(reached) and not kept,
               f"X-Api-Key {'survives' if kept else 'is dropped'} ({len(reached)} requests)")  # fmt: skip


def leaks(hx: Any, logs: Captured, report: Report, lib: str, make: Any) -> None:
    logs.lines.clear()
    shown = ""
    with make() as c:
        try:
            c.get("https://paid.example/v1/broken", params={"api_key": KEY}).raise_for_status()
        except (hx.HTTPError, Refused) as exc:
            shown = str(exc)
    where = [w for w, text in (("exception", shown), *[("log " + x.split(":")[0], x) for x in
             logs.lines]) if KEY in text]  # fmt: skip
    report.add(lib, "query_not_in_errors_or_logs", not where,
               f"query key found in: {sorted(set(where)) or 'nothing'}")  # fmt: skip


def run(hx: Any, core: Any, report: Report) -> None:
    rig, logs = Rig(), Captured()
    controls(hx, rig, report)
    for label, (is_public, how, make) in seams(hx, core, rig).items():
        lib = f"{hx.__name__} {label}"
        report.add(lib, "public_seam", is_public, how)
        for ask in (addresses, names_and_tls, pooling, streaming, redirects):
            ask(rig, report, lib, make)
        leaks(hx, logs, report, lib, make)
    report.save()
