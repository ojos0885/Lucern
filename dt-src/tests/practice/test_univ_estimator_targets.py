"""An explicit estimator name cannot silently change the parameter being estimated."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_prob_answer


@pytest.mark.parametrize("checker", ["check_mle", "check_mom_estimator"])
@pytest.mark.parametrize(
    ("ref", "answer"),
    [
        (r"\hat{\theta}=1/2", "theta_hat=0.5"),
        (r"\hat\theta=1/2", r"\widehat{\theta}=0.5"),
        (r"\hat{\mu}=1/2", "mu_hat=0.5"),
        (r"\hat{\theta}=1/2", "0.5"),
        (r"\bar{X}", r"\hat{\theta}=\bar{X}"),
        (r"\hat{\theta}_{1}=1/2", "theta_hat_1=0.5"),
        (r"\hat{\theta}_1=1/2 和 \hat{\theta}_2=2", "theta_hat_1=0.5,theta_hat_2=2"),
        (r"\hat{\mu}=1/2 和 \hat{\sigma}=2", "0.5,2"),
    ],
)
def test_optional_lhs_and_notation_aliases(checker, ref, answer):
    assert verify_prob_answer(ref, answer, checker=checker).passed


@pytest.mark.parametrize("checker", ["check_mle", "check_mom_estimator"])
@pytest.mark.parametrize(
    ("ref", "answer"),
    [
        (r"\hat{\mu}=1/2", r"\hat{\sigma}=0.5"),
        (r"\hat{\theta}=1/2", "mu_hat=0.5"),
        (r"\hat{\theta}=1/2", r"\hat{\Theta}=0.5"),
        (r"\hat{\mu}=1/2", r"\tilde{\mu}=0.5"),
        (r"\hat{\theta}_{1}=1/2", "theta_hat_2=0.5"),
        (r"\hat{\theta}=1/2", "theta_hat_1=0.5"),
        (r"\hat{\theta}_1=1/2 和 \hat{\theta}_2=2", "theta_hat_2=0.5,theta_hat_1=2"),
        (r"\hat{\mu}=1/2 和 \hat{\sigma}=2", "mu_hat=0.5,mu_hat=2"),
        ("1/2", r"\hat{1/0}=0.5"),
        ("1/2", r"\hat{unknown()}=0.5"),
        ("1/2", r"\hat{\theta}=1/2+0/x"),
    ],
)
def test_estimator_target_subscript_and_annotation_matter(checker, ref, answer):
    assert not verify_prob_answer(ref, answer, checker=checker).passed
