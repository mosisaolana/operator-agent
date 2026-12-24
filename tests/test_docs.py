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
