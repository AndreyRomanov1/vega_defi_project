"""Формула вероятности ликвидации против Монте-Карло GBM."""
import math

import numpy as np
import pytest

from basisgate.calibration import barrier, liquidation_probability, min_alpha, theta


def mc_first_passage(z: float, sigma: float, h: float, n_paths: int = 200_000, n_steps: int = 200,
                     seed: int = 0) -> tuple[float, float]:
    """Доля путей GBM (μ = 0), достигших уровня z за время h.

    Между узлами сетки учитывается пересечение по броуновскому мосту, поэтому
    оценка соответствует непрерывному мониторингу.
    """
    rng = np.random.default_rng(seed)
    dt = h / n_steps
    b = math.log(z)
    x = np.zeros(n_paths)
    alive = np.ones(n_paths, dtype=bool)
    for _ in range(n_steps):
        x_new = x - 0.5 * sigma**2 * dt + sigma * math.sqrt(dt) * rng.standard_normal(n_paths)
        crossed = x_new >= b
        bridge = np.exp(-2.0 * (b - x) * np.maximum(b - x_new, 0.0) / (sigma**2 * dt))
        crossed |= rng.random(n_paths) < bridge
        alive &= ~crossed
        x = x_new
    p = 1.0 - alive.mean()
    return p, math.sqrt(p * (1 - p) / n_paths)


@pytest.mark.parametrize("alpha", [0.127, 0.20])
def test_liquidation_probability_matches_monte_carlo(alpha):
    th, sigma, h = theta("BTC"), 0.72, 7 / 365
    analytic = liquidation_probability(alpha, th, sigma, h)
    mc, se = mc_first_passage(barrier(alpha, th), sigma, h)
    assert 0.001 < analytic < 0.5
    assert abs(analytic - mc) < 4 * se + 1e-4


def test_min_alpha_meets_budget():
    th, sigma = theta("ETH"), 0.95
    a = min_alpha(th, sigma, 1 / 365, 1e-3)
    assert liquidation_probability(a, th, sigma, 1 / 365) <= 1e-3
    assert liquidation_probability(a - 0.005, th, sigma, 1 / 365) > 1e-3
