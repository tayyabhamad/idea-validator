"""k-means over card vectors, with a fixed seed and an ordering that does not depend on input order."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray
from sklearn.cluster import KMeans

Matrix = NDArray[np.float64]


def normalise(matrix: Matrix) -> Matrix:
    """Unit-length rows, so a dot product is the cosine similarity."""
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


def choose_k(n_cards: int, k_min: int, k_max: int) -> int:
    """k grows with the square root of the corpus and stays inside the configured bounds."""
    if n_cards <= 0:
        return 0
    k = round(math.sqrt(n_cards / 2))
    return max(1, min(n_cards, max(k_min, min(k_max, k))))


def cluster(matrix: Matrix, k: int, seed: int, n_init: int) -> list[list[int]]:
    """Row indexes of each cluster, largest cluster first (ties: the cluster holding the earliest row).

    Callers sort their rows by card id first, which makes the whole result repeatable.
    """
    n_rows = matrix.shape[0]
    if n_rows == 0:
        return []
    if k <= 1 or n_rows == 1:
        labels = [0] * n_rows
    else:
        model = KMeans(n_clusters=min(k, n_rows), random_state=seed, n_init=n_init)
        labels = [int(label) for label in model.fit_predict(matrix)]
    groups: dict[int, list[int]] = {}
    for row, label in enumerate(labels):
        groups.setdefault(label, []).append(row)
    return sorted(groups.values(), key=lambda rows: (-len(rows), rows[0]))


def centroids(matrix: Matrix, groups: list[list[int]]) -> Matrix:
    return normalise(np.vstack([matrix[rows].mean(axis=0) for rows in groups]))
