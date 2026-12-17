"""Pydantic schemas for MediExplain AI extraction, classification, and pipeline."""

from __future__ import annotations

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
