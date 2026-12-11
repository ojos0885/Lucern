"""Regression test for thread-safe lazy loading in AtlasRegistry."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import threading

from deeptutor.learning.atlas.loader import AtlasRegistry


def test_lazy_atlas_registry_concurrent_mixed_reads_do_not_corrupt_state() -> None:
    ref = AtlasRegistry()
    expected_jmath_modules = len(ref.get_subject("j_math").modules)
    expected_jmath_kcs = len(ref.iter_subject_kcs("j_math"))
    expected_all_kcs = len(ref.iter_all_kcs())
    expected_edges = len(ref.iter_edges())
    expected_raw_deps = len(ref._dependents.get("j_math.u01.t01.s1", ()))

    for trial in range(5):
        reg = AtlasRegistry()
        barrier = threading.Barrier(8)

        def _worker(idx: int) -> tuple[str, int]:
            barrier.wait()
            if idx in (0, 1):
                subj = reg.get_subject("j_math")
                kcs = reg.iter_subject_kcs("j_math")
                return ("j_math", len(subj.modules) * 10000 + len(kcs))
            if idx in (2, 3):
                kc = reg.get_kc("j_phys.u01.t01.s1")
                return ("j_phys", 1 if kc.atlas_kc_id == "j_phys.u01.t01.s1" else 0)
            if idx in (4, 5):
                return ("all", len(reg.iter_all_kcs()))
            deps = reg.get_dependents("j_math.u01.t01.s1")
            return ("deps", len(deps))

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_worker, range(8)))

        for tag, val in results:
            if tag == "j_math":
                assert val == expected_jmath_modules * 10000 + expected_jmath_kcs, (
                    f"trial {trial}: corrupted j_math read {val}"
                )
            elif tag == "j_phys":
                assert val == 1
            elif tag == "all":
                assert val == expected_all_kcs, f"trial {trial}: corrupted iter_all_kcs {val}"
            else:
                assert val == expected_raw_deps

        assert len(reg._subject_kcs.get("j_math", ())) == expected_jmath_kcs
        assert len(reg._kcs) == expected_all_kcs
        assert len(reg._edges) == expected_edges, (
            f"trial {trial}: _edges duplicated ({len(reg._edges)} vs {expected_edges})"
        )
        assert len(reg._dependents.get("j_math.u01.t01.s1", ())) == expected_raw_deps, (
            f"trial {trial}: _dependents duplicated"
        )


def test_lazy_atlas_registry_concurrent_same_subject_reads_stay_exact() -> None:
    ref = AtlasRegistry()
    expected_modules = len(ref.get_subject("j_math").modules)
    expected_kcs = len(ref.iter_subject_kcs("j_math"))

    for trial in range(10):
        reg = AtlasRegistry()
        barrier = threading.Barrier(8)

        def _worker(_idx: int) -> tuple[int, int]:
            barrier.wait()
            subj = reg.get_subject("j_math")
            kcs = reg.iter_subject_kcs("j_math")
            return (len(subj.modules), len(kcs))

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_worker, range(8)))

        assert all(m == expected_modules and k == expected_kcs for m, k in results), (
            f"trial {trial}: concurrent get_subject/iter_subject_kcs corrupted: {results}"
        )
        assert len(reg._subject_kcs.get("j_math", ())) == expected_kcs
