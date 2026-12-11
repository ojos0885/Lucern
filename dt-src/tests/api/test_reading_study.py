"""Chapter ownership, atomic saves, lost acknowledgements and immutable provenance."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading_study as api
from deeptutor.reading.catalog_models import IngestionStatus, SourceKind
from deeptutor.reading.chapter_study import ChapterCheckpoint, ChapterStudyStore
from deeptutor.reading.models import ReadingUpgradeConflict


@pytest.fixture
def setup(tmp_path, monkeypatch):
    store = ChapterStudyStore(tmp_path / "reading")
    material = store.upsert_material(content_id="a" * 32, title="Probability", filename="probability.pdf", source_kind=SourceKind.FILE, status=IngestionStatus.READY)
    workspace = store.create_workspace("Probability course")
    store.add_material(workspace.workspace_id, material.material_id)
    store.attach_session(workspace.workspace_id, "session_a", active_material_id=material.material_id)
    monkeypatch.setattr(api, "ChapterStudyStore", lambda: store)
    monkeypatch.setattr(api, "assert_learning_material", lambda _: None)
    manifest = SimpleNamespace(revision=1, unit_count=424)
    monkeypatch.setattr(api, "ReadingStore", lambda *_: SimpleNamespace(manifest=lambda _: manifest))
    session = SimpleNamespace(get_session=AsyncMock(return_value={"id": "session_a"}))
    questions = SimpleNamespace(list_notebook_entries=AsyncMock(return_value={"items": [], "total": 0}), list_assessment_attempts=AsyncMock(return_value=[]))
    monkeypatch.setattr(api, "get_session_store", lambda: session)
    monkeypatch.setattr(api, "get_sqlite_session_store", lambda: questions)
    app = FastAPI(); app.include_router(api.router, prefix="/api/reading")
    payload = dict(workspace_id=workspace.workspace_id, session_id="session_a", material_id=material.material_id,
                   material_revision=1, page_from=51, page_to=65, title="随机变量", goals=[{"text": "解释方差", "self_checked": False}],
                   next_focus="方差推导", note="", resume_locator=58, expected_version=0, request_id="checkpoint_001")
    return TestClient(app), store, payload, manifest, session, questions


def test_checkpoint_and_lost_ack_retry_do_not_duplicate(setup):
    client, store, payload, *_ = setup
    first = client.put('/api/reading/studies', json=payload)
    assert first.status_code == 200
    assert client.put('/api/reading/studies', json=payload).json() == first.json()
    study = first.json()['study']
    assert study['version'] == 1 and study['progress_source'] == 'learner_self_check'
    assert len(store.entries(study['study_id'])) == 1
    assert client.get('/api/reading/studies').json()['studies'][0]['study_id'] == study['study_id']
    # A new store instance sees the same confirmed receipt after restart.
    assert ChapterStudyStore(store.root).get_study(study['study_id']) == study


def test_stale_version_and_reused_request_id_preserve_history(setup):
    client, store, payload, *_ = setup
    study = client.put('/api/reading/studies', json=payload).json()['study']
    assert client.put('/api/reading/studies', json={**payload, 'note': 'overwritten'}).status_code == 409
    assert client.put('/api/reading/studies', json={**payload, 'request_id': 'checkpoint_002'}).status_code == 409
    update = {**payload, 'request_id': 'checkpoint_002', 'expected_version': 1, 'note': 'learned variance'}
    second = client.put('/api/reading/studies', json=update).json()['study']
    assert second['version'] == 2
    old = store.entries(study['study_id'])[-1]
    assert old['note'] == '' and old['version'] == 1
    assert client.put('/api/reading/studies', json=payload).json()['study'] == study


@pytest.mark.parametrize('change', [dict(page_to=425), dict(material_revision=2), dict(resume_locator=66)])
def test_range_and_revision_cannot_rebind_a_checkpoint(setup, change):
    client, store, payload, *_ = setup
    assert client.put('/api/reading/studies', json={**payload, **change}).status_code in [409, 422]
    assert store.list_studies() == []


@pytest.mark.parametrize('field,value', [('session_id', 'other_session'), ('workspace_id', 'other_workspace'), ('material_id', 'other_material')])
def test_scope_mismatch_is_rejected(setup, field, value):
    client, store, payload, *_ = setup
    assert client.put('/api/reading/studies', json={**payload, field: value}).status_code == 404
    assert store.list_studies() == []


def test_revision_change_keeps_readonly_history_and_blocks_save(setup):
    client, _, payload, manifest, *_ = setup
    study = client.put('/api/reading/studies', json=payload).json()['study']
    manifest.revision = 2
    read = client.get('/api/reading/studies/' + study['study_id']).json()
    assert read['study']['resume_available'] is False
    assert read['entries'][0]['material_revision'] == 1
    assert client.put('/api/reading/studies', json=payload).status_code == 409


def test_deleted_session_or_removed_material_is_not_resumable(setup):
    client, store, payload, _, session, _ = setup
    study = client.put('/api/reading/studies', json=payload).json()['study']
    session.get_session.return_value = None
    assert client.get('/api/reading/studies').json() == {'studies': []}
    assert client.get('/api/reading/studies/' + study['study_id']).status_code == 404
    session.get_session.return_value = {'id': 'session_a'}
    store.remove_material(payload['workspace_id'], payload['material_id'])
    assert client.get('/api/reading/studies').json() == {'studies': []}


def test_actual_answers_require_same_session_revision_and_range(setup):
    client, _, payload, _, _, questions = setup
    study = client.put('/api/reading/studies', json=payload).json()['study']
    rows = [dict(id=7, result='incorrect', session_id='session_a', turn_id='turn1', question_id='q1'),
            dict(id=8, session_id='session_a', turn_id='turn2', question_id='q1'),
            dict(id=9, session_id='session_a', turn_id='turn3', question_id='q1')]
    questions.list_notebook_entries.return_value = {'total': 3, 'items': rows}
    questions.list_assessment_attempts.return_value = [
        {**row, 'visual_context': {'reading_source': {'material_id': payload['material_id'], 'revision': revision, 'locator': locator}}}
        for row,revision,locator in zip(rows,[1,2,1],[58,58,90])
    ]
    result = client.get('/api/reading/studies/' + study['study_id']).json()
    assert result['recorded_answers'] == [{'entry_id': 7, 'result': 'incorrect', 'locator': 58}]
    assert questions.list_notebook_entries.call_args.kwargs['session_ids'] == ['session_a']
    assert result['study']['goals'][0]['self_checked'] is False


def test_simultaneous_windows_have_only_one_winner(setup):
    _, store, payload, *_ = setup
    def save(index):
        try:
            return ChapterStudyStore(store.root).checkpoint(ChapterCheckpoint(**{**payload, 'request_id': f'concurrent_{index}'}))['version']
        except ReadingUpgradeConflict:
            return 'conflict'
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(save, [1, 2]))
    assert sorted(map(str, result)) == ['1', 'conflict']
    assert len(store.entries(ChapterCheckpoint(**payload).study_id)) == 1


def test_permission_denied_does_not_leak_private_studies(setup, monkeypatch):
    client, _, payload, *_ = setup
    study = client.put('/api/reading/studies', json=payload).json()['study']
    def deny(_): raise PermissionError('Not assigned')
    monkeypatch.setattr(api, 'assert_learning_material', deny)
    assert client.get('/api/reading/studies').json()['studies'] == []
    assert client.get('/api/reading/studies/' + study['study_id']).status_code == 403


def test_journal_pagination_retains_all_checkpoints(setup):
    client, store, payload, *_ = setup
    for i in range(32):
        store.checkpoint(ChapterCheckpoint(**{**payload, 'expected_version': i, 'request_id': f'checkpoint_{i:04d}'}))
    sid = ChapterCheckpoint(**payload).study_id
    latest = client.get('/api/reading/studies/' + sid).json()
    assert len(latest['entries']) == 30
    earlier = client.get('/api/reading/studies/' + sid, params={'before_version': latest['next_before_version']}).json()
    assert [row['version'] for row in earlier['entries']] == [2, 1]


def test_exact_lookup_is_not_limited_to_recent_thirty_chapters(setup):
    client, store, payload, *_ = setup
    for page in range(1, 36):
        store.checkpoint(ChapterCheckpoint(**{**payload, 'page_from': page, 'page_to': page, 'resume_locator': page}))
    query={key: payload[key] for key in ['workspace_id', 'session_id', 'material_id', 'material_revision']}
    query.update(page_from=1, page_to=1)
    assert client.get('/api/reading/studies/lookup', params=query).json()['study']['page_from'] == 1
    assert client.get('/api/reading/studies/lookup', params={**query, 'page_from': 100, 'page_to': 100}).json()['study'] is None


def test_account_index_keeps_authoritative_content_workspace_and_failures(setup, monkeypatch):
    client, _, payload, *_ = setup
    client.put('/api/reading/studies', json=payload)
    async def indexes(reader):
        rows=await reader()
        return [{**row, 'content_workspace_id': 'course_a'} for row in rows], ['offline_course']
    monkeypatch.setattr('deeptutor.services.workspace.navigation.read_workspace_indexes', indexes)
    monkeypatch.setattr('deeptutor.multi_user.learning_access.learning_surface_allowed', lambda _: True)
    result=client.get('/api/reading/studies', params={'all_workspaces': True}).json()
    assert result['studies'][0]['content_workspace_id']=='course_a'
    assert result['unavailable_workspaces']==['offline_course']
