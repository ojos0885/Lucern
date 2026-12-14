"""Wave 0 contract anchor tests for Lucern Knowledge Sheet Engine."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sqlite3

from jsonschema import Draft202012Validator
import pytest

from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.utils.latex.json_escape import sanitize_latex_json_escapes

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"
GOLDEN_DECK_PATH = ROOT / "tests" / "fixtures" / "knowledge_sheet" / "golden_deck_v1.json"


def _load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _load_golden_deck() -> dict:
    return json.loads(GOLDEN_DECK_PATH.read_text(encoding="utf-8"))


def test_knowledge_sheet_schema_and_golden_fixture_valid() -> None:
    schema = _load_schema()
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)

    deck = _load_golden_deck()
    errors = list(validator.iter_errors(deck))
    assert not errors, f"Golden deck failed Draft 2020-12 validation: {errors}"

    # Verify visual weight budget invariant (Tufte <= 8 core laws per page)
    for page in deck["pages"]:
        core_count = sum(
            1
            for node in page.get("nodes", [])
            for formula in node.get("formulas", [])
            if formula.get("isCoreLaw")
        )
        assert core_count <= 8, f"Page {page['pageId']} exceeds 8 core laws ({core_count})"


@pytest.mark.parametrize(
    "mutator,desc",
    [
        (lambda d: d["pages"][0].__setitem__("primaryArchetype", "rainbow_spaghetti"), "invalid archetype"),
        (lambda d: d["pages"][1]["layoutConfig"].pop("centerAxiomNodeId"), "axiom missing centerAxiomNodeId"),
        (lambda d: d["pages"][2].pop("contrastMatrix"), "matrix missing contrastMatrix"),
        (
            lambda d: d["pages"][0]["nodes"][2]["sourceAnchors"][0].__setitem__("locator", None),
            "verbatim_source with null locator",
        ),
        (
            lambda d: d["pages"][0]["nodes"][2].__setitem__(
                "sourceAnchors",
                [{"materialId": "rm_golden_phys_01", "locator": 12, "groundingType": "ai_synthesis"}],
            ),
            "ai_synthesis with fabricated locator",
        ),
        (
            lambda d: d["pages"][0]["nodes"][2].__setitem__("figureCrop", {"track": "visual_asset"}),
            "visual_asset missing assetId",
        ),
        (
            lambda d: d["pages"][0]["nodes"][2].__setitem__("figureCrop", {"track": "zero_vlm", "locator": 12}),
            "zero_vlm missing bboxNorm",
        ),
        (
            lambda d: d["pages"][2]["contrastMatrix"]["groups"][0]["rows"][0].__setitem__(
                "cellTones", {"bias": "rainbow"}
            ),
            "invalid cellTones enum",
        ),
    ],
)
def test_knowledge_sheet_schema_rejects_malformed_inputs(mutator, desc: str) -> None:
    validator = Draft202012Validator(_load_schema())
    candidate = copy.deepcopy(_load_golden_deck())
    mutator(candidate)
    errors = list(validator.iter_errors(candidate))
    assert errors, f"Expected schema rejection for: {desc}"


def test_json_escape_protects_new_knowledge_sheet_latex_fields() -> None:
    raw = (
        '{"conditionLatex": "\\frac{1}{2}\\tan\\theta \\neq \\rho", '
        '"clozeMaskLatex": "\\text{空}\\cdot\\beta + \\right", '
        '"keyResultLatex": "\\frac{h+d}{d}mg = 1300\\text{ N}"}'
    )
    repaired = sanitize_latex_json_escapes(raw)
    parsed = json.loads(repaired)
    assert parsed["conditionLatex"] == r"\frac{1}{2}\tan\theta \neq \rho"
    assert parsed["clozeMaskLatex"] == r"\text{空}\cdot\beta + \right"
    assert parsed["keyResultLatex"] == r"\frac{h+d}{d}mg = 1300\text{ N}"
    for value in parsed.values():
        assert "\f" not in value
        assert "\t" not in value
        assert "\r" not in value
        assert "\b" not in value


def test_catalog_store_migrates_knowledge_sheet_decks_on_fresh_and_legacy_v4_db(tmp_path: Path) -> None:
    # 1. Fresh DB creates table + index immediately
    store = ReadingCatalogStore(root=tmp_path / "fresh")
    with sqlite3.connect(store.db_path) as conn:
        names = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema")}
    assert "knowledge_sheet_decks" in names
    assert "idx_ks_decks_material" in names

    # 2. Simulate an existing v4 DB that predates knowledge_sheet_decks
    legacy_dir = tmp_path / "legacy"
    legacy_store = ReadingCatalogStore(root=legacy_dir)
    with sqlite3.connect(legacy_store.db_path) as conn:
        conn.execute("DROP INDEX IF EXISTS idx_ks_decks_material")
        conn.execute("DROP TABLE IF EXISTS knowledge_sheet_decks")
        conn.commit()

    # Re-opening ReadingCatalogStore must detect missing objects via _schema_ready() and auto-migrate
    reopened = ReadingCatalogStore(root=legacy_dir)
    with sqlite3.connect(reopened.db_path) as conn:
        names_after = {row[0] for row in conn.execute("SELECT name FROM sqlite_schema")}
        cols = {row[1] for row in conn.execute("PRAGMA table_info(knowledge_sheet_decks)")}
    assert "knowledge_sheet_decks" in names_after
    assert "idx_ks_decks_material" in names_after
    assert {"deck_id", "workspace_id", "primary_material_id", "storage_rel_path", "active_ai_rev"}.issubset(cols)
