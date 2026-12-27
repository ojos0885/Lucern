"""Directory completeness and identity across continuation pages and cache generations."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest

from deeptutor.reading import video_series as series
from deeptutor.reading.models import ReadingError
from deeptutor.reading.series_models import CourseSnapshot, VideoSeriesResponse
from deeptutor.reading.store import ReadingStore
from deeptutor.services.file_io import atomic_write_json

A, B = "PLcourse_A123", "PLcourse_B123"
LESSON, OTHER, LAST = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"


def lesson(vid, **kwargs):
    return {"id": vid, "title": f"Lesson {vid}", **kwargs}


def snapshot(ident, entries, count=None, log=None):
    raw = CourseSnapshot(id=ident, checked=time.time())
    series._read_entries(
        {"title": ident, "playlist_count": count, "entries": entries},
        log or series._ExtractionLog(),
        raw,
    )
    return raw


def get(store, vid, selected="", refresh=False):
    response = series.catalog(store, vid, selected, refresh)
    return VideoSeriesResponse.model_validate(response)


@pytest.fixture
def store(tmp_path):
    return ReadingStore(tmp_path)


def test_source_iterator_preserves_pages_repeats_and_unavailable_slots(monkeypatch, store):
    # A private slot and a repeated lesson straddle two continuation boundaries.
    pages = [
        [lesson(LESSON), None],
        [lesson(LESSON), lesson(OTHER, title="[Private video]")],
        [lesson(LAST), lesson(OTHER, title="[Deleted video]")],
    ]
    monkeypatch.setattr(
        series, "_fetch", lambda ident: snapshot(ident, (e for page in pages for e in page), 6)
    )
    result = get(store, LAST, A)
    assert (result.status, result.received, result.expected) == ("complete", 6, 6)
    assert [e.position for e in result.items] == list(range(1, 7))
    assert [e.id for e in result.items] == [LESSON, "", LESSON, OTHER, LAST, OTHER]
    assert [e.duplicate_of for e in result.items] == [None, None, 1, None, None, 4]
    assert [e.unavailable_reason for e in result.items] == [
        None,
        "unavailable",
        None,
        "private",
        None,
        "deleted",
    ]
    assert result.membership_confirmed


def test_source_count_and_unknown_ranges():
    log = series._ExtractionLog()
    log.warning("Unavailable videos are hidden")
    assert snapshot(A, [lesson(LESSON)], 3, log).reason == "hidden_entries"
    assert snapshot(A, [lesson(LESSON), None], 2, log).complete
    unknown = snapshot(A, [lesson(LESSON)])
    assert not unknown.complete and unknown.expected is None and unknown.reason == "total_unknown"
    jumped = snapshot(A, [lesson(LESSON, playlist_index=1), lesson(LAST, playlist_index=4)], 4)
    assert [r.position for r in jumped.items] == [1, 4] and jumped.reason == "count_mismatch"
    assert not snapshot(A, [], None).complete
    assert snapshot(A, [], 0).complete


def test_disconnect_retains_seen_rows_and_allows_missing_member_to_be_confirmed(monkeypatch, store):
    import sys
    from types import SimpleNamespace

    complete = False

    def entries():
        yield lesson(LESSON)
        if not complete:
            raise ConnectionError("continuation stopped")
        yield lesson(LAST)

    class Extractor:
        def __init__(self, options):
            assert options["skip_download"]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def extract_info(self, url, *, download, process):
            assert not download and not process and url.endswith(A)
            return {"id": A, "entries": entries(), "playlist_count": 2}

    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=Extractor))
    monkeypatch.setattr(series, "application_http_options", lambda url: {})
    partial = get(store, LAST, A)
    assert (partial.status, partial.received, partial.membership_confirmed) == ("partial", 1, False)
    assert partial.reason == "pagination_interrupted"
    assert not (series.directory(store) / f"for-{LAST}.json").exists()
    complete = True
    assert get(store, LAST, A, refresh=True).membership_confirmed
    assert get(store, LAST).source == "saved"


def test_ambiguous_membership_requires_choice_even_with_legacy_binding(monkeypatch, store):
    monkeypatch.setattr(
        series, "_fetch", lambda ident: snapshot(ident, [lesson(OTHER), lesson(LESSON)], 2)
    )
    get(store, OTHER, A)
    get(store, OTHER, B)
    atomic_write_json(series.directory(store) / f"for-{LESSON}.json", {"list": B})
    amb = get(store, LESSON)
    assert amb.status == "ambiguous" and not amb.items and [c.id for c in amb.candidates] == [A, B]
    assert get(store, LESSON, A).source == "selected"
    assert get(store, LESSON).id == A
    with pytest.raises(ReadingError, match="video_not_in_playlist"):
        get(store, LAST, B)
    assert get(store, LESSON).id == A


def test_plain_link_then_explicit_watch_link_then_corrected_list(monkeypatch, store):
    monkeypatch.setattr(
        series,
        "_fetch",
        lambda ident: snapshot(ident, [lesson(LESSON if ident == B else OTHER)], 1),
    )
    assert get(store, LESSON).status == "needs_playlist"
    series.remember_source_playlist(
        store, LESSON, f"https://www.youtube.com/watch?v={LESSON}&list={A}"
    )
    assert get(store, LESSON).status == "needs_playlist"
    series.remember_source_playlist(store, LESSON, f"https://youtu.be/{LESSON}?list={B}")
    selected = get(store, LESSON)
    assert selected.source == "source_link" and selected.membership_confirmed and selected.id == B
    other_store = ReadingStore(store.root / "different-account")
    assert get(other_store, LESSON).status == "needs_playlist"


def test_failed_refresh_serves_complete_directory_and_caches_failure(monkeypatch, store):
    calls = []

    def fetch(ident):
        calls.append(ident)
        if len(calls) == 2:
            return snapshot(ident, [lesson(LESSON)], 2)
        return snapshot(ident, [lesson(LESSON), lesson(LAST)], 2)

    monkeypatch.setattr(series, "_fetch", fetch)
    assert get(store, LAST, A).complete
    degraded = get(store, LAST, A, refresh=True)
    assert degraded.stale and degraded.received == 2 and degraded.reason == "count_mismatch"
    assert get(store, LAST).status == "stale" and len(calls) == 2
    assert get(store, LAST, A, refresh=True).status == "complete" and len(calls) == 3


@pytest.mark.parametrize("provider", ["youtube", "bilibili"])
@pytest.mark.parametrize("retry_shift", [0, -2])
def test_explicit_retry_after_failure_ignores_equal_or_rewound_clock(
    monkeypatch, store, provider, retry_shift
):
    clock = [1000.0]
    monkeypatch.setattr(series, "time", SimpleNamespace(time=lambda: clock[0]))
    calls = []

    def fetch(ident):
        calls.append(ident)
        if provider == "bilibili":
            pages = [] if len(calls) == 2 else [{"page": 1}, {"page": 2}]
            return series._bilibili_snapshot_from_pages(ident, ident, pages)
        rows = [lesson(LESSON)] if len(calls) == 2 else [lesson(LESSON), lesson(LAST)]
        return snapshot(ident, rows, 2)

    def load(refresh=False):
        if provider == "bilibili":
            return VideoSeriesResponse.model_validate(
                series.bilibili_catalog(store, "BV1xx411c7mD", part=2, refresh=refresh)
            )
        return get(store, LAST, A, refresh=refresh)

    monkeypatch.setattr(
        series, "_fetch_bilibili_pages" if provider == "bilibili" else "_fetch", fetch
    )
    assert load().complete
    clock[0] += 1
    assert load(refresh=True).stale
    cached = load()
    assert cached.stale and cached.received == 2 and len(calls) == 2
    clock[0] += retry_shift
    assert load(refresh=True).status == "complete" and len(calls) == 3
    assert load().status == "complete" and len(calls) == 3
    assert load(refresh=True).status == "complete" and len(calls) == 4


@pytest.mark.parametrize("first_action", ["refresh", "cache_hit", "write_failure"])
def test_manual_refresh_only_shares_a_committed_fetch(monkeypatch, store, first_action):
    entered, contended = threading.Event(), threading.Event()
    calls = []

    class ObservedLock:
        def __init__(self):
            self.lock = threading.Lock()

        def __enter__(self):
            if self.lock.locked():
                contended.set()
            self.lock.acquire()
            return self

        def __exit__(self, *_):
            self.lock.release()

    def fetch(ident):
        calls.append(ident)
        return snapshot(ident, [lesson(LESSON), lesson(OTHER)], 2)

    monkeypatch.setattr(series, "time", SimpleNamespace(time=lambda: 1000.0))
    monkeypatch.setattr(series, "_fetch", fetch)
    assert get(store, LESSON, A).complete
    calls.clear()
    stored, write = series._stored, series.atomic_write_json

    def block_first_read(path):
        if not entered.is_set():
            entered.set()
            assert contended.wait(5)
        return stored(path)

    def save(path, payload):
        if first_action == "write_failure" and path.name == f"list-{A}.json" and len(calls) == 1:
            raise OSError("simulated directory commit failure")
        return write(path, payload)

    monkeypatch.setattr(series, "Lock", ObservedLock)
    monkeypatch.setattr(series, "_stored", block_first_read)
    monkeypatch.setattr(series, "atomic_write_json", save)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(get, store, LESSON, A, first_action != "cache_hit")
        assert entered.wait(5)
        second = pool.submit(get, store, OTHER, A, True)
        if first_action == "write_failure":
            with pytest.raises(OSError, match="directory commit failure"):
                first.result()
        else:
            assert first.result().complete
        assert second.result().complete
    assert calls == ([A, A] if first_action == "write_failure" else [A])


def test_corrupted_legacy_cache_and_terminal_missing_membership(monkeypatch, store):
    state = [lesson(LESSON)]
    monkeypatch.setattr(series, "_fetch", lambda ident: snapshot(ident, state, len(state)))
    root = series.directory(store)
    root.mkdir(parents=True)
    (root / f"list-{A}.json").write_text("not json")
    assert get(store, LESSON, A).complete
    state.clear()
    state.append(lesson(OTHER))
    assert get(store, LESSON, refresh=True).status == "needs_playlist"
    assert get(store, OTHER).id == A


def test_simultaneous_opens_share_a_playlist_read(monkeypatch, store):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def fetch(ident):
        calls.append(ident)
        entered.set()
        assert release.wait(5)
        return snapshot(ident, [lesson(LESSON), lesson(OTHER)], 2)

    monkeypatch.setattr(series, "_fetch", fetch)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(get, store, LESSON, A)
        assert entered.wait(5)
        second = pool.submit(get, store, OTHER, A)
        release.set()
        assert first.result().complete and second.result().complete
    assert calls == [A]


@pytest.mark.parametrize(
    "value",
    (
        "https://example.org/?list=PLcourse_A123",
        "https://me@www.youtube.com/?list=PLcourse_A123",
        "https://youtu.be/video?list=PLcourse_A123&list=PLcourse_B123",
        "../not-a-list",
    ),
)
def test_invalid_explicit_selection_never_falls_back(store, value):
    with pytest.raises(ReadingError, match="invalid_playlist"):
        get(store, LESSON, value)


def test_expired_cache_reloads_and_offline_failure_can_recover(monkeypatch, store):
    now = 100000
    calls = []

    def fetch(ident):
        calls.append(ident)
        if len(calls) == 2:
            return CourseSnapshot(id=ident, reason="source_unavailable")
        return snapshot(ident, [lesson(LESSON)], 1)

    monkeypatch.setattr(series.time, "time", lambda: now)
    monkeypatch.setattr(series, "_fetch", fetch)
    assert get(store, LESSON, A).complete
    now += series._COMPLETE_TTL + 1
    assert get(store, LESSON).status == "stale"
    now += 1
    assert get(store, LESSON).status == "stale"
    now += series._PARTIAL_TTL
    assert get(store, LESSON).status == "complete" and len(calls) == 3


def test_unreachable_source_without_cache_and_unknown_total_are_distinct(monkeypatch, store):
    monkeypatch.setattr(
        series, "_fetch", lambda ident: CourseSnapshot(id=ident, reason="source_unavailable")
    )
    unavailable = get(store, LESSON, A)
    assert (
        unavailable.status == "unavailable"
        and unavailable.expected is None
        and unavailable.received == 0
    )
    monkeypatch.setattr(series, "_fetch", lambda ident: snapshot(ident, [lesson(LESSON)]))
    recovered = get(store, LESSON, A, refresh=True)
    assert recovered.status == "partial" and recovered.reason == "total_unknown"
    assert recovered.membership_confirmed and recovered.received == 1


def test_shorter_interrupted_refresh_keeps_longer_verified_prefix(monkeypatch, store):
    responses = iter(
        [snapshot(A, [lesson(LESSON), lesson(OTHER)], 4), snapshot(A, [lesson(LESSON)], 4)]
    )
    monkeypatch.setattr(series, "_fetch", lambda ident: next(responses))
    assert get(store, OTHER, A).received == 2
    stale = get(store, OTHER, A, refresh=True)
    assert (
        stale.status == "stale"
        and not stale.complete
        and stale.membership_confirmed
        and stale.received == 2
    )


def test_self_contradictory_cache_is_refetched(monkeypatch, store):
    bad = snapshot(A, [lesson(LESSON)], 1).model_dump()
    atomic_write_json(
        series.directory(store) / f"list-{A}.json",
        {**bad, "version": series._CACHE_VERSION, "expected": 9},
    )
    monkeypatch.setattr(
        series, "_fetch", lambda ident: snapshot(ident, [lesson(LESSON), lesson(OTHER)], 2)
    )
    fresh = get(store, OTHER, A)
    assert fresh.status == "complete" and fresh.received == fresh.expected == 2


def test_published_v02_examples_match_the_api():
    fixture = Path(__file__).resolve().parents[2] / "web/contracts/examples/video-series.json"
    examples = json.loads(fixture.read_text("utf8"))
    assert {row["status"] for row in examples.values()} == {
        "complete",
        "ambiguous",
        "partial",
        "stale",
        "unavailable",
        "needs_playlist",
    }
    for row in examples.values():
        assert VideoSeriesResponse.model_validate(row).model_dump() == row
