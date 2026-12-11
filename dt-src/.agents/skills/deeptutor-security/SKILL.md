---
name: deeptutor-security
description: Inventory outgoing requests and review data minimisation in DeepTutor changes. Use for 外发资料、模型请求字段、网络权限、凭据和发布数据边界.
---

# Review outbound data at changed boundaries

Run `python .agents/skills/deeptutor-security/scripts/scan_egress.py PATH ... --json` from `dt-src`. Paths are relative to that checkout. With no paths it examines provider adapters and web library calls. Each finding lists the file, line, call, destination category and visible field names.

Python analysis recognises direct imports, aliases, common clients and selected model SDK methods. Frontend fetch matches are textual leads. A dynamic address, a factory-created client, a wrapped call, WebSocket, browser navigation or a native sidecar requires manual tracing. The inventory includes loopback and relative calls because local services can forward data downstream.

- [ ] Follow each changed route to its transport owner and consumer. Identify whether the payload includes user text, source captions, a document excerpt, account fields or a credential reference.
- [ ] Compare before and after fields and the user-visible action authorising the call. Confirm costly optional work uses the recorded choice and cached results where applicable.
- [ ] Inspect logging, error serialization and packaged fixtures for copied values. Attach field names and source locations. Record unclassified destinations or uninspected processes explicitly.

Codex owns the review. For an input/output change ask the frontend owner to verify the visible disclosure. A static inventory can establish where to inspect; checking the payload requires a separately observed request or a fixture.
