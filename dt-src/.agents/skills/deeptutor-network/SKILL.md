---
name: deeptutor-network
description: Diagnose DeepTutor provider retries, cancellation, streaming interruptions and usage. Use for API 超时、限流、半流中断、重复投递或账单重复.
---

# Trace a provider request through completion

Identify the model, transport, task/turn and individual provider call. Record whether any answer was visible, which terminal event arrived and whether the provider returned usage. Keep private prompt and credential values out of review attachments.

Run `python .agents/skills/deeptutor-network/scripts/check_retry_matrix.py --json` from `dt-src` in the existing project test environment. It exercises [retry classification](../../../tests/services/llm/test_provider_retry_classification.py), [error mapping](../../../tests/services/llm/test_error_mapping.py), [terminal/usage handling](../../../tests/services/llm/test_stream_terminal_accounting.py) and [concurrent ledger deliveries](../../../tests/services/llm/test_ledger_concurrent_bootstrap.py). Each provider is a test double. A missing environment or an unexecuted required case fails the check.

- [ ] Distinguish permanent authentication/argument errors, rate limits with Retry-After, provider errors and pre-output connection timeouts.
- [ ] For cancellation or failure after partial output, preserve displayed text and the interrupted outcome. Record whether retry is automatic or a new explicit action.
- [ ] Link attempts to the [usage ledger](../../../deeptutor/services/llm/usage_ledger.py). Record provider-confirmed usage, estimated usage and unresolved calls separately.
- [ ] If a visible message changed, verify that message and its retry or cancel action in the actual UI.

Codex owns transport and billing. Gemini owns message placement and recovery controls.
