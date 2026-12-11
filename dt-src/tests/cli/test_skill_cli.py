"""Inspect and remove local, account-owned playbooks through the CLI."""

from typer.testing import CliRunner

from deeptutor.services.skill import service
from deeptutor_cli.main import app


def test_list_and_remove_a_local_playbook(tmp_path, monkeypatch):
    root = tmp_path / "skills"
    package = root / "optics"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_text(
        "---\nname: optics\ndescription: Study light\n---\nReflection.", encoding="utf-8"
    )
    local = service.SkillService(root=root, builtin_root=None)
    monkeypatch.setattr(service, "get_skill_service", lambda: local)
    cli = CliRunner()
    result = cli.invoke(app, ["skill", "list"])
    assert result.exit_code == 0, result.output
    assert "optics" in result.output
    assert cli.invoke(app, ["skill", "remove", "optics"]).exit_code == 0
    assert not package.exists()
