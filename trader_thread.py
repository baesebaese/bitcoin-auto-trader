import time
import ccxt
import pandas as pd
from PyQt5.QtCore import QThread, pyqtSignal

CANDLE_INTERVAL = "1h"
MA_SHORT = 7
MA_LONG = 30
RSI_PERIOD = 14
OHLCV_LIMIT = 50
CHECK_INTERVAL_SEC = 60
MIN_VALUE_KRW = 5_000 # 포지션 인식 최소 KRW 환산액
REQUEST_DELAY = 0.12  # OHLCV 요청 간격(초) — Upbit 10req/s 제한 대응

STRATEGIES = ["MA 이동평균", "RSI", "볼린저 밴드", "MACD + RSI", "볼린저 밴드 + RSI"]


class TraderThread(QThread):
    coins_updated   = pyqtSignal(list)               # [{...}, ...]
    balance_updated = pyqtSignal(float, float, dict) # krw, coin_total_krw, {coin: free_amount}
    log_message     = pyqtSignal(str)
    error_occurred  = pyqtSignal(str)

    def __init__(self, api_key: str, secret_key: str, invest_amount: float,
                 strategy: str = "MA 이동평균"):
        super().__init__()
        self._api_key = api_key
        self._secret_key = secret_key
        self._invest_amount = invest_amount
        self._strategy = strategy
        self._running = False
        self.exchange = None

    def stop(self):
        self._running = False

    def run(self):
        self._running = True
        try:
            self._init_exchange()
        except ccxt.AuthenticationError as e:
            self.error_occurred.emit(f"인증 실패: {e}")
            self._running = False
            return
        except Exception as e:
            self.error_occurred.emit(f"거래소 초기화 오류: {e}")
            self._running = False
            return

        self.log_message.emit("트레이딩 시작")

        while self._running:
            try:
                # ── 1. 전체 KRW 마켓 티커 (거래량 내림차순) ──────────────────
                sorted_tickers = self._fetch_sorted_tickers()
                ticker_prices  = {sym: price for sym, price, _ in sorted_tickers}
                vol_rank_map   = {sym: i for i, (sym, _, _) in enumerate(sorted_tickers)}

                # ── 2. 잔고 조회 + 평균매수가 파싱 ───────────────────────────
                balance = self.exchange.fetch_balance()
                krw = float(balance.get("KRW", {}).get("free", 0.0))
                avg_buy_prices = self._parse_avg_buy_prices(balance)

                # ── 3. 현재 보유 포지션 ───────────────────────────────────────
                held_coins = self._get_held_coins(balance, ticker_prices)
                self.log_message.emit(
                    f"보유 종목({len(held_coins)}): "
                    + (", ".join(sorted(held_coins)) if held_coins else "없음")
                )

                # ── 4. 스캔 대상 = 보유 종목 ∪ 전체 KRW 마켓 ────────────────
                top_symbols  = [sym for sym, _, _ in sorted_tickers]
                held_symbols = {f"{c}/KRW" for c in held_coins}
                scan_list    = list(held_symbols | set(top_symbols))

                # ── 5. 각 코인 OHLCV 분석 (요청 간격 준수) ───────────────────
                coin_data = []
                for symbol in scan_list:
                    if not self._running:
                        break
                    data = self._analyze_coin(symbol, vol_rank_map.get(symbol, 9999))
                    if data:
                        coin = data["coin"]
                        amt  = float(balance.get(coin, {}).get("free", 0.0))
                        avg  = avg_buy_prices.get(coin, 0.0)
                        data["held"] = coin in held_coins
                        data["avg_buy_price"] = avg
                        if data["held"] and avg > 0:
                            data["profit_rate"] = (data["price"] - avg) / avg * 100
                            data["profit_krw"]  = (data["price"] - avg) * amt
                        else:
                            data["profit_rate"] = 0.0
                            data["profit_krw"]  = 0.0
                        coin_data.append(data)
                    time.sleep(REQUEST_DELAY)

                if not self._running:
                    break

                coin_data.sort(key=lambda x: x["vol_rank"])
                self.coins_updated.emit(coin_data)

                coin_balances = {
                    sym.replace("/KRW", ""): float(balance.get(sym.replace("/KRW", ""), {}).get("free", 0.0))
                    for sym in scan_list
                }
                coin_total_krw = sum(
                    amt * ticker_prices.get(f"{coin}/KRW", 0.0)
                    for coin, amt in coin_balances.items()
                )
                self.balance_updated.emit(krw, coin_total_krw, coin_balances)

                # ── 6. 전략 실행 ──────────────────────────────────────────────
                for data in coin_data:
                    if not self._running:
                        break
                    if data["signal"] == "BEARISH" and data["coin"] in held_coins:
                        amt = float(balance.get(data["coin"], {}).get("free", 0.0))
                        self._sell(data["symbol"], amt)
                        held_coins.discard(data["coin"])

                bullish_candidates = sorted(
                    [d for d in coin_data if d["signal"] == "BULLISH" and d["coin"] not in held_coins],
                    key=lambda x: x["vol_rank"],
                )
                remaining_krw = krw
                for data in bullish_candidates:
                    if not self._running:
                        break
                    if remaining_krw < self._invest_amount:
                        break
                    spent = self._buy(data["symbol"], remaining_krw)
                    if spent > 0:
                        remaining_krw -= spent
                        held_coins.add(data["coin"])

            except ccxt.AuthenticationError as e:
                self.error_occurred.emit(f"인증 오류: {e}")
                self.stop()
                break
            except ccxt.NetworkError as e:
                self.log_message.emit(f"네트워크 오류 (재시도 예정): {e}")
            except ccxt.RateLimitExceeded as e:
                self.log_message.emit(f"요청 한도 초과, 10초 추가 대기: {e}")
                self._interruptible_sleep(10)
            except Exception as e:
                self.log_message.emit(f"오류 발생: {e}")

            self._interruptible_sleep(CHECK_INTERVAL_SEC)

        self.log_message.emit("트레이딩 종료")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _init_exchange(self):
        self.exchange = ccxt.upbit({
            "apiKey": self._api_key,
            "secret": self._secret_key,
            "enableRateLimit": True,
        })
        self.exchange.load_markets()
        self.log_message.emit("거래소 연결 완료")

    def _fetch_sorted_tickers(self) -> list[tuple[str, float, float]]:
        tickers = self.exchange.fetch_tickers()
        pairs = [
            (sym, t.get("last") or 0.0, t.get("quoteVolume") or 0.0)
            for sym, t in tickers.items()
            if sym.endswith("/KRW")
        ]
        pairs.sort(key=lambda x: x[2], reverse=True)
        return pairs

    def _parse_avg_buy_prices(self, balance: dict) -> dict[str, float]:
        """balance['info']에서 Upbit avg_buy_price 파싱."""
        result = {}
        for account in balance.get("info", []):
            if not isinstance(account, dict):
                continue
            currency = account.get("currency", "")
            avg = account.get("avg_buy_price", 0)
            try:
                result[currency] = float(avg) if avg else 0.0
            except (ValueError, TypeError):
                result[currency] = 0.0
        return result

    def _get_held_coins(self, balance: dict, ticker_prices: dict) -> set[str]:
        held = set()
        skip = {"KRW", "info", "free", "used", "total", "timestamp", "datetime"}
        for key, info in balance.items():
            if key in skip or not isinstance(info, dict):
                continue
            free  = float(info.get("free", 0.0))
            price = ticker_prices.get(f"{key}/KRW", 0.0)
            if free * price >= MIN_VALUE_KRW:
                held.add(key)
        return held

    def _analyze_coin(self, symbol: str, vol_rank: int) -> dict | None:
        """OHLCV 조회 + 지표 계산. RateLimitExceeded는 재시도."""
        for attempt in range(3):
            try:
                ohlcv = self.exchange.fetch_ohlcv(symbol, CANDLE_INTERVAL, limit=OHLCV_LIMIT)
                df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])

                # MA
                df["ma7"]  = df["close"].rolling(MA_SHORT).mean()
                df["ma30"] = df["close"].rolling(MA_LONG).mean()

                # RSI
                delta    = df["close"].diff()
                avg_gain = delta.clip(lower=0).ewm(com=RSI_PERIOD - 1, adjust=False).mean()
                avg_loss = (-delta.clip(upper=0)).ewm(com=RSI_PERIOD - 1, adjust=False).mean()
                df["rsi"] = 100 - 100 / (1 + avg_gain / (avg_loss + 1e-10))

                # MACD
                df["macd"]        = (df["close"].ewm(span=12, adjust=False).mean()
                                   - df["close"].ewm(span=26, adjust=False).mean())
                df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()

                # 볼린저 밴드
                bb_mid         = df["close"].rolling(20).mean()
                bb_std         = df["close"].rolling(20).std()
                df["bb_upper"] = bb_mid + 2 * bb_std
                df["bb_lower"] = bb_mid - 2 * bb_std

                signal = self._detect_signal(df)

                def _f(val):
                    return float(val) if not pd.isna(val) else 0.0

                return {
                    "symbol":      symbol,
                    "coin":        symbol.replace("/KRW", ""),
                    "price":       float(df["close"].iloc[-1]),
                    "ma7":         _f(df["ma7"].iloc[-1]),
                    "ma30":        _f(df["ma30"].iloc[-1]),
                    "rsi":         _f(df["rsi"].iloc[-1]),
                    "macd":        _f(df["macd"].iloc[-1]),
                    "macd_signal": _f(df["macd_signal"].iloc[-1]),
                    "bb_upper":    _f(df["bb_upper"].iloc[-1]),
                    "bb_lower":    _f(df["bb_lower"].iloc[-1]),
                    "signal":      signal,
                    "vol_rank":    vol_rank,
                }
            except ccxt.RateLimitExceeded:
                wait = (attempt + 1) * 3
                self.log_message.emit(f"{symbol} 속도 제한, {wait}초 대기 후 재시도")
                time.sleep(wait)
            except Exception as e:
                self.log_message.emit(f"{symbol} 분석 실패: {e}")
                return None
        return None

    def _detect_signal(self, df: pd.DataFrame) -> str:
        if len(df) < MA_LONG:
            return "NEUTRAL"
        s = self._strategy

        if s == "MA 이동평균":
            ma7, ma30 = df["ma7"].iloc[-1], df["ma30"].iloc[-1]
            if pd.isna(ma7) or pd.isna(ma30):
                return "NEUTRAL"
            return "BULLISH" if ma7 > ma30 else "BEARISH"

        elif s == "RSI":
            rsi = df["rsi"].iloc[-1]
            if pd.isna(rsi):
                return "NEUTRAL"
            if rsi < 30:
                return "BULLISH"
            if rsi > 70:
                return "BEARISH"
            return "NEUTRAL"

        elif s == "볼린저 밴드":
            price = df["close"].iloc[-1]
            upper = df["bb_upper"].iloc[-1]
            lower = df["bb_lower"].iloc[-1]
            if pd.isna(upper) or pd.isna(lower):
                return "NEUTRAL"
            if price <= lower:
                return "BULLISH"
            if price >= upper:
                return "BEARISH"
            return "NEUTRAL"

        elif s == "MACD + RSI":
            macd = df["macd"].iloc[-1]
            msig = df["macd_signal"].iloc[-1]
            rsi  = df["rsi"].iloc[-1]
            if pd.isna(macd) or pd.isna(msig) or pd.isna(rsi):
                return "NEUTRAL"
            if macd > msig and rsi < 70:
                return "BULLISH"
            if macd < msig or rsi > 80:
                return "BEARISH"
            return "NEUTRAL"

        elif s == "볼린저 밴드 + RSI":
            price = df["close"].iloc[-1]
            upper = df["bb_upper"].iloc[-1]
            lower = df["bb_lower"].iloc[-1]
            rsi   = df["rsi"].iloc[-1]
            if pd.isna(upper) or pd.isna(lower) or pd.isna(rsi):
                return "NEUTRAL"
            if price <= lower and rsi < 35:
                return "BULLISH"
            if price >= upper and rsi > 65:
                return "BEARISH"
            return "NEUTRAL"

        return "NEUTRAL"

    def _buy(self, symbol: str, available_krw: float) -> float:
        krw_amount = min(self._invest_amount, available_krw)
        coin = symbol.replace("/KRW", "")
        if krw_amount < MIN_VALUE_KRW:
            return 0.0
        try:
            order = self.exchange.create_order(
                symbol=symbol, type="market", side="buy",
                amount=None, params={"cost": krw_amount},
            )
            self.log_message.emit(f"[{coin}] 매수 {krw_amount:,.0f}원  주문ID={order.get('id', '-')}")
            return krw_amount
        except ccxt.InsufficientFunds as e:
            self.log_message.emit(f"[{coin}] 잔고 부족: {e}")
        except ccxt.InvalidOrder as e:
            self.log_message.emit(f"[{coin}] 유효하지 않은 주문: {e}")
        return 0.0

    def _sell(self, symbol: str, coin_amount: float):
        coin = symbol.replace("/KRW", "")
        if coin_amount <= 0:
            return
        try:
            order = self.exchange.create_order(
                symbol=symbol, type="market", side="sell", amount=coin_amount,
            )
            self.log_message.emit(f"[{coin}] 매도 {coin_amount:.8f}  주문ID={order.get('id', '-')}")
        except ccxt.InsufficientFunds as e:
            self.log_message.emit(f"[{coin}] 잔고 부족: {e}")
        except ccxt.InvalidOrder as e:
            self.log_message.emit(f"[{coin}] 유효하지 않은 주문: {e}")

    def _interruptible_sleep(self, seconds: int):
        elapsed = 0
        while self._running and elapsed < seconds:
            time.sleep(1)
            elapsed += 1
