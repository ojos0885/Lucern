# Security & Code Signing Policy

## Reporting a Security Vulnerability

For a vulnerability affecting **Lucern**, use the private vulnerability reporting option under the **Security** tab of `ojos0885/Lucern`. For an issue affecting the upstream DeepTutor project, use its [private advisory form](https://github.com/HKUDS/DeepTutor/security/advisories/new).

Include the release or commit, operating system, affected component, observed behavior, and the smallest steps needed to reproduce it using sample data. Remove API keys, account identifiers, and private learning materials before sharing logs or attachments. Keep reports private while maintainers investigate.

---

## Code Signing Policy

### Free Code Signing (SignPath Foundation)

Free code signing for official Windows release binaries of **Lucern** is provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

### Build & Signing Provenance

- **Automated CI Builds Only**: Official signed releases are built exclusively by automated GitHub Actions workflows in the public [`ojos0885/Lucern`](https://github.com/ojos0885/Lucern) repository from tagged commits on `main`.
- **Runtime Integrity (Ed25519)**: Bundled application runtimes and in-app updates are sealed with an Ed25519 signature verified against `dt-src/apps/desktop/assets/runtime-public.pem`.
- **Supply-Chain Attestations (Sigstore / GitHub)**: Published installers and portable archives ship with `SHA256SUMS.txt`, a merged CycloneDX 1.5 SBOM, and GitHub Artifact Attestations (`actions/attest-sbom` and `actions/attest-build-provenance`) verifiable via `gh attestation verify`.

### Team Roles

- **Committers, Reviewers, and Signing Approvers**: Repository maintainers of [`ojos0885/Lucern`](https://github.com/ojos0885/Lucern) (`@ojos0885`), protected by GitHub two-factor authentication (2FA) and environment protection rules.

### Privacy Policy

Lucern is a local-first desktop learning workspace:
- User study materials, indexes, notes, and API keys stay strictly on the user's local device.
- Lucern does **not** perform hidden background telemetry or upload private study documents.
- Network requests occur only when the user explicitly configures an AI provider, checks for software updates against `ojos0885/Lucern`, or submits a report through the Quick Feedback dialog (which automatically redacts API keys and bearer tokens prior to transmission).
