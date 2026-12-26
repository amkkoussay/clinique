"""Subgroup calibration of the no-show model on the synthetic split.

Overall calibration (ECE in the artefact) can hide systematic
over/under-prediction inside a subgroup. This module breaks the
held-out synthetic test split down by age band, appointment type, and
whether a reminder was sent, and reports per group: n, observed
no-show rate, mean predicted probability, the calibration gap
(mean predicted - observed), Brier score, and AUC where the group
contains both classes.

Honest limits: the split is the same synthetic held-out set the model
card reports (seed 20261225, n=750). Groups are slices of invented
data; a gap here describes how the fitted model approximates the
invented generator inside that slice — it is not evidence about any
real patient group, and no clinical or fairness claim follows from
it. Small groups (flagged ``low_n`` under 50 rows) have noisy rates
and are reported for completeness, not interpreted.

Run: ``python -m ml.subgroup_calibration``
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ml.inference import load_model
from ml.no_show import (APPOINTMENT_TYPES, auc_score, generate_synthetic,
                        stratified_split, vectorize)

LOW_N = 50


def age_band(age):
    if age < 18:
        return '<18'
    if age < 40:
        return '18-39'
    if age < 65:
        return '40-64'
    return '65+'


AGE_BANDS = ('<18', '18-39', '40-64', '65+')


def _group_stats(rows):
    """rows: list of (label, predicted_probability)."""
    n = len(rows)
    if n == 0:
        return {'n': 0, 'observed_rate': None, 'mean_predicted': None,
                'calibration_gap': None, 'brier': None, 'auc': None,
                'low_n': True}
    y = [label for label, _ in rows]
    probs = [p for _, p in rows]
    observed = sum(y) / n
    mean_pred = sum(probs) / n
    both_classes = 0 < sum(y) < n
    return {
        'n': n,
        'observed_rate': round(observed, 4),
        'mean_predicted': round(mean_pred, 4),
        'calibration_gap': round(mean_pred - observed, 4),
        'brier': round(sum((p - yi) ** 2 for yi, p in rows) / n, 4),
        'auc': round(auc_score(y, probs), 4) if both_classes else None,
        'low_n': n < LOW_N,
    }


def subgroup_calibration(model=None, seed=20261225, n_total=3000):
    """Per-group calibration on the held-out synthetic test split."""
    if model is None:
        model, _ = load_model()
    rows = generate_synthetic(n=n_total, seed=seed)
    _train, test = stratified_split(rows, seed=seed)
    scored = [(raw, label, model.predict_proba_one(vectorize(raw)))
              for raw, label in test]

    def collect(key_fn, groups):
        buckets = {g: [] for g in groups}
        for raw, label, p in scored:
            buckets[key_fn(raw)].append((label, p))
        return {g: _group_stats(buckets[g]) for g in groups}

    return {
        'data_label': 'synthetic-demo-only',
        'seed': seed,
        'n_test': len(test),
        'overall': _group_stats([(label, p) for _, label, p in scored]),
        'by_age_band': collect(lambda r: age_band(r['age_years']),
                               AGE_BANDS),
        'by_appointment_type': collect(
            lambda r: r['appointment_type'], APPOINTMENT_TYPES),
        'by_reminder_sent': collect(
            lambda r: 'reminder_sent' if r['reminder_sent']
            else 'no_reminder',
            ('reminder_sent', 'no_reminder')),
    }


def _print_section(title, groups):
    print(title)
    print(f"{'group':<18}{'n':>6}{'observed':>10}{'mean_pred':>11}"
          f"{'gap':>9}{'brier':>8}{'auc':>8}")
    for name, s in groups.items():
        auc = '-' if s['auc'] is None else f"{s['auc']:.4f}"
        flag = '  (low n)' if s['low_n'] else ''
        print(f"{name:<18}{s['n']:>6}{s['observed_rate']:>10.4f}"
              f"{s['mean_predicted']:>11.4f}{s['calibration_gap']:>+9.4f}"
              f"{s['brier']:>8.4f}{auc:>8}{flag}")
    print()


def main():
    report = subgroup_calibration()
    print('Subgroup calibration — SYNTHETIC held-out split '
          f"(n={report['n_test']}, seed={report['seed']}).")
    print('Gaps describe the fit to the invented generator, not any '
          'real patient group.\n')
    _print_section('Overall:', {'all': report['overall']})
    _print_section('By age band:', report['by_age_band'])
    _print_section('By appointment type:',
                   report['by_appointment_type'])
    _print_section('By reminder sent:', report['by_reminder_sent'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
