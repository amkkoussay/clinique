"""Tests for the reminder-policy simulation and subgroup calibration.

Both operate on synthetic data only. The assertions are properties of
the simulation (ordering, monotonicity, zero-effect tie) and of the
reported split, not clinical claims.
"""
import pytest

from ml.reminder_policy import build_cohort, simulate
from ml.subgroup_calibration import subgroup_calibration


@pytest.fixture(scope='module')
def cohort():
    return build_cohort()


def test_zero_assumed_effect_ties_every_policy(cohort):
    results = simulate(cohort, budget=1500, effect_scale=0.0)
    expected = {r['expected_no_shows'] for r in results.values()}
    assert len(expected) == 1
    for r in results.values():
        assert r['averted_vs_none'] == 0.0
        assert r['reminders_per_averted'] is None


def test_policy_ordering_at_quarter_budget(cohort):
    r = simulate(cohort, budget=1500, effect_scale=1.0)
    exp = {k: v['expected_no_shows'] for k, v in r.items()}
    # Oracle is the unreachable upper bound; model rankings beat the
    # simple policies; nearest-first wastes budget on low-risk,
    # short-lead appointments and loses even to random here.
    assert exp['oracle'] <= exp['benefit_ranked'] <= exp['risk_ranked']
    assert exp['risk_ranked'] < exp['random'] < exp['nearest']
    assert exp['nearest'] < exp['none']
    assert exp['all'] < exp['oracle']


def test_benefit_ranking_captures_most_of_oracle(cohort):
    r = simulate(cohort, budget=1500, effect_scale=1.0)
    capture = (r['benefit_ranked']['averted_vs_none']
               / r['oracle']['averted_vs_none'])
    assert capture > 0.95


def test_budget_monotonic_and_endpoints(cohort):
    averted = [simulate(cohort, budget=b)['risk_ranked']['averted_vs_none']
               for b in (0, 600, 1500, 3000, 6000)]
    assert averted == sorted(averted)
    assert averted[0] == 0.0
    full = simulate(cohort, budget=6000)
    assert (full['risk_ranked']['expected_no_shows']
            == full['all']['expected_no_shows'])


def test_random_is_exact_expectation(cohort):
    # Random allocation averts, in expectation, the budget fraction of
    # what reminding everyone averts.
    r = simulate(cohort, budget=1500, effect_scale=1.0)
    assert r['random']['averted_vs_none'] == pytest.approx(
        0.25 * r['all']['averted_vs_none'], abs=0.05)


def test_stronger_assumed_effect_averts_more(cohort):
    averted = [simulate(cohort, budget=1500, effect_scale=s)
               ['risk_ranked']['averted_vs_none']
               for s in (0.0, 0.5, 1.0, 1.5)]
    assert averted == sorted(averted)
    assert averted[0] == 0.0 < averted[-1]


def test_subgroup_calibration_covers_held_out_split():
    report = subgroup_calibration()
    assert report['n_test'] == 750
    for section in ('by_age_band', 'by_appointment_type',
                    'by_reminder_sent'):
        assert sum(g['n'] for g in report[section].values()) == 750
    # Same split/model as the committed artefact: overall numbers must
    # reproduce the model card exactly.
    assert report['overall']['auc'] == 0.7506
    assert report['overall']['brier'] == 0.1674
    assert report['overall']['observed_rate'] == 0.288


def test_subgroup_gaps_and_low_n_flag():
    report = subgroup_calibration()
    for section in ('by_age_band', 'by_appointment_type',
                    'by_reminder_sent'):
        for group in report[section].values():
            assert group['calibration_gap'] == pytest.approx(
                group['mean_predicted'] - group['observed_rate'],
                abs=1e-3)
            assert group['low_n'] == (group['n'] < 50)
    assert report['by_appointment_type']['emergency']['low_n'] is True


def test_subgroup_calibration_is_deterministic():
    assert subgroup_calibration() == subgroup_calibration()
