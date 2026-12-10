"""Стратегии на fractal-defi: basis с α-коридором, статичное плечо, Aave, basis с funding-гейтом.

Все basis-варианты используют один класс сущностей:
HEDGE — шорт perp на Hyperliquid (``HyperliquidEntity``, taker-комиссия),
SPOT — спот с асимметричными издержками входа/выхода из базиса,
AAVE — депозит USDC (только у стратегии с гейтом и у бенчмарка Aave).
"""
from collections import deque
from dataclasses import dataclass

from fractal.core.base import Action, ActionToTake, BaseStrategy, BaseStrategyParams
from fractal.core.base.strategy import NamedEntity
from fractal.core.entities import AaveEntity, HyperliquidEntity, UniswapV3SpotEntity
from fractal.core.entities.protocols.uniswap_v3_spot import UniswapV3SpotEntityException
from fractal.strategies.basis_trading_strategy import BasisTradingStrategy, BasisTradingStrategyHyperparams

from basisgate.config import HOURS_PER_YEAR

# Базовые издержки (basis_pitch, слайд 25: медианный |спред| между ногами в живом vault)
BUY_BASIS_SPREAD = 0.00190   # вход в базис: купить спот + открыть шорт
SELL_BASIS_SPREAD = 0.00389  # выход из базиса: продать спот + закрыть шорт
HL_TAKER_FEE = 0.00045       # taker-комиссия Hyperliquid, базовый уровень


class AsymmetricSpotEntity(UniswapV3SpotEntity):
    """Спот-нога с разной стоимостью покупки и продажи.

    Спред между ногами базиса относим на спот-ногу: покупка спота — это
    вход в базис (``buy_fee``), продажа — выход (``sell_fee``).
    """

    def __init__(self, buy_fee: float, sell_fee: float):
        if buy_fee < 0 or sell_fee < 0:
            raise UniswapV3SpotEntityException(f"fees must be >= 0, got {buy_fee}, {sell_fee}")
        self.buy_fee = buy_fee
        self.sell_fee = sell_fee
        super().__init__(trading_fee=buy_fee)

    def action_buy(self, amount_in_notional: float):
        self.trading_fee = self.buy_fee
        super().action_buy(amount_in_notional)

    def action_sell(self, amount_in_product: float):
        self.trading_fee = self.sell_fee
        super().action_sell(amount_in_product)


@dataclass
class BasisParams(BasisTradingStrategyHyperparams):
    """Коридор по плечу хедж-ноги (L = (1 − α) / α) и издержки."""
    HL_MAX_LEVERAGE: float = 40.0
    COST_MULTIPLIER: float = 1.0


class BandBasisStrategy(BasisTradingStrategy):
    """Базовая стратегия basis_pitch: ребаланс к α* при выходе α из коридора.

    В основном варианте коридор односторонний — только α ≥ α_L (по плечу
    MIN_LEVERAGE = 0); вариант с верхней границей α_U — проверка устойчивости.

    Логика ребалансировки — из ``BasisTradingStrategy`` библиотеки; здесь
    только сущности с нашими издержками и счётчики событий. С коридором
    [0, ∞) по плечу получается статичное плечо: позиция не ребалансируется
    и переоткрывается только после ликвидации.
    """
    PARAMS_CLS = BasisParams

    def set_up(self):
        k = self._params.COST_MULTIPLIER
        self.register_entity(NamedEntity('HEDGE', HyperliquidEntity(
            trading_fee=HL_TAKER_FEE * k, max_leverage=self._params.HL_MAX_LEVERAGE)))
        self.register_entity(NamedEntity('SPOT', AsymmetricSpotEntity(
            buy_fee=BUY_BASIS_SPREAD * k, sell_fee=SELL_BASIS_SPREAD * k)))
        self.n_rebalances = 0
        self.n_liquidations = 0
        self.n_lower = 0  # α < α_L (цена выросла): продаём базис
        self.n_upper = 0  # α > α_U (цена упала): докупаем базис
        super().set_up()

    def predict(self) -> list[ActionToTake]:
        hedge = self.get_entity('HEDGE')
        spot = self.get_entity('SPOT')
        actions = super().predict()
        if actions and self._deposited and not (hedge.balance == 0 and spot.balance == 0):
            self.n_rebalances += 1
            if hedge.balance == 0:
                self.n_liquidations += 1
            elif hedge.leverage > self._params.MAX_LEVERAGE:
                self.n_lower += 1
            else:
                self.n_upper += 1
        return actions


@dataclass
class AaveParams(BaseStrategyParams):
    INITIAL_BALANCE: float = 1_000_000


class AaveHoldStrategy(BaseStrategy[AaveParams]):
    """Безрисковый бенчмарк: весь капитал в USDC на Aave."""

    def set_up(self):
        self.register_entity(NamedEntity('AAVE', AaveEntity()))
        self._deposited = False

    def predict(self) -> list[ActionToTake]:
        if self._deposited:
            return []
        self._deposited = True
        return [ActionToTake('AAVE', Action('deposit', {'amount_in_notional': self._params.INITIAL_BALANCE}))]


@dataclass
class GatedBasisParams(BasisParams):
    """Гейт по funding.

    Сигнал — превышение годовой доходности базиса над Aave:
    g_t = (1 − α*) · f̄_t − w · r_t, где f̄_t — средний funding (годовых)
    за ``GATE_WINDOW_HOURS`` часов строго до t, r_t — APY Aave,
    w = ``GATE_AAVE_WEIGHT`` (1 — сравнение с Aave, 0 — только знак funding).
    Выход из базиса при g_t < ``GATE_EXIT``, возврат при g_t > ``GATE_ENTER``
    (гистерезис ``GATE_ENTER`` ≥ ``GATE_EXIT``); между переключениями не
    меньше ``GATE_MIN_HOLD_HOURS`` часов.
    """
    GATE_WINDOW_HOURS: int = 168
    GATE_EXIT: float = 0.0
    GATE_ENTER: float = 0.03
    GATE_MIN_HOLD_HOURS: int = 24
    GATE_AAVE_WEIGHT: float = 1.0


class GatedBasisStrategy(BandBasisStrategy):
    """Basis с α-коридором + выход в USDC на Aave при низком funding."""
    PARAMS_CLS = GatedBasisParams

    def set_up(self):
        super().set_up()
        self.register_entity(NamedEntity('AAVE', AaveEntity()))
        self._funding = deque(maxlen=self._params.GATE_WINDOW_HOURS)
        self.in_basis = False
        self._hours_in_state = 0
        self.n_switches = 0
        self.gate_log: list[tuple] = []

    def seed_funding(self, rates) -> None:
        """Funding за часы до начала прогона (прогрев скользящего окна)."""
        self._funding.extend(float(r) for r in rates)

    @property
    def _target_alpha(self) -> float:
        return 1.0 / (1.0 + self._params.TARGET_LEVERAGE)

    def gate_signal(self) -> float | None:
        """g_t по funding строго до текущего часа; None, пока окно не заполнено."""
        if len(self._funding) < self._funding.maxlen:
            return None
        f_bar = sum(self._funding) / len(self._funding) * HOURS_PER_YEAR
        r = (1.0 + self.get_entity('AAVE').global_state.lending_rate) ** HOURS_PER_YEAR - 1.0
        return (1.0 - self._target_alpha) * f_bar - self._params.GATE_AAVE_WEIGHT * r

    def predict(self) -> list[ActionToTake]:
        g = self.gate_signal()
        # funding текущего часа попадает в окно только после решения
        self._funding.append(self.get_entity('HEDGE').global_state.funding_rate)
        self._hours_in_state += 1

        if not self._deposited:
            self._deposited = True
            self.in_basis = g is None or g >= self._params.GATE_EXIT
            self._hours_in_state = 0
            amount = self._params.INITIAL_BALANCE
            if self.in_basis:
                return self._open_basis(amount, source=None)
            return [ActionToTake('AAVE', Action('deposit', {'amount_in_notional': amount}))]

        if g is not None and self._hours_in_state >= self._params.GATE_MIN_HOLD_HOURS:
            if self.in_basis and g < self._params.GATE_EXIT:
                return self._switch(False, g, self._close_basis())
            if not self.in_basis and g > self._params.GATE_ENTER:
                amount = self.get_entity('AAVE').balance
                return self._switch(True, g, self._open_basis(amount, source='AAVE'))

        if self.in_basis:
            return BandBasisStrategy.predict(self)
        return []

    def _switch(self, to_basis: bool, g: float, actions: list[ActionToTake]) -> list[ActionToTake]:
        self.in_basis = to_basis
        self._hours_in_state = 0
        self.n_switches += 1
        self.gate_log.append((self.get_entity('HEDGE').global_state.mark_price, to_basis, g))
        return actions

    def _open_basis(self, amount: float, source: str | None) -> list[ActionToTake]:
        """Вход в базис на сумму ``amount`` с долей маржи α*."""
        hedge_share = amount * self._target_alpha
        spot_share = amount - hedge_share
        actions = []
        if source is not None:
            actions.append(ActionToTake(source, Action(
                'withdraw', {'amount_in_notional': lambda s: s.get_entity(source).internal_state.collateral})))
        return actions + [
            ActionToTake('SPOT', Action('deposit', {'amount_in_notional': spot_share})),
            ActionToTake('HEDGE', Action('deposit', {'amount_in_notional': hedge_share})),
            ActionToTake('SPOT', Action('buy', {'amount_in_notional': spot_share})),
            ActionToTake('HEDGE', Action('open_position', {
                'amount_in_product': lambda s: -s.get_entity('SPOT').internal_state.amount})),
        ]

    def _close_basis(self) -> list[ActionToTake]:
        """Выход из базиса: продать спот, закрыть шорт, всё перевести в Aave."""
        return [
            ActionToTake('SPOT', Action('sell', {
                'amount_in_product': lambda s: s.get_entity('SPOT').internal_state.amount})),
            ActionToTake('HEDGE', Action('open_position', {
                'amount_in_product': lambda s: -s.get_entity('HEDGE').size})),
            *self.transfer('HEDGE', 'AAVE', lambda s: s.get_entity('HEDGE').balance),
            *self.transfer('SPOT', 'AAVE', lambda s: s.get_entity('SPOT').internal_state.cash),
        ]
