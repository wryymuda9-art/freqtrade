# pragma pylint: disable=missing-docstring, invalid-name, pointless-string-statement
# flake8: noqa: F401
# isort: skip_file
"""
TrendMomentumStrategy
=====================

A trend-following / momentum strategy for Freqtrade.

Idea in one sentence:
    "Only trade in the direction of the long-term trend, enter when short-term
     momentum flips that way with confirmation, and manage risk tightly."

Entry logic (long):
    * Regime filter  : price is above the long EMA (up-trend)        -> optional
    * Trigger        : fast EMA crosses ABOVE slow EMA (momentum up)
    * Momentum guard : RSI above the buy threshold but not overbought
    * Strength guard : ADX above a minimum (there is an actual trend)
    * Volume guard   : volume above its rolling average               -> optional

Exit logic (long):
    * fast EMA crosses BELOW slow EMA (momentum rolls over), OR
    * RSI becomes overbought
    * ...and on top of that the ROI table, stop-loss and trailing stop.

Short entries mirror the long logic and are only produced when the strategy is
allowed to short (`can_short = True`, which requires a futures config).

This file is meant to be readable and tunable. The threshold values are exposed
as Hyperopt parameters so you can optimise them with `freqtrade hyperopt`.

DISCLAIMER: For educational use. Backtest, then run in DRY-RUN, before ever
risking real money. Past performance does not guarantee future results.
"""

# --- Do not remove these imports ---
import numpy as np
import pandas as pd
from datetime import datetime
from pandas import DataFrame
from typing import Optional

from freqtrade.strategy import (
    IStrategy,
    BooleanParameter,
    DecimalParameter,
    IntParameter,
)

# --- TA libraries ---
import talib.abstract as ta
from technical import qtpylib


class TrendMomentumStrategy(IStrategy):
    # Strategy interface version - allow new iterations of the strategy interface.
    INTERFACE_VERSION = 3

    # ----------------------------------------------------------------------
    # Core configuration
    # ----------------------------------------------------------------------

    # Spot, long-only by default. Set to True *and* use a futures config to short.
    can_short: bool = False

    # Timeframe for the strategy. 15m is a sensible middle ground: less noise
    # (and fewer fees) than 1m/5m, more opportunities than 1h/4h.
    timeframe = "15m"

    # Minimal ROI: take profit sooner the longer a trade is open (minutes -> ratio).
    # e.g. grab 6% immediately, but after 4h be happy to exit at break-even.
    minimal_roi = {
        "0": 0.06,
        "40": 0.04,
        "100": 0.02,
        "240": 0.0,
    }

    # Hard stop-loss. A trade is force-closed if it loses this fraction.
    stoploss = -0.08

    # Trailing stop: once a trade is +3% in profit, protect it with a 2% trailing stop.
    trailing_stop = True
    trailing_stop_positive = 0.02
    trailing_stop_positive_offset = 0.03
    trailing_only_offset_is_reached = True

    # Only act on closed candles (no intra-candle repainting).
    process_only_new_candles = True

    # Exit behaviour.
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    # Number of candles the strategy needs before signals are valid (longest EMA).
    startup_candle_count: int = 200

    # ----------------------------------------------------------------------
    # Indicator periods (change here, or turn the *_period params below on to
    # let Hyperopt search them).
    # ----------------------------------------------------------------------
    ema_fast_period: int = 9
    ema_slow_period: int = 21
    ema_trend_period: int = 200
    rsi_period: int = 14
    adx_period: int = 14
    bb_period: int = 20
    volume_window: int = 24  # rolling window for the average-volume filter

    # ----------------------------------------------------------------------
    # Hyperopt parameters (optimise with: freqtrade hyperopt --spaces buy sell)
    # ----------------------------------------------------------------------
    # Entry (long)
    buy_rsi = IntParameter(30, 60, default=50, space="buy", optimize=True)
    buy_adx = IntParameter(15, 40, default=22, space="buy", optimize=True)
    buy_rsi_ceiling = IntParameter(65, 80, default=70, space="buy", optimize=True)
    use_trend_filter = BooleanParameter(default=True, space="buy", optimize=True)
    use_volume_filter = BooleanParameter(default=True, space="buy", optimize=True)

    # Exit (long)
    sell_rsi = IntParameter(60, 90, default=72, space="sell", optimize=True)

    # Entry / exit (short) - only used when can_short is True
    short_rsi = IntParameter(40, 70, default=50, space="sell", optimize=True)
    exit_short_rsi = IntParameter(10, 40, default=28, space="exit", optimize=True)

    # Optional order type mapping.
    order_types = {
        "entry": "limit",
        "exit": "limit",
        "stoploss": "market",
        "stoploss_on_exchange": False,
    }

    order_time_in_force = {"entry": "GTC", "exit": "GTC"}

    plot_config = {
        "main_plot": {
            "ema_fast": {"color": "#2962ff"},
            "ema_slow": {"color": "#ff6d00"},
            "ema_trend": {"color": "#9e9e9e"},
            "bb_upperband": {"color": "#bdbdbd"},
            "bb_lowerband": {"color": "#bdbdbd"},
        },
        "subplots": {
            "RSI": {"rsi": {"color": "#e91e63"}},
            "ADX": {"adx": {"color": "#00897b"}},
            "MACD": {
                "macd": {"color": "#2962ff"},
                "macdsignal": {"color": "#ff6d00"},
            },
        },
    }

    def informative_pairs(self):
        """No additional informative pairs by default."""
        return []

    # ----------------------------------------------------------------------
    # Indicators
    # ----------------------------------------------------------------------
    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # Trend / momentum EMAs
        dataframe["ema_fast"] = ta.EMA(dataframe, timeperiod=self.ema_fast_period)
        dataframe["ema_slow"] = ta.EMA(dataframe, timeperiod=self.ema_slow_period)
        dataframe["ema_trend"] = ta.EMA(dataframe, timeperiod=self.ema_trend_period)

        # Momentum
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=self.rsi_period)

        # Trend strength
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=self.adx_period)

        # MACD (used for plotting / optional confirmation)
        macd = ta.MACD(dataframe)
        dataframe["macd"] = macd["macd"]
        dataframe["macdsignal"] = macd["macdsignal"]
        dataframe["macdhist"] = macd["macdhist"]

        # Bollinger Bands (volatility context)
        bollinger = qtpylib.bollinger_bands(
            qtpylib.typical_price(dataframe), window=self.bb_period, stds=2
        )
        dataframe["bb_lowerband"] = bollinger["lower"]
        dataframe["bb_middleband"] = bollinger["mid"]
        dataframe["bb_upperband"] = bollinger["upper"]

        # Average volume for the volume filter
        dataframe["volume_mean"] = dataframe["volume"].rolling(self.volume_window).mean()

        return dataframe

    # ----------------------------------------------------------------------
    # Entry signals
    # ----------------------------------------------------------------------
    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # ---- LONG ----
        long_conditions = [
            # Trigger: fast EMA crosses above slow EMA -> momentum turning up
            qtpylib.crossed_above(dataframe["ema_fast"], dataframe["ema_slow"]),
            # Momentum guard: RSI confirms strength but is not overbought
            (dataframe["rsi"] > self.buy_rsi.value),
            (dataframe["rsi"] < self.buy_rsi_ceiling.value),
            # Strength guard: there is an actual trend
            (dataframe["adx"] > self.buy_adx.value),
            # Make sure volume is not zero
            (dataframe["volume"] > 0),
        ]
        # Optional regime filter: only go long above the long-term trend EMA
        if self.use_trend_filter.value:
            long_conditions.append(dataframe["close"] > dataframe["ema_trend"])
        # Optional volume filter: above-average participation
        if self.use_volume_filter.value:
            long_conditions.append(dataframe["volume"] > dataframe["volume_mean"])

        dataframe.loc[
            np.logical_and.reduce(long_conditions),
            ["enter_long", "enter_tag"],
        ] = (1, "ema_cross_up")

        # ---- SHORT (only when shorting is enabled) ----
        if self.can_short:
            short_conditions = [
                qtpylib.crossed_below(dataframe["ema_fast"], dataframe["ema_slow"]),
                (dataframe["rsi"] < self.short_rsi.value),
                (dataframe["rsi"] > (100 - self.buy_rsi_ceiling.value)),
                (dataframe["adx"] > self.buy_adx.value),
                (dataframe["volume"] > 0),
            ]
            if self.use_trend_filter.value:
                short_conditions.append(dataframe["close"] < dataframe["ema_trend"])
            if self.use_volume_filter.value:
                short_conditions.append(dataframe["volume"] > dataframe["volume_mean"])

            dataframe.loc[
                np.logical_and.reduce(short_conditions),
                ["enter_short", "enter_tag"],
            ] = (1, "ema_cross_down")

        return dataframe

    # ----------------------------------------------------------------------
    # Exit signals
    # ----------------------------------------------------------------------
    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        # ---- EXIT LONG ----
        exit_long = (
            (
                # Momentum rolls over ...
                qtpylib.crossed_below(dataframe["ema_fast"], dataframe["ema_slow"])
                # ... or RSI is overbought
                | (dataframe["rsi"] > self.sell_rsi.value)
            )
            & (dataframe["volume"] > 0)
        )
        dataframe.loc[exit_long, ["exit_long", "exit_tag"]] = (1, "momentum_fade")

        # ---- EXIT SHORT ----
        if self.can_short:
            exit_short = (
                (
                    qtpylib.crossed_above(dataframe["ema_fast"], dataframe["ema_slow"])
                    | (dataframe["rsi"] < self.exit_short_rsi.value)
                )
                & (dataframe["volume"] > 0)
            )
            dataframe.loc[exit_short, ["exit_short", "exit_tag"]] = (1, "momentum_fade")

        return dataframe

    # ----------------------------------------------------------------------
    # Leverage (only relevant for futures). Keep it conservative by default.
    # ----------------------------------------------------------------------
    def leverage(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: Optional[str],
        side: str,
        **kwargs,
    ) -> float:
        # 1x = no leverage. Raise deliberately and only if you understand the risk.
        return 1.0
