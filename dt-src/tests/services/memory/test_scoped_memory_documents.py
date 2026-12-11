"""Exercise scoped file migration, interrupted writes and all memory edit surfaces."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from deeptutor.services.cognition import memory_documents
from deeptutor.services.cognition.memory_claims import MemoryScope
from deeptutor.services.cognition.store import resolve_or_mint_kc
from deeptutor.services.memory import paths
from deeptutor.services.memory import temporal_cognition as temporal
from deeptutor.services.memory.consolidator.modes._runtime import write_doc_atomic
from deeptutor.services.memory.document import parse
from deeptutor.services.memory.store import MemoryStore


@pytest.fixture
def scoped(tmp_path, monkeypatch):
    value = SimpleNamespace(workspace="lab")

    def active():
        return MemoryScope("learner", value.workspace, tmp_path / "ledger.db", None)

    monkeypatch.setattr(MemoryScope, "current", classmethod(lambda cls: active()))
    monkeypatch.setattr(paths, "memory_root", lambda: tmp_path / "memory")
    monkeypatch.setattr(
        "deeptutor.services.workspace.context.current_workspace_id", lambda: value.workspace
    )
    return value, active, MemoryStore()


def test_first_read_in_second_workspace_partitions_legacy(scoped):
    value, active, store = scoped
    path = paths.l3_file("profile")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Profile\n\n## Notes\n- Use short examples.\n- Previously struggled with fractions.\n",
        encoding="utf8",
    )
    assert "struggled" not in store.read_raw("L3", "profile")
    assert "short examples" in store.read_raw("L3", "profile")
    value.workspace = "default"
    assert "struggled with fractions" in store.read_raw("L3", "profile")
    assert "struggled" not in store.read_l3_concat(["profile"])


def test_journal_recovers_interrupted_pair_and_keeps_entry_identity(scoped, monkeypatch):
    value, active, store = scoped
    asyncio.run(store.add_entry("L3", "profile", text="Use shorter problems."))
    general = paths.l3_file("profile")
    real = memory_documents.atomic_write_text

    def interrupt(path, txt):
        if path == general:
            raise OSError("simulated interruption between files")
        return real(path, txt)

    with monkeypatch.context() as patch:
        patch.setattr(memory_documents, "atomic_write_text", interrupt)
        with pytest.raises(OSError, match="interruption"):
            asyncio.run(
                store.add_entry("L3", "profile", text="Previously struggled with fractions.")
            )
    value.workspace = "physics"
    assert "struggled" not in store.read_raw("L3", "profile")
    assert "shorter" in store.read_raw("L3", "profile")
    value.workspace = "lab"
    docs = store.read_doc("L3", "profile").all_entries()
    local = next(e for e in docs if "fractions" in e.text)
    assert (
        asyncio.run(
            store.update_entry("L3", "profile", local.id, text="Prefer practice with diagrams.")
        )["id"]
        == local.id
    )
    value.workspace = "physics"
    assert "diagrams" not in store.read_raw("L3", "profile")


@pytest.mark.parametrize("ingress", ["raw", "add", "update", "preview", "tool", "consolidator"])
def test_memory_write_surfaces_retain_original_on_overlong_observation(scoped, ingress):
    value, active, store = scoped
    entry = asyncio.run(store.add_entry("L3", "preferences", text="Use diagrams."))
    before = store.read_raw("L3", "preferences")
    long_text = "Ordinary study observation. " * 16
    ref = "chat:01HZK4AAAAAAAAAAAAAAAAAAAA"
    if ingress == "preview":
        report = asyncio.run(
            store.apply_ops_payload(
                "L3",
                "preferences",
                [{"op": "add", "section": "Notes", "text": long_text, "refs": [ref]}],
            )
        )
        assert not report.accepted
    elif ingress == "tool":
        report = asyncio.run(store.write_preference(op="add", text=long_text, trace_id=ref))
        assert not report.accepted
    else:
        with pytest.raises(ValueError):
            if ingress == "raw":
                asyncio.run(store.overwrite_doc("L3", "preferences", "- " + long_text))
            elif ingress == "add":
                asyncio.run(store.add_entry("L3", "preferences", text=long_text))
            elif ingress == "update":
                asyncio.run(store.update_entry("L3", "preferences", entry["id"], text=long_text))
            else:
                doc = parse(before)
                doc.all_entries()[0].text = long_text
                asyncio.run(write_doc_atomic(paths.l3_file("preferences"), doc))
    assert store.read_raw("L3", "preferences") == before
    with active().connect() as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM memory_claims_index WHERE arbitration_status='quarantined_overclaim'"
            ).fetchone()[0]
            == 1
        )


def test_historical_temporal_keys_resolve_and_unverified_single_mastery_stays_out(scoped):
    value, active, store = scoped
    value.workspace = "default"
    with active().connect() as conn:
        kc = resolve_or_mint_kc(
            conn,
            user_id="learner",
            workspace_id="default",
            label="Physical measurement",
            path_id="path-1",
            objective_id="kp_0_1",
        )
    keys = ["kp:path-1:kp_0_1", "concept_9eabd5042f30", "vector_addition"]
    raw = {
        "edges": [
            dict(
                edge_id="old" + str(i),
                concept_key=k,
                concept_label=label,
                epistemic_state=state,
                valid_from="2020-03-04T12:00:00Z",
                surface="quiz",
            )
            for i, (k, label, state) in enumerate(
                zip(
                    keys,
                    ["Measurement", "积分", "Vector addition"],
                    ["fragile", "misconception", "mastered"],
                    strict=True,
                )
            )
        ]
    }
    file = temporal.temporal_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(raw), encoding="utf8")
    for _ in range(2):
        assert {e.edge_id for e in temporal.load_temporal_edges()} == {"old0", "old1"}
    with active().connect() as conn:
        ids = dict(
            conn.execute(
                "SELECT alias_norm,kc_id FROM kc_aliases WHERE alias_kind='temporal_key'"
            ).fetchall()
        )
        assert ids[keys[0]] == kc and set(ids) == set(keys)
        assert (
            conn.execute(
                "SELECT display_name FROM cognitive_kcs WHERE kc_id=?", (ids[keys[1]],)
            ).fetchone()[0]
            == "积分"
        )
    assert "当前理解薄弱" in temporal.format_temporal_cognition_for_prompt(language="zh")
    assert json.loads(file.read_text(encoding="utf8")) == raw
