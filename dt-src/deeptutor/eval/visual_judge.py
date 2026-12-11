"""Tier B 4-dimension VLM blind evaluation CLI for Visualizer Kit v2 (lucern.viz_eval.blind.v1)."""

from __future__ import annotations

import argparse
import asyncio
import base64
from decimal import Decimal
from importlib.resources import files
import json
from pathlib import Path
import secrets
from typing import Any

from .budget import EvaluationBudget

SCHEMA = "lucern.viz_eval.blind.v1"
DIMENSIONS = ("pictures", "look", "correct", "specific")
try:
    from deeptutor.agents.loop.pipeline import IMAGE_TOKEN_GUARD_RESERVE
except Exception:  # pragma: no cover - standalone fallback
    IMAGE_TOKEN_GUARD_RESERVE = 4096

OUTPUT_LIMIT = 512
DEFAULT_IMAGE_RATE = 24

_SOURCE_LEAK_MARKERS = ("<!doctype", "<html", "<script", "<style", "data-register=")


def load_blind_cases(split: str) -> list[dict[str, Any]]:
    if split not in {"main", "holdout"}:
        raise ValueError(f"Unsupported blind eval split: {split}")
    name = f"visualizer_blind_{split}.json"
    raw = files("deeptutor.eval").joinpath("fixtures", name).read_text(encoding="utf-8")
    cases = json.loads(raw)
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"Empty blind fixture {name}")
    return cases


def reserve_visual_judge_budget(
    budget: EvaluationBudget,
    *,
    image_count: int = 8,
    text_prompt_tokens: int = 800,
    output_limit: int = OUTPUT_LIMIT,
    rate: int = DEFAULT_IMAGE_RATE,
) -> int:
    """Reserve budget using IMAGE_TOKEN_GUARD_RESERVE * image_count (never raw base64 length)."""
    if image_count < 1:
        raise ValueError("image_count must be >= 1")
    estimated_tokens = image_count * IMAGE_TOKEN_GUARD_RESERVE + max(1, text_prompt_tokens) + max(
        64, output_limit
    )
    return budget.reserve(estimated_tokens * max(1, rate))


def settle_visual_judge_budget(
    budget: EvaluationBudget,
    reservation: int,
    *,
    reserved_ceiling: int,
    actual_tokens: int,
    rate: int = DEFAULT_IMAGE_RATE,
) -> int:
    upper = min(reserved_ceiling, max(0, actual_tokens) * max(1, rate))
    budget.settle(reservation, upper)
    return upper


def permute_blind_pair(
    candidate_a_views: list[str],
    candidate_b_views: list[str],
    *,
    rng: Any | None = None,
) -> tuple[list[str], list[str], dict[str, str]]:
    """Cryptographically permute candidate A/B into anonymous Side 1 / Side 2."""
    chooser = rng or secrets.SystemRandom()
    swap = bool(chooser.randrange(2))
    if swap:
        return (
            list(candidate_b_views),
            list(candidate_a_views),
            {"side_1": "B", "side_2": "A"},
        )
    return (
        list(candidate_a_views),
        list(candidate_b_views),
        {"side_1": "A", "side_2": "B"},
    )


def _ensure_no_source_leak(text: str) -> None:
    lowered = text.lower()
    for marker in _SOURCE_LEAK_MARKERS:
        if marker in lowered:
            raise ValueError(f"Source code marker '{marker}' leaked into blind VLM prompt")


def build_blind_messages(
    case: dict[str, Any],
    side1_views: list[str],
    side2_views: list[str],
) -> tuple[str, list[dict[str, Any]]]:
    """Construct image-only VLM judge messages (strictly zero HTML/CSS/JS source)."""
    if len(side1_views) != 4 or len(side2_views) != 4:
        raise ValueError("Each blind candidate must provide exactly 4 rendered PNG views")

    system_prompt = (
        "You are an impartial visual pedagogy judge. Judge ONLY the rendered screenshots "
        "(1280px light, 1280px dark, 390px light, 390px dark) for Side 1 and Side 2. "
        "Score each side on 4 integer dimensions (1-5): "
        "pictures (diagram carries explanation rather than wall of text), "
        "look (clean typography, hierarchy, zero overflow/invisible text across light/dark/mobile), "
        "correct (mathematical/scientific accuracy and labels), "
        "specific (tailored to the exact topic rather than generic boilerplate). "
        "Return strict JSON only: "
        '{"side_1":{"pictures":int,"look":int,"correct":int,"specific":int},'
        '"side_2":{"pictures":int,"look":int,"correct":int,"specific":int},"rationale":"..."}'
    )
    task_brief = (
        f"Case ID: {case.get('id', '')}\n"
        f"Subject: {case.get('subject', '')} | Language: {case.get('language', '')} | "
        f"Register: {case.get('register', '')}\n"
        f"Title: {case.get('title', '')}\n"
        f"Prompt: {case.get('prompt', '')}\n"
        "First 4 images = Side 1 (1280 light, 1280 dark, 390 light, 390 dark). "
        "Next 4 images = Side 2 (1280 light, 1280 dark, 390 light, 390 dark)."
    )
    _ensure_no_source_leak(system_prompt)
    _ensure_no_source_leak(task_brief)

    content: list[dict[str, Any]] = [{"type": "text", "text": task_brief}]
    for url in [*side1_views, *side2_views]:
        if not isinstance(url, str) or not url.startswith("data:image/png;base64,"):
            raise ValueError("Blind judge requires PNG data URLs")
        content.append({"type": "image_url", "image_url": {"url": url}})

    return system_prompt, [{"role": "user", "content": content}]


def _validate_side_scores(raw_side: Any, label: str) -> dict[str, float]:
    if not isinstance(raw_side, dict):
        raise ValueError(f"Missing score object for {label}")
    parsed: dict[str, float] = {}
    for dim in DIMENSIONS:
        val = raw_side.get(dim)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"Invalid score for {label}.{dim}")
        fval = float(val)
        if not (1.0 <= fval <= 5.0):
            raise ValueError(f"Out-of-range score for {label}.{dim}: {fval}")
        parsed[dim] = fval
    return parsed


def score_blind_verdict(raw_json: str, mapping: dict[str, str]) -> dict[str, Any]:
    """Unblind Side 1 / Side 2 scores back to A / B and apply tie threshold."""
    from deeptutor.agents._shared.json_output import extract_json_object

    obj = extract_json_object(raw_json) if isinstance(raw_json, str) else raw_json
    if not isinstance(obj, dict):
        raise ValueError("Judge did not return a JSON verdict object")

    s1 = _validate_side_scores(obj.get("side_1"), "side_1")
    s2 = _validate_side_scores(obj.get("side_2"), "side_2")
    by_candidate = {
        mapping["side_1"]: s1,
        mapping["side_2"]: s2,
    }
    if "A" not in by_candidate or "B" not in by_candidate:
        raise ValueError("Invalid blind mapping")

    scores_a = by_candidate["A"]
    scores_b = by_candidate["B"]
    total_a = sum(scores_a.values())
    total_b = sum(scores_b.values())
    max_dim_diff = max(abs(scores_a[dim] - scores_b[dim]) for dim in DIMENSIONS)

    if abs(total_a - total_b) <= 1.0 + 1e-9 and max_dim_diff < 2.0 - 1e-9:
        winner = "tie"
    elif total_a > total_b:
        winner = "A"
    else:
        winner = "B"

    return {
        "scores": {"A": scores_a, "B": scores_b},
        "total_a": total_a,
        "total_b": total_b,
        "max_dim_diff": max_dim_diff,
        "winner": winner,
        "rationale": str(obj.get("rationale") or "")[:500],
    }


async def collect_candidate_views_playwright(
    prepared_light_html: str,
    prepared_dark_html: str,
) -> tuple[list[str], dict[str, Any]]:
    """Capture 4 PNG data URLs (1280/390 x light/dark) and 0-token DOM health audit."""
    from playwright.async_api import async_playwright

    view_specs = (
        ("desktop_light", 1280, 800, True, prepared_light_html),
        ("desktop_dark", 1280, 800, True, prepared_dark_html),
        ("mobile_light", 390, 844, False, prepared_light_html),
        ("mobile_dark", 390, 844, False, prepared_dark_html),
    )
    png_urls: list[str] = []
    dom_checks: dict[str, Any] = {"network_requests": 0, "views": {}}

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            for name, width, height, full_page, html in view_specs:
                context = await browser.new_context(viewport={"width": width, "height": height})
                page = await context.new_page()

                def _track_req(req):
                    if req.url.startswith("http://") or req.url.startswith("https://"):
                        dom_checks["network_requests"] += 1

                page.on("request", _track_req)
                await page.set_content(html, wait_until="load")
                await page.wait_for_timeout(150)
                metrics = await page.evaluate(
                    """() => {
                      const doc = document.documentElement;
                      let minFont = 999;
                      document.querySelectorAll('body, p, li, figcaption, button').forEach(el => {
                        const fs = parseFloat(getComputedStyle(el).fontSize || '0');
                        if (fs > 0 && fs < minFont) minFont = fs;
                      });
                      return {
                        scrollWidth: doc.scrollWidth,
                        innerWidth: window.innerWidth,
                        overflow: doc.scrollWidth > window.innerWidth,
                        minFontSize: minFont === 999 ? 0 : minFont,
                      };
                    }"""
                )
                dom_checks["views"][name] = metrics
                png_bytes = await page.screenshot(full_page=full_page, type="png")
                b64 = base64.b64encode(png_bytes).decode("ascii")
                png_urls.append(f"data:image/png;base64,{b64}")
                await context.close()
        finally:
            await browser.close()

    return png_urls, dom_checks


async def judge_blind_pair(
    case: dict[str, Any],
    candidate_a_views: list[str],
    candidate_b_views: list[str],
    *,
    budget: EvaluationBudget,
    client: Any | None = None,
    rng: Any | None = None,
    rate: int = DEFAULT_IMAGE_RATE,
) -> dict[str, Any]:
    """Run one A/B blind VLM evaluation with budget reservation and zero source leak."""
    side1_views, side2_views, mapping = permute_blind_pair(
        candidate_a_views,
        candidate_b_views,
        rng=rng,
    )
    sys_prompt, messages = build_blind_messages(case, side1_views, side2_views)

    text_prompt_tokens = max(
        1,
        len(sys_prompt) // 3 + len(str(messages[0]["content"][0]["text"])) // 3,
    )
    reserved_ceiling = (8 * IMAGE_TOKEN_GUARD_RESERVE + text_prompt_tokens + OUTPUT_LIMIT) * rate
    reservation = reserve_visual_judge_budget(
        budget,
        image_count=8,
        text_prompt_tokens=text_prompt_tokens,
        output_limit=OUTPUT_LIMIT,
        rate=rate,
    )

    if client is None:
        from deeptutor.services.llm.vision_bridge import resolve_vision_client

        client, _ = resolve_vision_client()
    if client is None:
        raise RuntimeError("No vision-capable LLM client configured for Tier B blind judge")

    raw_response = await client.complete(
        "",
        system_prompt=sys_prompt,
        history=messages,
        temperature=0.0,
        max_tokens=OUTPUT_LIMIT,
    )
    actual_tokens = 8 * IMAGE_TOKEN_GUARD_RESERVE + text_prompt_tokens + min(
        OUTPUT_LIMIT, max(64, len(str(raw_response or "")) // 3)
    )
    upper_cost = settle_visual_judge_budget(
        budget,
        reservation,
        reserved_ceiling=reserved_ceiling,
        actual_tokens=actual_tokens,
        rate=rate,
    )
    verdict = score_blind_verdict(str(raw_response or ""), mapping)
    return {
        "id": case["id"],
        "mapping": mapping,
        "upper_micro_usd": upper_cost,
        **verdict,
    }


def main() -> int:
    from deeptutor.runtime.home import get_runtime_home
    from deeptutor.services.file_io import atomic_write_json

    parser = argparse.ArgumentParser(description="M8-B Tier B 4-dim VLM blind judge")
    parser.add_argument("--split", choices=("main", "holdout"), default="main")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--budget-usd", type=Decimal, default=Decimal("2"))
    parser.add_argument("--candidates-dir", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    cases = load_blind_cases(args.split)
    budget = EvaluationBudget(
        args.ledger or (get_runtime_home() / "data/eval/visual_judge.sqlite3"),
        int(args.budget_usd * 1_000_000),
    )

    if args.dry_run or args.candidates_dir is None:
        report = {
            "schema": SCHEMA,
            "tier": "B",
            "split": args.split,
            "dry_run": True,
            "case_count": len(cases),
            "image_token_guard_reserve": IMAGE_TOKEN_GUARD_RESERVE,
            "budget_micro_usd": budget.limit,
            "cases": [
                {"id": c["id"], "subject": c["subject"], "register": c["register"], "status": "READY"}
                for c in cases
            ],
        }
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(args.output, report)
        print(json.dumps({"split": args.split, "cases": len(cases), "dry_run": True}))
        return 0

    async def _run() -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for case in cases:
            cid = case["id"].replace("/", "__")
            pair_file = args.candidates_dir / f"{cid}.json"
            if not pair_file.is_file():
                results.append({"id": case["id"], "status": "INCOMPLETE", "error": "MissingCandidateViews"})
                continue
            payload = json.loads(pair_file.read_text(encoding="utf-8"))
            res = await judge_blind_pair(
                case,
                payload["a_views"],
                payload["b_views"],
                budget=budget,
            )
            res["status"] = "PASS"
            results.append(res)
        return results

    results = asyncio.run(_run())
    report = {
        "schema": SCHEMA,
        "tier": "B",
        "split": args.split,
        "dry_run": False,
        "case_count": len(cases),
        "budget_micro_usd": budget.limit,
        "cases": results,
    }
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(args.output, report)
    else:
        print(json.dumps(report, ensure_ascii=False))
    return int(any(r.get("status") != "PASS" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
