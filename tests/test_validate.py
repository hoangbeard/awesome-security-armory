import json
from pathlib import Path

import yaml

from validate import validate_data

ROOT = Path(__file__).resolve().parents[1]


def test_real_catalogue_is_valid():
    assert validate_data(ROOT / "data") == []


def test_duplicate_and_bad_tier_fail(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "schema").mkdir()
    source = ROOT / "data"
    for path in source.glob("*.yml"):
        (data / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    (data / "schema" / "catalog.schema.json").write_text(
        (source / "schema" / "catalog.schema.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    document = yaml.safe_load((data / "ai-security.yml").read_text(encoding="utf-8"))
    document["items"][0]["tier"] = "core"
    document["items"][1]["repo"] = document["items"][0]["repo"]
    (data / "ai-security.yml").write_text(yaml.safe_dump(document), encoding="utf-8")
    errors = validate_data(data)
    assert any("tier" in error for error in errors)
    assert any("duplicate" in error for error in errors)


def test_v01_counts():
    # Pin the v0.1 counts to the v0.1 metrics snapshot, not the live catalogue.
    # Weekly rescore legitimately moves repos between tiers (for example after
    # an anomaly clears) and removes archived or deleted repos, so live counts
    # drift by design. The live catalogue is checked by test_real_catalogue_is_valid.
    document = json.loads((ROOT / "data" / "metrics" / "2026-11-09.json").read_text(encoding="utf-8"))
    manual = yaml.safe_load((ROOT / "data" / "manual.yml").read_text(encoding="utf-8"))
    # manual.yml removals landed after the v0.1 metrics file was written
    # (penpot, excalidraw); treat them as already removed in the baseline.
    manual_removed = {entry["repo"].lower() for entry in manual.get("remove") or []}
    counts = {}
    removed = 0
    for row in document["repos"]:
        tier = (row.get("tier") or "").lower()
        if row["full_name"].lower() in manual_removed:
            tier = "removed"
        if tier == "removed":
            removed += 1
            continue
        bucket = counts.setdefault(row["category"] + ".yml", {"main": 0, "watchlist": 0})
        bucket[tier] += 1
    assert counts["ai-coding-agents.yml"] == {"main": 8, "watchlist": 9}
    assert counts["ai-skills.yml"] == {"main": 13, "watchlist": 18}
    assert counts["llm-agent-frameworks.yml"] == {"main": 13, "watchlist": 2}
    assert counts["ai-security.yml"] == {"main": 10, "watchlist": 4}
    assert counts["offensive-security.yml"] == {"main": 12, "watchlist": 4}
    assert counts["defensive-security.yml"] == {"main": 12, "watchlist": 3}
    assert counts["cloud-kubernetes-security.yml"] == {"main": 10, "watchlist": 4}
    assert counts["devsecops-appsec.yml"] == {"main": 15, "watchlist": 1}
    assert counts["software-dev-tools.yml"] == {"main": 9, "watchlist": 5}
    assert removed == 34
    listed = sum(value["main"] + value["watchlist"] for value in counts.values())
    assert listed == 152


def test_live_main_cap():
    for path in sorted((ROOT / "data").glob("*.yml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(document, dict) or "items" not in document:
            continue
        main = sum(item.get("tier") == "main" for item in document["items"])
        assert main <= 15, f"{path.name} has {main} Main entries"
