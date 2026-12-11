"""Discover optional capabilities shipped in enabled Lucern modules."""

from importlib.metadata import EntryPoint, entry_points
import logging

from . import catalog


def load_module_entries(group, coerce):
    declared = {
        (name, target)
        for module, manifest in catalog.manifests().items()
        if catalog.module_enabled(module)
        for name, target in manifest.get("entry_points", {}).get(group, {}).items()
    }
    found = {
        (ep.name, ep.value): ep
        for ep in entry_points(group=group)
        if (ep.name, ep.value) in declared
    }
    if catalog.source_checkout():
        for name, target in declared:
            found.setdefault((name, target), EntryPoint(name, target, group))
    loaded = []
    for (name, _), ep in sorted(found.items()):
        try:
            value = coerce(name, ep.load())
        except Exception:
            logging.getLogger(__name__).warning(
                "Unable to load module extension %s", name, exc_info=True
            )
            continue
        if value is not None:
            loaded.append(value)
    return loaded
