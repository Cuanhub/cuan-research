"""The locked final-exam year (research/program/PROGRAM.md, gate 3).

New ideas are discovered on data up to DISCOVERY_END. The year after it is
the final exam: an experiment may read it only through `final_exam`, which
records the idea in EXAMS so a second sitting is refused.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import numpy as np

DISCOVERY_END = "2025-11-30"
HOLDOUT_START_MS = int(datetime(2025, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
HOLDOUT_END_MS = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
EXAMS = Path(__file__).resolve().parent / "exams.json"


class Locked(RuntimeError):
    pass


def discovery_rows(day_ms: np.ndarray) -> np.ndarray:
    """Indices of P&L days before the locked year."""
    return np.where(np.asarray(day_ms) < HOLDOUT_START_MS)[0]


def check_discovery(day_ms: np.ndarray) -> None:
    """Refuse a discovery run that reaches into the locked year."""
    if (np.asarray(day_ms) >= HOLDOUT_START_MS).any():
        raise Locked("discovery data reaches into the locked year (2025-12-01 on)")


def final_exam(idea: str, prereg_sha256: str, exams: Path = EXAMS) -> Dict[str, Any]:
    """Grant one sitting of the locked year to `idea`, recorded. A second
    sitting, under any pre-registration, is refused."""
    done = json.loads(exams.read_text()) if exams.exists() else {}
    if idea in done:
        raise Locked(f"{idea} already sat its final exam on {done[idea]['at']}")
    done[idea] = {"at": datetime.now(timezone.utc).isoformat()[:19], "prereg_sha256": prereg_sha256}
    exams.write_text(json.dumps(done, indent=1))
    return {"start_ms": HOLDOUT_START_MS, "end_ms": HOLDOUT_END_MS}


def holdout_rows(day_ms: np.ndarray) -> np.ndarray:
    d = np.asarray(day_ms)
    return np.where((d >= HOLDOUT_START_MS) & (d < HOLDOUT_END_MS))[0]
