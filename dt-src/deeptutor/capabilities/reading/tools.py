"""Tools the immersive-reading capability mounts on the chat loop.

Two families, and the split matters:

**Reading** — ``material_outline`` / ``search_material`` / ``read_material``.
These are how the model gets grounded. Because the material is stored per unit,
every one of them returns a *locator*, so a claim is traceable to "page 12" as a
by-product of how the evidence was fetched rather than as an afterthought the
model has to remember to add.

**Driving the reader** — ``reader_goto`` / ``reader_annotate``. These reach out
of the conversation and act on what the user is looking at. ``reader_goto`` is
the one that makes the mode feel alive: ask "what does chapter three argue?" and
the page turns itself.

The two are guarded differently, on purpose. A **highlight** must be real, so it
is drawn only where the quoted text actually occurs; an unverifiable quote still
moves the view, without lighting anything up. A **saved annotation** is stronger
still — it persists and is written into the exported PDF — so it is refused
outright unless the quote checks out. The asymmetry matters in practice: a user
reading an English paper in Chinese gets translated "quotes" that can never match
verbatim, and refusing to move for those made the reader look broken.

The material id is never a parameter: the capability injects ``_material_id``
server-side via ``augment_kwargs``, so the model cannot read a document the user
has not opened, and cannot get the id wrong. Each call builds its own store,
matching the REST router, so concurrent turns never share mutable state.

UI side-effects travel on ``ToolResult.metadata`` under ``reader_action``, which
the pipeline already forwards to the client as part of the ``tool_result``
event — no new stream channel, no change to the chat engine.
"""

from __future__ import annotations

import asyncio
from typing import Any

from deeptutor.capabilities.reading._tool_base import (
    BINDING_KWARG,
    MATERIAL_KWARG,
    WORKSPACE_KWARG,
    _guard,
    _ReadingToolBase,
)
from deeptutor.capabilities.reading.figure_view import ViewFigureTool
from deeptutor.capabilities.reading.media_notes import render_media_note as _media_note
from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolParameter, ToolResult


# Mounted together whenever a reading material is open on the turn. Kept here so
# the mount policy and the registration list cannot drift apart.
def _selected_scope_refusal(kwargs: dict[str, Any]) -> ToolResult | None:
    """Refuse to read the open book under "已选资料" when it is only inherited.

    The reader's tools read the *material*, so the knowledge-base guard in
    ``RAGTool`` never sees them: a learner who picked "selected" and has
    mounted nothing by hand would still get the whole book read out of the
    open tab. The scope means hand-picked resources, so the inherited book
    stands down here too — navigation (``reader_goto``) stays available.
    """
    scope = str(kwargs.get("_turn_scope_kind") or "").strip().lower()
    inherited = kwargs.get("_inherited_knowledge_base") or {}
    explicit = {str(kb) for kb in (kwargs.get("_explicit_knowledge_bases") or [])}
    name = str(inherited.get("name") or "") if isinstance(inherited, dict) else ""
    if scope != "selected" or not name or name in explicit:
        return None
    source_label = (
        "当前打开的教材"
        if str(inherited.get("source") or "") == "reading_material"
        else "工作区默认教材"
    )
    return ToolResult(
        content=(
            f"当前范围是「已选资料」，但本轮只自动继承了《{name}》"
            f"（来源：{source_label}），学习者没有手动挂载这门资料。"
            "没有读取它。请先说明这一点，再请学习者手动挂载资料，"
            "或把检索范围改成「本书」。"
        ),
        success=False,
    )


READING_TOOL_NAMES: tuple[str, ...] = (
    "reading_list_tabs",
    "reading_switch_tab",
    "material_outline",
    "search_material",
    "read_material",
    "view_figure",
    "reader_goto",
    "reader_annotate",
)

_SEARCH_DEFAULT_LIMIT = 8
_SEARCH_MAX_LIMIT = 20


class ReadingListTabsTool(_ReadingToolBase):
    """Expose source identities without placing every source body in context."""

    name = "reading_list_tabs"

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=(
                "List the material tabs on the current reading table. Returns only "
                "identity, source type and processing status—never document bodies. "
                "Use this before comparing sources or switching to another material."
            ),
            parameters=[],
        )

    @_guard
    async def execute(self, **kwargs: Any) -> ToolResult:
        workspace_id = str(kwargs.get(WORKSPACE_KWARG) or "").strip()
        if not workspace_id:
            return self._failure("No reading workspace is open.")
        workspace = await asyncio.to_thread(self._catalog().get_workspace, workspace_id)
        if workspace is None:
            return self._failure("The reading workspace is unavailable.")
        from deeptutor.multi_user.learning_access import learning_material_allowed

        visible_tabs = [
            tab for tab in workspace.tabs if learning_material_allowed(tab.material.material_id)
        ]
        lines = [f"Reading table “{workspace.title}” has {len(visible_tabs)} material(s):"]
        tabs: list[dict[str, Any]] = []
        for tab in visible_tabs:
            material = tab.material
            active = material.material_id == workspace.active_material_id
            lines.append(
                f"- {'ACTIVE — ' if active else ''}{material.title} "
                f"[{material.source_kind.value}; {material.status.value}; id={material.material_id}]"
            )
            tabs.append(
                {
                    "material_id": material.material_id,
                    "title": material.title,
                    "source_kind": material.source_kind.value,
                    "status": material.status.value,
                    "active": active,
                }
            )
        return ToolResult(
            content="\n".join(lines),
            metadata={"workspace_id": workspace_id, "tabs": tabs},
        )


class ReadingSwitchTabTool(_ReadingToolBase):
    """Rebind this turn and the visible reader to one workspace material."""

    name = "reading_switch_tab"

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name=self.name,
            description=(
                "Switch the active reading tab before using outline/search/read tools on "
                "another workspace material. The material must come from reading_list_tabs."
            ),
            parameters=[
                ToolParameter(
                    name="material_id",
                    type="string",
                    description="The exact material id returned by reading_list_tabs.",
                )
            ],
        )

    @_guard
    async def execute(self, **kwargs: Any) -> ToolResult:
        workspace_id = str(kwargs.get(WORKSPACE_KWARG) or "").strip()
        material_id = str(kwargs.get("material_id") or "").strip()
        if not workspace_id:
            return self._failure("No reading workspace is open.")
        if not material_id:
            return self._failure("reading_switch_tab needs a material id.")
        from deeptutor.multi_user.learning_access import assert_learning_material

        assert_learning_material(material_id)
        binding = kwargs.get(BINDING_KWARG)
        if isinstance(binding, dict) and binding.get("video_task") and binding["material_id"] != material_id:
            return self._failure("This video task is bound to the video that the learner selected.")
        workspace = await asyncio.to_thread(
            self._catalog().set_active_material, workspace_id, material_id
        )
        binding = kwargs.get(BINDING_KWARG)
        if isinstance(binding, dict):
            binding["material_id"] = material_id
        material = next(
            tab.material for tab in workspace.tabs if tab.material.material_id == material_id
        )
        return ToolResult(
            content=f"Switched the reading tools to “{material.title}”.",
            metadata={
                "workspace_id": workspace_id,
                "material_id": material_id,
                "reader_action": "switch_tab",
            },
        )


class MaterialOutlineTool(_ReadingToolBase):
    """The map of the open document — always cheaper than reading to find out."""

    name = "material_outline"

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="material_outline",
            description=(
                "Show the structure of the document the user is reading: its "
                "size and an outline with the locator (page / chapter / slide / "
                "section number) of each heading. Call this FIRST when you need "
                "to find where something is discussed — it is far cheaper than "
                "reading units one by one to look for it."
            ),
            parameters=[],
        )

    @_guard
    async def execute(self, **kwargs: Any) -> ToolResult:
        from deeptutor.reading import render_outline

        material_id = self._material_id(kwargs)
        store = self._store()
        text = await asyncio.to_thread(render_outline, store, material_id)
        return ToolResult(content=text, metadata={"material_id": material_id})


class SearchMaterialTool(_ReadingToolBase):
    """Locator-addressed search — the retrieval substitute for this mode."""

    name = "search_material"

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="search_material",
            description=(
                "Search the full text of the document the user is reading. "
                "Returns matching locators (page / chapter / slide / section "
                "numbers) with a snippet from each. Use this to find where a "
                "term, name, formula or phrase appears, then read those "
                "locators with read_material."
            ),
            parameters=[
                ToolParameter(
                    name="query",
                    type="string",
                    description=(
                        "Words or a phrase to look for. A verbatim phrase from "
                        "the document matches most precisely."
                    ),
                ),
                ToolParameter(
                    name="limit",
                    type="integer",
                    description=f"Maximum matches to return (default {_SEARCH_DEFAULT_LIMIT}).",
                    required=False,
                ),
            ],
        )

    @_guard
    async def execute(self, **kwargs: Any) -> ToolResult:
        from deeptutor.reading import search_material
        from deeptutor.reading.scanned_page_bridge import bridge_scanned_reading_pages

        refusal = _selected_scope_refusal(kwargs)
        if refusal is not None:
            return refusal

        material_id = self._material_id(kwargs)
        query = str(kwargs.get("query") or "").strip()
        if not query:
            return self._failure("search_material needs a non-empty query.")
        limit = _clamp_int(kwargs.get("limit"), _SEARCH_DEFAULT_LIMIT, 1, _SEARCH_MAX_LIMIT)
        language = str(kwargs.get("_turn_language") or kwargs.get("language") or "en")

        binding = kwargs.get(BINDING_KWARG)
        stop_state = binding if isinstance(binding, dict) else getattr(self, "_fallback_stop_loss", None)
        if stop_state is None:
            stop_state = {}
            self._fallback_stop_loss = stop_state

        store = self._store()
        manifest = await asyncio.to_thread(store.manifest, material_id)
        result = await asyncio.to_thread(search_material, store, material_id, query, limit=limit)

        unit = manifest.unit
        if result.is_empty:
            is_scanned_pdf = (
                manifest.render_mode == "pdf"
                and (
                    bool(manifest.scan_empty_pages or manifest.garbled_text_pages)
                    or manifest.extractor.endswith("scan_pending")
                )
            )
            if is_scanned_pdf:
                probe_loc = (manifest.scan_empty_pages or manifest.garbled_text_pages or (1,))[0]
                bridge = await bridge_scanned_reading_pages(
                    store,
                    material_id,
                    [probe_loc],
                    language=language,
                    binding_state=stop_state,
                    allow_vlm=False,  # a search miss never authorizes paid OCR
                )
                if bridge.recovered_pages:
                    manifest = await asyncio.to_thread(store.manifest, material_id)
                    result = await asyncio.to_thread(
                        search_material, store, material_id, query, limit=limit
                    )
                elif bridge.scanned_pdf_no_text_layer:
                    return ToolResult(
                        content=bridge.message,
                        metadata={
                            "material_id": material_id,
                            "material_revision": manifest.revision,
                            "hits": [],
                            "render_mode": manifest.render_mode,
                            "unit_count": manifest.unit_count,
                            "locators": [probe_loc],
                            "scanned_pdf_no_text_layer": True,
                            "no_further_page_reads": bridge.no_further_page_reads,
                            "stop_loss_triggered": bridge.stop_loss_triggered,
                            "page_failures": bridge.page_failures,
                        },
                    )
            if result.is_empty:
                return ToolResult(
                    content=(
                        f'No matching passage for "{query}" in the checked material. '
                        "If this is the requested claim, report the evidence gap briefly."
                    ),
                    metadata={
                        "material_id": material_id,
                        "material_revision": manifest.revision,
                        "hits": [],
                        "render_mode": manifest.render_mode,
                        "unit_count": manifest.unit_count,
                        # A lexical miss says nothing about the readability
                        # of a page the learner identified explicitly.
                        "no_further_page_reads": False,
                    },
                )

        lines = [
            f'{len(result.hits)} match(es) for "{query}"'
            f"{' (loose term match — verify before citing)' if result.mode == 'terms' else ''}:"
        ]
        refs = {
            row.locator: row
            for row in (
                await asyncio.to_thread(store.unit_references, material_id)
                if manifest.render_mode in {"video", "audio"}
                else []
            )
        }
        for hit in result.hits:
            timestamp = refs.get(hit.locator)
            timed_label = f" [{timestamp.title}]" if timestamp and timestamp.title else ""
            lines.append(f"- {unit} {hit.locator}{timed_label}: {hit.snippet}")
        if result.truncated:
            lines.append("… more matches exist; narrow the query or raise the limit.")
        # Next-step guidance sits in the tool output, not only in the system
        # prompt: it reaches the model at the moment it is holding the result,
        # which is when it decides whether to quote a snippet directly. These
        # snippets are windowed and may cut mid-sentence, so quoting one
        # verbatim produces a citation that does not match the document.
        lines.append(
            f"→ These are windowed snippets, not the source. Read the {unit}(s) "
            "with read_material before quoting. Use its locator in the answer."
        )

        return ToolResult(
            content="\n".join(lines),
            sources=[
                {
                    "type": "reading",
                    "material_id": material_id,
                    "material_revision": manifest.revision,
                    "title": manifest.filename,
                    "page": hit.locator,
                    "content": hit.snippet,
                }
                for hit in result.hits
            ],
            metadata={
                "material_id": material_id,
                "material_revision": manifest.revision,
                "mode": result.mode,
                "hits": [hit.to_dict() for hit in result.hits],
            },
        )


class ReadMaterialTool(_ReadingToolBase):
    """Verbatim text of specific units — the grounding primitive."""

    name = "read_material"

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="read_material",
            description=(
                "Read the exact text of specific parts of the document the user "
                "is reading, addressed by locator (page / chapter / slide / "
                "section number). Accepts a single number ('12'), a range "
                "('12-14') or a list ('3,12,17'). Every claim you make about "
                "the document should come from text you read here, and should "
                "cite the locator it came from. For audio/video summaries, use "
                "locators='all' to read the bounded transcript with timestamps in "
                "one call. If truncated, state actual coverage and read the remainder."
            ),
            parameters=[
                ToolParameter(
                    name="locators",
                    type="string",
                    description=(
                        "Which parts to read: '12', '12-14', or '3,12,17'. "
                        "Locators are 1-indexed and match what the reader shows. "
                        "For audio/video only, 'all' reads the bounded transcript."
                    ),
                ),
            ],
        )

    @_guard
    async def execute(self, **kwargs: Any) -> ToolResult:
        from deeptutor.reading import render_units, unit_timestamps
        from deeptutor.reading.scanned_page_bridge import bridge_scanned_reading_pages

        refusal = _selected_scope_refusal(kwargs)
        if refusal is not None:
            return refusal

        material_id = self._material_id(kwargs)
        spec = kwargs.get("locators")
        if spec is None or (isinstance(spec, str) and not spec.strip()):
            return self._failure("read_material needs a locator, e.g. '12' or '12-14'.")
        language = str(kwargs.get("_turn_language") or kwargs.get("language") or "en")

        store = self._store()
        binding = kwargs.get(BINDING_KWARG)
        stop_state = binding if isinstance(binding, dict) else getattr(self, "_fallback_stop_loss", None)
        if stop_state is None:
            stop_state = {}
            self._fallback_stop_loss = stop_state

        expected = binding.get("video_revision") if isinstance(binding, dict) else None

        def read_snapshot():
            from deeptutor.reading.video_study import check_revision

            manifest = store.manifest(material_id)
            check_revision(manifest, expected)
            rendered = render_units(store, material_id, spec, identify_scans=True)
            stamps = unit_timestamps(store, manifest)
            check_revision(store.manifest(material_id), manifest.revision)
            return manifest, rendered, stamps, list(rendered.ocr_candidates)

        manifest, rendered, stamps, empty_locs = await asyncio.to_thread(read_snapshot)
        page_failures = {}
        bridge_engine = ""
        if empty_locs:
            bridge = await bridge_scanned_reading_pages(
                store,
                material_id,
                empty_locs,
                language=language,
                binding_state=stop_state,
            )
            page_failures = bridge.page_failures
            if bridge.recovered_pages or bridge.candidates:
                bridge_engine = bridge.engine
                manifest, rendered, stamps, empty_locs = await asyncio.to_thread(read_snapshot)
            elif rendered.is_empty or len(empty_locs) == len(rendered.locators):
                return ToolResult(
                    content=bridge.message
                    or (
                        f"Those {manifest.unit}s contain no extractable text "
                        "(they may be images or scans)."
                    ),
                    metadata={
                        "material_id": material_id,
                        "material_revision": manifest.revision,
                        "locators": list(rendered.locators),
                        "unit_count": manifest.unit_count,
                        "render_mode": manifest.render_mode,
                        "scanned_pdf_no_text_layer": True,
                        "no_further_page_reads": bridge.no_further_page_reads,
                        "stop_loss_triggered": bridge.stop_loss_triggered,
                        "stop_loss_short_circuit": bridge.stop_loss_short_circuit,
                        "page_failures": bridge.page_failures,
                    },
                )
        timing = ""
        if stamps and spec != "all":
            timing = "\n\nTimestamp map:\n" + "\n".join(
                f"- {manifest.unit} {locator}: [{stamps[locator]}]"
                for locator in rendered.locators
                if locator in stamps
            )
        media_note = await asyncio.to_thread(
            _media_note, store, material_id, manifest.unit, rendered.locators
        )
        followup = (
            "\n\nCite the verified passage in "
            + (
                "prose with the exact [MM:SS] or [H:MM:SS] timestamp above."
                if stamps
                else "prose as [p.N]."
            )
        )
        video_metadata = {}
        if stamps:
            from deeptutor.reading.video_citations import source_path
            from deeptutor.services.workspace.context import current_workspace_id

            path = source_path(kwargs.get(WORKSPACE_KWARG), kwargs.get("_video_session_id"),
                               material_id, manifest.revision, current_workspace_id())
            # Rounded clock labels shared by multiple cues cannot identify one passage.
            from collections import Counter

            clock_counts = Counter(stamps.values())
            times = {}
            for locator in rendered.locators:
                stamp = stamps.get(locator, "")
                if stamp and clock_counts[stamp] == 1 and all(part.isdigit() for part in stamp.split(":")):
                    seconds = 0
                    for part in stamp.split(":"):
                        seconds = seconds * 60 + int(part)
                    times[str(seconds)] = locator
            if path:
                video_metadata = {
                    "video_path": path, "video_times": times, "video_total_segments": manifest.unit_count,
                    "partial_locator": rendered.partial_locator,
                }
                binding = kwargs.get(BINDING_KWARG)
                if isinstance(binding, dict):
                    previous = binding.get("video_evidence", {})
                    known = previous.get("times", {}) if previous.get("path") == path else {}
                    binding["video_evidence"] = {
                        "path": path, "times": {**known, **times},
                        "material_id": material_id, "revision": manifest.revision,
                    }
            followup = "\n\nCite transcript passages with their exact [MM:SS] or [H:MM:SS] times. The learner can open each citation."
        from deeptutor.reading.epistemic_guard import wrap_untrusted_document

        # Guard against multi-call read_material context overflow on large code/textbooks
        # (e.g. 6 sequential page reads on a 368-page algorithm book accumulating >100k tokens).
        _READ_TURN_CHAR_BUDGET = 28_000
        _READ_SINGLE_CALL_CAP = 12_000
        used_chars = int(stop_state.get("_read_material_chars_used") or 0)
        remaining_chars = max(2_400, _READ_TURN_CHAR_BUDGET - used_chars)
        effective_cap = min(_READ_SINGLE_CALL_CAP, remaining_chars)
        body_text = rendered.text
        budget_truncated = False
        if len(body_text) > effective_cap:
            body_text = body_text[:effective_cap].rstrip()
            budget_truncated = True
        stop_state["_read_material_chars_used"] = used_chars + len(body_text)

        isolated_body = wrap_untrusted_document(
            body_text,
            source=manifest.filename,
            page=str(spec),
        )
        if budget_truncated:
            isolated_body += (
                "\n\n（已达本轮教材读取篇幅上限，请直接基于已读取的原文作答，避免继续批量翻页。）"
                if language.lower().startswith("zh")
                else "\n\n(Per-turn reading context budget reached; synthesize from the verified excerpts already loaded rather than reading additional pages.)"
            )
        if page_failures:
            failed = ", ".join(str(loc) for loc in sorted(page_failures))
            isolated_body += (
                f"\n\n以下页的识别结果未写入，请核对原页：{failed}。"
                if language.lower().startswith("zh")
                else f"\n\nOCR was not applied to pages {failed}. Verify against the original."
            )
        return ToolResult(
            content=isolated_body + timing + media_note + followup,
            sources=[
                {
                    "type": "reading",
                    "material_id": material_id,
                    "material_revision": manifest.revision,
                    "title": manifest.filename,
                    "page": locator,
                }
                for locator in rendered.locators
                if locator not in empty_locs
            ],
            metadata={
                "material_id": material_id,
                "material_revision": manifest.revision,
                "locators": list(rendered.locators),
                "unit_count": manifest.unit_count,
                "render_mode": manifest.render_mode,
                "truncated": rendered.truncated,
                **({"ocr_bridge_engine": bridge_engine} if bridge_engine else {}),
                **({"page_failures": page_failures} if page_failures else {}),
                **video_metadata,
            },
        )


class ReaderGotoTool(_ReadingToolBase):
    """Move the user's viewport — refused unless the quote checks out."""

    name = "reader_goto"

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="reader_goto",
            description=(
                "Scroll the user's reader to a specific locator and highlight "
                "a passage when the user asks to jump to or highlight it. "
                "For an explanation or a citation, keep the reader's position. "
                "To highlight text, pass the exact quote you are referring "
                "to — if it does not appear in the document the jump is "
                "refused, so quote verbatim rather than paraphrasing."
            ),
            parameters=[
                ToolParameter(
                    name="locator",
                    type="integer",
                    description="The page / chapter / slide / section number to show.",
                ),
                ToolParameter(
                    name="quote",
                    type="string",
                    description=(
                        "Verbatim text from that locator to highlight. Keep it "
                        "short (one sentence or phrase) and copy it exactly."
                    ),
                    required=False,
                ),
            ],
        )

    @_guard
    async def execute(self, **kwargs: Any) -> ToolResult:
        from deeptutor.reading import unit_timestamps, verify_quote

        material_id = self._material_id(kwargs)
        store = self._store()
        manifest = await asyncio.to_thread(store.manifest, material_id)
        # Timed media is cited by clock time, so say where the reader landed in
        # the same units the answer has to use.
        stamps = await asyncio.to_thread(unit_timestamps, store, manifest)

        locator = _as_locator(kwargs.get("locator"))
        if not 1 <= locator <= manifest.unit_count:
            return self._failure(
                f"reader_goto needs a locator between 1 and {manifest.unit_count}."
            )
        quote = str(kwargs.get("quote") or "").strip()

        if not quote:
            # No claim to verify: a bare navigation request is honoured.
            return _goto_result(material_id, locator, quote="", manifest=manifest, stamps=stamps)

        check = await asyncio.to_thread(verify_quote, store, material_id, locator, quote)
        if not check.verified:
            # Move anyway, without a highlight.
            #
            # The locator came from text the model just read; the quote is only
            # what the highlight needs. Refusing the whole jump made the reader
            # sit still for the most ordinary case there is — answering in one
            # language about a document written in another, where the "quote" is
            # the model's own translation and can never match verbatim. Landing
            # on the right page with no highlight is far more useful than not
            # moving at all, and it never paints a highlight over the wrong words.
            return _goto_result(
                material_id,
                locator,
                quote="",
                manifest=manifest,
                stamps=stamps,
                unverified_quote=quote,
            )
        target = check.found_locator or locator
        return _goto_result(
            material_id,
            target,
            quote=quote,
            manifest=manifest,
            stamps=stamps,
            corrected_from=locator if target != locator else None,
        )


class ReaderAnnotateTool(_ReadingToolBase):
    """Leave a durable mark on the document, exportable with the user's own."""

    name = "reader_annotate"

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="reader_annotate",
            description=(
                "Mark a passage in the user's document with an optional note. "
                "The mark persists, appears in the reader's annotation list, "
                "and is included when the user exports their annotated file. "
                "Use it when the user asks you to highlight, mark up or "
                "annotate something — not for ordinary explanation."
            ),
            parameters=[
                ToolParameter(
                    name="locator",
                    type="integer",
                    description="The page / chapter / slide / section number to mark.",
                ),
                ToolParameter(
                    name="quote",
                    type="string",
                    description="Verbatim text from that locator to mark. Must appear there.",
                ),
                ToolParameter(
                    name="note",
                    type="string",
                    description="Optional note to attach to the mark.",
                    required=False,
                ),
                ToolParameter(
                    name="color",
                    type="string",
                    description="Highlight colour.",
                    required=False,
                    enum=["yellow", "green", "blue", "pink", "purple"],
                ),
            ],
        )

    @_guard
    async def execute(self, **kwargs: Any) -> ToolResult:
        from deeptutor.reading import ANNOTATION_COLORS, Annotation, verify_quote

        material_id = self._material_id(kwargs)
        store = self._store()
        manifest = await asyncio.to_thread(store.manifest, material_id)

        locator = _as_locator(kwargs.get("locator"))
        if not 1 <= locator <= manifest.unit_count:
            return self._failure(
                f"reader_annotate needs a locator between 1 and {manifest.unit_count}."
            )
        quote = str(kwargs.get("quote") or "").strip()
        if not quote:
            return self._failure("reader_annotate needs the verbatim quote to mark.")

        check = await asyncio.to_thread(verify_quote, store, material_id, locator, quote)
        if not check.verified:
            return self._failure(
                "That quote does not appear in this document, so nothing was marked. "
                "Read the passage first and copy it exactly."
            )
        target = check.found_locator or locator

        colour = str(kwargs.get("color") or "").strip().lower()
        annotation = Annotation(
            annotation_id="",
            locator=target,
            kind="highlight",
            color=colour if colour in ANNOTATION_COLORS else "yellow",
            quote=quote,
            note=str(kwargs.get("note") or "").strip(),
            author="assistant",
        )
        saved = await asyncio.to_thread(store.save_annotation, material_id, annotation)

        return ToolResult(
            content=(
                f"Marked {manifest.unit} {target}: “{_ellipsis(quote, 80)}”"
                f"{f' — {saved.note}' if saved.note else ''}"
            ),
            metadata={
                "material_id": material_id,
                "reader_action": "annotate",
                "annotation": saved.to_dict(),
                # Marking is also a reason to look: carry the jump so the client
                # can reveal the mark it just made without a second tool call.
                "locator": target,
                "quote": quote,
            },
        )


def _goto_result(
    material_id: str,
    locator: int,
    *,
    quote: str,
    manifest: Any,
    stamps: dict[int, str] | None = None,
    corrected_from: int | None = None,
    unverified_quote: str = "",
) -> ToolResult:
    stamp = (stamps or {}).get(locator, "")
    where = f"{manifest.unit} {locator}" + (f" [{stamp}]" if stamp else "")
    note = ""
    if corrected_from is not None:
        note = (
            f" (that passage is on {manifest.unit} {locator}, "
            f"not {manifest.unit} {corrected_from} — cite {locator})"
        )
    elif unverified_quote:
        # Say why nothing lit up, so the model can supply source-language text
        # next time instead of repeating a translation or a paraphrase.
        note = (
            " — but nothing was highlighted: that wording does not appear "
            "verbatim in the document. To highlight a passage, pass the text "
            "exactly as the document writes it, in its own language"
        )
    return ToolResult(
        content=f"Reader moved to {where}{note}.",
        metadata={
            "material_id": material_id,
            "material_revision": manifest.revision,
            "reader_action": "goto",
            "locator": locator,
            "quote": quote,
            "corrected_from": corrected_from,
        },
    )


def _clamp_int(value: Any, default: int, low: int, high: int) -> int:
    """Clamp a *bounded preference* (a result limit) into range."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, parsed))


def _as_locator(value: Any) -> int:
    """Parse a locator without clamping it.

    Deliberately not clamped: silently turning "page 900" into the last page
    would have the model cite text the user never asked about, and it would
    contradict ``parse_locators``, which drops out-of-range values. An invalid
    locator becomes 0 and the caller reports the real range.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _ellipsis(text: str, limit: int) -> str:
    flat = " ".join((text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


READING_TOOL_TYPES: tuple[type[BaseTool], ...] = (
    ReadingListTabsTool,
    ReadingSwitchTabTool,
    MaterialOutlineTool,
    SearchMaterialTool,
    ReadMaterialTool,
    ViewFigureTool,
    ReaderGotoTool,
    ReaderAnnotateTool,
)


__all__ = [
    "MATERIAL_KWARG",
    "BINDING_KWARG",
    "READING_TOOL_NAMES",
    "READING_TOOL_TYPES",
    "MaterialOutlineTool",
    "ReadingListTabsTool",
    "ReadingSwitchTabTool",
    "ReadMaterialTool",
    "ViewFigureTool",
    "ReaderAnnotateTool",
    "ReaderGotoTool",
    "SearchMaterialTool",
    "WORKSPACE_KWARG",
]
