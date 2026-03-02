import ccxt
from PyQt5.QtCore import QThread, pyqtSignal


class CoinListThread(QThread):
    tickers_updated = pyqtSignal(list)   # list of dicts
    error_occurred = pyqtSignal(str)

    def run(self):
        try:
            exchange = ccxt.upbit()
            tickers = exchange.fetch_tickers()

            result = []
            for symbol, t in tickers.items():
                if not symbol.endswith("/KRW"):
                    continue
                result.append({
                    "symbol": symbol.replace("/KRW", ""),
                    "price": t.get("last") or 0.0,
                    "change": t.get("percentage") or 0.0,
                    "volume_krw": t.get("quoteVolume") or 0.0,
                })

            result.sort(key=lambda x: x["volume_krw"], reverse=True)
            self.tickers_updated.emit(result)

        except Exception as e:
            self.error_occurred.emit(str(e))
