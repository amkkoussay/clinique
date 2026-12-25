"""Train / verify the synthetic no-show model artefact.

Usage:
    python -m ml.train_no_show           # retrain, rewrite artefact
    python -m ml.train_no_show --check   # retrain in memory, verify the
                                         # committed artefact matches
                                         # (weights, checksum, metrics)

Training data is synthetic only (see ml/no_show.py). The check mode is
what CI runs, so the metrics quoted in the README/model card are the
metrics this code actually reproduces.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ml.no_show import artefact_checksum, train_pipeline

ARTEFACT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             'artifacts', 'no_show_model.json')


def _print_metrics(artefact):
    m = artefact['held_out_metrics']
    print(f"model {artefact['model_name']} v{artefact['model_version']} "
          f"({artefact['data_label']})")
    print(f"synthetic n={artefact['n_total']} "
          f"train={artefact['n_train']} test={artefact['n_test']} "
          f"seed={artefact['seed']}")
    print(f"{'predictor':<22}{'AUC':>8}{'logloss':>10}{'Brier':>8}"
          f"{'ECE':>8}{'acc@.5':>8}{'F1@.5':>8}")
    for name in ('model', 'prevalence_baseline', 'rule_baseline'):
        r = m[name]
        print(f"{name:<22}{r['auc']:>8.4f}{r['logloss']:>10.4f}"
              f"{r['brier']:>8.4f}{r['ece']:>8.4f}"
              f"{r['accuracy']:>8.4f}{r['f1']:>8.4f}")
    print(f"test prevalence={m['model']['prevalence']} "
          f"confusion@0.5={m['model']['confusion']}")
    print(f"checksum_sha256={artefact['checksum_sha256']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true',
                        help='verify committed artefact instead of writing')
    args = parser.parse_args(argv)

    _, artefact = train_pipeline()
    _print_metrics(artefact)

    if args.check:
        with open(ARTEFACT_PATH, encoding='utf-8') as fh:
            committed = json.load(fh)
        stored = committed.pop('checksum_sha256', None)
        if stored != artefact_checksum(committed):
            print('FAIL: committed artefact checksum does not verify')
            return 1
        if stored != artefact['checksum_sha256']:
            print('FAIL: retraining does not reproduce committed artefact')
            return 1
        print('OK: committed artefact reproduced exactly by retraining')
        return 0

    os.makedirs(os.path.dirname(ARTEFACT_PATH), exist_ok=True)
    with open(ARTEFACT_PATH, 'w', encoding='utf-8') as fh:
        json.dump(artefact, fh, indent=2, sort_keys=True)
        fh.write('\n')
    print(f'wrote {ARTEFACT_PATH}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
