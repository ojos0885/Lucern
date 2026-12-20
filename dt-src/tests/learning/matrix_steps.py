"""Validate embedded blanks independently of whole-question choice keys."""

import re

_SLOT = re.compile(r"\{\{\s*([\w-]+)\s*\}\}")
_MATRIX = re.compile(r"\\begin\{([bpv]matrix)\}.*?\\end\{\1\}", re.S)


def matrix_answers(prompt, options, expected):
    """Rebuild from the learner's choices and try every single misplaced cell."""
    (matrix,) = [m[0] for m in _MATRIX.finditer(prompt) if _SLOT.search(m[0])]
    slots = _SLOT.findall(matrix)
    assert len(slots) >= 2 and len(slots) == len(set(slots))
    assert set(slots) == set(options)
    pieces = _SLOT.split(matrix)
    choices = {s: [v.strip() for v in options[s].split("|")] for s in slots}
    for values in choices.values():
        assert len(values) == len(set(values)) >= 2 and all(values)
    pattern = "".join(
        re.escape(text) if i % 2 == 0 else "(" + "|".join(map(re.escape, choices[text])) + ")"
        for i, text in enumerate(pieces)
    )
    match = re.fullmatch(pattern, expected)
    assert match, (matrix, options, expected)
    selected = dict(zip(slots, match.groups(), strict=True))
    wrong = []
    for slot, correct in selected.items():
        for other in choices[slot]:
            if other != correct:
                cells = {**selected, slot: other}
                wrong.append(_SLOT.sub(lambda m: cells[m[1]], matrix))
    assert wrong and expected not in wrong
    return wrong


def check_matrix(step):
    assert step.step_id == "s_matrix_blank" and step.answer_type == "short"
    assert step.expected_answer in step.hints[-1].prompt_zh
    return matrix_answers(step.prompt_zh, step.options, step.expected_answer)


def conclusion(steps):
    """The independent matrix extension follows the main answer in twelve lessons."""
    if steps[-1].step_id == "s_matrix_blank":
        check_matrix(steps[-1])
        assert len(steps) >= 2
        return steps[-2]
    return steps[-1]
