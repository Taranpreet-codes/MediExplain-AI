"""LangChain BaseRetriever and CLI for MedlinePlus Chroma retrieval."""

from __future__ import annotations

import argparse
import json
import time
import uuid
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Iterator

from langchain_chroma import Chroma
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from pydantic import Field

from src.classify import MARKER_ALIASES, canonicalize_marker_name, classify_markers
from src.config import (
    EXPLAIN_NUM_PREDICT,
    MAX_EXPLAIN,
    flush_langfuse,
    get_embeddings,
    get_langfuse_client,
    get_llm,
    get_settings,
    make_run_config,
)
from src.extraction.extractor import extract_markers as default_extract_markers
from src.extraction.pdf_parser import parse_pdf_bytes
from src.guardrails import check_input as default_check_input
from src.guardrails import check_output, get_refusal_message
from src.prompts import (
    DISCLAIMER_TEXT,
    EXPLAIN_PROMPT,
    EXPLAIN_PROMPT_VERSION,
    EXTRACT_PROMPT_VERSION,
    INTENT_PROMPT_VERSION,
    NO_SOURCE_MESSAGE,
    get_prompt_text,
)
from src.rag.embeddings import PrefixedEmbeddings
from src.rag.ingest import COLLECTION_NAME, DEFAULT_CHROMA_DIR
from src.schemas import (
    CitationSource,
    ExplanationItem,
    Marker,
    PipelineResult,
    PipelineState,
)

DEFAULT_SOURCES_PATH = Path("data/sources.json")


def _load_sources(sources_path: Path = DEFAULT_SOURCES_PATH) -> list[dict[str, Any]]:
    return json.loads(sources_path.read_text(encoding="utf-8"))


def covered(analyte: str | None, sources_path: Path = DEFAULT_SOURCES_PATH) -> bool:
    """Return True if analyte is None or covered by at least one page in sources.json."""
    if analyte is None:
        return True
    key = analyte.strip().lower()
    if not key:
        return True
    for entry in _load_sources(sources_path):
        if key in [c.lower() for c in entry.get("covers", [])]:
            return True
    return False


def doc_ids_for_analyte(analyte: str | None, sources_path: Path = DEFAULT_SOURCES_PATH) -> list[str]:
    """Return doc_ids whose covers list includes analyte or 'general'."""
    if analyte is None:
        return []
    key = analyte.strip().lower()
    doc_ids: list[str] = []
    for entry in _load_sources(sources_path):
        covers = [c.lower() for c in entry.get("covers", [])]
        if key in covers or "general" in covers:
            doc_ids.append(entry["doc_id"])
    return doc_ids


class MedlinePlusRetriever(BaseRetriever):
    """LangChain BaseRetriever over Chroma with cosine distance thresholding."""

    vectorstore: Any = Field(description="Chroma vectorstore instance")
    k: int = Field(default=4)
    max_distance: float = Field(default=0.60)
    chroma_filter: dict[str, Any] | None = Field(default=None)

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> list[Document]:
        pairs = self.vectorstore.similarity_search_with_score(
            query,
            k=self.k,
            filter=self.chroma_filter,
        )
        kept: list[Document] = []
        for doc, dist in pairs:
            score = float(dist)
            if score <= self.max_distance:
                doc.metadata["distance"] = round(score, 4)
                kept.append(doc)
        return kept


def get_retriever(
    analyte: str | None = None,
    *,
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    sources_path: Path = DEFAULT_SOURCES_PATH,
    embeddings: Embeddings | None = None,
    k: int | None = None,
    max_distance: float | None = None,
) -> BaseRetriever:
    """Build a LangChain BaseRetriever filtered by analyte doc_ids."""
    settings = get_settings()
    embedder = PrefixedEmbeddings(embeddings or get_embeddings())
    vectorstore = Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embedder,
        persist_directory=str(chroma_dir),
        collection_metadata={"hnsw:space": "cosine"},
    )
    chroma_filter: dict[str, Any] | None = None
    if analyte is not None:
        ids = doc_ids_for_analyte(analyte, sources_path=sources_path)
        if len(ids) == 1:
            chroma_filter = {"doc_id": ids[0]}
        elif len(ids) > 1:
            chroma_filter = {"doc_id": {"$in": ids}}
        else:
            chroma_filter = {"doc_id": "__none__"}

    return MedlinePlusRetriever(
        vectorstore=vectorstore,
        k=k if k is not None else settings.retrieval_k,
        max_distance=max_distance if max_distance is not None else settings.retrieval_max_distance,
        chroma_filter=chroma_filter,
    )


def retrieve(
    query: str,
    analyte: str | None = None,
    config: RunnableConfig | None = None,
    *,
    chroma_dir: Path = DEFAULT_CHROMA_DIR,
    sources_path: Path = DEFAULT_SOURCES_PATH,
    embeddings: Embeddings | None = None,
    k: int | None = None,
    max_distance: float | None = None,
) -> list[Document]:
    """Single retrieval entry point; returns [] for uncovered analytes without querying Chroma."""
    if analyte is not None and not covered(analyte, sources_path=sources_path):
        return []
    retriever = get_retriever(
        analyte=analyte,
        chroma_dir=chroma_dir,
        sources_path=sources_path,
        embeddings=embeddings,
        k=k,
        max_distance=max_distance,
    )
    return retriever.invoke(query, config=config)


def build_marker_query(marker: str, flag: str) -> str:
    """Build a canonical retrieval query for a marker and explicit flag (high/low/normal)."""
    clean_flag = flag.strip().lower()
    if clean_flag not in {"high", "low", "normal"}:
        raise ValueError(f"Unsupported flag for query: {flag!r}")
    return f"What is {marker} and what does a {clean_flag} result mean?"


def _cmd_search(args: argparse.Namespace) -> int:
    docs = retrieve(args.query, analyte=args.analyte)
    if not docs:
        print("no source")
        return 0
    for doc in docs:
        chunk_id = doc.metadata.get("chunk_id", "-")
        dist = doc.metadata.get("distance", "-")
        title = doc.metadata.get("title", "-")
        snippet = doc.page_content.replace("\n", " ")[:120]
        print(f"{chunk_id} | dist={dist} | {title} | {snippet}")
    return 0


class UploadStore:
    """Thread-safe in-memory store for uploaded PDF bytes so raw bytes never enter LangGraph state."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._blobs: dict[str, bytes] = {}

    def put(self, data: bytes) -> str:
        ref = str(uuid.uuid4())
        with self._lock:
            self._blobs[ref] = data
        return ref

    def pop(self, ref: str) -> bytes:
        with self._lock:
            if ref not in self._blobs:
                raise ValueError(f"Unknown or expired pdf_ref: {ref}")
            return self._blobs.pop(ref)


UPLOAD_STORE = UploadStore()


def _source_link_for_analyte(analyte: str | None, sources_path: Path = DEFAULT_SOURCES_PATH) -> CitationSource | None:
    if not analyte:
        return None
    key = analyte.strip().lower()
    for entry in _load_sources(sources_path):
        covers = [c.lower() for c in entry.get("covers", [])]
        if key in covers:
            return CitationSource(label="S1", title=entry["title"], url=entry["url"])
    return None


def _detect_analyte_from_question(question: str) -> str | None:
    lower = question.lower()
    # Sort longest alias first so "total cholesterol" matches before "cholesterol"
    for alias in sorted(MARKER_ALIASES.keys(), key=len, reverse=True):
        if alias in lower:
            return MARKER_ALIASES[alias]
    if "esr" in lower or "sedimentation rate" in lower:
        return "esr"
    return None


def _citations_from_contexts(contexts: list[Document]) -> list[CitationSource]:
    citations: list[CitationSource] = []
    for idx, doc in enumerate(contexts[:4], start=1):
        citations.append(
            CitationSource(
                label=f"S{idx}",
                title=str(doc.metadata.get("title", "MedlinePlus")),
                url=str(doc.metadata.get("url", "")),
            )
        )
    return citations


def _format_context_block(contexts: list[Document]) -> str:
    parts = []
    for idx, doc in enumerate(contexts[:4], start=1):
        title = doc.metadata.get("title", "MedlinePlus")
        parts.append(f"[S{idx}] ({title}):\n{doc.page_content}")
    return "\n\n".join(parts)


def _range_source_note(marker: Marker) -> str:
    if marker.range_source == "report":
        return f"printed report range ({marker.reference_text})"
    if marker.range_source == "medlineplus":
        return "recommended level (MedlinePlus), not a lab reference range"
    return "no reference range available"


def _template_for_marker(
    marker: Marker,
    source_link: CitationSource | None = None,
    *,
    capped: bool = False,
) -> ExplanationItem:
    citations = [source_link] if source_link else []
    src_note = _range_source_note(marker)
    if marker.flag == "normal":
        link_txt = f" Source: {source_link.title} ({source_link.url})." if source_link else ""
        text = (
            f"{marker.name} is {marker.value_text} {marker.unit or ''}".strip()
            + f", which is within the normal {src_note}.{link_txt}"
        )
    elif marker.flag == "unknown":
        issue_txt = ", ".join(marker.issues) if marker.issues else "insufficient data"
        text = (
            f"{marker.name} could not be classified (flag: unknown; issue: {issue_txt}). "
            f"Range source: {src_note}."
        )
    elif marker.canonical_name is None or not covered(marker.canonical_name):
        text = f"{marker.name} ({marker.value_text} {marker.unit or ''}, flag: {marker.flag}, {src_note}). {NO_SOURCE_MESSAGE}"
        citations = []
    elif capped:
        link_txt = f" Source: {source_link.title} ({source_link.url})." if source_link else ""
        text = (
            f"{marker.name} is {marker.value_text} {marker.unit or ''} (flag: {marker.flag}, {src_note}). "
            f"Detailed LLM explanation was skipped due to the per-report cap.{link_txt}"
        )
    else:
        link_txt = f" Source: {source_link.title} ({source_link.url})." if source_link else ""
        text = (
            f"{marker.name} is {marker.value_text} {marker.unit or ''} "
            f"(flag: {marker.flag}, {src_note}).{link_txt}"
        )
    return ExplanationItem(
        target=marker.name,
        flag=marker.flag,
        range_source=marker.range_source,
        text=text,
        citations=citations,
        used_llm=False,
        fallback_used=False,
    )


def build_graph(
    llm: Any = None,
    extractor: Callable[..., Any] | None = None,
    retrieve_fn: Callable[..., list[Document]] | None = None,
    classifier: Callable[..., Any] | None = None,
) -> Any:
    """Build and compile the Guardrailed Two-Step Extraction + RAG StateGraph."""
    active_extractor = extractor or default_extract_markers
    active_retrieve = retrieve_fn or retrieve
    active_classifier = classifier or default_check_input

    def _get_explain_llm() -> Any:
        if llm is not None:
            return llm
        return get_llm(num_predict=EXPLAIN_NUM_PREDICT)

    def input_guard_node(state: PipelineState, config: RunnableConfig) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        question = (state.get("question") or "").strip()
        if question:
            res = active_classifier(question, llm=llm, config=config)
            intent = res.intent
            reason = res.reason
        else:
            intent = "explain"
            reason = "report-only request"
        timings["input_guard"] = round(time.perf_counter() - t0, 3)
        return {"intent": intent, "intent_reason": reason, "timings": timings}

    def parse_pdf_node(state: PipelineState) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        pdf_ref = state.get("pdf_ref")
        if not pdf_ref:
            raise ValueError("parse_pdf called without pdf_ref")
        pdf_bytes = UPLOAD_STORE.pop(pdf_ref)
        parsed = parse_pdf_bytes(pdf_bytes)
        issues = list(state.get("issues") or [])
        for iss in parsed.issues:
            if iss not in issues:
                issues.append(iss)
        timings["parse_pdf"] = round(time.perf_counter() - t0, 3)
        return {"parsed_report": parsed, "issues": issues, "timings": timings}

    def extract_markers_node(state: PipelineState, config: RunnableConfig) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        parsed = state["parsed_report"]
        extracted = active_extractor(parsed, llm=llm, config=config)
        issues = list(state.get("issues") or [])
        for iss in extracted.issues:
            if iss not in issues:
                issues.append(iss)
        timings["extract_markers"] = round(time.perf_counter() - t0, 3)
        return {"extracted_report": extracted, "markers": extracted.markers, "issues": issues, "timings": timings}

    def validate_node(state: PipelineState) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        raw_markers = list(state.get("markers") or [])
        recovered_lines = {m.line_no for m in raw_markers if "recovered_by_parser" in m.issues}
        markers = [
            m
            for m in raw_markers
            if not ("unverified" in m.issues and m.line_no in recovered_lines)
        ]
        issues = list(state.get("issues") or [])
        for m in markers:
            for iss in m.issues:
                tag = f"{m.name}:{iss}"
                if tag not in issues:
                    issues.append(tag)
        timings["validate"] = round(time.perf_counter() - t0, 3)
        return {"markers": markers, "issues": issues, "timings": timings}

    def classify_node(state: PipelineState) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        markers = list(state.get("markers") or [])
        classified = classify_markers(markers, age=state.get("age"), sex=state.get("sex"))
        timings["classify"] = round(time.perf_counter() - t0, 3)
        return {"markers": classified, "timings": timings}

    def retrieve_node(state: PipelineState, config: RunnableConfig) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        contexts_by_key: dict[str, list[Document]] = {}
        mode = state.get("mode", "report")

        if mode == "question":
            q = (state.get("question") or "").strip()
            analyte = state.get("analyte_hint") or _detect_analyte_from_question(q)
            docs = active_retrieve(q, analyte=analyte, config=config)
            contexts_by_key["question"] = docs
        else:
            llm_count = 0
            for idx, m in enumerate(state.get("markers") or []):
                if m.flag in {"high", "low"} and llm_count < MAX_EXPLAIN:
                    analyte = m.canonical_name
                    if analyte and covered(analyte):
                        q = build_marker_query(m.name, m.flag)
                        docs = active_retrieve(q, analyte=analyte, config=config)
                        contexts_by_key[f"m_{idx}"] = docs
                        llm_count += 1
                    else:
                        contexts_by_key[f"m_{idx}"] = []

        timings["retrieve"] = round(time.perf_counter() - t0, 3)
        return {"contexts_by_key": contexts_by_key, "timings": timings}

    def explain_node(state: PipelineState, config: RunnableConfig) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        mode = state.get("mode", "report")
        contexts_by_key = state.get("contexts_by_key") or {}
        drafts_by_key = dict(state.get("drafts_by_key") or {})
        failing_keys = set(state.get("failing_keys") or [])
        guard_feedback_by_key = state.get("guard_feedback_by_key") or {}
        retry_count = state.get("retry_count", 0)
        explain_llm = _get_explain_llm()
        explain_template, lf_explain_prompt = get_prompt_text("explain")
        explain_cfg = config
        if lf_explain_prompt is not None:
            base_cfg = dict(config or {})
            meta = dict(base_cfg.get("metadata") or {})
            meta["langfuse_prompt"] = lf_explain_prompt
            base_cfg["metadata"] = meta
            explain_cfg = base_cfg

        if mode == "question":
            key = "question"
            if retry_count == 0 or key in failing_keys:
                docs = contexts_by_key.get(key, [])
                if not docs:
                    drafts_by_key[key] = ExplanationItem(
                        target=state.get("question") or "Question",
                        text=NO_SOURCE_MESSAGE,
                        citations=[],
                        used_llm=False,
                    )
                else:
                    prompt = explain_template.format(
                        range_source_note="general educational question",
                        marker_block=f"Question: {state.get('question')}",
                        context_block=_format_context_block(docs),
                    )
                    if retry_count > 0 and key in failing_keys:
                        reasons = ", ".join(guard_feedback_by_key.get(key, [])) or "validation failed"
                        prompt = (
                            f"{prompt}\n\n"
                            f"CORRECTION REQUIRED (previous draft rejected for: {reasons}). "
                            "Start immediately with the educational explanation (no preamble like 'Hmm,' or 'Okay,'), "
                            "cite [S1]..[S4], and use only numbers from the context."
                        )
                    msg = explain_llm.invoke(prompt, config=explain_cfg)
                    text = (getattr(msg, "content", None) or str(msg)).strip()
                    drafts_by_key[key] = ExplanationItem(
                        target=state.get("question") or "Question",
                        text=text,
                        citations=_citations_from_contexts(docs),
                        used_llm=True,
                    )
        else:
            llm_used = 0
            for idx, m in enumerate(state.get("markers") or []):
                key = f"m_{idx}"
                if retry_count > 0 and key not in failing_keys:
                    continue

                src_link = _source_link_for_analyte(m.canonical_name)
                if m.flag not in {"high", "low"}:
                    drafts_by_key[key] = _template_for_marker(m, src_link)
                    continue

                if llm_used >= MAX_EXPLAIN and retry_count == 0:
                    drafts_by_key[key] = _template_for_marker(m, src_link, capped=True)
                    continue

                docs = contexts_by_key.get(key, [])
                if not docs:
                    drafts_by_key[key] = _template_for_marker(m, None)
                    continue

                llm_used += 1
                marker_block = (
                    f"Marker: {m.name} (canonical: {m.canonical_name or 'unmapped'})\n"
                    f"Value: {m.value_text} {m.unit or ''}\n"
                    f"Flag: {m.flag} {f'({m.band})' if m.band else ''}\n"
                    f"Reference range: {m.reference_text or 'N/A'}\n"
                    f"Range source: {_range_source_note(m)}"
                )
                prompt = explain_template.format(
                    range_source_note=_range_source_note(m),
                    marker_block=marker_block,
                    context_block=_format_context_block(docs),
                )
                if retry_count > 0 and key in failing_keys:
                    reasons = ", ".join(guard_feedback_by_key.get(key, [])) or "validation failed"
                    prompt = (
                        f"{prompt}\n\n"
                        f"CORRECTION REQUIRED (previous draft rejected for: {reasons}). "
                        "Start immediately with the educational explanation (no preamble like 'Hmm,' or 'Okay,'), "
                        "cite [S1]..[S4], and use only numbers from Marker Data or CONTEXT."
                    )
                msg = explain_llm.invoke(prompt, config=explain_cfg)
                text = (getattr(msg, "content", None) or str(msg)).strip()
                drafts_by_key[key] = ExplanationItem(
                    target=m.name,
                    flag=m.flag,
                    range_source=m.range_source,
                    text=text,
                    citations=_citations_from_contexts(docs),
                    used_llm=True,
                )

        timings["explain"] = round(time.perf_counter() - t0, 3)
        return {"drafts_by_key": drafts_by_key, "timings": timings}

    def output_guard_node(state: PipelineState) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        drafts_by_key = state.get("drafts_by_key") or {}
        contexts_by_key = state.get("contexts_by_key") or {}
        markers = state.get("markers") or []

        new_failing: list[str] = []
        feedback_by_key: dict[str, list[str]] = {}
        for key, item in drafts_by_key.items():
            if not item.used_llm:
                continue
            docs = contexts_by_key.get(key, [])
            marker_obj: Marker | None = None
            if key.startswith("m_"):
                idx = int(key.split("_", 1)[1])
                if 0 <= idx < len(markers):
                    marker_obj = markers[idx]
            violations = check_output(item.text, docs, marker=marker_obj)
            if violations:
                new_failing.append(key)
                feedback_by_key[key] = violations

        retry_count = state.get("retry_count", 0)
        if new_failing:
            retry_count += 1
        timings["output_guard"] = round(time.perf_counter() - t0, 3)
        return {
            "failing_keys": new_failing,
            "guard_feedback_by_key": feedback_by_key,
            "retry_count": retry_count,
            "timings": timings,
        }

    def fallback_node(state: PipelineState) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        mode = state.get("mode", "report")
        drafts_by_key = dict(state.get("drafts_by_key") or {})
        contexts_by_key = state.get("contexts_by_key") or {}
        failing_keys = set(state.get("failing_keys") or [])
        markers = state.get("markers") or []

        if mode == "question":
            docs = contexts_by_key.get("question", [])
            if not docs:
                text = NO_SOURCE_MESSAGE
                citations: list[CitationSource] = []
            else:
                citations = _citations_from_contexts(docs)[:1]
                src = citations[0]
                text = (
                    f"Educational summary from MedlinePlus ({src.title}): "
                    f"please review the official MedlinePlus page at {src.url} for details [S1]."
                )
            drafts_by_key["question"] = ExplanationItem(
                target=state.get("question") or "Question",
                text=text,
                citations=citations,
                used_llm=False,
                fallback_used=True,
            )
        else:
            for idx, m in enumerate(markers):
                key = f"m_{idx}"
                if key in failing_keys or key not in drafts_by_key:
                    src_link = _source_link_for_analyte(m.canonical_name)
                    item = _template_for_marker(m, src_link)
                    item.fallback_used = True
                    drafts_by_key[key] = item

        timings["fallback"] = round(time.perf_counter() - t0, 3)
        return {"drafts_by_key": drafts_by_key, "failing_keys": [], "timings": timings}

    def refuse_node(state: PipelineState) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        msg = get_refusal_message(state.get("intent", "unrelated"))
        if get_langfuse_client() is not None:
            try:
                from langfuse import propagate_attributes

                with propagate_attributes(tags=["safety_refusal"]):
                    pass
            except Exception:
                pass
        timings["refuse"] = round(time.perf_counter() - t0, 3)
        return {"refusal": msg, "timings": timings}

    def assemble_node(state: PipelineState) -> dict[str, Any]:
        t0 = time.perf_counter()
        timings = dict(state.get("timings") or {})
        drafts_by_key = state.get("drafts_by_key") or {}
        ordered_keys = sorted(
            drafts_by_key.keys(),
            key=lambda k: (0, int(k.split("_", 1)[1])) if k.startswith("m_") else (1, 0),
        )
        explanations = [drafts_by_key[k] for k in ordered_keys]
        timings["assemble"] = round(time.perf_counter() - t0, 3)
        result = PipelineResult(
            markers=list(state.get("markers") or []),
            explanations=explanations,
            issues=list(state.get("issues") or []),
            refusal=state.get("refusal"),
            disclaimer=DISCLAIMER_TEXT,
            timings=timings,
        )
        return {"result": result, "timings": timings}

    def _route_after_input_guard(state: PipelineState) -> str:
        if state.get("intent") != "explain":
            return "refuse"
        if state.get("pdf_ref"):
            return "parse_pdf"
        return "retrieve"

    def _route_after_parse(state: PipelineState) -> str:
        parsed = state.get("parsed_report")
        if parsed is None or len(parsed.lines) == 0:
            return "assemble"
        return "extract_markers"

    def _route_after_retrieve(state: PipelineState) -> str:
        contexts_by_key = state.get("contexts_by_key") or {}
        if state.get("mode") == "question":
            return "explain" if contexts_by_key.get("question") else "fallback"
        markers = state.get("markers") or []
        needs_llm = any(m.flag in {"high", "low"} for m in markers)
        if needs_llm and not any(contexts_by_key.values()):
            return "fallback"
        return "explain"

    def _route_after_output_guard(state: PipelineState) -> str:
        failing = state.get("failing_keys") or []
        if not failing:
            return "assemble"
        if state.get("retry_count", 0) <= 1:
            return "explain"
        return "fallback"

    graph = StateGraph(PipelineState)
    graph.add_node("input_guard", input_guard_node)
    graph.add_node("parse_pdf", parse_pdf_node)
    graph.add_node("extract_markers", extract_markers_node)
    graph.add_node("validate", validate_node)
    graph.add_node("classify", classify_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("explain", explain_node)
    graph.add_node("output_guard", output_guard_node)
    graph.add_node("refuse", refuse_node)
    graph.add_node("assemble", assemble_node)
    graph.add_node("fallback", fallback_node)

    graph.add_edge(START, "input_guard")
    graph.add_conditional_edges(
        "input_guard",
        _route_after_input_guard,
        {"refuse": "refuse", "parse_pdf": "parse_pdf", "retrieve": "retrieve"},
    )
    graph.add_edge("refuse", "assemble")
    graph.add_conditional_edges(
        "parse_pdf",
        _route_after_parse,
        {"assemble": "assemble", "extract_markers": "extract_markers"},
    )
    graph.add_edge("extract_markers", "validate")
    graph.add_edge("validate", "classify")
    graph.add_edge("classify", "retrieve")
    graph.add_conditional_edges(
        "retrieve",
        _route_after_retrieve,
        {"explain": "explain", "fallback": "fallback"},
    )
    graph.add_edge("explain", "output_guard")
    graph.add_conditional_edges(
        "output_guard",
        _route_after_output_guard,
        {"assemble": "assemble", "explain": "explain", "fallback": "fallback"},
    )
    graph.add_edge("fallback", "assemble")
    graph.add_edge("assemble", END)

    return graph.compile()


def stream_report(
    pdf_bytes: bytes,
    *,
    age: int | None = None,
    sex: str | None = None,
    question: str | None = None,
    config: RunnableConfig | None = None,
    graph: Any = None,
) -> Iterator[dict[str, Any]]:
    """Stream LangGraph node updates for a lab report PDF."""
    compiled = graph or build_graph()
    pdf_ref = UPLOAD_STORE.put(pdf_bytes)
    init_state: PipelineState = {
        "mode": "report",
        "pdf_ref": pdf_ref,
        "question": question,
        "age": age,
        "sex": sex,
        "retry_count": 0,
        "issues": [],
        "timings": {},
    }
    yield from compiled.stream(init_state, config=config, stream_mode="updates")


def run_report(
    pdf_bytes: bytes,
    *,
    age: int | None = None,
    sex: str | None = None,
    question: str | None = None,
    config: RunnableConfig | None = None,
    graph: Any = None,
) -> PipelineResult:
    """Run the report pipeline to completion and return PipelineResult."""
    final_result: PipelineResult | None = None
    for update in stream_report(
        pdf_bytes,
        age=age,
        sex=sex,
        question=question,
        config=config,
        graph=graph,
    ):
        for node_payload in update.values():
            if isinstance(node_payload, dict) and node_payload.get("result") is not None:
                final_result = node_payload["result"]
    if final_result is None:
        raise RuntimeError("Pipeline completed without assembling a PipelineResult")
    return final_result


def stream_question(
    question: str,
    *,
    age: int | None = None,
    sex: str | None = None,
    analyte_hint: str | None = None,
    markers: list[Marker] | None = None,
    config: RunnableConfig | None = None,
    graph: Any = None,
) -> Iterator[dict[str, Any]]:
    """Stream LangGraph node updates for a standalone educational question."""
    compiled = graph or build_graph()
    init_state: PipelineState = {
        "mode": "question",
        "pdf_ref": None,
        "question": question,
        "analyte_hint": analyte_hint,
        "age": age,
        "sex": sex,
        "markers": markers or [],
        "retry_count": 0,
        "issues": [],
        "timings": {},
    }
    yield from compiled.stream(init_state, config=config, stream_mode="updates")


def run_question(
    question: str,
    *,
    age: int | None = None,
    sex: str | None = None,
    analyte_hint: str | None = None,
    markers: list[Marker] | None = None,
    config: RunnableConfig | None = None,
    graph: Any = None,
) -> PipelineResult:
    """Run the question pipeline to completion and return PipelineResult."""
    final_result: PipelineResult | None = None
    for update in stream_question(
        question,
        age=age,
        sex=sex,
        analyte_hint=analyte_hint,
        markers=markers,
        config=config,
        graph=graph,
    ):
        for node_payload in update.values():
            if isinstance(node_payload, dict) and node_payload.get("result") is not None:
                final_result = node_payload["result"]
    if final_result is None:
        raise RuntimeError("Pipeline completed without assembling a PipelineResult")
    return final_result


def _infer_panel(markers: list[Marker]) -> str:
    cbc_set = {"hemoglobin", "hematocrit", "rbc", "wbc", "platelets", "mcv", "mch", "mchc", "rdw"}
    lipid_set = {"total_cholesterol", "ldl", "hdl", "triglycerides", "non_hdl"}
    found_cbc = any((m.canonical_name or "") in cbc_set for m in markers)
    found_lipid = any((m.canonical_name or "") in lipid_set for m in markers)
    if found_cbc and found_lipid:
        return "mixed"
    if found_lipid:
        return "lipid"
    if found_cbc:
        return "cbc"
    return "other"


def _record_run_scores(config: dict[str, Any] | None, result: PipelineResult) -> None:
    client = get_langfuse_client()
    if client is None or not config:
        return
    trace_id = None
    for cb in config.get("callbacks") or []:
        tid = getattr(cb, "last_trace_id", None)
        if tid:
            trace_id = tid
            break
    if not trace_id:
        return
    try:
        client.create_score(
            name="safety_refusal",
            value=1.0 if result.refusal else 0.0,
            trace_id=trace_id,
            data_type="BOOLEAN",
        )
        if result.markers:
            client.create_score(
                name="panel",
                value=_infer_panel(result.markers),
                trace_id=trace_id,
                data_type="CATEGORICAL",
            )
    except Exception:
        pass


def _cmd_report(args: argparse.Namespace) -> int:
    session_id = f"cli-report-{uuid.uuid4().hex[:8]}"
    tags = ["mediexplain", "rag", "env:dev", "report"]
    cfg = make_run_config(
        session_id=session_id,
        tags=tags,
        metadata={"prompt_version": f"{EXTRACT_PROMPT_VERSION},{EXPLAIN_PROMPT_VERSION}"},
        run_name="cli_report",
    )
    pdf_bytes = Path(args.pdf).read_bytes()
    res = run_report(pdf_bytes, age=args.age, sex=args.sex, question=args.question, config=cfg)
    _record_run_scores(cfg, res)
    flush_langfuse()
    print(f"session_id={session_id}")
    print(res.model_dump_json(indent=2))
    return 0


def _cmd_question(args: argparse.Namespace) -> int:
    session_id = f"cli-question-{uuid.uuid4().hex[:8]}"
    intent_pre = default_check_input(args.text)
    tags = ["mediexplain", "rag", "env:dev", "question"]
    if intent_pre.intent != "explain":
        tags.append("safety_refusal")
    cfg = make_run_config(
        session_id=session_id,
        tags=tags,
        metadata={"prompt_version": f"{INTENT_PROMPT_VERSION},{EXPLAIN_PROMPT_VERSION}"},
        run_name="cli_question",
    )
    res = run_question(args.text, analyte_hint=args.analyte, config=cfg)
    _record_run_scores(cfg, res)
    flush_langfuse()
    print(f"session_id={session_id}")
    print(res.model_dump_json(indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser with subcommands."""
    parser = argparse.ArgumentParser(description="MediExplain AI RAG retriever and pipeline CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    search_p = subparsers.add_parser("search", help="Search MedlinePlus chunks in Chroma.")
    search_p.add_argument("query", help="Search query text.")
    search_p.add_argument("--analyte", default=None, help="Canonical analyte name to filter by.")
    search_p.set_defaults(func=_cmd_search)

    report_p = subparsers.add_parser("report", help="Run the full pipeline on a PDF report.")
    report_p.add_argument("pdf", help="Path to the PDF report.")
    report_p.add_argument("--age", type=int, default=None, help="Patient age.")
    report_p.add_argument("--sex", choices=["male", "female"], default=None, help="Patient sex.")
    report_p.add_argument("--question", default=None, help="Optional accompanying question.")
    report_p.set_defaults(func=_cmd_report)

    question_p = subparsers.add_parser("question", help="Run the pipeline on a standalone question.")
    question_p.add_argument("text", help="Question text.")
    question_p.add_argument("--analyte", default=None, help="Optional canonical analyte hint.")
    question_p.set_defaults(func=_cmd_question)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
