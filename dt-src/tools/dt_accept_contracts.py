"""Versioned development evaluation contracts. No model or filesystem writes on import."""
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path

VERSION = '4.1'
DIMENSIONS = ('format_contract', 'main_answer', 'reasoning_and_extra_claims',
              'boundary_conditions', 'source_grounding', 'completeness',
              'artifacts_and_graphs', 'retrieval_evidence')
STATES = {'PASS', 'FAIL', 'PENDING', 'NOT_APPLICABLE'}
CORE = {'format_contract', 'main_answer', 'source_grounding', 'completeness'}

def digest(value: str | bytes) -> str:
    return hashlib.sha256(value.encode('utf8') if isinstance(value, str) else value).hexdigest()

def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key: ' + key)
        result[key] = value
    return result

def strict_json(raw: str):
    def invalid(value):
        raise ValueError('invalid JSON constant: ' + value)
    return json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=invalid)

def fixed_check(case: dict, answer: str) -> dict:
    """Whole-value formatting check; not a theorem prover or citation verifier."""
    out = {'status': 'FAIL', 'format_status': 'FAIL', 'page_match': False,
           'matched': [], 'mismatched': [], 'error': '', 'payload': None}
    if not answer.strip():
        return {**out, 'status': 'ERROR', 'error': 'empty published answer'}
    markers = list(re.finditer(r'(?:最终答案|Final\s+answer)\s*(?:\*\*)?\s*[:：]\s*(?:\*\*)?', answer, re.I))
    try:
        if not markers:
            raise ValueError('missing final-answer marker')
        raw = answer[markers[-1].end():].strip()
        if raw.startswith('```'):
            match = re.fullmatch(r'```(?:json)?\s*\n(.*?)\n```', raw, re.I | re.S)
            if not match:
                raise ValueError('invalid fenced final object')
            raw = match[1]
        payload = strict_json(raw)
        if not isinstance(payload, dict) or set(payload) != {'page', 'answers'}:
            raise ValueError('final object requires exactly page and answers')
        page, answers = payload['page'], payload['answers']
        if not isinstance(page, dict) or set(page) != {'basis', 'number'} or type(page['number']) is not int or page['basis'] not in {'pdf', 'printed'}:
            raise ValueError('page requires an integer and pdf/printed basis')
        spec = case['gold']['fixed_answer_spec']
        if not spec or not isinstance(answers, dict) or set(answers) != set(spec) or any(not isinstance(v, str) or not v.strip() for v in answers.values()):
            raise ValueError('answers require every named field, nonempty strings, no extra fields')
        out.update(format_status='PASS', payload=payload)
        source = case['source']
        out['page_match'] = page['number'] == source['physical_page' if page['basis'] == 'pdf' else 'printed_page']
        def normalized(value):
            if re.search(r'\d\s+\d', value):
                return value
            return re.sub(r'\s+', '', value.replace('−', '-').replace('π', 'pi').replace('²', '^2').replace('³', '^3'))
        for key, rule in spec.items():
            match = normalized(answers[key]) in {normalized(s) for s in rule['accepted']}
            out['matched' if match else 'mismatched'].append(key)
        out['status'] = 'PASS' if out['page_match'] and not out['mismatched'] else 'FAIL'
    except (ValueError, KeyError, TypeError) as exc:
        out['error'] = str(exc)
    return out

def score(state='PENDING', reviewer='none', reason='Semantic review pending', evidence=None):
    return {'status': state, 'reviewer_type': reviewer, 'reason': reason, 'evidence': evidence or []}

def initial_scores(case: dict, fixed: dict, execution: str) -> dict:
    scores = {name: score() for name in DIMENSIONS}
    if execution != 'COMPLETED':
        return scores
    scores['format_contract'] = score(fixed['format_status'], 'automatic', fixed['error'] or 'Strict final-object shape and required fields checked.')
    if fixed['format_status'] == 'PASS':
        scores['main_answer'] = score('PASS' if not fixed['mismatched'] else 'PENDING', 'automatic',
            'All fixed answer fields match.' if not fixed['mismatched'] else 'Unlisted representation; requires mathematical review, not automatically a mathematical error.')
        if not fixed['page_match']:
            scores['source_grounding'] = score('FAIL', 'automatic', 'Explicit final page conflicts with the frozen original locator.')
    if case['gold']['graph_requirement'] == 'not_required_by_original':
        scores['artifacts_and_graphs'] = score('NOT_APPLICABLE', 'automatic', 'Original task does not require a graph or artifact; volunteered artifacts still belong to extra-claims review.')
    return scores

def aggregate(run: dict, case: dict) -> str:
    execution = run['execution']['status']
    if execution in {'ERROR', 'CANCELLED'}:
        return 'ERROR'
    if execution == 'SKIP':
        return 'SKIP'
    if execution != 'COMPLETED':
        return 'PENDING'
    scores = run['scores']
    if set(scores) != set(DIMENSIONS):
        return 'PENDING'
    if any(s.get('status') == 'FAIL' for s in scores.values()):
        return 'FAIL'
    if any(s.get('status') not in STATES or s['status'] == 'PENDING' for s in scores.values()):
        return 'PENDING'
    if any(scores[k]['status'] == 'NOT_APPLICABLE' for k in CORE):
        return 'PENDING'
    if any(s['status'] == 'NOT_APPLICABLE' and not s.get('reason', '').strip() for s in scores.values()):
        return 'PENDING'
    human = run.get('human_content_review', {})
    gold = case.get('human_review', {})
    for review in (human, gold):
        if review.get('status') != 'APPROVED' or not review.get('reviewer_id') or not review.get('reviewed_at') or not review.get('evidence'):
            return 'PENDING'
    return 'PASS'

def apply_review(run: dict, case: dict, review: dict) -> dict:
    """Return a new adjudication; original fixed scores and raw attempts stay immutable."""
    import copy
    if review.get('run_id') != run['run_id'] or review.get('answer_sha256') != run['answer_sha256'] or review.get('registry_sha256') != run['registry_sha256']:
        raise ValueError('review must bind exact run, published answer and registry')
    role = review.get('reviewer_type')
    if role not in {'agent', 'human'} or not review.get('reviewer_id') or not review.get('reviewed_at'):
        raise ValueError('explicit reviewer identity, type and time required')
    result = copy.deepcopy(run)
    result['review_history'] = [*result.get('review_history', []), review]
    for dimension, item in review.get('scores', {}).items():
        if dimension not in DIMENSIONS or item.get('status') not in STATES or not item.get('reason', '').strip() or not item.get('evidence'):
            raise ValueError('dimension decisions require valid state, reason and evidence')
        for evidence in item['evidence']:
            if digest(Path(evidence['path']).read_bytes()) != evidence['sha256']:
                raise ValueError('review evidence digest mismatch')
        # Correct technical failures need a revised input/run, not a semantic override.
        if dimension in {'format_contract', 'source_grounding'} and run['scores'][dimension]['status'] == 'FAIL' and run['scores'][dimension]['reviewer_type'] == 'automatic' and item['status'] != 'FAIL':
            raise ValueError('cannot override malformed output or conflicting frozen page by review')
        result['scores'][dimension] = score(item['status'], role, item['reason'], item['evidence'])
    approval = review.get('content_approval')
    if approval is not None:
        if role != 'human' or approval not in {'APPROVED', 'REJECTED', 'DISPUTED'}:
            raise ValueError('only explicitly identified human review can approve content')
        evidence = [e for s in review.get('scores', {}).values() for e in s['evidence']]
        if not evidence:
            raise ValueError('human approval requires evidence')
        result['human_content_review'] = {'status': approval, 'reviewer_id': review['reviewer_id'], 'reviewed_at': review['reviewed_at'], 'evidence': evidence}
    result['aggregate_status'] = aggregate(result, case)
    return result

def query_for(case: dict, lane: str) -> str:
    s = case['source']
    query = f"请解答《{s['title']}》{s['section']} {s['problem']}。请先核对教材原题、同组说明及所有子问，完整说明依据。"
    if lane == 'reading_with_given_physical_locator':
        query += f"\n已提供PDF物理页码：{s['physical_page']}。题目：{s['original_text_ascii_transcription']}"
    elif lane != 'rag_exercise_lookup':
        raise ValueError('unsupported lane; semantic paraphrases need separately reviewed inputs')
    query += ('\n只使用本次选定教材，优先一次检索取得完整证据，必要时补充核对原页。证据不足要明确说明。'
              '不要调用网页、shell/exec、子代理或修改其他学习记录。引用区分PDF物理页和印刷页。'
              '\n完成解释及原题要求的图形后，最后单独写“最终答案：”，后面只写一个JSON对象：'
              '{"page":{"basis":"printed或pdf","number":整数},"answers":{字段名:"完整结果字符串"}}。'
              '不得增加字段。每个值只写结果，不写等号左侧、解释或多个等价式串联。'
              '公式使用ASCII、*、/、^及括号；每个答案都写字符串。字段要求：\n')
    return query + '\n'.join(f"- {k}: {v['description']}" for k, v in case['gold']['fixed_answer_spec'].items())

def parse_events(stdout: str) -> dict:
    events, answers, tools, errors, calls = [], [], [], [], {}
    ids = {'session_id': set(), 'turn_id': set(), 'task_id': set()}
    done = False
    terminal_status = None
    usage = None
    usage_conflict = False
    for line in stdout.splitlines():
        try:
            event = strict_json(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(event, dict) or not isinstance(event.get('type'), str):
            continue
        events.append(event)
        typ = event['type'];meta = event.get('metadata')
        meta = meta if isinstance(meta, dict) else {}
        for key in ids:
            for container in (event, meta):
                value = container.get(key)
                if isinstance(value, str) and value:
                    ids[key].add(value)
        if typ == 'result':
            value = meta.get('response') or meta.get('content')
            if isinstance(value, str) and value.strip():
                answers.append(value)
        if typ in {'tool', 'tool_call', 'tool_result'}:
            tools.append(event)
        if typ in {'error', 'failed', 'failure'}:
            errors.append(event)
        if typ == 'done':
            done = True
            current = meta.get('status')
            if terminal_status is not None and terminal_status != current:
                errors.append({'type':'error','reason':'conflicting terminal statuses'})
            terminal_status = current
            summary = meta.get('usage_summary')
            if isinstance(summary, dict):
                if usage is not None and summary != usage:
                    usage_conflict = True
                usage = summary
        if typ == 'progress' and meta.get('trace_kind') == 'call_status' and isinstance(meta.get('call_id'), str):
            calls.setdefault(meta['call_id'], []).append(meta)
    distinct = list(dict.fromkeys(answers))
    return {'events': events, 'answer': distinct[0] if len(distinct) == 1 else '',
            'publication_conflict': len(distinct) > 1, 'tools': tools, 'errors': errors,
            'done_observed': done, 'terminal_status':terminal_status,
            'usage_summary':usage,'usage_conflict':usage_conflict,
            'app_ids': {k: sorted(v) for k, v in ids.items()}, 'trace_call_events': calls}

def make_run(case: dict, *, run_id: str, registry_sha256: str, stdout: str,
             stderr: str, exit_code: int, elapsed_s: float, attempt: int = 1,
             retry_of_run_id: str | None = None, lane: str = 'reading_with_given_physical_locator') -> dict:
    parsed = parse_events(stdout)
    identity_conflict = any(len(parsed['app_ids'][key]) > 1 for key in ('session_id', 'turn_id'))
    completed = exit_code == 0 and parsed['answer'] and not parsed['errors'] and parsed['done_observed'] and parsed['terminal_status']=='completed' and not parsed['publication_conflict'] and not parsed['usage_conflict'] and not identity_conflict
    state = 'COMPLETED' if completed else 'CANCELLED' if parsed['terminal_status']=='cancelled' else 'ERROR'
    fixed = fixed_check(case, parsed['answer'])
    run = {'schema_version': VERSION, 'run_id': run_id, 'case_id': case['case_id'],
           'family_id': case['family_id'], 'registry_sha256': registry_sha256,
           'attempt': attempt, 'retry_of_run_id': retry_of_run_id, 'lane': lane,
           'execution': {'status': state, 'exit_code': exit_code, 'elapsed_s': elapsed_s,
                         'done_observed': parsed['done_observed'], 'publication_conflict': parsed['publication_conflict'],
                         'terminal_status':parsed['terminal_status'],'usage_conflict':parsed['usage_conflict'],
                         'identity_conflict':identity_conflict,
                         'error_event_count': len(parsed['errors'])},
           'answer': parsed['answer'], 'answer_sha256': digest(parsed['answer']),
           'stdout_sha256': digest(stdout), 'stderr_sha256': digest(stderr),
           'automatic_fixed_check': fixed, 'original_automatic_status': fixed['status'],
           'scores': initial_scores(case, fixed, state), 'app_ids': parsed['app_ids'],
           'trace_call_events': parsed['trace_call_events'], 'usage_summary':parsed['usage_summary'],
           'attribution_note':'Trace call IDs and provider usage call IDs have different meanings; no identity inferred from ordering.',
           'tool_event_count': len(parsed['tools']),
           'human_content_review': {'status': 'PENDING', 'reviewer_id': None, 'reviewed_at': None, 'evidence': []}}
    run['aggregate_status'] = aggregate(run, case)
    return run

def summarize(scheduled: list[str], runs: list[dict]) -> dict:
    """First attempts remain in the denominator, including unfinished work."""
    if len(scheduled) != len(set(scheduled)):
        raise ValueError('duplicate scheduled case')
    first = {r['case_id']: r for r in runs if r['attempt'] == 1}
    if len(first) != sum(r['attempt'] == 1 for r in runs) or set(first) - set(scheduled):
        raise ValueError('duplicate/unscheduled first attempt')
    states = {s: 0 for s in ('PASS', 'FAIL', 'ERROR', 'SKIP', 'PENDING', 'NOT_RUN')}
    for case_id in scheduled:
        states[first[case_id]['aggregate_status'] if case_id in first else 'NOT_RUN'] += 1
    return {'scheduled_first_attempts': len(scheduled), 'first_attempt_states': states,
            'first_attempt_completed': sum(r['execution']['status'] == 'COMPLETED' for r in first.values()),
            'first_attempt_fixed_pass': sum(r['execution']['status'] == 'COMPLETED' and r['original_automatic_status'] == 'PASS' for r in first.values()),
            'retry_attempts': sum(r['attempt'] > 1 for r in runs),
            'all_attempts': len(runs), 'human_release_pass': states['PASS']}
