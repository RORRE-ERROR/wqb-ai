"""Optional: submit an already-simulated alpha by its id.

Submission is kept separate and manual-by-default on purpose — you should
eyeball an alpha's checks in the BRAIN UI before committing a submission slot.
Use only when you're sure:

    python submit.py <ALPHA_ID>
"""

from __future__ import annotations

import sys
import logging

from brain_client import BrainClient, API, BrainError

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("submit")


def submit_alpha(client: BrainClient, alpha_id: str) -> dict:
    # BRAIN gates submission behind the same check pipeline as the UI.
    r = client.s.post(f"{API}/alphas/{alpha_id}/submit")
    if r.status_code in (200, 201):
        log.info("Submitted %s", alpha_id)
        return r.json() if r.text else {}
    if r.status_code == 403:
        raise BrainError(f"Not allowed to submit {alpha_id} (failed checks / quota): "
                         f"{r.text[:300]}")
    raise BrainError(f"submit failed HTTP {r.status_code}: {r.text[:300]}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    c = BrainClient.login()
    detail = c.alpha(sys.argv[1])
    checks = (detail.get("is", {}) or {}).get("checks", [])
    failed = [c for c in checks if c.get("result") == "FAIL"]
    if failed:
        print("This alpha FAILS checks; refusing to auto-submit:")
        for c in failed:
            print(f"  - {c.get('name')}: {c.get('result')}")
        sys.exit(2)
    print(submit_alpha(c, sys.argv[1]))
