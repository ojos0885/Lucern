"""Interactive Learning Lab 2.0 backend services (ADR-LAB-2.0).

Strict security boundary:
- NEVER imports or delegates to `SandboxService`, `RestrictedSubprocessBackend`,
  `subprocess`, `eval`, or `exec`.
- Provides Class A snapshot persistence (`chat_history.db`), decoupled offline
  AST->SymPy verification (`asyncio.to_thread` + `Semaphore(2)`), and lightweight
  `ResourceGuard` runtime status inspection.
"""

from deeptutor.services.lab.snapshots import (
    LabSnapshotError,
    create_lab_snapshot,
    delete_lab_snapshot,
    get_lab_snapshot,
    list_lab_snapshots,
    validate_and_sanitize_lab_svg,
)
from deeptutor.services.lab.verifier import (
    LabVerificationError,
    get_lab_runtime_status,
    verify_lab_equation,
    verify_lab_steps,
)

__all__ = [
    "LabSnapshotError",
    "LabVerificationError",
    "create_lab_snapshot",
    "delete_lab_snapshot",
    "get_lab_runtime_status",
    "get_lab_snapshot",
    "list_lab_snapshots",
    "validate_and_sanitize_lab_svg",
    "verify_lab_equation",
    "verify_lab_steps",
]
