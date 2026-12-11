from types import SimpleNamespace

from deeptutor.api.routers import reading


def test_navigation_history_uses_saved_position_and_only_granted_materials(monkeypatch):
    monkeypatch.setattr(reading, '_assigned_material_ids', lambda: {'allowed', 'import-only'})
    monkeypatch.setattr(reading, '_material_knowledge_base', lambda _id: (_ for _ in ()).throw(AssertionError('Navigation must not discover KBs')))
    calls = []
    def saved_position(material_id, *, content_id=None):
        calls.append(material_id)
        return SimpleNamespace(updated_at=123) if material_id == 'allowed' else None
    monkeypatch.setattr(reading, '_store', lambda: SimpleNamespace(saved_position=saved_position))
    row = SimpleNamespace(to_dict=lambda: {'active_material_id': 'private', 'updated_at': 999, 'tabs': [
        {'material': {'material_id': key, 'status': 'ready'}} for key in ['private', 'allowed', 'import-only']
    ]})
    result = reading._workspace_payload(row, navigation=True)
    assert result['last_studied_at'] == 123
    assert result['active_material_id'] is None
    assert calls == ['allowed', 'import-only']
    assert 'private' not in str(result)


def test_imported_textbook_without_position_has_no_study_timestamp(monkeypatch):
    monkeypatch.setattr(reading, '_assigned_material_ids', lambda: None)
    monkeypatch.setattr(reading, '_store', lambda: SimpleNamespace(saved_position=lambda _id, **kwargs: None))
    row = SimpleNamespace(to_dict=lambda: {'updated_at': 999, 'tabs': [{'material': {'material_id': 'book', 'status': 'ready'}}]})
    assert reading._workspace_payload(row, navigation=True)['last_studied_at'] == 0
