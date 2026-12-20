"""Layout defaults must not inflate the solver's automatic repair rate."""

import pytest

from deeptutor.agents.visualize.utils import audit_visualization_payload


@pytest.mark.parametrize("head", ["", "<head></head>", "<head><title>Plot</title></head>"])
@pytest.mark.parametrize(
    "body", ["<p>速度与时间</p>", "<p>$12 or $17</p>", '<p title="$x<t$">ok</p>']
)
def test_embedded_layout_is_idempotent_and_does_not_claim_a_repair(head, body):
    html = f"<!doctype html><html>{head}<body>{body}</body></html>"
    first = audit_visualization_payload(html, "html")
    second = audit_visualization_payload(first.normalized_payload, "html")
    assert first.ok and second.ok
    assert not first.auto_repaired and not second.auto_repaired
    assert first.normalized_payload == second.normalized_payload
    assert first.normalized_payload.count('name="viewport"') == 1
    assert body in first.normalized_payload


@pytest.mark.parametrize("delim", ["$", "$$"])
def test_report_distinguishes_rejection_repair_and_clean_recheck(delim):
    html = f"<!doctype html><html><body><p>{delim}x<y{delim}</p></body></html>"
    first = audit_visualization_payload(html, "html", attempt=1)
    assert not first.ok and not first.auto_repaired
    assert "x<y" in first.normalized_payload
    fixed = audit_visualization_payload(html, "html", attempt=2)
    assert fixed.ok and fixed.auto_repaired and "x&lt;y" in fixed.normalized_payload
    verified = audit_visualization_payload(fixed.normalized_payload, "html", attempt=1)
    assert verified.ok and not verified.auto_repaired
