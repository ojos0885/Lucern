"""ADR-VID-200 V2-P2 §5.3: Three-Signal Chaptering, Deterministic Mermaid DAG Compiler
and Honest 0-Token Deterministic Fallback."""

from __future__ import annotations

import asyncio
import logging
import math
import re
from typing import Any

from deeptutor.video_learning.lecture_workbench import (
    _TOPIC_SHIFT_RE,
    _extract_json_block,
    _extract_keywords,
    _mermaid_label,
    format_clock,
    normalize_segments,
    parse_subtitle_text,
)

logger = logging.getLogger(__name__)

_FILLER_PREFIX_RE = re.compile(
    r"^(?:那么|然后|接下来|下面|现在|好的|好|嗯|啊|呃|就是说|也就是说|大家看|我们来看|同学们|okay|so|now|well|let'?s\s+look\s+at)[，,、:\s]*",
    re.IGNORECASE,
)
_VALID_NODE_ID_RE = re.compile(r"^[a-zA-Z0-9_]+$")
_ALLOWED_RELATIONS = {"derives", "requires", "applies", "contrasts"}


def _clean_chapter_heading(text: str, *, max_len: int = 24) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    for _ in range(2):
        cleaned = _FILLER_PREFIX_RE.sub("", cleaned).strip()
    # Cut cleanly at the first clause delimiter rather than chopping mid-word
    clause = re.split(r"[。！？.!?;；\n]", cleaned)[0].strip()
    if len(clause) > max_len:
        # Try cutting at a comma/space before max_len
        sub = clause[:max_len]
        for sep in ("，", ",", "、", " "):
            pos = sub.rfind(sep)
            if pos >= 8:
                sub = sub[:pos]
                break
        clause = sub.rstrip("，,、:：- ")
    return clause or cleaned[:max_len]


def segment_three_signal_chapters(
    segments: list[dict[str, Any]],
    *,
    board_timestamps: list[float] | None = None,
    blackboard_notes: list[dict[str, Any]] | None = None,
    max_chapters: int = 16,
    min_chapter_seconds: int = 45,
    language: str = "zh",
) -> list[dict[str, Any]]:
    """Fuse (1) auto-board flip timestamps, (2) >=15s speech pauses, and (3) lecture transitions."""
    norm = normalize_segments(segments)
    if not norm:
        return []

    zh = (language or "zh").lower().startswith("zh")
    total_span = max(1, norm[-1]["start"] - norm[0]["start"])
    target_max_win = max(180, min(600, int(total_span / max(5, min(max_chapters, 12))) + 30))

    board_flips = sorted(
        {
            float(t)
            for t in (board_timestamps or [])
            if isinstance(t, (int, float)) and float(t) > 0
        }
    )

    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    group_start = norm[0]["start"]

    for seg in norm:
        if not current:
            current.append(seg)
            group_start = seg["start"]
            continue
        elapsed = seg["start"] - group_start
        gap = max(0, seg["start"] - current[-1]["end"])
        prev_t = current[-1]["start"]
        crossed_board = any(prev_t < bf <= seg["start"] for bf in board_flips)
        topic_shift = bool(_TOPIC_SHIFT_RE.search(seg["text"]))

        should_split = False
        if elapsed >= min_chapter_seconds:
            if crossed_board and elapsed >= max(min_chapter_seconds, 60):
                should_split = True
            elif gap >= 15:
                should_split = True
            elif topic_shift and elapsed >= max(min_chapter_seconds, 55):
                should_split = True
            elif elapsed >= target_max_win or len(current) >= 45:
                should_split = True

        if should_split and len(groups) + 1 < max_chapters:
            groups.append(current)
            current = [seg]
            group_start = seg["start"]
        else:
            current.append(seg)

    if current:
        groups.append(current)

    # Index blackboard notes by timestamp for deterministic OCR heading priority
    notes_list = list(blackboard_notes or [])
    chapters: list[dict[str, Any]] = []
    for idx, grp in enumerate(groups, start=1):
        start_s = int(grp[0]["start"])
        end_s = max(start_s + 5, int(grp[-1].get("end") or grp[-1]["start"] + 5))
        combined = " ".join(s["text"] for s in grp)
        keywords = _extract_keywords(combined, limit=5)

        # Priority 1: Blackboard OCR first line inside this chapter's span
        ocr_heading = ""
        for note in notes_list:
            nts = int(note.get("timestamp_seconds", note.get("time", -1)) or -1)
            if start_s - 5 <= nts <= end_s + 5:
                ocr = str(note.get("ocr_text") or note.get("text") or "").strip()
                if ocr:
                    ocr_heading = _clean_chapter_heading(ocr.splitlines()[0], max_len=24)
                    if len(ocr_heading) >= 4:
                        break

        # Priority 2: Transition sentence inside this chapter
        transition_heading = ""
        if not ocr_heading:
            for seg in grp:
                if _TOPIC_SHIFT_RE.search(seg["text"]):
                    transition_heading = _clean_chapter_heading(seg["text"], max_len=24)
                    if len(transition_heading) >= 4:
                        break

        # Priority 3: Highest-density salient sentence lead phrase (no 2-3 char chopped keywords)
        salient = sorted(
            grp,
            key=lambda s: (
                (3 if any(tok in s["text"] for tok in ("=", "定理", "公式", "定义", "证明", "theorem", "formula")) else 0)
                + sum(1 for kw in keywords if kw in s["text"])
                + min(len(s["text"]), 80) / 40.0
            ),
            reverse=True,
        )
        lead_heading = _clean_chapter_heading(salient[0]["text"], max_len=24) if salient else ""
        chosen_title = ocr_heading or transition_heading or lead_heading or (
            f"章节 {idx}" if zh else f"Chapter {idx}"
        )

        key_points = [s["text"][:160] for s in salient[:3]]
        summary = ("；" if zh else "; ").join(key_points[:2])
        if len(summary) > 220:
            summary = summary[:217].rstrip() + "..."

        chapters.append(
            {
                "index": idx,
                "start_seconds": start_s,
                "end_seconds": end_s,
                "clock": format_clock(start_s),
                "end_clock": format_clock(end_s),
                "title": chosen_title,
                "summary": summary,
                "key_points": key_points,
                "keywords": keywords,
                "segment_count": len(grp),
            }
        )
    return chapters


def compile_deterministic_mermaid_dag(
    title: str,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    *,
    max_timestamp_seconds: int = 86400,
    max_nodes: int = 28,
    max_edges: int = 40,
) -> dict[str, Any]:
    """Deterministically compile validated DAG nodes/edges into 100% syntactically valid Mermaid."""
    clean_title = (title or "Lecture Concept Map").strip()[:120]
    sanitized_nodes: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for idx, raw in enumerate(nodes[:max_nodes]):
        if not isinstance(raw, dict):
            continue
        raw_id = re.sub(r"[^a-zA-Z0-9_]", "_", str(raw.get("id") or f"n_{idx}")).strip("_")
        if not raw_id or not _VALID_NODE_ID_RE.match(raw_id) or raw_id[0].isdigit():
            raw_id = f"n_{idx}"
        if raw_id in seen_ids:
            raw_id = f"{raw_id}_{idx}"
        seen_ids.add(raw_id)

        ts = max(0, min(max_timestamp_seconds, int(round(float(raw.get("timestamp_seconds") or 0)))))
        kind = str(raw.get("kind") or "concept")
        if kind not in {"root", "chapter", "concept", "blackboard"}:
            kind = "concept"
        sanitized_nodes.append(
            {
                "id": raw_id,
                "label": str(raw.get("label") or raw_id).strip()[:72],
                "summary": str(raw.get("summary") or "").strip()[:180],
                "kind": kind,
                "timestamp_seconds": ts,
                "clock": format_clock(ts),
            }
        )

    if not sanitized_nodes:
        sanitized_nodes.append(
            {
                "id": "root",
                "label": clean_title,
                "kind": "root",
                "timestamp_seconds": 0,
                "clock": "00:00",
            }
        )
        seen_ids.add("root")

    # Enforce DAG (acyclic) & valid node endpoints & <= max_edges
    sanitized_edges: list[dict[str, str]] = []
    adj: dict[str, set[str]] = {}

    def _creates_cycle(src: str, dst: str) -> bool:
        if src == dst:
            return True
        stack = [dst]
        visited: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur == src:
                return True
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(adj.get(cur, ()))
        return False

    for raw_e in edges:
        if len(sanitized_edges) >= max_edges or not isinstance(raw_e, dict):
            continue
        src = re.sub(r"[^a-zA-Z0-9_]", "_", str(raw_e.get("source") or "")).strip("_")
        dst = re.sub(r"[^a-zA-Z0-9_]", "_", str(raw_e.get("target") or "")).strip("_")
        if src not in seen_ids or dst not in seen_ids or _creates_cycle(src, dst):
            continue
        if dst in adj.get(src, set()):
            continue
        rel = str(raw_e.get("relation") or "").strip().lower()
        adj.setdefault(src, set()).add(dst)
        edge_obj: dict[str, str] = {"source": src, "target": dst}
        if rel in _ALLOWED_RELATIONS:
            edge_obj["relation"] = rel
        sanitized_edges.append(edge_obj)

    lines = ["flowchart LR"]
    for node in sanitized_nodes:
        lines.append(f'    {node["id"]}["{_mermaid_label(node["label"], 40)}"]')
    for edge in sanitized_edges:
        rel = edge.get("relation")
        if rel:
            lines.append(f'    {edge["source"]} -->|{rel}| {edge["target"]}')
        else:
            lines.append(f'    {edge["source"]} --> {edge["target"]}')

    return {
        "title": clean_title,
        "nodes": sanitized_nodes,
        "edges": sanitized_edges,
        "mermaid": "\n".join(lines),
    }


def _compile_candidate(graph: dict, title: str, max_ts: float) -> dict:
    """Reject malformed nodes and edges before the tolerant compiler can drop them."""
    nodes = graph["nodes"]
    edges = graph.get("edges", [])
    if not isinstance(nodes, list) or not nodes or not isinstance(edges, list):
        raise ValueError("Invalid graph")
    ids = set()
    for node in nodes:
        key = node["id"]
        stamp = node.get("timestamp_seconds", 0)
        if (not _VALID_NODE_ID_RE.fullmatch(key) or key[0].isdigit() or key in ids
                or key.strip("_") != key or not isinstance(node.get("label"), str)
                or not node["label"].strip() or type(stamp) not in (int, float)
                or not math.isfinite(stamp) or not 0 <= stamp <= max_ts):
            raise ValueError("Invalid graph node")
        ids.add(key)
    root = {"id": "root", "label": title or "Lecture", "kind": "root", "timestamp_seconds": 0}
    nodes = [root, *(node for node in nodes if node["id"] != "root")]
    if len(nodes) < 2 or len(nodes) > 28 or len(edges) > 40:
        raise ValueError("Invalid graph size")
    ids.add("root")
    for edge in edges:
        if edge["source"] not in ids or edge["target"] not in ids:
            raise ValueError("Unknown graph reference")
    compiled = compile_deterministic_mermaid_dag(
        title, nodes, edges, max_timestamp_seconds=max_ts, max_nodes=28, max_edges=40
    )
    if len(compiled["nodes"]) != len(nodes) or len(compiled["edges"]) != len(edges):
        raise ValueError("Graph contained a cycle or duplicate")
    return compiled


async def build_lecture_digest_v2(
    *,
    title: str,
    provider: str = "bilibili",
    segments: list[dict[str, Any]] | None = None,
    raw_transcript: str = "",
    blackboard_notes: list[dict[str, Any]] | None = None,
    board_timestamps: list[float] | None = None,
    language: str = "zh",
    enhance_with_llm: bool = True,
) -> dict[str, Any]:
    """Three-signal chaptering + structured JSON LLM polish + deterministic Mermaid DAG compiler."""
    zh = (language or "zh").lower().startswith("zh")
    merged = list(segments or [])
    if raw_transcript.strip():
        merged.extend(parse_subtitle_text(raw_transcript))
    norm_segments = normalize_segments(merged)
    if not norm_segments and blackboard_notes:
        norm_segments = normalize_segments(
            [
                {
                    "start": int(n.get("timestamp_seconds", n.get("time", 0)) or 0),
                    "text": str(n.get("ocr_text") or n.get("text") or n.get("summary") or ""),
                    "source": "blackboard",
                }
                for n in blackboard_notes
            ]
        )

    chapters = segment_three_signal_chapters(
        norm_segments,
        board_timestamps=board_timestamps,
        blackboard_notes=blackboard_notes,
        language=language,
    )
    duration_seconds = max((seg["end"] for seg in norm_segments), default=0)
    max_ts = max(duration_seconds, 1)

    executive_summary = (
        f"本节课程共切分 {len(chapters)} 个自然小节，涵盖：{'、'.join(ch['title'] for ch in chapters[:4])}。"
        if zh and chapters
        else (
            f"Distilled {len(chapters)} natural chapters covering: {', '.join(ch['title'] for ch in chapters[:4])}."
            if chapters
            else ("已提取课程时间轴章节与知识点。" if zh else "Extracted lecture chapters and concepts.")
        )
    )
    key_takeaways = [f"[{ch['clock']}] {ch['summary']}" for ch in chapters[:5] if ch.get("summary")]

    # Default deterministic concept graph (root -> chapters -> concepts + blackboard)
    dag_nodes: list[dict[str, Any]] = [
        {"id": "root", "label": title or "Lecture", "kind": "root", "timestamp_seconds": 0}
    ]
    dag_edges: list[dict[str, Any]] = []
    for ch in chapters[:12]:
        cid = f"ch_{ch['index']}"
        dag_nodes.append(
            {
                "id": cid,
                "label": f"[{ch['clock']}] {ch['title']}",
                "summary": ch.get("summary", ""),
                "kind": "chapter",
                "timestamp_seconds": int(ch.get("start_seconds", 0)),
            }
        )
        dag_edges.append({"source": "root", "target": cid})
        for k_i, kw in enumerate((ch.get("keywords") or [])[:2], start=1):
            kid = f"{cid}_k{k_i}"
            dag_nodes.append(
                {
                    "id": kid,
                    "label": str(kw),
                    "kind": "concept",
                    "timestamp_seconds": int(ch.get("start_seconds", 0)),
                }
            )
            dag_edges.append({"source": cid, "target": kid})

    concept_map = compile_deterministic_mermaid_dag(
        title, dag_nodes, dag_edges, max_timestamp_seconds=max_ts, max_nodes=28, max_edges=40,
    )
    generation_mode = "deterministic_fallback"
    llm_enhanced = False

    # Check ResourceGuard before spending tokens on LLM chaptering
    allow_llm = bool(enhance_with_llm and chapters)
    if allow_llm:
        try:
            from deeptutor.runtime.resource_guard import CRITICAL, SUSPENDED, get_resource_guard

            if get_resource_guard().level in {CRITICAL, SUSPENDED}:
                allow_llm = False
        except Exception:
            pass

    if allow_llm:
        try:
            from deeptutor.services.llm import complete

            # Compress input <= 4,000 tokens
            chapter_brief = "\n".join(
                f"#{ch['index']} [{ch['clock']}-{ch['end_clock']}] {ch['title']}: {ch['summary'][:180]}"
                for ch in chapters[:16]
            )[:9000]
            prompt = (
                f"课程标题：{title}\n以下是三信号预分章摘要：\n{chapter_brief}\n\n"
                "请输出严格 JSON（不含额外解释）：\n"
                '{"executive_summary":"2-3句总览","key_takeaways":["要点1","要点2"],'
                '"chapters":[{"index":1,"title":"自然可读章节标题(20字内)","summary":"1-2句核心结论"}],'
                '"concept_graph":{"nodes":[{"id":"n1","label":"核心概念","kind":"concept","timestamp_seconds":60}],'
                '"edges":[{"source":"root","target":"n1","relation":"derives"}]}}'
                if zh
                else f"Lecture: {title}\nPre-segmented chapters:\n{chapter_brief}\n\n"
                "Output strict JSON only:\n"
                '{"executive_summary":"2-3 sentence overview","key_takeaways":["point 1","point 2"],'
                '"chapters":[{"index":1,"title":"Natural chapter title","summary":"1-2 sentence takeaway"}],'
                '"concept_graph":{"nodes":[{"id":"n1","label":"Core concept","kind":"concept","timestamp_seconds":60}],'
                '"edges":[{"source":"root","target":"n1","relation":"derives"}]}}'
            )
            raw_out = await asyncio.wait_for(complete(prompt, temperature=0.2, max_tokens=1100), timeout=20.0)
            parsed = _extract_json_block(raw_out or "")
            if isinstance(parsed, dict) and parsed:
                summary = parsed.get("executive_summary", "").strip()[:500] or executive_summary
                items = parsed.get("key_takeaways", [])
                if not isinstance(items, list):
                    raise ValueError("Invalid takeaways")
                takeaways = [x.strip()[:220] for x in items if isinstance(x, str) and x.strip()][:6] or key_takeaways
                proposed = [dict(ch) for ch in chapters]
                by_idx = {ch["index"]: ch for ch in proposed}
                for patch in parsed.get("chapters", []):
                    chapter = by_idx[patch["index"]]
                    for field in ("start_seconds", "end_seconds", "timestamp_seconds"):
                        if field in patch:
                            value = patch[field]
                            if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= max_ts:
                                raise ValueError("Invalid chapter time")
                    for field, size in (("title", 80), ("summary", 260)):
                        value = patch.get(field, "").strip()
                        if value:
                            chapter[field] = value[:size]
                graph = concept_map
                if "concept_graph" in parsed:
                    graph = _compile_candidate(parsed["concept_graph"], title, max_ts)
                candidate = (summary, takeaways, proposed, graph)
                if candidate != (executive_summary, key_takeaways, chapters, concept_map):
                    executive_summary, key_takeaways, chapters, concept_map = candidate
                    llm_enhanced = True
                    generation_mode = "llm_structured"
        except Exception as exc:  # noqa: BLE001
            logger.debug("Digest enhancement rejected (%s)", type(exc).__name__)

    return {
        "title": title,
        "provider": provider,
        "segment_count": len(norm_segments),
        "duration_seconds": duration_seconds,
        "duration_clock": format_clock(duration_seconds),
        "executive_summary": executive_summary,
        "key_takeaways": key_takeaways,
        "chapters": chapters,
        "concept_map": concept_map,
        "segments": norm_segments,
        "llm_enhanced": llm_enhanced,
        "generation_mode": generation_mode,
    }
