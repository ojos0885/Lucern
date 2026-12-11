import json
from pathlib import Path

import pytest

from deeptutor.reading.media_assets import MediaJobError, verify_file
from deeptutor.reading.media_jobs import MediaJobService
from deeptutor.reading.media_transcript import normalize_cues
from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict
from deeptutor.reading.store import ReadingStore


@pytest.fixture
def source(tmp_path):
    store = ReadingStore(tmp_path / 'reading')
    material = 'a' * 16
    store.ingest_units(material, filename='lesson.url', units=['No subtitles'], unit='segment',
                       extractor='youtube-no-captions', render_mode='video',
                       source_type='youtube', source_url='https://youtu.be/JGeTcRfKgBo')
    return MediaJobService(store, tmp_path / 'models'), material


def test_subtitle_revision_and_exact_timestamps(source):
    service, material = source
    result = service.import_captions(material, base_revision=1,
        text='1\n00:00:01,250 --> 00:00:04,000\n条件概率\n\n2\n00:00:05,000 --> 00:00:06,500\nP(A)>0\n')
    assert result == {'revision': 2, 'segments': 2}
    assert service.store.unit_references(material)[0].source_href == '#t=1.250'
    assert service.store.revision_unit_text(material, 1, 1) == 'No subtitles'
    assert list(service.store.iter_units(material)) == [(1, '条件概率'), (2, 'P(A)>0')]
    evidence = json.loads((service.directory(material) / 'transcript-2.json').read_bytes())
    assert evidence['segments'][0] == {'start': 1.25, 'end': 4.0, 'text': '条件概率', 'segment_id': 1, 'raw_text': '条件概率'}


def test_whole_video_read_retains_every_segment_and_bounds_context(source):
    from deeptutor.reading.service import render_units
    service, material = source
    cues=[{'start':i*3.0,'end':i*3.0+2,'text':f'原始字幕 {i}'} for i in range(100)]
    service.apply(material,cues,1,'test')
    rendered=render_units(service.store,material,'all')
    assert rendered.locators==tuple(range(1,101)) and not rendered.truncated
    assert '[00:00] (segment 1) 原始字幕 0' in rendered.text
    assert '原始字幕 99' in rendered.text
    short=render_units(service.store,material,'all',max_chars=80)
    assert short.truncated and len(short.locators)<100 and 'Last included locator:' in short.text


def test_subtitle_change_uses_compare_and_swap(source):
    service, material = source
    service.import_captions(material, base_revision=1, text='WEBVTT\n\n00:01.000 --> 00:02.000\nFirst')
    with pytest.raises(ReadingUpgradeConflict):
        service.import_captions(material, base_revision=1, text='WEBVTT\n\n00:01.000 --> 00:02.000\nStale')
    assert service.store.revision_unit_text(material, 2, 1) == 'First'


def test_active_job_deduplicates_and_cancel_is_scoped(source):
    service, material = source
    one = service.start(material, base_revision=1, launch=False)['job']
    assert service.start(material, base_revision=1, launch=False)['job']['id'] == one['id']
    with pytest.raises(ReadingUpgradeConflict): service.cancel(material, job_id='old-task')
    assert service.cancel(material, job_id=one['id'])['job']['state'] == 'cancelled'
    assert service.store.manifest(material).revision == 1


def test_old_worker_cannot_overwrite_resumed_job(source):
    service, material = source
    service.start(material, base_revision=1, launch=False)
    old = service._read(material)
    service.cancel(material)
    service.start(material, base_revision=1, launch=False)
    with pytest.raises(MediaJobError, match='video_cancelled'):
        service.progress(material, old['run_nonce'], 'completed')
    assert service.status(material)['job']['state'] == 'queued'


def test_process_restart_is_interrupted_not_completed(source):
    service, material = source
    service.start(material, base_revision=1, launch=False)
    row = service._read(material)
    service._write(material, {**row, 'parent_pid': -1})
    status = MediaJobService(service.store, service.cache).status(material)
    assert status['job']['state'] == 'interrupted'
    assert 'parent_pid' not in status['job']


def test_import_cannot_race_running_transcription(source):
    service, material = source
    service.start(material, base_revision=1, launch=False)
    with pytest.raises(ReadingUpgradeConflict):
        service.import_captions(material, base_revision=1, text='WEBVTT\n\n00:01.000 --> 00:02.000\nHello')


def test_completed_result_is_reused_without_revision_or_call(source):
    service, material = source
    service.start(material, base_revision=1, launch=False)
    service.apply(material, [{'start': 1, 'end': 3, 'text': 'Hello'}], 1, 'local-whisper')
    row = service._read(material)
    service._write(material, {**row, 'state': 'completed', 'applied_revision': 2})
    repeated = service.start(material, base_revision=2, launch=False)
    assert repeated['job']['id'] == row['id']
    assert service.store.manifest(material).revision == 2


@pytest.mark.parametrize('start,end', [(0,0),(-1,2),(2,1),(float('nan'),2),(1,float('inf')),(0,90000)])
def test_invalid_timestamps_rejected(start,end):
    with pytest.raises(ReadingError): normalize_cues([{'start':start,'end':end,'text':'Test'}])


def test_limits_are_enforced():
    with pytest.raises(ReadingError): normalize_cues([{'start':0,'end':1,'text':'a'*2097153}])


def test_other_account_has_no_job_access(source, tmp_path):
    service, material = source
    service.start(material, base_revision=1, launch=False)
    other = MediaJobService(ReadingStore(tmp_path/'other'), service.cache)
    with pytest.raises(ReadingError): other.status(material)
    with pytest.raises(ReadingError): other.start(material, base_revision=1, launch=False)


def test_hash_verification_does_not_trust_equal_file_size(tmp_path):
    import hashlib
    path=tmp_path/'weights';path.write_bytes(b'abc')
    assert verify_file(path,3,'sha256',hashlib.sha256(b'abc').hexdigest())
    path.write_bytes(b'xyz')
    assert not verify_file(path,3,'sha256',hashlib.sha256(b'abc').hexdigest())


def test_empty_subtitles_preserve_current_revision(source):
    service, material = source
    with pytest.raises(ReadingError): service.import_captions(material,base_revision=1,text='not subtitles')
    assert service.store.manifest(material).revision == 1


def test_mathematical_inequality_survives_subtitle_tags(source):
    service, material = source
    service.import_captions(material,base_revision=1,text='WEBVTT\n\n00:01.000 --> 00:02.000\n<b>P(A)<P(B)</b> &amp; 条件')
    assert service.store.revision_unit_text(material,2,1) == 'P(A)<P(B) & 条件'


def test_manual_subtitles_clear_a_cancelled_task_but_do_not_claim_asr_reuse(source):
    service, material = source
    old = service.start(material,base_revision=1,launch=False)['job']['id']
    service.cancel(material)
    service.import_captions(material,base_revision=1,text='WEBVTT\n\n00:01.000 --> 00:02.000\nManual')
    assert service.status(material)['job']['state'] == 'subtitles_imported'
    assert service.start(material,base_revision=2,launch=False)['job']['id'] != old
