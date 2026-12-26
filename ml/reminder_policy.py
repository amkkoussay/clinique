"""Reminder-policy simulation under a limited reminder budget.

What this is
------------
The no-show model (``ml/no_show.py``) only *ranks* appointments. This
module connects that ranking to a decision: a clinic can send at most
``B`` reminders for a cohort of booked appointments — who should get
them? It compares allocation policies on a fresh synthetic cohort:

- ``none``          — send no reminders (reference)
- ``all``           — remind everyone (budget = cohort size, reference)
- ``random``        — remind a uniformly random subset (exact
                      expectation over random subsets, not one draw)
- ``nearest``       — soonest appointments first (smallest lead time)
- ``risk_ranked``   — highest model-estimated no-show risk first
- ``benefit_ranked``— highest model-implied risk *reduction* first
                      (score with reminder toggled on vs off)
- ``oracle``        — highest true benefit first; an upper bound no
                      real policy can reach, shown only to size the gap

What this is NOT
----------------
Everything is synthetic. The cohort comes from the same invented
generator as the training data (different seed, so the model never saw
these rows), and "true" outcome probabilities are that generator's
probabilities. The reminder effect is an *assumption*, not a measured
effect: the generator bakes in a -0.75 log-odds shift for a reminder,
and the sensitivity analysis scales that assumed shift from 0 (a
reminder does nothing — every policy must then tie) to 1.5x. Expected
no-show counts are computed analytically from the generator
probabilities, so there is no Bernoulli sampling noise; what varies
between policies is only who gets reminded. No number here estimates
what reminders would do in a real clinic.

Run: ``python -m ml.reminder_policy``
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ml.inference import load_model
from ml.no_show import _true_logit, generate_synthetic, sigmoid, vectorize

# The reminder shift baked into the synthetic generator (_true_logit).
GENERATOR_REMINDER_LOGIT_SHIFT = -0.75

COHORT_SEED = 20261226  # different from the training seed (20261225)
COHORT_N = 6000
BUDGET_FRACTIONS = (0.10, 0.25, 0.50)
EFFECT_SCALES = (0.0, 0.5, 1.0, 1.5)


def build_cohort(n=COHORT_N, seed=COHORT_SEED, model=None):
    """Fresh synthetic cohort scored by the committed artefact model.

    Every row starts un-reminded: the policy decides who gets one.
    ``true_p_no_reminder`` is the generator probability; the reminded
    probability is derived from it under an assumed effect scale.
    """
    if model is None:
        model, _ = load_model()
    cohort = []
    for raw, _label in generate_synthetic(n=n, seed=seed):
        raw = dict(raw, reminder_sent=False)
        reminded = dict(raw, reminder_sent=True)
        model_p = model.predict_proba_one(vectorize(raw))
        cohort.append({
            'raw': raw,
            'lead_time_days': raw['lead_time_days'],
            'model_p': model_p,
            'model_benefit': (
                model_p - model.predict_proba_one(vectorize(reminded))),
            'true_p_no_reminder': sigmoid(_true_logit(raw)),
        })
    return cohort


def _reminded_probability(p_no_reminder, effect_scale):
    """Apply the assumed reminder effect (scaled generator shift)."""
    if effect_scale == 0.0:
        return p_no_reminder
    logit = _logit(p_no_reminder) + \
        GENERATOR_REMINDER_LOGIT_SHIFT * effect_scale
    return sigmoid(logit)


def _logit(p):
    p = min(max(p, 1e-12), 1 - 1e-12)
    return math.log(p / (1 - p))


def _expected_no_shows(cohort, reminded_idx, effect_scale):
    total = 0.0
    for i, row in enumerate(cohort):
        p0 = row['true_p_no_reminder']
        total += (_reminded_probability(p0, effect_scale)
                  if i in reminded_idx else p0)
    return total


def _top_k(cohort, key, budget, reverse=True):
    order = sorted(range(len(cohort)),
                   key=lambda i: cohort[i][key], reverse=reverse)
    return set(order[:budget])


def simulate(cohort, budget, effect_scale=1.0):
    """Expected no-shows per policy for one budget / effect scale.

    Returns {policy: {reminders_sent, expected_no_shows,
    expected_no_shows_per_1000, averted_vs_none,
    reminders_per_averted}} where ``averted_vs_none`` is measured
    against sending nothing. ``random`` is the exact expectation over
    uniform random subsets of size ``budget``.
    """
    n = len(cohort)
    budget = max(0, min(budget, n))
    benefits = [
        row['true_p_no_reminder']
        - _reminded_probability(row['true_p_no_reminder'], effect_scale)
        for row in cohort
    ]
    base = sum(row['true_p_no_reminder'] for row in cohort)

    selections = {
        'none': set(),
        'all': set(range(n)),
        'nearest': _top_k(cohort, 'lead_time_days', budget, reverse=False),
        'risk_ranked': _top_k(cohort, 'model_p', budget),
        'benefit_ranked': _top_k(cohort, 'model_benefit', budget),
        'oracle': set(sorted(range(n), key=lambda i: benefits[i],
                             reverse=True)[:budget]),
    }
    results = {}
    for policy, idx in selections.items():
        sent = len(idx)
        expected = _expected_no_shows(cohort, idx, effect_scale)
        results[policy] = _summarise(n, sent, expected, base)
    # Random: expected averted = budget * mean benefit (exact).
    random_expected = base - budget * (sum(benefits) / n)
    results['random'] = _summarise(n, budget, random_expected, base)
    return results


def _summarise(n, sent, expected, base):
    averted = base - expected
    if abs(averted) < 1e-9:  # float summation noise, e.g. effect = 0
        averted = 0.0
    return {
        'reminders_sent': sent,
        'expected_no_shows': round(expected, 2),
        'expected_no_shows_per_1000': round(expected / n * 1000, 2),
        'averted_vs_none': round(averted, 2),
        'reminders_per_averted': (round(sent / averted, 2)
                                  if averted > 0 else None),
    }


def run_report(n=COHORT_N, seed=COHORT_SEED):
    cohort = build_cohort(n=n, seed=seed)
    report = {'cohort_n': n, 'cohort_seed': seed,
              'data_label': 'synthetic-demo-only',
              'by_budget': {}, 'sensitivity': {}}
    for fraction in BUDGET_FRACTIONS:
        budget = int(round(n * fraction))
        report['by_budget'][fraction] = simulate(cohort, budget, 1.0)
    budget = int(round(n * 0.25))
    for scale in EFFECT_SCALES:
        report['sensitivity'][scale] = simulate(cohort, budget, scale)
    return report


_POLICIES = ('none', 'random', 'nearest', 'risk_ranked',
             'benefit_ranked', 'oracle', 'all')


def _print_table(title, results):
    print(title)
    print(f"{'policy':<16}{'sent':>7}{'exp.no-shows':>14}"
          f"{'per 1000':>10}{'averted':>10}{'sent/averted':>14}")
    for policy in _POLICIES:
        r = results[policy]
        per = ('-' if r['reminders_per_averted'] is None
               else f"{r['reminders_per_averted']:.2f}")
        print(f"{policy:<16}{r['reminders_sent']:>7}"
              f"{r['expected_no_shows']:>14.2f}"
              f"{r['expected_no_shows_per_1000']:>10.2f}"
              f"{r['averted_vs_none']:>10.2f}{per:>14}")
    print()


def main():
    report = run_report()
    print('Reminder-policy simulation — SYNTHETIC cohort '
          f"(n={report['cohort_n']}, seed={report['cohort_seed']}, "
          'generator probabilities, assumed reminder effect).')
    print('Not a measured reminder effect; not clinically valid.\n')
    for fraction, results in report['by_budget'].items():
        _print_table(
            f"Budget {fraction:.0%} of cohort, assumed effect = "
            'generator shift (-0.75 log-odds):', results)
    for scale, results in report['sensitivity'].items():
        _print_table(
            f"Sensitivity: budget 25%, assumed effect scale {scale}x "
            f"({GENERATOR_REMINDER_LOGIT_SHIFT * scale:+.3f} log-odds):",
            results)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
