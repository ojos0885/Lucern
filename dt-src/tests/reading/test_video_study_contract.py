"""The public turn wire accepts only the two timed study tasks."""
import pytest

from deeptutor.runtime.request_contracts import validate_capability_config
from deeptutor.reading.video_citations import link_article


@pytest.mark.parametrize("task", ["points", "article"])
def test_study_task_reaches_the_reading_capability(task):
    assert validate_capability_config("immersive_reading", {"video_study_task": task}) == {"video_study_task": task}


def test_plain_reading_has_no_study_task():
    assert validate_capability_config("immersive_reading", {}) == {}


def test_saved_article_only_links_verified_timestamps():
    evidence = {"path": "/learning/reading/w?material=m&rev=1", "times": {"61": 2}}
    text = "See [01:01]. Compare [02:00] and [01:01](https://example.com)."
    assert link_article(text, evidence) == "See [01:01](/learning/reading/w?material=m&rev=1&at=61&cue=2). Compare [02:00] and [01:01](https://example.com)."
