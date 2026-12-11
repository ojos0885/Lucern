"""Open a historical local PageIndex library for read operations."""


def local_reader(storage_path):
    from pageindex import PageIndexLocalClient

    return PageIndexLocalClient(storage_path=str(storage_path))
