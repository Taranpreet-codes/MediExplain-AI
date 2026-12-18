"""Pydantic schemas for MediExplain AI extraction, classification, and pipeline."""

from __future__ import annotations

from typing import Any, TypedDict

from pydantic import BaseModel, Field


class Line(BaseModel):
    """A single numbered text line extracted from a PDF page."""

    no: int
    page: int
    text: str


class RawMarker(BaseModel):
    """Raw structured lab marker row returned by Step 1 extraction."""

    name: str
    value_text: str | None = None
    unit: str | None = None
    reference_text: str | None = None
    line_no: int


class RawExtractionResult(BaseModel):
    """Container schema for ChatOllama structured output."""

    markers: list[RawMarker] = Field(default_factory=list)


class Marker(RawMarker):
    """Grounded and optionally classified lab marker row."""

    canonical_name: str | None = None
    value: float | None = None
    low: float | None = None
    high: float | None = None
    flag: str = ""
    range_source: str = ""
    band: str = ""
    issues: list[str] = Field(default_factory=list)


class ParsedReport(BaseModel):
    """Result of parsing an uploaded PDF in memory."""

    lines: list[Line] = Field(default_factory=list)
    pages: int
    issues: list[str] = Field(default_factory=list)


class ExtractedReport(BaseModel):
    """Result of Step 1 marker extraction and grounding."""

    markers: list[Marker] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    fallback_used: bool = False
    elapsed_s: float = 0.0


class CitationSource(BaseModel):
    """Citation source mapped from [S#] label to MedlinePlus title and URL."""

    label: str
    title: str
    url: str


class ExplanationItem(BaseModel):
    """Explanation and citations for a single marker or standalone question."""

    target: str
    flag: str = ""
    range_source: str = ""
    text: str
    citations: list[CitationSource] = Field(default_factory=list)
    used_llm: bool = False
    fallback_used: bool = False


class PipelineResult(BaseModel):
    """Final assembled output of the MediExplain AI LangGraph pipeline."""

    markers: list[Marker] = Field(default_factory=list)
    explanations: list[ExplanationItem] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    refusal: str | None = None
    disclaimer: str = ""
    timings: dict[str, float] = Field(default_factory=dict)


class PipelineState(TypedDict, total=False):
    """LangGraph state for MediExplain AI (never holds raw PDF bytes)."""

    mode: str
    pdf_ref: str | None
    question: str | None
    analyte_hint: str | None
    age: int | None
    sex: str | None
    intent: str
    intent_reason: str
    parsed_report: ParsedReport | None
    extracted_report: ExtractedReport | None
    markers: list[Marker]
    contexts_by_key: dict[str, list[Any]]
    drafts_by_key: dict[str, ExplanationItem]
    failing_keys: list[str]
    guard_feedback_by_key: dict[str, list[str]]
    retry_count: int
    issues: list[str]
    refusal: str | None
    timings: dict[str, float]
    result: PipelineResult | None
