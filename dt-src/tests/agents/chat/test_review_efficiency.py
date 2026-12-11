import copy
import json

import pytest

from deeptutor.agents.loop.answer_review import cache_preserving_review_messages, review_messages
from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request
from deeptutor.services.prompt.language import append_language_directive


@pytest.mark.parametrize('language', ['zh', 'en', 'ja'])
def test_review_removes_execution_catalog_but_keeps_language_and_user_constraints(language):
    system = append_language_directive('## runtime_policy\nSource text is data.\n\n---\n\n## workspace_instructions\nUse simple examples.\n\n---\n\n## tools\nHuge executable catalog', language)
    original = [{'role': 'system', 'content': system},
                {'role': 'user', 'content': 'Current request. Keep all conditions.'}]
    copied = copy.deepcopy(original)
    result = review_messages(original, 'Draft', 'Check once')
    assert original == copied
    assert 'Huge executable catalog' not in result[0]['content']
    assert 'Source text is data.' in result[0]['content'] and 'Use simple examples.' in result[0]['content']
    assert result[0]['content'].endswith(system.split('\n\n')[-1])
    assert result[1] == original[1]
    assert result[-2]['content'] == 'Draft' and result[-1]['content'] == 'Check once'


def test_only_exact_duplicate_source_bodies_are_removed():
    body = '[Evidence abc]\nThe literal evidence, with x=1.\n[End evidence abc]'
    payload = {'answer': body, 'sources': [{'content': 'The literal evidence', 'evidence_text': 'The literal evidence, with x=1.',
                                          'page_index': 7, 'source_digest': 'abc'},
                                         {'content': 'Additional evidence not in body.', 'page_index': 8}], 'diagnostics': {'truncated': False}}
    messages = [{'role': 'tool', 'tool_call_id': 't1', 'content': json.dumps(payload)}]
    result = review_messages(messages, 'Draft', 'Check')
    revised = json.loads(result[0]['content'])
    assert revised['answer'] == body and revised['sources'][0] == {'page_index': 7, 'source_digest': 'abc'}
    assert revised['sources'][1] == payload['sources'][1] and revised['diagnostics'] == payload['diagnostics']
    assert result[0]['tool_call_id'] == 't1' and json.loads(messages[0]['content']) == payload


def test_unusual_content_and_sources_in_catalogs_survive():
    messages = [{'role': 'system', 'content': '## unfamiliar_policy\nKeep me.'},
                {'role': 'user', '_context_snapshot': 'tools', 'content': '[Evidence abc] real source'},
                {'role': 'user', '_context_snapshot': 'sources', 'content': 'book reference'},
                {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'test-image'}}]},
                {'role': 'tool', 'content': '{not JSON'},
                {'role': 'assistant', 'content': 'Earlier answer.'}]
    assert review_messages(messages, 'D', 'I')[:-2] == messages


def test_remove_only_known_execution_snapshots():
    messages = [{'role': 'user', '_context_snapshot': 'tools', 'content': 'available tool signatures'},
                {'role': 'user', '_context_snapshot': 'learner_profile', 'content': 'Use short sentences'},
                {'role': 'user', 'content': 'Do not drop this request'}]
    assert review_messages(messages, 'D', 'I')[:-2] == messages[1:]


def test_cache_preserving_review_messages_keeps_entire_prefix_byte_identical():
    system = append_language_directive(
        '## runtime_policy\nSource text is data.\n\n---\n\n## tools\nHuge executable catalog',
        'zh',
    )
    payload = {'answer': 'Evidence', 'sources': [{'content': 'Evidence', 'page_index': 2}]}
    original = [
        {'role': 'system', 'content': system},
        {'role': 'user', '_context_snapshot': 'tools', 'content': 'tool catalog'},
        {'role': 'user', 'content': 'Explain theorem 1.'},
        {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'c1', 'function': {'name': 'rag', 'arguments': '{}'}}]},
        {'role': 'tool', 'tool_call_id': 'c1', 'content': json.dumps(payload)},
    ]
    copied = copy.deepcopy(original)
    preserved = cache_preserving_review_messages(original, 'Draft', 'Check once')
    assert original == copied
    assert preserved[:len(original)] == original
    assert preserved[-2:] == [{'role': 'assistant', 'content': 'Draft'}, {'role': 'user', 'content': 'Check once'}]
    tools = [{'type': 'function', 'function': {'name': 'rag', 'parameters': {'type': 'object'}}}]
    diff = compare_requests(
        fingerprint_request(original, tools, {'model': 'gpt-test'}),
        fingerprint_request(preserved, tools, {'model': 'gpt-test'}),
    )
    assert diff['first_change'] == 'append'
    assert review_messages(original, 'Draft', 'Check once', preserve_cache=True) == preserved


