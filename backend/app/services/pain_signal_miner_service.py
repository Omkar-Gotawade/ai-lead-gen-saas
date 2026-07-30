"""
PainSignalMinerService
-----------------------
Thin re-export of pain_signal_miner.py for use inside the Celery worker.

No logic changes — just provides a clean import path aligned with the
services package and re-exports PainSignalResult so callers have one
import point.

Usage in worker:
    from ..services.pain_signal_miner_service import score_pain_signal, PainSignalResult

    result = score_pain_signal(site_text=raw_content, pain_keywords=pain_keywords)
    intent_score = result.score          # 0-100
    matched = result.matched_phrases     # list of matched keyword strings
"""
from .pain_signal_miner import score_pain_signal, PainSignalResult  # noqa: F401

__all__ = ["score_pain_signal", "PainSignalResult"]
