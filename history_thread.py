import ccxt
from datetime import datetime
from PyQt5.QtCore import QThread, pyqtSignal


class HistoryThread(QThread):
    history_updated = pyqtSignal(list)
    error_occurred  = pyqtSignal(str)

    def __init__(self, api_key: str, secret_key: str):
        super().__init__()
        self._api_key    = api_key
        self._secret_key = secret_key

    def run(self):
        try:
            ex = ccxt.upbit({
                "apiKey": self._api_key,
                "secret": self._secret_key,
                "enableRateLimit": True,
            })
            raw = ex.privateGetOrdersClosed({
                "limit": 100,
                "order_by": "desc",
            })
            result = []
            for o in raw:
                market = o.get("market", "")
                if not market.startswith("KRW-"):
                    continue
                coin      = market.replace("KRW-", "")
                side      = "매수" if o.get("side") == "bid" else "매도"
                avg_price = float(o.get("avg_price") or 0)
                volume    = float(o.get("executed_volume") or 0)
                total     = avg_price * volume
                created   = o.get("created_at", "")
                try:
                    dt = datetime.fromisoformat(created).strftime("%m/%d %H:%M")
                except Exception:
                    dt = created[:16] if len(created) >= 16 else created
                result.append({
                    "datetime": dt,
                    "coin":     coin,
                    "side":     side,
                    "price":    avg_price,
                    "volume":   volume,
                    "total":    total,
                })
            self.history_updated.emit(result)
        except Exception as e:
            self.error_occurred.emit(str(e))
