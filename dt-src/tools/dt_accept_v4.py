"""Opt-in dt-accept registry runner. New run directories only; append-only attempts."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
from dt_accept_contracts import VERSION, digest, strict_json, query_for, make_run, summarize, apply_review

def write_new(path: Path, data):
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())

def invoke(command: list[str], *, cwd: Path, timeout: int):
    started = time.monotonic()
    try:
        p = subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                           encoding='utf8', errors='replace', timeout=timeout,
                           env=dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1'),
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return p.stdout, p.stderr, p.returncode, time.monotonic()-started
    except subprocess.TimeoutExpired as exc:
        # An interrupted client does not establish cancellation in the server/provider.
        raw = exc.stdout or ''
        if isinstance(raw, bytes):
            raw = raw.decode('utf8', errors='replace')
        return raw, 'client timeout; remote outcome uncertain; automatic retry disabled', -1, time.monotonic()-started
    except OSError as exc:
        return '', f'process launch failed: {type(exc).__name__}: {exc}', -2, time.monotonic()-started

def retry_allowed(run: dict, stderr: str, stdout: str) -> bool:
    # Only explicit terminal provider rejections before any answer/tool are retryable.
    if run['execution']['exit_code'] < 0 or run['answer'] or run['tool_event_count']:
        return False
    if run['execution']['status'] != 'ERROR' or not run['execution']['error_event_count']:
        return False
    return bool(re.search(r'\b429\b|\b50609\b|rate.?limit|system is too busy', stderr+'\n'+stdout, re.I))

def main(argv=None):
    parser = argparse.ArgumentParser(description='Versioned development evaluation; automatic checks do not grant human acceptance.')
    parser.add_argument('--registry', required=True)
    parser.add_argument('--only', default='')
    parser.add_argument('--lane', choices=['reading_with_given_physical_locator','rag_exercise_lookup'], default='reading_with_given_physical_locator')
    parser.add_argument('--kb', default='')
    parser.add_argument('--language', default='zh')
    parser.add_argument('--run-dir')
    parser.add_argument('--python', default=sys.executable)
    parser.add_argument('--app-root', default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--app-manifest')
    parser.add_argument('--model-tag', default='')
    parser.add_argument('--corpus-tag', default='')
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--retries', type=int, default=0)
    parser.add_argument('--retry-wait', type=int, default=20)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--review', help='Offline adjudication JSON; never invokes a model')
    parser.add_argument('--attempt-record')
    parser.add_argument('--review-output')
    args = parser.parse_args(argv)
    if args.timeout <= 0 or not 0 <= args.retries <= 2 or not 0 <= args.retry_wait <= 60:
        parser.error('timeout>0, retries 0..2, retry-wait 0..60 required')
    raw = Path(args.registry).read_bytes();registry = strict_json(raw.decode('utf8'))
    cases = registry['cases']
    if len({c['case_id'] for c in cases}) != len(cases):
        parser.error('duplicate case IDs')
    if args.review:
        if args.execute or not args.attempt_record or not args.review_output:
            parser.error('review requires attempt-record and review-output, without execute')
        run = strict_json(Path(args.attempt_record).read_text(encoding='utf8'))
        if run['registry_sha256'] != digest(raw):
            parser.error('attempt registry digest mismatch')
        case = next((c for c in cases if c['case_id'] == run['case_id']), None)
        if case is None:
            parser.error('attempt case missing from registry')
        review = strict_json(Path(args.review).read_text(encoding='utf8'))
        revised = apply_review(run, case, review)
        write_new(Path(args.review_output), revised)
        print(json.dumps({'mode':'OFFLINE_ADJUDICATION','aggregate_status':revised['aggregate_status'],'original_automatic_status':revised['original_automatic_status']}))
        return 0 if revised['aggregate_status']=='PASS' else 1 if revised['aggregate_status']=='FAIL' else 3
    if args.only:
        wanted = {s.strip() for s in args.only.split(',') if s.strip()}
        if wanted - {c['case_id'] for c in cases}:
            parser.error('unknown case IDs')
        cases = [c for c in cases if c['case_id'] in wanted]
    if not cases or any(c['kind'] != 'real_textbook_question' or c['readiness'] != 'ready_for_review' for c in cases):
        parser.error('select at least one source-complete real original')
    queries = {c['case_id']: query_for(c, args.lane) for c in cases}
    if not args.execute or args.dry_run:
        print(json.dumps({'mode':'PLAN_NO_CALLS','registry_sha256':digest(raw),'lane':args.lane,'queries':queries,'scheduled_first_attempts':len(cases),'max_retries_per_case':args.retries,'human_approval_claimed':False}, ensure_ascii=False, indent=2))
        return 0
    if len({c['source']['sha256'] for c in cases}) != 1:
        parser.error('one source/KB per execution batch; split multi-document sets explicitly')
    if not all([args.run_dir,args.kb,args.model_tag,args.corpus_tag,args.app_manifest]):
        parser.error('execution requires run-dir, kb, model-tag, corpus-tag and app-manifest')
    manifest = Path(args.app_manifest)
    if not manifest.is_file():
        parser.error('app manifest missing')
    source = cases[0]['source']
    if digest(Path(source['path']).read_bytes()) != source['sha256']:
        parser.error('source PDF changed since registry review')
    for c in cases:
        for item in c['evidence']:
            if digest(Path(item['path']).read_bytes()) != item['sha256']:
                parser.error('case evidence changed: '+c['case_id'])
    root = Path(args.run_dir).resolve()
    # Atomic exclusive directory creation prevents a repeated command issuing duplicate calls.
    root.mkdir(parents=True, exist_ok=False)
    batch = uuid.uuid4().hex
    pin = {'schema_version':VERSION,'batch_id':batch,'created_utc':datetime.now(timezone.utc).isoformat(),
           'registry_sha256':digest(raw),'registry_id':registry['dataset_id'],'app_manifest_sha256':digest(manifest.read_bytes()),
           'app_manifest_path':str(manifest.resolve()),'model_tag':args.model_tag,'corpus_tag':args.corpus_tag,
           'source_sha256':source['sha256'],'kb':args.kb,'lane':args.lane,
           'scheduled_cases':[c['case_id'] for c in cases],
           'retry_policy':{'max_per_case':args.retries,'wait_s':args.retry_wait,'only':'explicit provider rejection with error event, no answer/tool; no ambiguous timeout retry'},
           'query_sha256':{cid:digest(text) for cid,text in queries.items()},
           'evaluator_files':{p.name:digest(p.read_bytes()) for p in [Path(__file__),Path(__file__).with_name('dt_accept_contracts.py'),Path(__file__).with_name('dt-accept.py')]},
           'scope':'Development; all scheduled first attempts retained. Human approval is independent.',
           'idempotency':'Run-directory exclusivity is local deduplication, not provider idempotency. No automatic resume after uncertainty.',
           'cancel_contract':'Client timeout is ERROR/uncertain, not a confirmed server cancellation. No session deletion.'}
    write_new(root/'plan.json',pin)
    write_new(root/'queries.json',queries)
    runs=[]
    for c in cases:
        previous=None
        for attempt in range(1,args.retries+2):
            run_id=f'{batch}:{c["case_id"]}:{attempt}'
            target=root/f'{c["case_id"]}-attempt-{attempt:02d}';target.mkdir(exist_ok=False)
            write_new(target/'scheduled.json',{'run_id':run_id,'acceptance_task_id':f'{batch}:{c["case_id"]}',
                 'attempt':attempt,'retry_of_run_id':previous,'query_sha256':digest(queries[c['case_id']]),
                 'source_sha256':source['sha256'],'created_utc':datetime.now(timezone.utc).isoformat()})
            command=[args.python,'-m','deeptutor','run','chat',queries[c['case_id']],'--kb',args.kb,'--language',args.language,'--format','json']
            stdout,stderr,code,elapsed=invoke(command,cwd=Path(args.app_root),timeout=args.timeout)
            # Persist raw evidence before any evaluator step, even if later evaluation fails.
            with (target/'stdout.ndjson').open('x',encoding='utf8',newline='\n') as f:f.write(stdout)
            with (target/'stderr.txt').open('x',encoding='utf8',newline='\n') as f:f.write(stderr)
            run=make_run(c,run_id=run_id,registry_sha256=pin['registry_sha256'],stdout=stdout,stderr=stderr,exit_code=code,elapsed_s=round(elapsed,4),attempt=attempt,retry_of_run_id=previous,lane=args.lane)
            run['acceptance_task_id']=f'{batch}:{c["case_id"]}'
            write_new(target/'run.json',run);runs.append(run)
            print(json.dumps({'case_id':c['case_id'],'attempt':attempt,'execution':run['execution']['status'],'fixed':run['original_automatic_status'],'aggregate':run['aggregate_status'],'elapsed_s':round(elapsed,2)},ensure_ascii=False),flush=True)
            if attempt>args.retries or not retry_allowed(run,stderr,stdout):
                break
            previous=run_id;time.sleep(args.retry_wait)
    summary=summarize(pin['scheduled_cases'],runs)
    write_new(root/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    # Code3 explicitly means completed evidence awaiting content/human review, not success.
    if summary['first_attempt_states']['ERROR'] or summary['first_attempt_states']['FAIL']:
        return 1
    return 0 if summary['human_release_pass']==len(cases) else 3

if __name__=='__main__':
    raise SystemExit(main())
