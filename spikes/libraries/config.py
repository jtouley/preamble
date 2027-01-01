# /// script
# requires-python = "==3.13.*"
# dependencies = [
#   "pydantic==2.14.4", "jsonschema==4.26.0", "msgspec==0.23.0",
#   "pyyaml==6.0.5", "ruamel.yaml==0.19.1", "strictyaml==1.7.3",
# ]
# ///
"""Validating a source catalog, and reading it from YAML."""

from spikes.libraries import _validators, _yamls
from spikes.libraries._report import Report


def main() -> None:
    report = Report("config", "pydantic", "jsonschema", "msgspec", "pyyaml", "ruamel.yaml",
                    "strictyaml")  # fmt: skip
    _validators.checks(report)
    _yamls.checks(report)
    report.save()


main()
