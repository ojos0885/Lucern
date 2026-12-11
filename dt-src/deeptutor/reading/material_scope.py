"""A view of the current workspace's reading catalog limited to assigned materials."""

from deeptutor.multi_user.learning_access import assigned_reading_material_ids


class AssignedReadingCatalog:
    def __init__(self, store, allowed: set[str]):
        self.store = store
        self.allowed = allowed

    def list_materials(self):
        return [m for m in self.store.list_materials() if m.material_id in self.allowed]

    def exists(self, material_id: str) -> bool:
        return material_id in self.allowed and self.store.exists(material_id)

    def manifest(self, material_id: str):
        if material_id not in self.allowed:
            raise FileNotFoundError("Material not found")
        return self.store.manifest(material_id)


def assigned_reading_catalog(store):
    allowed = assigned_reading_material_ids()
    return store if allowed is None else AssignedReadingCatalog(store, allowed)
