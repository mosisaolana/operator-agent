"""Offline checks for the scope of reviewed evidence, independent of test overrides."""
import re
from pathlib import Path
from core.registry import Registry
from core.policy import Action


def test_prior_work_is_commit_pinned_and_offers_still_unconfirmed():
    r = Registry.load(Path(__file__).resolve().parents[1] / "registries")
    assert not r.errors
    for pid, repo, keys in [
        ("delivery-harness", "verified-delivery-harness", {"H1", "H2", "H4"}),
        ("routing-audit", "routed-harness", {"R1"}),
    ]:
        assert r.product(pid)["offer"]["owner_confirmed"] is False
        claims = r.verified_claims(pid)
        assert keys.issubset(claims)
        for item in claims.values():
            assert re.fullmatch(r"https://github\.com/mosisaolana/" + repo +
                                r"/blob/[0-9a-f]{40}/[^#]+#L[0-9]+-L[0-9]+", item["file"])
        assert "H3" not in claims


def test_retired_constitution_claim_is_refused(system):
    act = Action("send_message", "outreach", "p_amara", "amara@ledgerline.test",
                 "delivery-harness", evidence_ids=["H3"], logical_id="retired")
    assert system.executor.execute(act)["outcome"] == "refused"
    assert not system.mail.outbox
