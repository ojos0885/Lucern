"""Desktop installs may include a relocatable cache for their own CPython ABI."""

import os

if (
    os.environ.get("DEEPTUTOR_DESKTOP_INSTANCE")
    and os.environ.get("DEEPTUTOR_DESKTOP_LAZY_ROUTERS") == "1"
):
    from deeptutor.runtime.desktop_imports import enable

    enable(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
