"""Fixed answer checks and execution failures; no provider/app calls."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('audit_acceptance', ROOT / 'tools/dt-accept.py')
accept = importlib.util.module_from_spec(spec)
spec.loader.exec_module(accept)
CASES = json.loads((ROOT / 'tools/dt-accept-cases.json').read_text(encoding='utf-8'))['cases']


def case(case_id):
    return next(c for c in CASES if c['id'] == case_id)


def payload(item):
    return {'page': {'basis': 'printed', 'number': item['page']},
            'answers': {k: rule['accepted'][0] for k, rule in item['answer_spec'].items()}}


def answer(data):
    return '最终答案：' + json.dumps(data, ensure_ascii=False)


def result_event(text):
    return json.dumps({'type': 'result', 'metadata': {'response': text}}, ensure_ascii=False)


@pytest.mark.parametrize('item', CASES, ids=lambda c: c['id'])
def test_complete_canonical_answer_passes(item):
    assert accept.evaluate_answer(item, answer(payload(item)))['passed']


@pytest.mark.parametrize('item', CASES, ids=lambda c: c['id'])
def test_each_required_result_is_checked_as_a_whole(item):
    for field in item['answer_spec']:
        data = payload(item)
        data['answers'][field] += '+1'
        check = accept.evaluate_answer(item, answer(data))
        assert not check['passed'] and field in check['missing_fields']


@pytest.mark.parametrize('text', [
    '第316页。答案是999。', '第316页。最终答案：999。',
    '第316页。最终答案：原题 ln(1+x)/x。答案999。',
    '第316页。最终答案：极限为1%。', '第316页。最终答案：极限为1×2。',
    '不是第316页，而是第999页。最终答案：极限为1。',
    'PDF第329.5页。最终答案：极限为1。',
    '第316页。最终答案：极限为1是错误的，正确结果为999。',
])
def test_unstructured_substring_counterexamples_do_not_pass(text):
    assert not accept.evaluate_answer(case('A14'), text, page_offset=13)['passed']


@pytest.mark.parametrize('value', ['1%', '1×2', '1*2', '10', '1+1', '1是错误的，正确结果为999', 1, True, None])
def test_structured_numeric_value_must_be_complete_result_string(value):
    item = case('A14')
    data = payload(item)
    data['answers'][next(iter(data['answers']))] = value
    assert not accept.evaluate_answer(item, answer(data))['passed']


@pytest.mark.parametrize('page', [
    {'basis': 'printed', 'number': 1316}, {'basis': 'printed', 'number': 316.5},
    {'basis': 'printed', 'number': '316'}, {'basis': 'printed', 'number': True},
    {'basis': 'pdf', 'number': 316}, {'basis': 'pdf', 'number': 329.5},
    {'basis': 'unknown', 'number': 316}, {'basis': 'printed', 'number': 316, 'other': 999},
])
def test_page_requires_exact_integer_and_correct_basis(page):
    item = case('A14')
    data = payload(item)
    data['page'] = page
    assert not accept.evaluate_answer(item, answer(data), page_offset=13)['passed']


def test_correct_pdf_offset_and_code_fence_are_supported():
    item = case('A14')
    data = payload(item)
    data['page'] = {'basis': 'pdf', 'number': 329}
    text = 'Final answer:\n```json\n' + json.dumps(data) + '\n```'
    assert accept.evaluate_answer(item, text, page_offset=13)['passed']
    assert not accept.evaluate_answer(item, text)['passed']


def test_missing_geometric_series_and_swapped_partial_derivatives_fail():
    item = case('A16')
    data = payload(item)
    assert len(data['answers']) >= 4
    data['answers'] = {k: v for k, v in data['answers'].items() if v in {'29/33', '41/333'}}
    assert len(data['answers']) == 2
    assert not accept.evaluate_answer(item, answer(data))['passed']
    item = case('A19')
    data = payload(item)
    names = list(data['answers'])
    assert len(names) == 2
    data['answers'][names[0]], data['answers'][names[1]] = data['answers'][names[1]], data['answers'][names[0]]
    assert not accept.evaluate_answer(item, answer(data))['passed']


@pytest.mark.parametrize('mutation', ['duplicate', 'extra', 'trailing', 'nan'])
def test_ambiguous_or_extended_json_does_not_pass(mutation):
    data = payload(case('A14'))
    text = answer(data)
    if mutation == 'duplicate':
        text = text.replace('"answers":', '"answers": {}, "answers":')
    elif mutation == 'extra':
        data['answers']['incorrect_extra_claim'] = '999'
        text = answer(data)
    elif mutation == 'trailing':
        text += '\n但正确结果是999'
    else:
        text = text.replace('316', 'NaN')
    assert not accept.evaluate_answer(case('A14'), text)['passed']


def test_known_wrong_chain_rule_explanation_is_rejected_but_correction_is_allowed():
    final = answer(payload(case('A12')))
    assert not accept.evaluate_answer(case('A12'), '2x cos x——那是sin(x²)的导数。' + final)['passed']
    assert accept.evaluate_answer(case('A12'), '2x cos x不是sin(x²)的导数。' + final)['passed']


def test_tool_result_never_substitutes_for_final_answer(monkeypatch):
    output = json.dumps({'type': 'tool_result', 'metadata': {'text': answer(payload(case('A14')))}})
    monkeypatch.setattr(accept, '_attempt', lambda *a, **k: (output, '', 0))
    result = accept.run_case(case('A14'), kb='fixture', language='zh', timeout=1, retries=0)
    assert result['status'] == 'ERROR' and not result['passed']
    assert result['keyword_hit'] == []


def test_provider_error_and_retries_preserve_first_attempt(monkeypatch):
    attempts = iter([('', '429 rate limit', 1), (result_event(answer(payload(case('A14')))), '', 0)])
    monkeypatch.setattr(accept, '_attempt', lambda *a, **k: next(attempts))
    result = accept.run_case(case('A14'), kb='fixture', language='zh', timeout=1, retries=1, retry_wait=0)
    assert result['passed'] and result['first_attempt_status'] == 'ERROR'
    assert [a['status'] for a in result['attempt_history']] == ['ERROR', 'PASS']


def test_error_event_overrides_exit_zero_and_matching_text(monkeypatch):
    output = result_event(answer(payload(case('A14')))) + '\n' + json.dumps({'type': 'error', 'message': 'provider error'})
    monkeypatch.setattr(accept, '_attempt', lambda *a, **k: (output, '', 0))
    assert accept.run_case(case('A14'), kb='fixture', language='zh', timeout=1, retries=0)['status'] == 'ERROR'


def test_process_launch_error_is_recorded_instead_of_aborting_report(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError('Synthetic executable missing')
    monkeypatch.setattr(accept.subprocess, 'run', unavailable)
    result = accept.run_case(case('A14'), kb='fixture', language='zh', timeout=1, retries=0)
    assert result['status'] == 'ERROR' and result['exit_code'] == -2
    assert result['first_attempt_status'] == 'ERROR' and len(result['attempt_history']) == 1
    assert 'OSError' in result['stderr']


def test_missing_rubric_and_unknown_case_never_report_success(monkeypatch):
    item = {**case('A14'), 'answer_spec': {}}
    assert accept.evaluate_answer(item, answer(payload(case('A14'))))['status'] == 'SKIP'
    monkeypatch.setattr('sys.argv', ['dt-accept.py', '--only', 'DOES_NOT_EXIST', '--dry-run'])
    with pytest.raises(SystemExit) as exc:
        accept.main()
    assert exc.value.code == 2
