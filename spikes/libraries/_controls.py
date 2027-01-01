"""What the meters show with no guard at all, or a guard that only checks first."""

import ipaddress
from typing import Any

from spikes.libraries._report import Report
from spikes.libraries._transport import MIB, PRIVATE, Rig, attempt, names, peak_mib, reset_peak, vet


def controls(hx: Any, rig: Rig, report: Report) -> None:
    public = names()["facts.example"]
    rig.reset()
    rig.answers["facts.example"] = [public, PRIVATE]

    def naive() -> None:
        vet("facts.example", 443)
        hx.Client(verify=rig.trusted).get("https://facts.example/x")

    attempt(naive)
    report.add(f"{hx.__name__} control: check, then connect by name", "dns_rebinding",
               rig.private_connects() == 0, f"{rig.private_connects()} connects to the private address")  # fmt: skip

    with hx.Client(verify=rig.trusted) as c:  # what unbounded looks like to the same meter
        reset_peak()
        before = peak_mib()
        whole = len(c.get("https://health.example/files/large.bin").content)
    report.add(f"{hx.__name__} control: .content", "stream_100MiB", False,
               f"{whole // MIB} MiB held, peak RSS grew {peak_mib() - before:.1f} MiB")  # fmt: skip

    slipped = [a for a in ("224.0.0.1", "64:ff9b::a00:5") if ipaddress.ip_address(a).is_global]
    report.add("ipaddress is_global (the guard's test)", "covers_every_non_public_address",
               not slipped, f"called global: {slipped} (multicast; NAT64 form of 10.0.0.5)")  # fmt: skip
