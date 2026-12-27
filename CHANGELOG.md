# Changelog

All notable changes to `daily-ai-brief` are documented in this file.

## [0.2.1] - 2026-12-27

### Fixed
- `skills/list` and `skills/get` no longer make sequential GitHub fetches on every call. The assembled skills catalog is built with a bounded thread pool and cached with a TTL, shared by the native Skills extension (`io.modelcontextprotocol/skills`) and the legacy `skills_list` / `skill_read` tools.
- Removed the duplicate skills layout (`skills/<name>.md` plus `skills/<name>/SKILL.md`) and the two loaders behind it. Skills now live once at `skills/<name>/SKILL.md` and are read through a single GitHub-first loader with the bundled directory as offline fallback; legacy skill names remain accepted as aliases.
- Server instructions now point models at the native Skills extension (`skills/list` + `skill://<name>/SKILL.md`) when the client advertises it, with `skills_list` and `skill_read` only as fallback for clients without the extension.

## [0.2.0] - 2026-12-26

### Added
- Skills over MCP extension (`io.modelcontextprotocol/skills`) with `skills/list` and `skill://<name>/SKILL.md` resources.
- `skills_ext_supported` and `skills_ext_called` telemetry events.
