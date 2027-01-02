"""The command line in a process of its own, off the network, which can die or stop at a given point.

`SPIKE_DIE` is `sent:<n>` or `noted:<n>`: killed when the n-th request went out, or its answer was saved. With `stop:` in
front, the process is frozen there and not killed, as a machine that hangs.
"""

import os
import signal
import sys
from typing import Any

from spikes.common import offline
from spikes.factory import cli
from spikes.factory.work import Runner

assert offline


def at(hook: str, number: int, stops: bool) -> None:
    counted = [0]

    def reached(self: Any) -> None:
        counted[0] += 1
        if counted[0] == number:
            if not stops:
                os._exit(9)
            os.kill(os.getpid(), signal.SIGSTOP)

    setattr(Runner, hook, reached)


if __name__ == "__main__":
    if said := os.environ.get("SPIKE_DIE"):
        stops, _, rest = said.rpartition("stop:")
        hook, _, number = rest.partition(":")
        at(hook, int(number), said.startswith("stop:"))
    sys.exit(cli.main(sys.argv[1:]))
