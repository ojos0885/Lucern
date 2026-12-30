"""Quantile inversion stays bounded and resolves very small upper tails."""

import os
import random

import mpmath
import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    ("quantile", "tail", "alpha", "dfs"),
    [
        (u.exact_normal_quantile, u.exact_normal_sf, "1e-100", ()),
        (u.exact_chi2_quantile, u.exact_chi2_sf, "1e-70", (4,)),
        (u.exact_t_quantile, u.exact_t_sf, "1e-40", (1,)),
        (u.exact_t_quantile, u.exact_t_sf, "1e-65", (2,)),
        (u.exact_t_quantile, u.exact_t_sf, "0.499999999999", (10,)),
        (u.exact_f_quantile, u.exact_f_sf, "1e-40", (1, 1)),
        (u.exact_f_quantile, u.exact_f_sf, "1e-100", (2, 3)),
        (u.exact_f_quantile, u.exact_f_sf, "0.9999999", (1, 2)),
    ],
)
def test_upper_tail_round_trip(quantile, tail, alpha, dfs):
    value = quantile(alpha, *dfs)
    assert value > 0
    probability = tail(value, *dfs)
    assert probability > 0 and abs(float(probability) / float(alpha) - 1) < 1e-11


def test_closed_form_checks_do_not_require_probability_tables():
    mp = mpmath.mp.clone()
    mp.dps = 55
    a = mp.mpf("1e-60")
    cot = mp.cot(mp.pi * a)
    assert abs(u.exact_t_quantile("1e-60", 1) / cot - 1) < 1e-12
    # F(1,1) is the square of a Cauchy variate, so each tail has mass a/2.
    assert abs(u.exact_f_quantile("1e-60", 1, 1) / mp.cot(mp.pi * a / 2) ** 2 - 1) < 1e-12
    assert abs(u.exact_chi2_quantile("1e-60", 2) / (-2 * mp.log(a)) - 1) < 1e-12


@pytest.mark.parametrize("alpha", [0, 1, -0.01, 1.1, "nan", "1e-500", "not a probability"])
@pytest.mark.parametrize(
    ("fn", "args"),
    [
        (u.exact_normal_quantile, ()),
        (u.exact_chi2_quantile, (3,)),
        (u.exact_t_quantile, (4,)),
        (u.exact_f_quantile, (3, 5)),
    ],
)
def test_invalid_or_excessive_tail_inputs_fail_before_iteration(alpha, fn, args):
    with pytest.raises(ValueError):
        fn(alpha, *args)


@pytest.mark.parametrize(
    ("fn", "args"),
    [
        (u.exact_chi2_quantile, (0,)),
        (u.exact_chi2_quantile, (-1,)),
        (u.exact_t_quantile, (0,)),
        (u.exact_f_quantile, (0, 2)),
        (
            u.exact_f_quantile,
            (
                5,
                -1,
            ),
        ),
        (u.exact_t_quantile, (float("nan"),)),
    ],
)
def test_undefined_degrees_of_freedom_are_rejected(fn, args):
    with pytest.raises(ValueError):
        fn("0.5", *args)


def test_exhausted_bisection_budget_never_returns_the_last_midpoint(monkeypatch):
    from types import SimpleNamespace

    ticks = iter(range(1000))
    monkeypatch.setattr(u, "time", SimpleNamespace(perf_counter=lambda: next(ticks)))
    with pytest.raises((ValueError, TimeoutError)):
        u.exact_normal_quantile(0.05)


_EDGES = ("1e-150", "1e-50", "0.499999999999", "0.5", "0.500000000001", "0.999999999999")


def _probabilities():
    yield from _EDGES
    for i in range(max(4, int(os.getenv("LUCERN_STEM_FUZZ_SEEDS", "4")))):
        rng = random.Random(24531893 * (i + 1))
        digits = rng.randrange(1, 10**10)
        exponent = 10 if i % 2 else rng.randrange(11, 141)
        yield f"{digits}e-{exponent}"


@pytest.mark.parametrize("raw", list(_probabilities()))
def test_quantiles_against_independent_identities(raw):
    ctx = mpmath.mp.clone()
    ctx.dps = 80
    alpha = ctx.mpf(raw)
    two = ctx.mpf(2)

    def close(actual, reference):
        assert abs(ctx.mpf(actual) - reference) <= ctx.mpf("1e-13") * abs(reference), (
            raw,
            actual,
            reference,
        )

    # For two degrees of freedom the chi-square survival function is exp(-x/2).
    close(u.exact_chi2_quantile(raw, 2), -2 * ctx.log(alpha))
    # The first two Student distributions have elementary inverses.
    close(
        u.exact_t_quantile(raw, 1), ctx.cot(ctx.pi * alpha) if alpha != ctx.mpf("0.5") else ctx.zero
    )
    close(u.exact_t_quantile(raw, 2), (1 - 2 * alpha) / ctx.sqrt(2 * alpha * (1 - alpha)))
    # F(2, 2k) has survival function (1+x/k)**(-k), including fractional k.
    k = random.Random(raw).choice((0.5, 1, 1.25, 2, 2.5, 5, 9, 20))
    close(u.exact_f_quantile(raw, 2, 2 * k), k * ctx.expm1(-ctx.log(alpha) / k))
    # Z^2 is chi-square with one degree of freedom. Independently retain the sign.
    z = ctx.mpf(u.exact_normal_quantile(raw))
    assert ctx.sign(z) == ctx.sign(1 - 2 * alpha)
    close(ctx.gammainc(1 / two, z * z / 2, ctx.inf, regularized=True) / 2, min(alpha, 1 - alpha))
