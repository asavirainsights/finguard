"""Metrics for heavily imbalanced data. Accuracy is deliberately not reported."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score


def at_threshold(y: np.ndarray, p: np.ndarray, threshold: float) -> dict[str, float]:
    hit = p >= threshold
    tp, fp = int((hit & (y == 1)).sum()), int((hit & (y == 0)).sum())
    fn, tn = int((~hit & (y == 1)).sum()), int((~hit & (y == 0)).sum())
    precision, recall = tp / (tp + fp) if tp + fp else 0.0, tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return dict(precision=precision, recall=recall, f1=f1, tp=tp, fp=fp, fn=fn, tn=tn)


def ranking(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    if y.sum() == 0 or y.sum() == len(y):
        return dict(roc_auc=float("nan"), pr_auc=float("nan"))
    return dict(roc_auc=float(roc_auc_score(y, p)), pr_auc=float(average_precision_score(y, p)))


def evaluate(y, p, threshold) -> dict[str, float]:
    return {"rows": int(len(y)), "frauds": int(y.sum()), "base_rate": float(y.mean()) if len(y) else 0.0,
            "threshold": float(threshold), **at_threshold(y, p, threshold), **ranking(y, p)}


def best_f1_threshold(y: np.ndarray, p: np.ndarray) -> float:
    precision, recall, cut = precision_recall_curve(y, p)
    f1 = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-12)
    return float(cut[int(np.argmax(f1))])


def recall_threshold(y: np.ndarray, p: np.ndarray, target: float) -> float:
    """Highest threshold that still reaches the target recall."""
    frauds = np.sort(p[y == 1])
    return float(frauds[int(np.floor((1 - target) * len(frauds)))]) if len(frauds) else 1.0


def bootstrap_ci(y, p, metric, rounds: int = 200, seed: int = 0) -> tuple[float, float]:
    """95% interval from resampling frauds and legitimate rows separately."""
    rng = np.random.default_rng(seed)
    pos, neg = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
    values = []
    for _ in range(rounds):
        i = np.concatenate([rng.choice(pos, len(pos)), rng.choice(neg, len(neg))])
        values.append(metric(y[i], p[i]))
    return float(np.quantile(values, 0.025)), float(np.quantile(values, 0.975))


def pr_curve(y: np.ndarray, p: np.ndarray, points: int = 200) -> dict[str, list[float]]:
    """Curve for plotting, sampled evenly over recall. Sampling evenly over rows would leave almost
    no points where the frauds are, because nearly all rows are legitimate."""
    precision, recall, _ = precision_recall_curve(y, p)
    pick = np.unique(np.searchsorted(-recall, -np.linspace(1, 0, points)).clip(0, len(recall) - 1))
    return {"precision": precision[pick].round(4).tolist(), "recall": recall[pick].round(4).tolist()}
