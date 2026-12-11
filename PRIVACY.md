# Privacy Policy

**Lucern** is a local-first, open-source desktop learning workspace. We do not operate user accounts, tracking servers, or background analytics.

## 1. Local Data Storage
All textbooks, PDFs, notes, knowledge graphs, chat histories, review cards, and application settings are stored locally on your device (`%LOCALAPPDATA%\Lucern` on Windows, or `portable-data/` in portable mode). API keys are encrypted locally using your operating system's credential protection (Windows DPAPI / macOS Keychain).

## 2. Bring Your Own Model / API Key (BYOK)
Lucern connects directly from your machine to the AI model provider you configure (or to your local Ollama / OpenAI-compatible server). Prompts and retrieved textbook excerpts are sent only to the provider you explicitly select, under that provider's own privacy policy.

## 3. Optional Online Features (User-Initiated Only)
- **Software Updates**: When you check for updates (or on startup update check), Lucern queries the public GitHub Releases API (`https://api.github.com/repos/ojos0885/Lucern/releases/latest`) with no personal identifiers.
- **Quick Feedback**: If you explicitly choose to submit feedback via the in-app Quick Feedback dialog, your message, optional screenshots, and redacted non-sensitive diagnostics (app version, OS/arch) are forwarded via our public Cloudflare Worker relay to the public [`feedback` branch](https://github.com/ojos0885/Lucern/tree/feedback) of `ojos0885/Lucern` so maintainers can triage and fix issues. API keys, credentials, and personal file paths are automatically scrubbed before submission.
- **Web Search**: Disabled unless you explicitly enable web search in the chat composer.

## 4. No Telemetry or Third-Party Trackers
Lucern contains no advertising SDKs, analytics trackers, or hidden background telemetry.

## 5. Contact
For privacy or security inquiries, please see [`SECURITY.md`](SECURITY.md) or open an issue at https://github.com/ojos0885/Lucern/issues.
