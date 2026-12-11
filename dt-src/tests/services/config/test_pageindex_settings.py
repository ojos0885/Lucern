from deeptutor.services.config.runtime_settings import RuntimeSettingsService


def test_retired_cloud_settings_are_not_created_when_loading_the_application(tmp_path):
    store = RuntimeSettingsService(tmp_path, process_env={"PAGEINDEX_API_KEY": "unused-fixture"})
    store.ensure_defaults()
    assert not (tmp_path / "pageindex.json").exists()
