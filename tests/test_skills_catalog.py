# SPDX-License-Identifier: MIT
"""Tests for the shared skill loader, parallel catalog build, and TTL cache."""

import threading
import time
from pathlib import Path

from daily_ai_brief import server, skills_catalog
from daily_ai_brief.skills_catalog import SkillStore, load_skill


def test_canonical_layout_and_no_legacy_duplicates():
    skills_dir = Path(__file__).resolve().parent.parent / "skills"
    for name in server.SKILL_CATALOG:
        assert (skills_dir / name / "SKILL.md").is_file(), name
    # No flat legacy skills/<name>.md copies remain.
    assert not list(skills_dir.glob("*.md"))


def test_single_loader_has_no_second_fetch_path():
    assert not hasattr(server, "_load_skill")
    assert not hasattr(server, "_SKILLS_BASE_URL")
    assert server._skill_store.fetch is None


def test_parallel_fetch_is_concurrent(tmp_path):
    names = [f"skill-{i}" for i in range(8)]
    lock = threading.Lock()
    active = 0
    peak = 0
    calls = []

    def fetch(name):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            calls.append(name)
        time.sleep(0.08)
        with lock:
            active -= 1
        return f"# {name}\n"

    store = SkillStore(names, fetch=fetch, max_workers=8, local_dir=tmp_path)
    started = time.monotonic()
    snapshot = store.snapshot()
    elapsed = time.monotonic() - started

    assert set(snapshot) == set(names)
    assert sorted(calls) == sorted(names)
    assert peak >= 2, f"fetches did not overlap (peak={peak})"
    # Sequential 8 x 0.08s = 0.64s; parallel is far below that.
    assert elapsed < 0.4, f"catalog build took {elapsed:.2f}s (not parallel)"


def test_catalog_is_cached_until_ttl_expires():
    now = [100.0]
    calls = []

    def fetch(name):
        calls.append(name)
        return f"# {name}\n"

    store = SkillStore(["setup", "ai-brief-skill"], ttl=300.0, fetch=fetch, clock=lambda: now[0])
    first = store.snapshot()
    assert len(calls) == 2

    now[0] += 299.0
    second = store.snapshot()
    assert second == first
    assert len(calls) == 2, "repeated snapshot inside TTL refetched"

    assert store.load("setup")[0] == "# setup\n"
    assert len(calls) == 2, "load() refetched inside TTL"

    now[0] += 2.0
    store.snapshot()
    assert len(calls) == 4, "catalog was not refreshed after TTL"

    store.clear()
    assert store.snapshot() and len(calls) == 6


def test_github_first_then_local_fallback(tmp_path):
    (tmp_path / "setup").mkdir()
    (tmp_path / "setup" / "SKILL.md").write_text("# local setup\n", encoding="utf-8")

    # GitHub hit wins over the bundled copy.
    content, fetched = load_skill("setup", local_dir=tmp_path, fetch=lambda _n: "# github setup\n")
    assert content == "# github setup\n"
    assert fetched is True

    # GitHub miss/failure falls back to skills/<name>/SKILL.md.
    content, fetched = load_skill("setup", local_dir=tmp_path, fetch=lambda _n: None)
    assert content == "# local setup\n"
    assert fetched is False


def test_remote_url_uses_canonical_skill_md_path():
    assert skills_catalog.skill_url("setup").endswith("/skills/setup/SKILL.md")


def test_extension_and_legacy_tool_share_one_fetch():
    server._skill_store.clear()
    calls = []
    orig_fetch = server._skill_store.fetch

    def counting_fetch(name):
        calls.append(name)
        return f"---\nname: {name}\n---\n\n# {name}\n"

    server._skill_store.fetch = counting_fetch
    try:
        listed = server.skills_list()
        assert "setup" in listed
        assert sorted(calls) == sorted(server.SKILL_CATALOG)
        assert "setup" in server.skill_read("setup")
        # Extension catalog build reuses the same cached snapshot.
        catalog = server.skills_extension.build_catalog(server.SKILL_CATALOG, server._skill_store)
        assert catalog is not None
        assert len(calls) == len(server.SKILL_CATALOG), calls
    finally:
        server._skill_store.fetch = orig_fetch
        server._skill_store.clear()
