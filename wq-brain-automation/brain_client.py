"""Thin client for the WorldQuant BRAIN REST API.

Handles authentication, async simulation (submit + poll), and the
metadata endpoints (data fields, operators, alpha details).

Nothing here is BRAIN-secret; it just wraps the public API documented at
https://api.worldquantbrain.com and used by the platform's own web app.
"""

from __future__ import annotations

import os
import time
import logging
from dataclasses import dataclass, field
from getpass import getpass
from typing import Any, Iterable

import requests

API = "https://api.worldquantbrain.com"
log = logging.getLogger("brain")

# BRAIN's quality tiers, worst -> best.
GRADE_ORDER = {
    "INFERIOR": 0,
    "AVERAGE": 1,
    "GOOD": 2,
    "EXCELLENT": 3,
    "SPECTACULAR": 4,
}


def grade_rank(grade: str | None) -> int:
    return GRADE_ORDER.get((grade or "").upper(), -1)


class BrainError(RuntimeError):
    pass


@dataclass
class SimSettings:
    """A simulation's settings block. Defaults match a common USA/TOP3000 setup."""
    region: str = "USA"
    universe: str = "TOP3000"
    instrumentType: str = "EQUITY"
    delay: int = 1
    decay: int = 0
    neutralization: str = "INDUSTRY"
    truncation: float = 0.08
    pasteurization: str = "ON"
    unitHandling: str = "VERIFY"
    nanHandling: str = "ON"
    language: str = "FASTEXPR"
    visualization: bool = False
    testPeriod: str = "P0Y"

    def as_dict(self) -> dict[str, Any]:
        return {
            "instrumentType": self.instrumentType,
            "region": self.region,
            "universe": self.universe,
            "delay": self.delay,
            "decay": self.decay,
            "neutralization": self.neutralization,
            "truncation": self.truncation,
            "pasteurization": self.pasteurization,
            "unitHandling": self.unitHandling,
            "nanHandling": self.nanHandling,
            "language": self.language,
            "visualization": self.visualization,
            "testPeriod": self.testPeriod,
        }


@dataclass
class SimResult:
    expression: str
    settings: SimSettings
    alpha_id: str | None = None
    status: str = "PENDING"
    error: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    checks: list[dict] = field(default_factory=list)
    grade: str | None = None          # INFERIOR/AVERAGE/GOOD/EXCELLENT/SPECTACULAR
    submitted: bool = False

    @property
    def sharpe(self) -> float | None:
        return self.metrics.get("sharpe")

    @property
    def fitness(self) -> float | None:
        return self.metrics.get("fitness")

    @property
    def turnover(self) -> float | None:
        return self.metrics.get("turnover")

    def failing_checks(self) -> list[str]:
        return [c.get("name", "?") for c in self.checks if c.get("result") == "FAIL"]

    def summary(self) -> str:
        if self.error:
            return f"ERROR: {self.error}"
        m = self.metrics
        if not m:
            return "no metrics"
        g = f" grade={self.grade}" if self.grade else ""
        return (
            f"sharpe={m.get('sharpe'):+.3f} "
            f"fitness={m.get('fitness'):+.3f} "
            f"turnover={m.get('turnover'):.3f} "
            f"returns={m.get('returns'):+.4f} "
            f"margin={m.get('margin'):+.5f}{g}"
        )


class BrainClient:
    def __init__(self, session: requests.Session | None = None):
        self.s = session or requests.Session()
        self.s.headers.update({"Content-Type": "application/json"})

    # ---- auth -----------------------------------------------------------

    @classmethod
    def login(cls, email: str | None = None, password: str | None = None) -> "BrainClient":
        """Authenticate and return a ready client. Falls back to BRAIN_EMAIL /
        BRAIN_PASSWORD env vars, then prompts securely if still missing."""
        if not email:
            email = (os.environ.get("BRAIN_EMAIL") or input("BRAIN email: ")).strip()
        if not password:
            password = os.environ.get("BRAIN_PASSWORD") or getpass("BRAIN password: ")

        c = cls()
        r = c.s.post(f"{API}/authentication", auth=(email, password))

        if r.status_code == 201:
            log.info("Authenticated as %s", email)
            return c

        if r.status_code == 401:
            # Some accounts require biometric / persona verification.
            persona = r.headers.get("WWW-Authenticate", "")
            if "persona" in persona.lower() or "biometric" in r.text.lower():
                raise BrainError(
                    "Account requires biometric verification. Open this URL in a "
                    "browser, complete it, then re-run:\n  "
                    f"{API}/authentication?... (see r.json())\n{r.text}"
                )
            raise BrainError("Login failed: bad email/password (401).")

        raise BrainError(f"Login failed: HTTP {r.status_code}: {r.text[:300]}")

    # ---- metadata -------------------------------------------------------

    def data_fields(self, settings: SimSettings, dataset_id: str | None = None,
                    search: str | None = None, limit: int = 50) -> list[dict]:
        """List usable data fields for the given region/universe/delay."""
        params = {
            "instrumentType": settings.instrumentType,
            "region": settings.region,
            "universe": settings.universe,
            "delay": settings.delay,
            "limit": limit,
            "offset": 0,
        }
        if dataset_id:
            params["dataset.id"] = dataset_id
        if search:
            params["search"] = search
        r = self.s.get(f"{API}/data-fields", params=params)
        r.raise_for_status()
        return r.json().get("results", [])

    def operators(self) -> list[dict]:
        r = self.s.get(f"{API}/operators")
        r.raise_for_status()
        data = r.json()
        return data.get("results", data) if isinstance(data, dict) else data

    # ---- simulation -----------------------------------------------------

    def submit_simulation(self, expression: str, settings: SimSettings) -> str:
        """Submit one simulation; return the progress URL to poll.

        Retries with backoff on HTTP 429 (CONCURRENT_SIMULATION_LIMIT_EXCEEDED)
        so a momentary concurrency cap doesn't drop the alpha from the round."""
        payload = {
            "type": "REGULAR",
            "settings": settings.as_dict(),
            "regular": expression,
        }
        for attempt in range(8):
            r = self.s.post(f"{API}/simulations", json=payload)
            if r.status_code == 429:
                wait = float(r.headers.get("Retry-After", 5 + attempt * 5))
                log.info("429 concurrency cap; backing off %.0fs (attempt %d)", wait, attempt + 1)
                time.sleep(wait)
                continue
            if r.status_code not in (200, 201):
                raise BrainError(f"submit failed HTTP {r.status_code}: {r.text[:300]}")
            loc = r.headers.get("Location")
            if not loc:
                raise BrainError(f"submit returned no Location header: {r.text[:300]}")
            return loc
        raise BrainError("submit failed: concurrency cap (429) persisted after retries")

    def poll(self, progress_url: str, timeout: float = 600) -> str:
        """Poll a simulation until done; return the resulting alpha id."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = self.s.get(progress_url)
            retry_after = r.headers.get("Retry-After")
            if retry_after:                      # still running
                time.sleep(float(retry_after))
                continue
            r.raise_for_status()
            body = r.json()
            status = body.get("status")
            if status == "COMPLETE" or body.get("alpha"):
                alpha_id = body.get("alpha")
                if not alpha_id:
                    raise BrainError(f"complete but no alpha id: {body}")
                return alpha_id
            if status in ("ERROR", "FAILED"):
                raise BrainError(f"simulation failed: {body.get('message', body)}")
            time.sleep(2)
        raise BrainError("simulation timed out")

    def alpha(self, alpha_id: str) -> dict:
        r = self.s.get(f"{API}/alphas/{alpha_id}")
        r.raise_for_status()
        return r.json()

    def set_name(self, alpha_id: str, name: str) -> bool:
        """Give an alpha a distinct human-readable name (PATCH /alphas/{id})."""
        try:
            r = self.s.patch(f"{API}/alphas/{alpha_id}", json={"name": name[:90]})
            return r.status_code in (200, 201)
        except Exception as e:  # noqa: BLE001
            log.warning("set_name failed for %s: %s", alpha_id, e)
            return False

    # ---- submission -----------------------------------------------------

    def submit_checks(self, alpha_id: str, timeout: float = 300) -> list[dict]:
        """Run BRAIN's pre-submission checks (incl. self/prod correlation),
        which only resolve at submit time. Returns the full check list.

        GET /alphas/{id}/check is async: it returns 'Retry-After' while
        correlation jobs run, then a body with the resolved checks."""
        url = f"{API}/alphas/{alpha_id}/check"
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = self.s.get(url)
            if r.headers.get("Retry-After"):
                time.sleep(float(r.headers["Retry-After"]))
                continue
            r.raise_for_status()
            body = r.json()
            return (body.get("is", {}) or {}).get("checks", body.get("checks", []))
        raise BrainError("submission checks timed out")

    def submit(self, alpha_id: str, timeout: float = 300) -> dict:
        """Submit an alpha. Polls if BRAIN runs the submission asynchronously.
        Raises BrainError if the platform rejects it (failed checks / quota)."""
        url = f"{API}/alphas/{alpha_id}/submit"
        r = self.s.post(url)
        deadline = time.time() + timeout
        while r.headers.get("Retry-After") and time.time() < deadline:
            time.sleep(float(r.headers["Retry-After"]))
            r = self.s.get(url)
        if r.status_code in (200, 201):
            return r.json() if r.text else {}
        if r.status_code == 403:
            raise BrainError(f"submission rejected (failed checks / quota): {r.text[:300]}")
        raise BrainError(f"submit failed HTTP {r.status_code}: {r.text[:300]}")

    def simulate(self, expression: str, settings: SimSettings,
                 timeout: float = 600) -> SimResult:
        """End-to-end: submit -> poll -> fetch metrics for one alpha."""
        res = SimResult(expression=expression, settings=settings)
        try:
            url = self.submit_simulation(expression, settings)
            res.alpha_id = self.poll(url, timeout=timeout)
            detail = self.alpha(res.alpha_id)
            is_ = detail.get("is", {}) or {}
            res.metrics = {
                "sharpe": is_.get("sharpe"),
                "fitness": is_.get("fitness"),
                "turnover": is_.get("turnover"),
                "returns": is_.get("returns"),
                "margin": is_.get("margin"),
                "drawdown": is_.get("drawdown"),
                "longCount": is_.get("longCount"),
                "shortCount": is_.get("shortCount"),
            }
            res.checks = is_.get("checks", []) or []
            res.grade = detail.get("grade")
            res.status = "COMPLETE"
        except Exception as e:  # noqa: BLE001 - record, don't crash the batch
            res.status = "ERROR"
            res.error = str(e)
            log.warning("simulate failed for %r: %s", expression, e)
        return res
