"""Калибровка доли маржи α по вероятности ликвидации (basis_pitch, слайды 14–22).

Шорт perp с долей маржи α ликвидируется, когда p_t / p_0 достигает барьера
z(α) = 1 / ((1 + θ)(1 − α)), θ = 1 / (2 L_max) для Hyperliquid.
Вероятность ликвидации за горизонт h — вероятность первого достижения
барьера геометрическим броуновским движением.
"""
import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from basisgate.config import HOURS_PER_YEAR

# Максимальное плечо Hyperliquid по активу; θ = 1 / (2 L_max) — как на слайде 17
HL_MAX_LEVERAGE = {"BTC": 40.0, "ETH": 25.0}

EPS_STATIC = 1e-3     # бюджет вероятности ликвидации для α* (Variant 2)
H_STATIC_DAYS = 1.0   # горизонт для α*; на слайде не указан, см. отчёт
EPS_LOWER = 1e-4      # ε_liq для нижней границы α_L
H_LOWER_HOURS = 3.0   # h_liq для нижней границы α_L
VOL_STRESS = 1.5      # стресс-множитель волатильности
# Верхняя граница: α_U = α† + K_reb / (D · κ̃_h). В основном basis не используется
# (при наших издержках она исчезает, слайд 27) — только для проверки устойчивости
K_REB_SHARE = 0.001   # фиксированная стоимость вмешательства, доля капитала (буфер 10 б.п., слайд 25)
H_UPPER_DAYS = 30.0   # горизонт окупаемости вмешательства


def theta(coin: str) -> float:
    return 1.0 / (2.0 * HL_MAX_LEVERAGE[coin])


def barrier(alpha: float, theta_f: float) -> float:
    return 1.0 / ((1.0 + theta_f) * (1.0 - alpha))


def liquidation_probability(alpha: float, theta_f: float, sigma: float, h_years: float, mu: float = 0.0) -> float:
    """Π_liq(α; h) — формула первого достижения барьера (слайд 15)."""
    z = barrier(alpha, theta_f)
    if z <= 1.0:
        return 1.0
    nu = mu / sigma**2 - 0.5
    a = math.log(z) / (sigma * math.sqrt(2.0 * h_years))
    b = nu * sigma * math.sqrt(h_years) / math.sqrt(2.0)
    return 0.5 * math.erfc(a - b) + 0.5 * z ** (2.0 * nu) * math.erfc(a + b)


def min_alpha(theta_f: float, sigma: float, h_years: float, eps: float) -> float:
    """Наименьшее α с Π_liq(α; h) ≤ ε (Π монотонно убывает по α) — бисекция."""
    lo, hi = 0.0, 0.999
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if liquidation_probability(mid, theta_f, sigma, h_years) <= eps:
            hi = mid
        else:
            lo = mid
    return hi


def annual_vol(price: pd.Series) -> float:
    """Годовая волатильность по часовым лог-доходностям."""
    r = np.log(price).diff().dropna()
    return float(r.std() * math.sqrt(HOURS_PER_YEAR))


def leverage(alpha: float) -> float:
    """Плечо хедж-ноги в терминах fractal: |size|·mark / баланс маржи = (1 − α) / α."""
    return (1.0 - alpha) / alpha


@dataclass
class AlphaCalibration:
    coin: str
    theta: float
    sigma: float
    sigma_stressed: float
    mean_funding_apr: float
    alpha_star: float
    alpha_lower: float
    alpha_upper: float

    @property
    def target_leverage(self) -> float:
        return leverage(self.alpha_star)

    @property
    def max_leverage(self) -> float:
        """Верхний триггер по плечу соответствует нижней границе α_L."""
        return leverage(self.alpha_lower)

    @property
    def min_leverage(self) -> float:
        return leverage(self.alpha_upper)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.update(target_leverage=self.target_leverage, min_leverage=self.min_leverage,
                 max_leverage=self.max_leverage)
        return d


def calibrate(coin: str, price: pd.Series, funding: pd.Series) -> AlphaCalibration:
    """Калибровка по ряду периода подбора: α*, α_L, α_U."""
    th = theta(coin)
    sigma = annual_vol(price)
    sigma_s = VOL_STRESS * sigma
    alpha_star = min_alpha(th, sigma_s, H_STATIC_DAYS / 365.0, EPS_STATIC)
    alpha_lower = min_alpha(th, sigma_s, H_LOWER_HOURS / HOURS_PER_YEAR, EPS_LOWER)
    funding_apr = float(funding.mean() * HOURS_PER_YEAR)
    kappa_h = funding_apr * H_UPPER_DAYS / 365.0
    alpha_upper = alpha_star + K_REB_SHARE / kappa_h
    return AlphaCalibration(coin, th, sigma, sigma_s, funding_apr, alpha_star, alpha_lower, alpha_upper)
