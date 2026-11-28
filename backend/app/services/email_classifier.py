"""Conservative interpretation of a separately configured local classifier."""
import math
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Classification:
    category: Literal["JOB_RELATED", "NOT_JOB_RELATED", "UNCERTAIN"]
    label: str | None
    score: float | None


def interpret_local_output(label: object, score: object, *, threshold: float | None = None) -> Classification:
    """Do not skip email without an empirically validated confidence threshold.

    No threshold is configured until evaluation on held-out data is complete.
    An unavailable model or malformed result always requires review.
    """
    if not isinstance(label, str) or isinstance(score, bool) or not isinstance(score, (float, int)):
        return Classification("UNCERTAIN", None, None)
    score = float(score)
    label = label.strip().casefold()
    if not math.isfinite(score) or not 0 <= score <= 1:
        return Classification("UNCERTAIN", label, None)
    if label not in {"confirmation", "rejection", "interview", "offer", "not_job"}:
        return Classification("UNCERTAIN", label, score)
    if threshold is None or not math.isfinite(threshold) or not 0 <= threshold <= 1 or score < threshold:
        return Classification("UNCERTAIN", label, score)
    return Classification("NOT_JOB_RELATED" if label == "not_job" else "JOB_RELATED", label, score)
