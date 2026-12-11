"""Use an exact local verdict whenever the requested result is objectively testable."""


def deterministic(observed, expected):
    if type(observed) is not type(expected):
        return False
    if isinstance(expected, float):
        return abs(observed - expected) <= 0.00011
    return observed == expected


def binary_vote(content):
    """Accept only an explicit JSON boolean from the independent judge."""
    from deeptutor.utils.json_parser import parse_json_response

    vote = parse_json_response(str(content or ""), fallback=None)
    if not isinstance(vote, dict) or type(vote.get("pass")) is not bool:
        raise ValueError("Judge did not return a binary verdict")
    return vote["pass"]
