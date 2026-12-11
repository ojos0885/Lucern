"""Bounded timestamp validation shared by subtitle import and local ASR."""
import math
import re
import html
from deeptutor.reading.models import ReadingError


def normalize_cues(cues):
    result = []
    size = 0
    for cue in cues:
        start = float(cue.get("start", cue.get("start_seconds", 0)))
        end = float(cue.get("end", cue.get("end_seconds", start)))
        text = html.unescape(re.sub(r"</?[A-Za-z][A-Za-z0-9]*(?:[ .][^>]*)?>|<\d{2}:[^>]*>", "", str(cue.get("text", "")))).strip()
        if not all(math.isfinite(v) for v in (start, end)) or not 0 <= start < end <= 24 * 3600:
            raise ReadingError("Invalid subtitle timestamp")
        if not text:
            continue
        size += len(text.encode("utf8"))
        if len(result) >= 20_000 or size > 2 * 1024 * 1024:
            raise ReadingError("The transcript exceeds the supported limit")
        result.append({"start": round(start, 3), "end": round(end, 3), "text": text})
    return sorted(result, key=lambda row: (row["start"], row["end"]))
