"""Background Exam PDF parse worker with ResourceGuard 4-state, checkpoint resume, and <1s cancel."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
import json
import logging
from pathlib import Path
import threading
import time
from typing import Any

from deeptutor.runtime.memory_reclaim import release_unused_memory
from deeptutor.runtime.resource_guard import (
    CRITICAL,
    NORMAL,
    PRESSURE,
    SUSPENDED,
    get_resource_guard,
)

from .kc_mapper import map_question_to_kc
from .models import SegmentedQuestion
from .pdf_segmenter import PdfExamSegmenter, flush_open_question_state
from .store import ExamHeatmapStore

logger = logging.getLogger(__name__)

MAX_CONCURRENT_JOBS = 1
PER_PAGE_TIMEOUT_SECONDS = 15.0
NORMAL_BATCH_PAGES = 4


class ExamParseWorker:
    """Single-concurrency exam paper set parser with memory hysteresis & cooperative cancellation."""

    def __init__(
        self,
        *,
        per_page_timeout_s: float = PER_PAGE_TIMEOUT_SECONDS,
    ) -> None:
        self.per_page_timeout_s = min(15.0, max(0.05, float(per_page_timeout_s)))
        self._lock = threading.RLock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._active_threads: dict[str, threading.Thread] = {}

    def _get_cancel_event(self, job_id: str) -> threading.Event:
        with self._lock:
            ev = self._cancel_events.get(job_id)
            if ev is None:
                ev = threading.Event()
                self._cancel_events[job_id] = ev
            return ev

    def cancel_job(
        self, job_id: str, *, store: ExamHeatmapStore | None = None
    ) -> dict[str, Any] | None:
        """Signal cooperative cancellation (<1s response) and update job state if not running."""
        st = store or ExamHeatmapStore()
        job = st.get_job(job_id, scoped=True)
        if job is None:
            return None
        ev = self._get_cancel_event(job_id)
        ev.set()
        if job["status"] in {"queued", "paused_memory", "paused_user"}:
            st.update_job(job_id, status="cancelled")
            for m in st.get_set_members(job["set_id"]):
                if m["parse_status"] in {"pending", "running", "paused_memory"}:
                    st.update_member_status(job["set_id"], m["material_id"], "cancelled")
        return st.get_job(job_id, scoped=True)

    def _run_page_with_timeout(
        self,
        segmenter: PdfExamSegmenter,
        pdf_page: Any,
        *,
        page_1based: int,
        material_id: str | None,
        manifest: Any | None,
        state: dict[str, Any],
    ):
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="exam_page")
        try:
            fut = pool.submit(
                segmenter.process_page,
                pdf_page,
                page_1based=page_1based,
                material_id=material_id,
                manifest=manifest,
                state=state,
            )
            return fut.result(timeout=self.per_page_timeout_s)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _persist_questions(
        self,
        store: ExamHeatmapStore,
        *,
        set_row: dict[str, Any],
        member: dict[str, Any],
        filename: str,
        questions: list[SegmentedQuestion],
        allow_llm_disambig: bool,
        cancel_ev: threading.Event,
    ) -> int:
        if not questions:
            return 0
        # Legacy annual evidence requires a known year. An undated paper
        # still belongs to the set and can be reviewed in its course.
        if member.get("exam_year") is None:
            return 0
        exam_year = int(member["exam_year"])
        records: list[dict[str, Any]] = []
        for q in questions:
            if cancel_ev.is_set():
                break
            mapped = map_question_to_kc(
                q.text,
                scope_kind=set_row["target_scope_kind"],
                scope_id=set_row["target_scope_id"],
                allow_llm_disambig=allow_llm_disambig,
            )
            records.append(
                {
                    "source_doc_id": member["material_id"],
                    "filename": filename,
                    "exam_year": exam_year,
                    "question_no": q.question_no,
                    "question_type": q.question_type,
                    "page_1based": q.page_1based,
                    "continuation_pages": q.continuation_pages,
                    "bbox_norm": q.bbox_norm,
                    "quote_snippet": q.quote_snippet,
                    "points": q.points,
                    "points_source": q.points_source,
                    "mapped_kc_id": mapped["mapped_kc_id"],
                    "secondary_kc_ids": mapped["secondary_kc_ids"],
                    "mapping_confidence": mapped["mapping_confidence"],
                    "confidence_tier": mapped["confidence_tier"],
                    "mapping_source": mapped["mapping_source"],
                }
            )
        if not records:
            return 0
        return store.upsert_parsed_evidence(set_row["set_id"], records)

    def run_job_sync(
        self,
        job_id: str,
        *,
        store: ExamHeatmapStore | None = None,
        reading_store: Any | None = None,
        material_ids: list[str] | None = None,
        allow_llm_disambig: bool = True,
        use_offline_ocr_if_available: bool = True,
        force_reparse: bool = False,
        pdf_path_override: dict[str, Path] | None = None,
        guard: Any | None = None,
    ) -> dict[str, Any]:
        """Execute (or resume) a parse job synchronously with ResourceGuard & checkpoints."""
        from deeptutor.services.pdf_backend import open_pdf

        st = store or ExamHeatmapStore()
        job = st.get_job(job_id, scoped=False)
        if job is None:
            raise KeyError(f"Unknown parse job: {job_id!r}")
        set_row = st.get_set(job["set_id"], scoped=False)
        if set_row is None:
            raise KeyError(f"Unknown exam set: {job['set_id']!r}")

        cancel_ev = self._get_cancel_event(job_id)
        res_guard = guard or get_resource_guard()

        if reading_store is None and pdf_path_override is None:
            from deeptutor.reading.store import ReadingStore

            reading_store = ReadingStore()

        members = st.get_set_members(set_row["set_id"])
        if material_ids:
            wanted = {str(m).strip() for m in material_ids if str(m).strip()}
            members = [m for m in members if m["material_id"] in wanted]

        if force_reparse:
            for m in members:
                st.clear_unverified_evidence(set_row["set_id"], material_id=m["material_id"])

        # Precompute total pages across selected members
        member_sources: list[tuple[dict[str, Any], Path | None, Any | None, int]] = []
        total_pages = 0
        for m in members:
            mid = str(m["material_id"])
            manifest = None
            raw_path: Path | None = (pdf_path_override or {}).get(mid)
            if raw_path is None and reading_store is not None:
                try:
                    manifest = reading_store.manifest(mid)
                    raw_path = reading_store.render_path(mid)
                except Exception:
                    raw_path = None
            n_pages = 0
            if raw_path is not None and raw_path.is_file():
                try:
                    with open_pdf(raw_path) as doc:
                        n_pages = len(doc)
                except Exception:
                    n_pages = 0
            total_pages += n_pages
            member_sources.append((m, raw_path, manifest, n_pages))

        existing_cps = st.get_page_checkpoints(job_id)
        done_by_mat: dict[str, dict[int, dict[str, Any]]] = {}
        for cp in existing_cps:
            done_by_mat.setdefault(str(cp["material_id"]), {})[int(cp["page_1based"])] = cp

        processed_pages = sum(len(v) for v in done_by_mat.values())
        ocr_needed_pages = sum(
            1
            for mat_cps in done_by_mat.values()
            for cp in mat_cps.values()
            if cp["page_status"] == "needs_ocr"
        )
        extracted_questions = int(job.get("extracted_questions") or 0)
        started_at = job.get("started_at") or time.time()

        st.update_job(
            job_id,
            status="running",
            total_pages=total_pages,
            processed_pages=processed_pages,
            ocr_needed_pages=ocr_needed_pages,
            started_at=started_at,
            last_error=None,
        )

        segmenter = PdfExamSegmenter(
            reading_store=reading_store,
            use_offline_ocr_if_available=use_offline_ocr_if_available,
        )

        batch_counter = 0
        try:
            for member, raw_path, manifest, n_pages in member_sources:
                mid = str(member["material_id"])
                filename = (
                    str(
                        getattr(manifest, "filename", "")
                        or member.get("paper_label")
                        or raw_path.name
                    )
                    if raw_path is not None
                    else str(member.get("paper_label") or mid)
                )
                if raw_path is None or not raw_path.is_file() or n_pages <= 0:
                    st.update_member_status(set_row["set_id"], mid, "failed")
                    continue

                mat_cps = done_by_mat.get(mid, {})
                start_page = 1
                state: dict[str, Any] = {}
                if mat_cps:
                    last_p = max(mat_cps.keys())
                    start_page = last_p + 1
                    raw_oq = mat_cps[last_p].get("open_question_json")
                    if raw_oq:
                        try:
                            parsed_state = json.loads(raw_oq)
                            if isinstance(parsed_state, dict):
                                if "state" in parsed_state and isinstance(
                                    parsed_state["state"], dict
                                ):
                                    state = parsed_state["state"]
                                elif "question_no" in parsed_state:
                                    state = {"open_question": parsed_state}
                        except Exception:
                            state = {}

                if start_page > n_pages:
                    continue

                st.update_member_status(set_row["set_id"], mid, "running")
                member_had_ocr = any(cp["page_status"] == "needs_ocr" for cp in mat_cps.values())

                with open_pdf(raw_path) as doc:
                    for page_1based in range(start_page, n_pages + 1):
                        if cancel_ev.is_set():
                            st.update_member_status(set_row["set_id"], mid, "cancelled")
                            st.update_job(
                                job_id,
                                status="cancelled",
                                processed_pages=processed_pages,
                                ocr_needed_pages=ocr_needed_pages,
                                extracted_questions=extracted_questions,
                            )
                            return st.get_job(job_id)  # type: ignore[return-value]

                        guard_level = str(getattr(res_guard, "level", NORMAL) or NORMAL)
                        if guard_level in {CRITICAL, SUSPENDED}:
                            st.update_member_status(set_row["set_id"], mid, "paused_memory")
                            st.update_job(
                                job_id,
                                status="paused_memory",
                                processed_pages=processed_pages,
                                ocr_needed_pages=ocr_needed_pages,
                                extracted_questions=extracted_questions,
                            )
                            return st.get_job(job_id)  # type: ignore[return-value]

                        if guard_level == PRESSURE:
                            release_unused_memory()
                            batch_counter = 0

                        page = doc[page_1based - 1]
                        try:
                            outcome, flushed = self._run_page_with_timeout(
                                segmenter,
                                page,
                                page_1based=page_1based,
                                material_id=mid,
                                manifest=manifest,
                                state=state,
                            )
                        except FutureTimeoutError:
                            st.save_page_checkpoint(
                                job_id=job_id,
                                material_id=mid,
                                page_1based=page_1based,
                                page_status="failed",
                                open_question_json=json.dumps(
                                    {
                                        "state": state,
                                        "error": f"page_timeout_{self.per_page_timeout_s}s",
                                    },
                                    ensure_ascii=False,
                                ),
                            )
                            processed_pages += 1
                            st.update_job(
                                job_id,
                                processed_pages=processed_pages,
                                last_error=f"Page {page_1based} timed out after {self.per_page_timeout_s}s",
                            )
                            continue

                        if outcome.page_status == "needs_ocr":
                            ocr_needed_pages += 1
                            member_had_ocr = True

                        if flushed and not cancel_ev.is_set():
                            saved_n = self._persist_questions(
                                st,
                                set_row=set_row,
                                member=member,
                                filename=filename,
                                questions=flushed,
                                allow_llm_disambig=allow_llm_disambig,
                                cancel_ev=cancel_ev,
                            )
                            extracted_questions += saved_n

                        cp_payload = {
                            "state": state,
                            **({"ocr_reason": outcome.ocr_reason} if outcome.ocr_reason else {}),
                        }
                        st.save_page_checkpoint(
                            job_id=job_id,
                            material_id=mid,
                            page_1based=page_1based,
                            page_status=outcome.page_status,
                            open_question_json=json.dumps(cp_payload, ensure_ascii=False),
                        )
                        processed_pages += 1
                        st.update_job(
                            job_id,
                            processed_pages=processed_pages,
                            ocr_needed_pages=ocr_needed_pages,
                            extracted_questions=extracted_questions,
                        )

                        batch_counter += 1
                        if guard_level == NORMAL and batch_counter >= NORMAL_BATCH_PAGES:
                            batch_counter = 0
                            time.sleep(0)

                if cancel_ev.is_set():
                    st.update_member_status(set_row["set_id"], mid, "cancelled")
                    st.update_job(job_id, status="cancelled")
                    return st.get_job(job_id)  # type: ignore[return-value]

                last_q = flush_open_question_state(state)
                if last_q is not None:
                    extracted_questions += self._persist_questions(
                        st,
                        set_row=set_row,
                        member=member,
                        filename=filename,
                        questions=[last_q],
                        allow_llm_disambig=allow_llm_disambig,
                        cancel_ev=cancel_ev,
                    )
                st.update_member_status(
                    set_row["set_id"],
                    mid,
                    "partial_ocr" if member_had_ocr else "completed",
                )

            st.update_job(
                job_id,
                status="completed",
                processed_pages=processed_pages,
                ocr_needed_pages=ocr_needed_pages,
                extracted_questions=extracted_questions,
            )
            return st.get_job(job_id)  # type: ignore[return-value]
        except Exception as exc:
            logger.exception("Exam parse job %s failed", job_id)
            st.update_job(job_id, status="failed", last_error=str(exc)[:500])
            return st.get_job(job_id)  # type: ignore[return-value]

    def enqueue_parse_job(
        self,
        set_id: str,
        *,
        store: ExamHeatmapStore | None = None,
        material_ids: list[str] | None = None,
        allow_llm_disambig: bool = True,
        use_offline_ocr_if_available: bool = True,
        force_reparse: bool = False,
        run_async: bool = True,
    ) -> dict[str, Any]:
        st = store or ExamHeatmapStore()
        set_row = st.get_set(set_id, scoped=True)
        if set_row is None:
            raise KeyError(f"Unknown exam set: {set_id!r}")

        from deeptutor.reading.store import ReadingStore
        from deeptutor.services.pdf_backend import open_pdf

        r_store = ReadingStore()
        members = st.get_set_members(set_id)
        if material_ids:
            wanted = {str(m).strip() for m in material_ids if str(m).strip()}
            members = [m for m in members if m["material_id"] in wanted]

        total_pages = 0
        for m in members:
            try:
                raw_path = r_store.render_path(m["material_id"])
                if raw_path is not None and raw_path.is_file():
                    with open_pdf(raw_path) as doc:
                        total_pages += len(doc)
            except Exception:
                continue

        job = st.create_parse_job(set_id, total_pages=total_pages)
        job["resumed_from_checkpoint"] = False
        if not run_async:
            res = self.run_job_sync(
                job["job_id"],
                store=st,
                reading_store=r_store,
                material_ids=material_ids,
                allow_llm_disambig=allow_llm_disambig,
                use_offline_ocr_if_available=use_offline_ocr_if_available,
                force_reparse=force_reparse,
            )
            res["resumed_from_checkpoint"] = False
            return res

        t = threading.Thread(
            target=self.run_job_sync,
            args=(job["job_id"],),
            kwargs={
                "store": ExamHeatmapStore(st.db_path),
                "reading_store": r_store,
                "material_ids": material_ids,
                "allow_llm_disambig": allow_llm_disambig,
                "use_offline_ocr_if_available": use_offline_ocr_if_available,
                "force_reparse": force_reparse,
            },
            daemon=True,
            name=f"exam-parse-{job['job_id']}",
        )
        with self._lock:
            self._active_threads[job["job_id"]] = t
        t.start()
        return job

    def resume_job(
        self,
        job_id: str,
        *,
        store: ExamHeatmapStore | None = None,
        reading_store: Any | None = None,
        run_async: bool = True,
        allow_llm_disambig: bool = True,
        use_offline_ocr_if_available: bool = True,
        pdf_path_override: dict[str, Path] | None = None,
        guard: Any | None = None,
    ) -> dict[str, Any]:
        st = store or ExamHeatmapStore()
        job = st.resume_parse_job(job_id, scoped=True)
        if job is None:
            raise KeyError(f"Unknown parse job: {job_id!r}")
        if not job.get("resumed_from_checkpoint"):
            return job

        if reading_store is None and pdf_path_override is None:
            from deeptutor.reading.store import ReadingStore

            reading_store = ReadingStore()

        self._get_cancel_event(job_id).clear()

        if not run_async:
            res = self.run_job_sync(
                job_id,
                store=st,
                reading_store=reading_store,
                allow_llm_disambig=allow_llm_disambig,
                use_offline_ocr_if_available=use_offline_ocr_if_available,
                pdf_path_override=pdf_path_override,
                guard=guard,
            )
            res["resumed_from_checkpoint"] = True
            return res

        t = threading.Thread(
            target=self.run_job_sync,
            args=(job_id,),
            kwargs={
                "store": ExamHeatmapStore(st.db_path),
                "reading_store": reading_store,
                "allow_llm_disambig": allow_llm_disambig,
                "use_offline_ocr_if_available": use_offline_ocr_if_available,
                "pdf_path_override": pdf_path_override,
                "guard": guard,
            },
            daemon=True,
            name=f"exam-resume-{job_id}",
        )
        with self._lock:
            self._active_threads[job_id] = t
        t.start()
        out = st.get_job(job_id, scoped=True) or job
        out["resumed_from_checkpoint"] = True
        return out


_WORKER_SINGLETON: ExamParseWorker | None = None
_WORKER_LOCK = threading.Lock()


def get_exam_parse_worker() -> ExamParseWorker:
    global _WORKER_SINGLETON
    with _WORKER_LOCK:
        if _WORKER_SINGLETON is None:
            _WORKER_SINGLETON = ExamParseWorker()
        return _WORKER_SINGLETON
