"""Appointment no-show risk model — hand-written, pure Python, local.

What this is
------------
A logistic-regression classifier implemented from scratch (standardised
features, full-batch gradient descent, L2 penalty) that estimates the
probability that a booked appointment ends as a no-show. It runs entirely
in this codebase: no external model, no API call, no third-party ML
library.

What this is NOT
----------------
It is trained on **synthetic data only** (see ``generate_synthetic``).
The generative process below is invented for demonstration and testing;
its coefficients are plausible shapes, not estimates from any clinic.
The model has no clinical validity, must not be used for real patient
decisions, and every surface that shows its output labels it as a
synthetic-data demo. See ``docs/model-card-no-show.md``.

Prediction time: staff review before the appointment (e.g. the day
before), when ``reminder_sent`` is already known. Features are limited
to fields that exist on the app's Appointment/Patient models, so the
same vector can be built for a real row (``ml/inference.py``).
"""
import hashlib
import json
import math
import random

MODEL_NAME = 'clinique-no-show-logreg'
MODEL_VERSION = '1.0.0'
DATA_LABEL = 'synthetic-demo-only'

# Fixed feature order for the design matrix. Raw appointment fields are
# expanded into this vector by ``vectorize``.
FEATURE_NAMES = [
    'lead_time_days',          # days between booking and appointment
    'prior_no_shows',          # patient's earlier no-show count
    'prior_completed_visits',  # patient's earlier completed count
    'reminder_sent',           # 1 if a reminder was sent
    'start_hour',              # appointment start hour (9..17)
    'is_monday',
    'is_friday',
    'age_years',
    'age_sq_centered',         # ((age-45)/10)^2 — U-shaped age effect
    'is_recurring',
    'type_routine_checkup',    # consultation is the reference category
    'type_emergency',
    'type_follow_up',
]

APPOINTMENT_TYPES = ('consultation', 'follow_up', 'routine_checkup',
                     'emergency')


def vectorize(raw):
    """Expand a raw feature dict into the fixed-order numeric vector."""
    age = float(raw['age_years'])
    weekday = int(raw['weekday'])  # Monday=0 .. Sunday=6
    appt_type = raw.get('appointment_type') or 'consultation'
    return [
        float(raw['lead_time_days']),
        float(raw['prior_no_shows']),
        float(raw['prior_completed_visits']),
        1.0 if raw['reminder_sent'] else 0.0,
        float(raw['start_hour']),
        1.0 if weekday == 0 else 0.0,
        1.0 if weekday == 4 else 0.0,
        age,
        ((age - 45.0) / 10.0) ** 2,
        1.0 if raw.get('is_recurring') else 0.0,
        1.0 if appt_type == 'routine_checkup' else 0.0,
        1.0 if appt_type == 'emergency' else 0.0,
        1.0 if appt_type == 'follow_up' else 0.0,
    ]


# ---------------------------------------------------------------------------
# Synthetic data generation (documented, seeded, invented coefficients)
# ---------------------------------------------------------------------------

def _true_logit(raw):
    """Ground-truth log-odds used ONLY to draw synthetic labels.

    Deliberately not the same parametrisation the model fits: the hour
    effect is a step function (early/late slots), age is U-shaped, and
    Saturday exists in the data but has no dedicated model feature, so
    the fitted model must approximate rather than memorise the rule.
    """
    logit = -1.35
    logit += 0.030 * raw['lead_time_days']
    logit += 0.55 * raw['prior_no_shows']
    logit -= 0.055 * raw['prior_completed_visits']
    logit -= 0.75 if raw['reminder_sent'] else 0.0
    if raw['start_hour'] <= 9:
        logit += 0.35
    elif raw['start_hour'] >= 16:
        logit += 0.30
    if raw['weekday'] == 0:
        logit += 0.28
    elif raw['weekday'] == 4:
        logit += 0.38
    elif raw['weekday'] == 5:
        logit += 0.10
    age_dev = raw['age_years'] - 45.0
    logit += 0.006 * age_dev + 0.00045 * age_dev * age_dev
    logit -= 0.45 if raw['is_recurring'] else 0.0
    logit += {'routine_checkup': 0.35, 'emergency': -0.85,
              'follow_up': -0.25}.get(raw['appointment_type'], 0.0)
    return logit


def generate_synthetic(n=3000, seed=20261225):
    """Return ``n`` synthetic (raw_features, label) rows.

    Distributions (all invented for the demo): lead time ~ exponential
    (mean 14d, capped 60); prior no-shows heavily zero-inflated; prior
    completed visits ~ normal(6, 4) clamped, reduced when the patient
    has many prior no-shows; reminder sent 65%; start hour 9..16;
    weekday Mon-Fri with a rare Saturday; age ~ normal(42, 18) clamped
    2..92; type mix consultation/follow-up/routine/emergency =
    45/30/20/5; recurring 18% (mostly follow-up/routine). Labels are
    Bernoulli draws from ``_true_logit``. No real patient data is used
    anywhere in this process.
    """
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        prior_no_shows = rng.choices(
            [0, 1, 2, 3, 4, 5],
            weights=[62, 22, 9, 4, 2, 1])[0]
        prior_completed = int(round(rng.gauss(6, 4))) - prior_no_shows
        appt_type = rng.choices(
            list(APPOINTMENT_TYPES), weights=[45, 30, 20, 5])[0]
        raw = {
            'lead_time_days': min(60, int(rng.expovariate(1.0 / 14.0))),
            'prior_no_shows': prior_no_shows,
            'prior_completed_visits': max(0, min(25, prior_completed)),
            'reminder_sent': rng.random() < 0.65,
            'start_hour': rng.choices(
                list(range(9, 17)),
                weights=[14, 16, 14, 10, 10, 12, 12, 12])[0],
            'weekday': rng.choices(
                [0, 1, 2, 3, 4, 5],
                weights=[20, 20, 20, 19, 18, 3])[0],
            'age_years': max(2, min(92, int(round(rng.gauss(42, 18))))),
            'is_recurring': rng.random() < (
                0.35 if appt_type in ('follow_up', 'routine_checkup')
                else 0.04),
            'appointment_type': appt_type,
        }
        p = sigmoid(_true_logit(raw))
        rows.append((raw, 1 if rng.random() < p else 0))
    return rows


def stratified_split(rows, test_fraction=0.25, seed=20261225):
    """Deterministic stratified train/test split."""
    rng = random.Random(seed + 1)
    pos = [r for r in rows if r[1] == 1]
    neg = [r for r in rows if r[1] == 0]
    rng.shuffle(pos)
    rng.shuffle(neg)
    n_pos_test = int(round(len(pos) * test_fraction))
    n_neg_test = int(round(len(neg) * test_fraction))
    test = pos[:n_pos_test] + neg[:n_neg_test]
    train = pos[n_pos_test:] + neg[n_neg_test:]
    rng.shuffle(train)
    rng.shuffle(test)
    return train, test


# ---------------------------------------------------------------------------
# Logistic regression (from scratch)
# ---------------------------------------------------------------------------

def sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


class LogisticRegression:
    """Standardised logistic regression, full-batch gradient descent."""

    def __init__(self, l2=1e-3, iterations=600, learning_rate=0.5):
        self.l2 = l2
        self.iterations = iterations
        self.learning_rate = learning_rate
        self.means = []
        self.stds = []
        self.weights = []
        self.intercept = 0.0
        self.loss_history = []

    def fit(self, X, y):
        n, d = len(X), len(X[0])
        self.means = [sum(row[j] for row in X) / n for j in range(d)]
        self.stds = []
        for j in range(d):
            var = sum((row[j] - self.means[j]) ** 2 for row in X) / n
            self.stds.append(math.sqrt(var) or 1.0)
        Z = [[(row[j] - self.means[j]) / self.stds[j] for j in range(d)]
             for row in X]
        w = [0.0] * d
        b = 0.0
        self.loss_history = []
        for step in range(self.iterations):
            grad_w = [0.0] * d
            grad_b = 0.0
            loss = 0.0
            for zi, yi in zip(Z, y):
                p = sigmoid(b + sum(wj * zj for wj, zj in zip(w, zi)))
                err = p - yi
                grad_b += err
                for j in range(d):
                    grad_w[j] += err * zi[j]
                loss -= yi * math.log(max(p, 1e-12)) + \
                    (1 - yi) * math.log(max(1 - p, 1e-12))
            loss = loss / n + self.l2 * sum(wj * wj for wj in w)
            if step % 100 == 0 or step == self.iterations - 1:
                self.loss_history.append(round(loss, 6))
            lr = self.learning_rate / (1.0 + step / 200.0)
            for j in range(d):
                w[j] -= lr * (grad_w[j] / n + 2 * self.l2 * w[j])
            b -= lr * grad_b / n
        self.weights = w
        self.intercept = b
        return self

    def predict_proba_one(self, x):
        z = self.intercept + sum(
            wj * (xj - mj) / sj
            for wj, xj, mj, sj in zip(self.weights, x, self.means,
                                      self.stds))
        return sigmoid(z)

    def predict_proba(self, X):
        return [self.predict_proba_one(x) for x in X]

    def contributions(self, x):
        """Per-feature log-odds contributions (weight x standardised x).

        Sorted by absolute size; positive pushes risk up, negative down.
        This is an exact decomposition of the model's log-odds, not an
        approximation.
        """
        parts = [
            (name, wj * (xj - mj) / sj)
            for name, wj, xj, mj, sj in zip(
                FEATURE_NAMES, self.weights, x, self.means, self.stds)
        ]
        return sorted(parts, key=lambda kv: abs(kv[1]), reverse=True)


# ---------------------------------------------------------------------------
# Metrics + baselines
# ---------------------------------------------------------------------------

def auc_score(y, scores):
    """ROC AUC via the Mann-Whitney rank statistic (ties averaged)."""
    order = sorted(range(len(y)), key=lambda i: scores[i])
    ranks = [0.0] * len(y)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    n_pos = sum(y)
    n_neg = len(y) - n_pos
    rank_sum_pos = sum(r for r, yi in zip(ranks, y) if yi == 1)
    return (rank_sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def evaluate(y, probs, threshold=0.5):
    """Held-out metrics for probabilistic predictions."""
    n = len(y)
    eps = 1e-12
    logloss = -sum(
        yi * math.log(max(p, eps)) + (1 - yi) * math.log(max(1 - p, eps))
        for yi, p in zip(y, probs)) / n
    brier = sum((p - yi) ** 2 for yi, p in zip(y, probs)) / n
    tp = sum(1 for yi, p in zip(y, probs) if p >= threshold and yi == 1)
    fp = sum(1 for yi, p in zip(y, probs) if p >= threshold and yi == 0)
    fn = sum(1 for yi, p in zip(y, probs) if p < threshold and yi == 1)
    tn = n - tp - fp - fn
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall else 0.0)
    # Expected calibration error over 10 equal-width probability bins.
    ece = 0.0
    bins = []
    for lo in [i / 10 for i in range(10)]:
        hi = lo + 0.1
        idx = [k for k, p in enumerate(probs)
               if lo <= p < hi or (hi == 1.0 and p == 1.0)]
        if not idx:
            bins.append({'bin': [round(lo, 1), round(hi, 1)], 'n': 0,
                         'mean_predicted': None, 'observed_rate': None})
            continue
        mean_pred = sum(probs[k] for k in idx) / len(idx)
        observed = sum(y[k] for k in idx) / len(idx)
        ece += len(idx) / n * abs(mean_pred - observed)
        bins.append({'bin': [round(lo, 1), round(hi, 1)], 'n': len(idx),
                     'mean_predicted': round(mean_pred, 4),
                     'observed_rate': round(observed, 4)})
    return {
        'n': n,
        'prevalence': round(sum(y) / n, 4),
        'auc': round(auc_score(y, probs), 4),
        'logloss': round(logloss, 4),
        'brier': round(brier, 4),
        'ece': round(ece, 4),
        'threshold': threshold,
        'accuracy': round((tp + tn) / n, 4),
        'precision': round(precision, 4),
        'recall': round(recall, 4),
        'f1': round(f1, 4),
        'confusion': {'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn},
        'calibration_bins': bins,
    }


def prevalence_baseline_probs(train_y, n):
    """Constant predictor: always the training prevalence."""
    p = sum(train_y) / len(train_y)
    return [p] * n


def rule_baseline_probs(rows):
    """Hand rule a receptionist might use, as a scored baseline.

    High if the patient already missed 2+ visits or booked 30+ days
    ahead; medium for 1 prior no-show or 15+ days lead; else low.
    """
    probs = []
    for raw, _ in rows:
        if raw['prior_no_shows'] >= 2 or raw['lead_time_days'] >= 30:
            probs.append(0.55)
        elif raw['prior_no_shows'] == 1 or raw['lead_time_days'] >= 15:
            probs.append(0.35)
        else:
            probs.append(0.10)
    return probs


# ---------------------------------------------------------------------------
# Artefact serialisation with checksum
# ---------------------------------------------------------------------------

BAND_THRESHOLDS = {'moderate_from': 0.15, 'high_from': 0.35}


def band_for(probability):
    if probability >= BAND_THRESHOLDS['high_from']:
        return 'high'
    if probability >= BAND_THRESHOLDS['moderate_from']:
        return 'moderate'
    return 'low'


def artefact_checksum(payload):
    """SHA-256 over the canonical JSON of the payload (no checksum)."""
    canonical = json.dumps(payload, sort_keys=True,
                           separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(canonical).hexdigest()


def choose_threshold(y, probs):
    """Threshold maximising F1 on the given (training) predictions.

    Chosen on train only, then applied unchanged to the held-out set —
    tuning it on the test set would leak and inflate the report.
    """
    best_threshold, best_f1 = 0.5, -1.0
    for step in range(5, 96, 5):
        threshold = step / 100.0
        f1 = evaluate(y, probs, threshold=threshold)['f1']
        if f1 > best_f1:
            best_threshold, best_f1 = threshold, f1
    return best_threshold


def build_artefact(model, train_rows, test_rows, seed, n_total):
    X_test = [vectorize(raw) for raw, _ in test_rows]
    y_test = [label for _, label in test_rows]
    X_train = [vectorize(raw) for raw, _ in train_rows]
    y_train = [label for _, label in train_rows]
    chosen = choose_threshold(y_train, model.predict_proba(X_train))
    payload = {
        'model_name': MODEL_NAME,
        'model_version': MODEL_VERSION,
        'data_label': DATA_LABEL,
        'trained_on': (
            'Synthetic data only, generated in ml/no_show.py '
            '(generate_synthetic) with invented coefficients. '
            'No real patient data. Not clinically valid.'),
        'seed': seed,
        'n_total': n_total,
        'n_train': len(train_rows),
        'n_test': len(test_rows),
        'feature_names': FEATURE_NAMES,
        'means': model.means,
        'stds': model.stds,
        'weights': model.weights,
        'intercept': model.intercept,
        'l2': model.l2,
        'iterations': model.iterations,
        'loss_history': model.loss_history,
        'band_thresholds': BAND_THRESHOLDS,
        'train_chosen_threshold': chosen,
        'held_out_metrics': {
            'model': evaluate(y_test, model.predict_proba(X_test)),
            'model_at_train_chosen_threshold': evaluate(
                y_test, model.predict_proba(X_test), threshold=chosen),
            'prevalence_baseline': evaluate(
                y_test, prevalence_baseline_probs(y_train, len(y_test))),
            'rule_baseline': evaluate(
                y_test, rule_baseline_probs(test_rows)),
        },
    }
    payload['checksum_sha256'] = artefact_checksum(payload)
    return payload


def train_pipeline(n=3000, seed=20261225):
    """Generate -> split -> fit -> artefact. Fully deterministic."""
    rows = generate_synthetic(n=n, seed=seed)
    train_rows, test_rows = stratified_split(rows, seed=seed)
    X_train = [vectorize(raw) for raw, _ in train_rows]
    y_train = [label for _, label in train_rows]
    model = LogisticRegression().fit(X_train, y_train)
    artefact = build_artefact(model, train_rows, test_rows, seed, n)
    return model, artefact
