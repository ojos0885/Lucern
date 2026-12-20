"""Match a topic-wide whiteboard frame to the experiment's knowledge point."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from deeptutor.learning.whiteboard_compiler import WhiteboardLessonDeck


def _terms(text: str, width: int) -> set[str]:
    return {
        phrase[i : i + width]
        for phrase in re.findall(r"[\u4e00-\u9fff]+", text)
        for i in range(len(phrase) - width + 1)
    }


def other_lab_frames(
    frames: list[Mapping[str, Any]],
    current: str,
    names: Mapping[str, str],
    labs: Mapping[str, str],
) -> set[int]:
    """Collapse only for an unambiguous sibling with a different experiment.

    The curriculum has one experiment per knowledge point but a shared
    four-frame lesson per topic. Preserve pinned experiments for a comparison,
    a shared scene, unknown bindings or an inconclusive match.
    """
    if current not in names or not labs.get(current) or len(set(labs.values())) < 2:
        return set()
    terms = {k: {n: _terms(label, n) for n in (2, 3, 4)} for k, label in names.items()}
    hidden: set[int] = set()
    for frame in frames:
        index = frame.get("frame_index")
        if not isinstance(index, int):
            continue
        heading = str(frame.get("keypoint_zh") or frame.get("heading_zh") or "")
        body = str(frame.get("board_markdown_zh") or "")
        title3, body2 = _terms(heading, 3), _terms(body, 2)
        text4 = _terms(f"{heading} {body}", 4)
        matches = [k for k, t in terms.items() if text4 & t[4] or (title3 & t[3] and body2 & t[2])]
        if len(matches) == 1:
            sibling = matches[0]
            if labs.get(sibling) and labs[sibling] != labs[current]:
                hidden.add(index)
    return hidden if len(hidden) < len(frames) else set()


def scope_pinned_lab(deck: WhiteboardLessonDeck, topic: Mapping[str, Any]) -> WhiteboardLessonDeck:
    """Keep the content identity and the original experiment intact."""
    pinned = deck.pinned_lab
    keys = topic.get("sub_kc_ids")
    frames = topic.get("frames")
    if (
        not pinned
        or not pinned.step_keyframes
        or not isinstance(keys, list)
        or len(keys) < 2
        or deck.kp_id not in keys
        or not isinstance(frames, list)
        or not all(isinstance(f, Mapping) for f in frames)
    ):
        return deck

    from deeptutor.learning.atlas.loader import get_atlas_registry

    names: dict[str, str] = {}
    labs: dict[str, str] = {}
    registry = get_atlas_registry()
    for key in keys:
        if not isinstance(key, str):
            return deck
        kc = registry.get_kc_or_none(key)
        if kc is None or not kc.name_zh:
            return deck
        names[key] = kc.name_zh
        binding = kc.visualizer_binding
        if isinstance(binding, Mapping):
            labs[key] = str(binding.get("scene_id") or binding.get("template_id") or "")

    hidden = other_lab_frames(frames, deck.kp_id, names, labs)
    if not hidden or not any(
        step.get("frame_index") not in hidden for step in pinned.step_keyframes
    ):
        return deck
    steps = [
        {**step, "collapsed_by_default": True} if step.get("frame_index") in hidden else step
        for step in pinned.step_keyframes
    ]
    lab = pinned.model_copy(update={"step_keyframes": steps})
    return deck.model_copy(update={"pinned_lab": lab})
