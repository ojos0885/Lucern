"""Text and score protocol consumed by source-support checks."""

from dataclasses import dataclass


@dataclass
class TextChunk:
    text: str
    metadata: dict[str, str]

    def get_content(self, **options) -> str:
        return self.text


@dataclass
class RankedChunk:
    node: TextChunk
    score: float
