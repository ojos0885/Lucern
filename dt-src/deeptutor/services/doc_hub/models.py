"""Stable identities, page-local chunks and normalized document coordinates."""

from dataclasses import dataclass
from hashlib import sha256
from math import isfinite

ACTIVE_CHUNK_POLICY = "paragraph-v1-1600"
CHUNK_POLICY = ACTIVE_CHUNK_POLICY
LEGACY_CHUNK_POLICIES: tuple[str, ...] = ("paragraph-v1-1600",)


def readable_chunk_policies() -> tuple[str, ...]:
    """Return active chunk policy first, followed by distinct legacy policies for zero-downtime dual-read."""
    ordered: list[str] = [ACTIVE_CHUNK_POLICY]
    for policy in LEGACY_CHUNK_POLICIES:
        if policy and policy not in ordered:
            ordered.append(policy)
    return tuple(ordered)


def stable_chunk_id(doc_id: str, locator: int, ordinal: int, policy_hash: str, text: str) -> str:
    identity = f"{doc_id}/{locator}/{ordinal}/{policy_hash}/".encode()
    return sha256(identity + text.encode("utf-8")).hexdigest()[:32]


def page_chunks(doc_id: str, locator: int, text: str):
    offset = 0
    ordinal = 0
    while offset < len(text):
        end = min(len(text), offset + 1600)
        if end < len(text):
            split = text.rfind("\n", offset + 900, end)
            if split > offset:
                end = split + 1
        part = text[offset:end].strip()
        if part:
            yield stable_chunk_id(doc_id, locator, ordinal, CHUNK_POLICY, part), part
            ordinal += 1
        offset = end


@dataclass(frozen=True, slots=True)
class IRBlock:
    locator: int
    kind: str
    text: str
    bbox_norm: tuple[float, float, float, float] | None = None

    @classmethod
    def from_geometry(cls, locator, kind, text, bbox=None, page_size=None):
        if bbox is None:
            return cls(locator, kind, text)
        if (
            page_size is None
            or len(bbox) != 4
            or len(page_size) != 2
            or not all(isfinite(v) for v in (*bbox, *page_size))
        ):
            raise ValueError("Invalid page coordinates")
        width, height = page_size
        if min(width, height) <= 0 or bbox[2] < bbox[0] or bbox[3] < bbox[1]:
            raise ValueError("Invalid page bounds")
        norm = tuple(
            min(1.0, max(0.0, v / d)) for v, d in zip(bbox, (width, height, width, height))
        )
        return cls(locator, kind, text, norm)


def outline_nodes(outline, page_count):
    rows = sorted(
        (
            (int(row.locator), int(row.level), str(row.title))
            for row in outline
            if 1 <= row.locator <= page_count
        ),
        key=lambda row: row[0],
    )
    if not rows and page_count:
        rows = [(1, 1, "")]
    stack = []
    for index, (start, depth, title) in enumerate(rows):
        end = next(
            (
                later - 1
                for later, level, _ in rows[index + 1 :]
                if level <= depth and later > start
            ),
            page_count,
        )
        while stack and stack[-1][0] >= depth:
            stack.pop()
        node = f"n{index}"
        yield node, stack[-1][1] if stack else None, start, max(start, end), title
        stack.append((depth, node))
        if end - start + 1 > 12 and (index + 1 == len(rows) or rows[index + 1][1] <= depth):
            size = end - start + 1
            groups = (size + 9) // 10
            for group in range(groups):
                a = start + size * group // groups
                b = start + size * (group + 1) // groups - 1
                yield f"{node}-{group + 1}", node, a, b, f"{a}–{b}"
