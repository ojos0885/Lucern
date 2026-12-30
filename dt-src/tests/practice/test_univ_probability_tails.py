"""Tail probabilities must not vanish by subtracting two almost equal values."""

import mpmath as mp
import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize("z", [1, 5, 10, 12, 15, 24, 30])
def test_small_lower_normal_tail_is_symmetric_and_nonzero(z):
    expected = u.exact_normal_sf(z)
    got = u.exact_normal_cdf(-z)
    assert 0 < got < 1
    assert abs(got / expected - 1) < 1e-15


@pytest.mark.parametrize(("t", "df"), [(2, 1), (10, 2), (1e6, 10), (1e12, 3), (1e20, 4)])
def test_small_positive_student_t_tail_matches_the_opposite_lower_tail(t, df):
    expected = u.exact_t_cdf(-t, df)
    got = u.exact_t_sf(t, df)
    assert 0 < got < 1
    assert abs(got / expected - 1) < 1e-15


@pytest.mark.parametrize(("x", "df"), [(0, 2), (1, 1), (1.5, 10), (3, 30)])
def test_real_t_and_normal_tails_are_complementary(x, df):
    assert abs(u.exact_t_cdf(x, df) + u.exact_t_sf(x, df) - 1) < 1e-15
    assert abs(u.exact_normal_cdf(x) + u.exact_normal_sf(x) - 1) < 1e-15


def test_tail_queries_do_not_change_another_computations_precision(monkeypatch):
    old = mp.mp.dps

    def no_shared_context(*args, **kwargs):
        pytest.fail("Changing global mpmath precision can affect concurrent requests")

    monkeypatch.setattr(mp, "workdps", no_shared_context)
    for fn, args in (
        (u.exact_normal_sf, (1,)),
        (u.exact_normal_cdf, (-1,)),
        (u.exact_t_sf, (2, 3)),
        (u.exact_t_cdf, (-2, 3)),
        (u.exact_chi2_sf, (1, 2)),
        (u.exact_f_sf, (2, 2, 1)),
    ):
        assert 0 < fn(*args) < 1
        assert mp.mp.dps == old
