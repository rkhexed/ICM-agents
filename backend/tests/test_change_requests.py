import subprocess

from apdesk.arms.common import ROOT
from apdesk.evals import change_requests as cr


def test_patches_still_apply_to_the_repo_and_costs_are_counted_per_arm():
    for name in cr.CRS:
        p = subprocess.run(["patch", "-p1", "--dry-run", "-s", "-d", str(ROOT)],
                           input=(cr.HERE / f"{name}.patch").read_text(), text=True, capture_output=True)
        assert p.returncode == 0, p.stdout + p.stderr  # the repo moved under the patch: remake it
    one, two = cr.cost("cr1"), cr.cost("cr2")
    assert all(one[a]["arm code"]["files"] == 0 for a in cr.ARMS)  # CR1 is rules only, for every arm
    assert "desk/_tools/check_w9.py" in two["i1"]["paths"]
    assert "backend/apdesk/arms/lg_scoped.py" not in two["i1"]["paths"]
    assert two["m"]["shared logic"]["files"] == 0  # M doesn't run the matcher, so core's new check isn't its change
