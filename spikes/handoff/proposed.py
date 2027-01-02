"""The one public function that Covenant would gain, written as it would stand in `covenant/lake/ingest.py`.

It is `load_file` for bytes that a program fetched: several parts, each with its own address and time, and not "by
hand". It lives here to be measured. Covenant is not changed.
"""

from datetime import UTC, datetime

from covenant.lake.ingest import _accept, _interrupted, _refused
from covenant.lake.landing import Landing
from covenant.lake.sources import Context, Scope, adapter_type, refuse_barred
from covenant.lake.store import Accepted, RawFetch


def load_fetches(context: Context, scope: Scope, fetches: list[RawFetch]) -> Accepted:
    """Responses already fetched, landed and checked as a download of their period would be."""
    refuse_barred([context.source])
    source = context.source
    adapter_type(source).check_period(context, str(scope["period"]))
    if any(len(got.content) > source.max_bytes for got in fetches):
        raise ValueError("a part is over the source's max_bytes")
    landing = Landing(context.lake, source, scope, len(fetches))
    try:
        for got in fetches:
            landing.keep(got)
        landing.save(fetched_all=True)
        return _accept(context, landing, fetches, accepted_at=datetime.now(UTC))
    except (OSError, KeyboardInterrupt) as exc:
        _interrupted(landing, exc)
        raise
    except Exception as exc:
        raise _refused(landing, exc) from exc
