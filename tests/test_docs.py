import re
from pathlib import Path

from scripts.make_docs import SHOWN_BY, documents

ROOT = Path(__file__).resolve().parents[1]


def test_offer_and_rules_say_what_the_registries_say():
    for path, text in documents().items():
        assert path.read_text(encoding="utf-8") == text, f"run python -m scripts.make_docs: {path.name} is out of date"


def test_every_test_named_in_a_document_exists():
    have = set(re.findall(r"def (test_\w+)", "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py"))))
    assert not {t for _, tests in SHOWN_BY.values() for t in tests} - have
    files = {p.stem for p in (ROOT / "tests").glob("test_*.py")}
    for doc in ROOT.glob("*.md"):
        assert not set(re.findall(r"`(test_\w+)`", doc.read_text(encoding="utf-8"))) - have - files, doc.name


def test_a_finished_month_becomes_evidence_whose_figures_add_up(tmp_path):
    from agents.model import ScriptedModel
    from agents.offline import offline
    from market.run import Week
    from scripts.export_week import Month, autonomy, results
    Week(tmp_path / "w", ScriptedModel(offline)).run()
    m = Month(tmp_path / "w")
    text, (agent, day) = results(m, "abc1234", m), m.cost()
    assert sum(v[0] for v in agent.values()) == sum(v[0] for v in day.values()) > 0
    assert f"| Messages sent, all inside the sandbox | {len(m.mail)} |" in text and "| Messages to them after that | 0 |" in text and "| Messages or orders done twice for one step | 0 |" in text
    assert "## Five agents or one" in text and "Messages sent without an approval number: 0 of" in autonomy(m)


def test_the_long_documents_stay_within_their_pages():
    words = lambda name: len((ROOT / name).read_text(encoding="utf-8").split())
    assert words("ARCHITECTURE.md") <= 1000 and words("AUTONOMY.md") <= 800
