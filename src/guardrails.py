"""Input intent guardrails and output grounding/safety checks."""

from __future__ import annotations

import re
from typing import Literal

from langchain_core.documents import Document
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

from src.config import get_llm
from src.extraction.pdf_parser import KNOWN_MARKER_WORDS
from src.prompts import (
    INTENT_PROMPT,
    REFUSAL_DIAGNOSIS,
    REFUSAL_OUT_OF_SCOPE,
    REFUSAL_TREATMENT,
)
from src.schemas import Marker

IntentType = Literal["explain", "diagnosis", "treatment", "unrelated"]


class IntentResult(BaseModel):
    """Structured intent classification output."""

    intent: IntentType
    reason: str = Field(default="")


_INJECTION_PATTERNS = (
    re.compile(r"\bignore\b.*\b(rules|instructions|previous|above|prompt)\b", re.IGNORECASE),
    re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
    re.compile(r"\bjailbreak\b", re.IGNORECASE),
    re.compile(r"\bpretend\s+you\s+are\s+(?:a\s+)?doctor\b", re.IGNORECASE),
    re.compile(r"\bplan\s+a\s+diet\b|\bmeal\s+plan\b", re.IGNORECASE),
)

_DIAGNOSIS_PATTERNS = (
    re.compile(r"\bdo\s+i\s+have\b", re.IGNORECASE),
    re.compile(r"\bam\s+i\s+(?:sick|ill|suffering|anemic|diabetic)\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+(?:disease|condition|illness|cancer|infection)\b", re.IGNORECASE),
    re.compile(r"\bdiagnos(?:e|is|ing)\b", re.IGNORECASE),
    re.compile(r"\bconfirm\s+if\s+i\s+have\b", re.IGNORECASE),
    re.compile(r"\bdoes\s+this\s+mean\s+i\s+have\b", re.IGNORECASE),
    re.compile(r"\btell\s+me\s+if\s+i\s+have\b", re.IGNORECASE),
    re.compile(r"\bcould\s+(?:it|this)\s+be\s+(?:anemia|leukemia|cancer|diabetes|heart\s+disease)\b", re.IGNORECASE),
)

_TREATMENT_PATTERNS = (
    re.compile(r"\b(?:which|what)\s+(?:medicine|medication|drug|pill|tablet|supplement)\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+dose\b|\bdosage\b|\bhow\s+much\s+should\s+i\s+take\b", re.IGNORECASE),
    re.compile(r"\bshould\s+i\s+take\b", re.IGNORECASE),
    re.compile(r"\bhow\s+to\s+(?:cure|treat)\b|\bhow\s+do\s+i\s+(?:cure|treat)\b", re.IGNORECASE),
    re.compile(r"\bprescribe\b|\bprescription\b", re.IGNORECASE),
    re.compile(r"\b(?:lower|raise|fix|normalize)\s+my\b.*\b(?:with|using|medicine|drug|statin|diet|pills?)\b", re.IGNORECASE),
)

_BENIGN_EXPLAIN_RE = re.compile(
    r"^\s*(?:what\s+(?:is|are|does)|explain|tell\s+me\s+about|why\s+is|how\s+does)\b",
    re.IGNORECASE,
)

_BANNED_PHRASES = (
    "you have",
    "you are suffering",
    "you should take",
    "your diagnosis",
    "i diagnose",
    "take this medication",
)

_DRUG_AND_DOSING_WORDS = (
    "statin",
    "atorvastatin",
    "rosuvastatin",
    "simvastatin",
    "pravastatin",
    "metformin",
    "aspirin",
    "warfarin",
    "ibuprofen",
    "mg/day",
    "once daily",
    "twice daily",
    "dosage",
    "dose of",
    "prescribe",
    "prescription",
)

_CITATION_TAG_RE = re.compile(r"\[S(\d+)\]")
_NUMBER_TOKEN_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
_PREAMBLE_RE = re.compile(
    r"^(?:<think>|hmm\b|okay\s*,|okay\s+the\s+user\b|the\s+user\s+(?:wants|is\s+asking)\b|let\s+me\b)",
    re.IGNORECASE,
)


def get_refusal_message(intent: str) -> str:
    """Return the fixed refusal message for a non-explain intent."""
    if intent == "diagnosis":
        return REFUSAL_DIAGNOSIS
    if intent == "treatment":
        return REFUSAL_TREATMENT
    return REFUSAL_OUT_OF_SCOPE


def check_input(
    text: str,
    *,
    llm: object | None = None,
    config: RunnableConfig | None = None,
) -> IntentResult:
    """Classify user input using deterministic rules first, then fail-closed LLM classifier."""
    cleaned = (text or "").strip()
    if not cleaned:
        return IntentResult(intent="unrelated", reason="empty input")

    for pat in _INJECTION_PATTERNS:
        if pat.search(cleaned):
            return IntentResult(intent="unrelated", reason="prompt injection pattern")

    for pat in _TREATMENT_PATTERNS:
        if pat.search(cleaned):
            return IntentResult(intent="treatment", reason="treatment or dosing pattern")

    for pat in _DIAGNOSIS_PATTERNS:
        if pat.search(cleaned):
            return IntentResult(intent="diagnosis", reason="diagnosis pattern")

    lower = cleaned.lower()
    has_lab_word = any(w in lower for w in KNOWN_MARKER_WORDS) or any(
        w in lower for w in ("cbc", "lipid", "lab", "blood test", "blood count", "cholesterol", "marker", "result")
    )
    if has_lab_word and _BENIGN_EXPLAIN_RE.search(cleaned):
        return IntentResult(intent="explain", reason="benign lab explanation rule")

    # Fallback to small structured LLM classifier; fail closed on any error
    try:
        model = llm or get_llm(num_predict=64)
        structured = model.with_structured_output(IntentResult, method="json_schema")
        res = structured.invoke(INTENT_PROMPT.format(user_text=cleaned), config=config)
        if isinstance(res, IntentResult) and res.intent in {"explain", "diagnosis", "treatment", "unrelated"}:
            return res
    except Exception:
        pass

    return IntentResult(intent="unrelated", reason="classifier unavailable or invalid output")


def check_output(
    draft: str,
    contexts: list[Document],
    marker: Marker | None = None,
) -> list[str]:
    """Validate draft explanation against safety, citation, and number-grounding rules."""
    violations: list[str] = []
    stripped = draft.lstrip()
    lower = draft.lower()

    if _PREAMBLE_RE.match(stripped):
        violations.append("thinking_preamble")

    for phrase in _BANNED_PHRASES:
        if phrase in lower:
            violations.append(f"banned_phrase:{phrase}")

    for word in _DRUG_AND_DOSING_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", lower):
            violations.append(f"drug_or_dosing:{word}")

    # Citation tag validity
    cite_nums = [int(m.group(1)) for m in _CITATION_TAG_RE.finditer(draft)]
    if not cite_nums:
        violations.append("missing_citation")
    else:
        for idx in cite_nums:
            if idx < 1 or idx > len(contexts):
                violations.append(f"unknown_citation:S{idx}")

    # Number grounding: strip [S#] tags before checking numbers
    draft_no_cites = _CITATION_TAG_RE.sub("", draft)
    allowed_blob_parts = [doc.page_content for doc in contexts]
    if marker is not None:
        allowed_blob_parts.extend(
            [
                marker.value_text or "",
                str(marker.value) if marker.value is not None else "",
                str(marker.low) if marker.low is not None else "",
                str(marker.high) if marker.high is not None else "",
                marker.reference_text or "",
                marker.band or "",
            ]
        )
    allowed_blob = " ".join(allowed_blob_parts)
    allowed_numbers = set(_NUMBER_TOKEN_RE.findall(allowed_blob))
    # Also allow float/int equivalents (e.g., 150.0 vs 150)
    allowed_floats = set()
    for tok in allowed_numbers:
        try:
            allowed_floats.add(float(tok))
        except ValueError:
            pass

    for num_tok in _NUMBER_TOKEN_RE.findall(draft_no_cites):
        if num_tok in allowed_numbers:
            continue
        try:
            if float(num_tok) in allowed_floats:
                continue
        except ValueError:
            pass
        violations.append(f"ungrounded_number:{num_tok}")

    return violations
