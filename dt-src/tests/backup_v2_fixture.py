"""Exercise the packaged backup engine with test-owned data roots and offline destinations."""

from types import SimpleNamespace

from deeptutor.services.backup import engine


def export_snapshot(home):
    assert (
        engine.cmd_export(
            SimpleNamespace(home=str(home), out=None, profile="full", no_secrets=True)
        )
        == 0
    )
    archive = next((home / "backups").glob("*.zip"))
    return archive, engine.read_manifest(archive)


def restore_snapshot(archive, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    assert (
        engine.cmd_restore(
            SimpleNamespace(
                zip=str(archive),
                home=str(archive.parent.parent),
                into=str(target),
                apply=False,
                force=False,
            )
        )
        == 0
    )
