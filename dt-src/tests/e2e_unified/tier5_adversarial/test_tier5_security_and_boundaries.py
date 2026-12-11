"""Tier 5 Adversarial Probes: BlockNote URL Sanitization & Asset Ref Parsing."""

from __future__ import annotations

import pytest


class TestBlockNoteSecurity:
    def test_blocknote_preview_url_backslash_open_redirect_and_traversal(self):
        from deeptutor.notes.blocks import validate_blocks

        for bad in ["/\\evil.com/phish.png", "/api/a\\..\\..\\secret"]:
            with pytest.raises(ValueError, match="previewUrl"):
                validate_blocks(
                    [{"id": "b1", "type": "academicAsset", "props": {"assetId": "asset_1234", "previewUrl": bad}}]
                )

    def test_blocknote_preview_url_control_chars_percent_encoding_and_safe_link(self):
        from deeptutor.notes.blocks import (
            _safe_academic_preview_url,
            blocks_to_markdown,
            safe_link,
            validate_blocks,
        )

        bad_preview_urls = [
            "/\t/evil.com/x.png",
            "/\n/evil.com/x.png",
            "/\r/evil.com/x.png",
            "/%5cevil.com/x.png",
            "/%5Cevil.com/x.png",
            "/api/%2e%2e/secret",
            "/api/..%2fsecret",
            "/api/..%5csecret",
        ]
        for bad in bad_preview_urls:
            with pytest.raises(ValueError, match="previewUrl"):
                validate_blocks(
                    [{"id": "b1", "type": "academicAsset", "props": {"assetId": "asset_1234", "previewUrl": bad}}]
                )
            assert _safe_academic_preview_url(bad) == ""
            md = blocks_to_markdown(
                [{"id": "b1", "type": "academicAsset", "props": {"assetId": "asset_1234", "previewUrl": bad}}]
            )
            assert "evil.com" not in md
            assert "secret" not in md
            assert md == "<!-- lucern-asset:asset_1234@1 -->\n![asset_1234]()"

        valid_percent_url = "/api/notes/assets/fig%201.png"
        validate_blocks(
            [{"id": "b1", "type": "academicAsset", "props": {"assetId": "asset_1234", "previewUrl": valid_percent_url}}]
        )
        assert _safe_academic_preview_url(valid_percent_url) == valid_percent_url

        assert safe_link("/\\evil.com") is False
        assert safe_link("/\t/evil.com/x.png") is False
        assert safe_link("/\n/evil.com/x.png") is False
        assert safe_link("/\r/evil.com/x.png") is False
        assert safe_link("https://example.com/a%20b") is True

    def test_extract_academic_asset_refs_ignores_fenced_code_blocks(self):
        from deeptutor.notes.blocks import extract_academic_asset_refs

        md = "Real text.\n\n```markdown\n<!-- lucern-asset:fake_code_asset_9999 -->\n```\n"
        assert "fake_code_asset_9999" not in [r[1] for r in extract_academic_asset_refs(content=md)]
