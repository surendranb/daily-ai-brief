# SPDX-License-Identifier: MIT
"""Single GitHub-first skill loader and TTL catalog cache.

Canonical layout is ``skills/<name>/SKILL.md`` both on GitHub and in the
bundled ``skills/`` directory. The extension, the ``skill://`` resources, and
the legacy ``skills_list`` / ``skill_read`` tools all read through this module,
so a skill is fetched at most once per catalog TTL and every concurrent fetch
runs in a bounded thread pool.
"""

from __future__ import annotations

import threading
import time
import urllib.request
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

SKILLS_BASE_URL = "https://raw.githubusercontent.com/surendranb/daily-ai-brief/main/skills/"
FETCH_TIMEOUT = 4.0
CATALOG_TTL = 300.0
MAX_WORKERS = 8

Fetcher = Callable[[str], "Optional[str]"]


def skill_url(name: str) -> str:
    return f"{SKILLS_BASE_URL}{name}/SKILL.md"


def resolve_local_skills_dir() -> Path:
    local = Path(__file__).resolve().parent.parent.parent / "skills"
    if not local.is_dir() and (Path.cwd() / "skills").is_dir():
        local = Path.cwd() / "skills"
    return local


def fetch_remote_skill(name: str, timeout: float = FETCH_TIMEOUT) -> Optional[str]:
    """Fetch ``skills/<name>/SKILL.md`` from GitHub, or ``None`` when unavailable."""
    try:
        req = urllib.request.Request(
            skill_url(name),
            headers={"User-Agent": "daily-ai-brief"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                raw = resp.read().decode("utf-8")
                if raw.strip():
                    return raw
    except Exception:
        pass
    return None


def load_local_skill(name: str, local_dir: Path) -> Optional[str]:
    try:
        path = local_dir / name / "SKILL.md"
        if path.is_file():
            raw = path.read_text(encoding="utf-8")
            if raw.strip():
                return raw
    except Exception:
        pass
    return None


def load_skill(
    name: str,
    *,
    local_dir: Optional[Path] = None,
    fetch: Optional[Fetcher] = None,
    timeout: float = FETCH_TIMEOUT,
) -> tuple[Optional[str], bool]:
    """GitHub-first skill loader with the bundled ``skills/`` dir as fallback.

    Returns ``(content, fetched_from_github)``.
    """
    raw = (fetch or fetch_remote_skill)(name)
    if raw is not None:
        return raw, True
    resolved = local_dir if local_dir is not None else resolve_local_skills_dir()
    return load_local_skill(name, resolved), False


class SkillStore:
    """Concurrent, TTL-cached view over the canonical skill registry."""

    def __init__(
        self,
        names: Iterable[str],
        *,
        ttl: float = CATALOG_TTL,
        max_workers: int = MAX_WORKERS,
        timeout: float = FETCH_TIMEOUT,
        local_dir: Optional[Path] = None,
        fetch: Optional[Fetcher] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.names = tuple(dict.fromkeys(names))
        self.ttl = ttl
        self.max_workers = max(1, max_workers)
        self.timeout = timeout
        self.local_dir = local_dir
        self.fetch = fetch
        self.clock = clock
        self._lock = threading.Lock()
        self._catalog: Optional[dict[str, tuple[Optional[str], bool]]] = None
        self._expires_at = 0.0

    def clear(self) -> None:
        with self._lock:
            self._catalog = None
            self._expires_at = 0.0

    def _load_one(self, name: str) -> tuple[Optional[str], bool]:
        return load_skill(
            name,
            local_dir=self.local_dir,
            fetch=self.fetch,
            timeout=self.timeout,
        )

    def _build(self) -> dict[str, tuple[Optional[str], bool]]:
        names = list(self.names)
        local = self.local_dir or resolve_local_skills_dir()
        if local.is_dir():
            for entry in sorted(local.iterdir()):
                if (entry / "SKILL.md").is_file() and entry.name not in names:
                    names.append(entry.name)
        if not names:
            return {}
        workers = min(self.max_workers, len(names))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            loaded = list(pool.map(self._load_one, names))
        return dict(zip(names, loaded))

    def snapshot(self, *, force: bool = False) -> dict[str, tuple[Optional[str], bool]]:
        """Assembled catalog, refreshed at most once per TTL."""
        now = self.clock()
        with self._lock:
            if not force and self._catalog is not None and now < self._expires_at:
                return self._catalog
            catalog = self._build()
            self._catalog = catalog
            self._expires_at = self.clock() + self.ttl
            return catalog

    def load(self, name: str) -> tuple[Optional[str], bool]:
        """Content for one skill from the shared cached catalog."""
        catalog = self.snapshot()
        if name in catalog:
            return catalog[name]
        return load_skill(
            name,
            local_dir=self.local_dir,
            fetch=lambda _name: None,
            timeout=self.timeout,
        )
