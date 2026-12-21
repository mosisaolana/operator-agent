import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.system import System  # noqa: E402


@pytest.fixture
def reg_root(tmp_path):
    dst = tmp_path / "registries"
    shutil.copytree(ROOT / "registries", dst)
    # Simulate a withdrawn citation in the isolated copy. The real registry stays intact.
    p = dst / "products" / "delivery-harness.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    next(e for e in d["evidence"] if e["claim_id"] == "H1")["verified"] = False
    p.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    return dst


@pytest.fixture
def system(tmp_path, reg_root):
    s = System(tmp_path / "state", reg_root)
    s.pipeline.upsert("p_amara", addresses=["amara@ledgerline.test"], company="co_ledgerline")
    s.pipeline.upsert("p_ravi", addresses=["ravi@tallyhop.test"], company="co_tallyhop")
    return s


def edit_product(reg_root, pid, fn):
    p = reg_root / "products" / f"{pid}.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    fn(d)
    p.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
