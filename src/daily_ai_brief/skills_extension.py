# SPDX-License-Identifier: MIT
"""Skills over MCP extension (`io.modelcontextprotocol/skills`, SEP-2640).

Advertises the extension through the MCP SDK's `Skills` provider, serving
`skills/list`, `skills/get`, `resources/directory/read`, and the
`skill://<skill-name>/SKILL.md` resources. Content comes from the same
GitHub-first skill loader the `skills_list` / `skill_read` tools serve, so
skills stay updatable without a release; those tools remain the fallback for
clients that do not implement the extension.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Mapping

from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.server import Skills

from daily_ai_brief.skills_catalog import SkillStore

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


def _skill_body(raw: str) -> str:
    """The markdown body with any legacy frontmatter stripped and one trailing newline."""
    body = _FRONTMATTER_RE.sub("", raw, count=1).lstrip("\r\n").rstrip()
    return body + "\n"


def conformant_skill_md(name: str, description: str, raw: str) -> str:
    """A spec-conformant SKILL.md: required name/description frontmatter + the skill body.

    SEP-2640 requires the frontmatter name to match the last segment of the skill's
    URI path, so the extension normalizes the legacy tool payloads (which may start
    with `title:` or with no frontmatter at all) instead of serving them verbatim.
    """
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {json.dumps(description, ensure_ascii=False)}\n"
        "---\n\n"
        f"{_skill_body(raw)}"
    )


def build_catalog(
    registry: Mapping[str, str],
    store: SkillStore,
) -> SkillCatalog:
    """One skill per registry entry whose content is currently available."""
    snapshot = store.snapshot()
    files: dict[str, str] = {}
    for name, description in registry.items():
        raw, _fetch_ok = snapshot.get(name, (None, False))
        if raw is not None:
            files[f"{name}/SKILL.md"] = conformant_skill_md(name, description, raw)
    return SkillCatalog(files)


def build_skills_extension(
    registry: Mapping[str, str],
    store: SkillStore,
) -> Skills:
    """The Skills extension provider, backed by the shared TTL catalog cache."""

    async def _get_catalog(_ctx) -> SkillCatalog:
        return await asyncio.to_thread(build_catalog, registry, store)

    return Skills(get_catalog=_get_catalog)
