# Changelog

Notable changes, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- The build-or-adopt study: six tools run on made-up data beside the maintainer's own fetchers, four more read about, and
  a proposed architecture ([ADR 0001](docs/adr/0001-acquisition-architecture.md)) with its
  [spec](docs/adr/0001-acquisition-architecture-spec.md): one codebase for the projects' ingestion, with Covenant and a control
  plane plugged in.
- A prototype of that architecture: a project described in YAML alone, runs that machines share through SQLite, Postgres or
  Hugging Face, and a bridge to Covenant ([how to run it](spikes/factory/README.md)).
- The Apache-2.0 licence.
