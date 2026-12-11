# Extension compatibility

Reading tools, model providers and other native extensions are registered by
installed, enabled module manifests. The loader matches the entry point name
and target to the declaration before importing its implementation. A source
checkout uses the same declarations as an installed wheel.
[Module ownership](MODULES.md) · [Native entry point loader](../deeptutor/modules/entry_points.py)

The third-party plugin catalog, worker protocol and plugin-hosted pages were
retired in Wave 1. Existing readers can continue using the five built-in
reading tools. To contribute a reading action, register it in the owning
module and validate its typed manifest and result.
[Reading extensions](READING_EXTENSIONS.md)
