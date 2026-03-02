import ccxt
from PyQt5.QtCore import QThread, pyqtSignal


class PortfolioThread(QThread):
    portfolio_updated = pyqtSignal(list, float)  # rows, total_krw_balance
    error_occurred    = pyqtSignal(str)

    def __init__(self, api_key: str, secret_key: str):
        super().__init__()
        self._api_key    = api_key
        self._secret_key = secret_key

    def run(self):
        try:
            exchange = ccxt.upbit({
                "apiKey": self._api_key,
                "secret": self._secret_key,
                "enableRateLimit": True,
            })
            balance = exchange.fetch_balance()

            krw_free = float(balance.get("KRW", {}).get("free", 0.0))

            # ── 보유 코인 파싱 (Upbit raw info에서 avg_buy_price 획득) ──
            holdings = []
            for account in balance.get("info", []):
                if not isinstance(account, dict):
                    continue
                coin = account.get("currency", "")
                if coin == "KRW":
                    continue
                amt  = float(account.get("balance", 0) or 0) \
                     + float(account.get("locked",  0) or 0)
                avg  = float(account.get("avg_buy_price", 0) or 0)
                if amt <= 0:
                    continue
                holdings.append({"coin": coin, "amount": amt, "avg_buy_price": avg})

            if not holdings:
                self.portfolio_updated.emit([], krw_free)
                return

            # ── KRW 마켓이 있는 코인만 필터 ──
            markets = exchange.load_markets()
            valid_krw = {s for s in markets if s.endswith("/KRW")}
            holdings = [h for h in holdings if f"{h['coin']}/KRW" in valid_krw]

            if not holdings:
                self.portfolio_updated.emit([], krw_free)
                return

            # ── 현재가 일괄 조회 ──
            symbols = [f"{h['coin']}/KRW" for h in holdings]
            tickers = exchange.fetch_tickers(symbols)

            result = []
            for h in holdings:
                sym           = f"{h['coin']}/KRW"
                current_price = float(tickers.get(sym, {}).get("last") or 0)
                value_krw     = current_price * h["amount"]
                if value_krw < 100:          # 먼지(dust) 제외
                    continue
                avg = h["avg_buy_price"]
                result.append({
                    "coin":          h["coin"],
                    "amount":        h["amount"],
                    "avg_buy_price": avg,
                    "current_price": current_price,
                    "value_krw":     value_krw,
                    "profit_rate":   (current_price - avg) / avg * 100 if avg > 0 else 0.0,
                    "profit_krw":    (current_price - avg) * h["amount"] if avg > 0 else 0.0,
                })

            result.sort(key=lambda x: x["value_krw"], reverse=True)
            self.portfolio_updated.emit(result, krw_free)

        except Exception as e:
            self.error_occurred.emit(str(e))
