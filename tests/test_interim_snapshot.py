"""Check the authoring snapshot offline, including deliberate corruption of a copy."""
import json
from pathlib import Path
from shutil import copytree

import pytest

from scripts.check_snapshot import check_snapshot


ROOT = Path(__file__).resolve().parents[1]


def test_saved_interim_matches_its_history_and_registries():
    assert check_snapshot(ROOT) == 0


@pytest.mark.parametrize("change, expected", [
    ("referral", "Bad referral"),
    ("policy", "Missing connection"),
    ("registry", "configuration drift"),
    ("history", "Check history mismatch"),
])
def test_snapshot_detects_drift(tmp_path, capsys, change, expected):
    for folder in ("docs/review", "registries/agents", "simhours/v3"):
        copytree(ROOT / folder, tmp_path / folder)
    path = tmp_path / "simhours/v3/world.json"
    if change == "history":
        path = tmp_path / "docs/review/admission-history.json"
    entry = json.loads(path.read_text(encoding="utf-8"))
    if change == "referral":
        entry["context"]["market"]["co-tallyhop"]["contacts"][0]["refer_to"] = "nobody"
    elif change == "policy":
        entry["connectors"] = [e for e in entry["connectors"] if e["from"]["component"] != "pilot-policy"]
    elif change == "registry":
        entry["context"]["agent_registry"]["lead"]["tools"] = ["a_tool_the_role_never_had"]
    else:
        entry["checks"][-1]["status"] = "failed"
    path.write_text(json.dumps(entry), encoding="utf-8")
    assert check_snapshot(tmp_path) == 1
    assert expected in capsys.readouterr().out
