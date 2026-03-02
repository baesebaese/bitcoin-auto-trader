import ccxt
from PyQt5.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QDoubleSpinBox, QSpinBox,
    QPushButton, QGroupBox, QStackedWidget, QMessageBox,
)
from PyQt5.QtCore import QThread, pyqtSignal, Qt
from PyQt5.QtGui import QFont


# ──────────────────────────────────────────────────────────────────────
# 백그라운드 워커
# ──────────────────────────────────────────────────────────────────────

class _BalanceFetcher(QThread):
    fetched = pyqtSignal(float, float)   # krw, coin_free
    failed  = pyqtSignal(str)

    def __init__(self, api_key: str, secret_key: str, coin: str):
        super().__init__()
        self._api_key    = api_key
        self._secret_key = secret_key
        self._coin       = coin

    def run(self):
        try:
            ex = ccxt.upbit({"apiKey": self._api_key, "secret": self._secret_key})
            bal = ex.fetch_balance()
            krw  = float(bal.get("KRW",        {}).get("free", 0.0))
            coin = float(bal.get(self._coin,   {}).get("free", 0.0))
            self.fetched.emit(krw, coin)
        except Exception as e:
            self.failed.emit(str(e))


class _OrderExecutor(QThread):
    success = pyqtSignal(str)
    failed  = pyqtSignal(str)

    def __init__(self, api_key: str, secret_key: str, symbol: str,
                 side: str, krw_amount: float = 0, coin_amount: float = 0):
        super().__init__()
        self._api_key     = api_key
        self._secret_key  = secret_key
        self._symbol      = symbol
        self._side        = side
        self._krw_amount  = krw_amount
        self._coin_amount = coin_amount

    def run(self):
        try:
            ex = ccxt.upbit({"apiKey": self._api_key, "secret": self._secret_key,
                             "enableRateLimit": True})
            if self._side == "buy":
                order = ex.create_order(
                    self._symbol, "market", "buy",
                    amount=None, params={"cost": self._krw_amount},
                )
                self.success.emit(
                    f"매수 완료\n{self._krw_amount:,.0f} KRW\n주문 ID: {order.get('id', '-')}"
                )
            else:
                order = ex.create_order(
                    self._symbol, "market", "sell", amount=self._coin_amount,
                )
                self.success.emit(
                    f"매도 완료\n{self._coin_amount:.8f} {self._symbol.replace('/KRW','')}\n"
                    f"주문 ID: {order.get('id', '-')}"
                )
        except Exception as e:
            self.failed.emit(str(e))


# ──────────────────────────────────────────────────────────────────────
# 수동 주문 다이얼로그
# ──────────────────────────────────────────────────────────────────────

class ManualOrderDialog(QDialog):
    def __init__(self, coin: str, price: float,
                 access_key: str, secret_key: str, parent=None):
        super().__init__(parent)
        self._coin        = coin
        self._symbol      = f"{coin}/KRW"
        self._price       = price
        self._access_key  = access_key
        self._secret_key  = secret_key
        self._krw_bal     = 0.0
        self._coin_bal    = 0.0
        self._fetcher     = None
        self._executor    = None

        self.setWindowTitle(f"{coin} / KRW  수동 주문")
        self.setFixedWidth(400)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self._init_ui()
        self._fetch_balance()

    # ── UI 구성 ────────────────────────────────────────────────────────

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setSpacing(10)

        # ── 코인 정보 헤더 ──
        header = QLabel(f"<b>{self._coin} / KRW</b>")
        header.setAlignment(Qt.AlignCenter)
        f = QFont()
        f.setPointSize(13)
        header.setFont(f)
        root.addWidget(header)

        price_lbl = QLabel(f"현재가: <b>{self._price:,.0f} KRW</b>")
        price_lbl.setAlignment(Qt.AlignCenter)
        root.addWidget(price_lbl)

        self._balance_lbl = QLabel("잔고 조회 중...")
        self._balance_lbl.setAlignment(Qt.AlignCenter)
        self._balance_lbl.setStyleSheet("color: gray;")
        root.addWidget(self._balance_lbl)

        # ── 매수 / 매도 탭 버튼 ──
        tab_row = QHBoxLayout()
        self._buy_btn  = QPushButton("매수")
        self._sell_btn = QPushButton("매도")
        for btn in (self._buy_btn, self._sell_btn):
            btn.setCheckable(True)
            btn.setMinimumHeight(36)
        self._buy_btn.setChecked(True)
        self._buy_btn.clicked.connect(lambda: self._switch(0))
        self._sell_btn.clicked.connect(lambda: self._switch(1))
        self._apply_tab_style()
        tab_row.addWidget(self._buy_btn)
        tab_row.addWidget(self._sell_btn)
        root.addLayout(tab_row)

        # ── 매수 / 매도 폼 (스택) ──
        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_buy_form())
        self._stack.addWidget(self._build_sell_form())
        root.addWidget(self._stack)

        # ── 하단 버튼 ──
        btn_row = QHBoxLayout()
        cancel = QPushButton("취소")
        cancel.clicked.connect(self.reject)
        self._confirm_btn = QPushButton("주문 실행")
        self._confirm_btn.setMinimumHeight(36)
        self._confirm_btn.clicked.connect(self._on_confirm)
        btn_row.addWidget(cancel)
        btn_row.addWidget(self._confirm_btn)
        root.addLayout(btn_row)

    def _build_buy_form(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        self._krw_avail_lbl = QLabel("사용 가능 KRW: -")
        layout.addWidget(self._krw_avail_lbl)

        row = QHBoxLayout()
        row.addWidget(QLabel("매수금액:"))
        self._buy_spin = QSpinBox()
        self._buy_spin.setRange(1, 100_000)
        self._buy_spin.setValue(1)
        self._buy_spin.setSuffix(" 만원")
        self._buy_spin.valueChanged.connect(self._update_buy_preview)
        row.addWidget(self._buy_spin)
        max_btn = QPushButton("최대")
        max_btn.clicked.connect(self._set_buy_max)
        row.addWidget(max_btn)
        layout.addLayout(row)

        self._buy_preview = QLabel("예상 수량: -")
        self._buy_preview.setStyleSheet("color: #c0392b;")
        layout.addWidget(self._buy_preview)

        return w

    def _build_sell_form(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        self._coin_avail_lbl = QLabel(f"보유 {self._coin}: -")
        layout.addWidget(self._coin_avail_lbl)

        pct_row = QHBoxLayout()
        for pct in [25, 50, 75, 100]:
            btn = QPushButton(f"{pct}%")
            btn.clicked.connect(lambda _, p=pct: self._set_sell_pct(p))
            pct_row.addWidget(btn)
        layout.addLayout(pct_row)

        row = QHBoxLayout()
        row.addWidget(QLabel("매도수량:"))
        self._sell_edit = QLineEdit()
        self._sell_edit.setPlaceholderText(f"{self._coin} 수량 입력")
        self._sell_edit.textChanged.connect(self._update_sell_preview)
        row.addWidget(self._sell_edit)
        layout.addLayout(row)

        self._sell_preview = QLabel("예상 금액: -")
        self._sell_preview.setStyleSheet("color: #2980b9;")
        layout.addWidget(self._sell_preview)

        return w

    # ── 탭 전환 ────────────────────────────────────────────────────────

    def _switch(self, index: int):
        self._buy_btn.setChecked(index == 0)
        self._sell_btn.setChecked(index == 1)
        self._stack.setCurrentIndex(index)
        self._apply_tab_style()

    def _apply_tab_style(self):
        self._buy_btn.setStyleSheet(
            "background:#c0392b; color:white; font-weight:bold;"
            if self._buy_btn.isChecked() else ""
        )
        self._sell_btn.setStyleSheet(
            "background:#2980b9; color:white; font-weight:bold;"
            if self._sell_btn.isChecked() else ""
        )

    # ── 잔고 조회 ──────────────────────────────────────────────────────

    def _fetch_balance(self):
        self._fetcher = _BalanceFetcher(self._access_key, self._secret_key, self._coin)
        self._fetcher.fetched.connect(self._on_balance)
        self._fetcher.failed.connect(lambda e: self._balance_lbl.setText(f"잔고 조회 실패: {e}"))
        self._fetcher.start()

    def _on_balance(self, krw: float, coin_amt: float):
        self._krw_bal  = krw
        self._coin_bal = coin_amt
        self._balance_lbl.setText(
            f"KRW {krw:,.0f}  |  {self._coin} {coin_amt:.8f}"
        )
        self._balance_lbl.setStyleSheet("")
        self._krw_avail_lbl.setText(f"사용 가능 KRW: {krw:,.0f} 원")
        self._coin_avail_lbl.setText(f"보유 {self._coin}: {coin_amt:.8f}")
        self._buy_spin.setRange(1, max(1, int(krw // 10_000)))
        self._update_buy_preview()
        self._update_sell_preview()

    # ── 미리보기 업데이트 ──────────────────────────────────────────────

    def _set_buy_max(self):
        self._buy_spin.setValue(max(1, int(self._krw_bal // 10_000)))

    def _set_sell_pct(self, pct: int):
        amt = self._coin_bal * pct / 100
        self._sell_edit.setText(f"{amt:.8f}")

    def _update_buy_preview(self):
        krw = self._buy_spin.value() * 10_000
        if self._price > 0:
            qty = krw / self._price
            self._buy_preview.setText(f"예상 수량: ≈ {qty:.8f} {self._coin}")

    def _update_sell_preview(self):
        try:
            amt = float(self._sell_edit.text())
            self._sell_preview.setText(f"예상 금액: ≈ {amt * self._price:,.0f} KRW")
        except ValueError:
            self._sell_preview.setText("예상 금액: -")

    # ── 주문 실행 ──────────────────────────────────────────────────────

    def _on_confirm(self):
        is_buy = self._buy_btn.isChecked()

        if is_buy:
            krw_amount = self._buy_spin.value() * 10_000
            if krw_amount < 5_000:
                QMessageBox.warning(self, "오류", "최소 주문금액은 5,000원입니다.")
                return
            self._executor = _OrderExecutor(
                self._access_key, self._secret_key,
                self._symbol, "buy", krw_amount=krw_amount,
            )
        else:
            try:
                coin_amount = float(self._sell_edit.text())
            except ValueError:
                QMessageBox.warning(self, "오류", "수량을 올바르게 입력하세요.")
                return
            if coin_amount <= 0:
                QMessageBox.warning(self, "오류", "0보다 큰 수량을 입력하세요.")
                return
            self._executor = _OrderExecutor(
                self._access_key, self._secret_key,
                self._symbol, "sell", coin_amount=coin_amount,
            )

        self._confirm_btn.setEnabled(False)
        self._confirm_btn.setText("주문 중...")
        self._executor.success.connect(self._on_success)
        self._executor.failed.connect(self._on_failed)
        self._executor.start()

    def _on_success(self, msg: str):
        QMessageBox.information(self, "주문 완료", msg)
        self.accept()

    def _on_failed(self, msg: str):
        QMessageBox.critical(self, "주문 실패", msg)
        self._confirm_btn.setEnabled(True)
        self._confirm_btn.setText("주문 실행")
