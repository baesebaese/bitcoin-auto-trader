from datetime import datetime
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QLabel, QLineEdit,
    QPushButton, QTextEdit, QComboBox,
    QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QProgressBar,
)
from PyQt5.QtGui import QColor
from PyQt5.QtCore import Qt, QTimer
from trader_thread import TraderThread, STRATEGIES
from coin_list_thread import CoinListThread
from manual_order_dialog import ManualOrderDialog
from portfolio_thread import PortfolioThread


class _NumericItem(QTableWidgetItem):
    def __lt__(self, other):
        try:
            return self.data(Qt.UserRole) < other.data(Qt.UserRole)
        except TypeError:
            return super().__lt__(other)


class TraderWindow(QMainWindow):
    def __init__(self, access_key: str, secret_key: str, invest_amount: int):
        super().__init__()
        self._access_key = access_key
        self._secret_key = secret_key
        self._invest_amount = invest_amount   # KRW
        self.thread: TraderThread | None = None
        self._coin_thread: CoinListThread | None = None
        self._portfolio_thread: PortfolioThread | None = None
        self._capacity_thread: PortfolioThread | None = None
        self._balance_thread: PortfolioThread | None = None
        self._all_tickers: list = []
        self._init_ui()

    # ------------------------------------------------------------------
    # UI setup
    # ------------------------------------------------------------------

    def _init_ui(self):
        self.setWindowTitle("코인 자동매매 - 골든크로스 전략")
        self.resize(820, 680)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)

        tabs = QTabWidget()
        tabs.addTab(self._build_trader_tab(),    "자동매매 (상위 10종목)")
        tabs.addTab(self._build_coin_list_tab(), "코인 목록")
        tabs.addTab(self._build_portfolio_tab(), "내 보유 코인")
        tabs.addTab(self._build_capacity_tab(), "투자 여력")
        tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(tabs)

    # ── Tab 1: Auto trader ─────────────────────────────────────────────

    def _build_trader_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(10)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(self._build_status_group())
        layout.addWidget(self._build_control_group())
        layout.addWidget(self._build_log_group())
        return w

    def _build_status_group(self) -> QGroupBox:
        invest_man = self._invest_amount // 10_000
        group = QGroupBox(
            f"스캔 결과  ·  코인당 {invest_man}만원  ·  전체 KRW 마켓 스캔  ·  잔액 소진 시까지 매수"
        )
        layout = QVBoxLayout(group)

        self.coin_status_table = QTableWidget(0, 7)
        self.coin_status_table.setHorizontalHeaderLabels(
            ["보유", "코인", "현재가 (KRW)", "MA7", "MA30", "신호", "수익률"]
        )
        self.coin_status_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.coin_status_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.coin_status_table.setAlternatingRowColors(True)
        hdr = self.coin_status_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.Stretch)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.coin_status_table.setMinimumHeight(200)
        layout.addWidget(self.coin_status_table)

        krw_row = QHBoxLayout()
        krw_row.addWidget(QLabel("KRW 잔고:"))
        self.krw_label = QLabel("-")
        self.krw_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        krw_row.addWidget(self.krw_label)
        layout.addLayout(krw_row)

        coin_row = QHBoxLayout()
        coin_row.addWidget(QLabel("코인 평가금액:"))
        self.coin_total_label = QLabel("-")
        self.coin_total_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        coin_row.addWidget(self.coin_total_label)
        layout.addLayout(coin_row)

        total_row = QHBoxLayout()
        total_row.addWidget(QLabel("총 자산:"))
        self.total_label = QLabel("-")
        self.total_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.total_label.setStyleSheet("font-weight: bold;")
        total_row.addWidget(self.total_label)
        layout.addLayout(total_row)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._balance_refresh_btn = QPushButton("잔고 새로고침")
        self._balance_refresh_btn.setFixedWidth(110)
        self._balance_refresh_btn.clicked.connect(self._refresh_balance)
        btn_row.addWidget(self._balance_refresh_btn)
        layout.addLayout(btn_row)

        return group

    def _build_control_group(self) -> QGroupBox:
        group = QGroupBox("컨트롤")
        layout = QHBoxLayout(group)

        layout.addWidget(QLabel("전략:"))
        self._strategy_combo = QComboBox()
        self._strategy_combo.addItems(STRATEGIES)
        self._strategy_combo.setMinimumWidth(160)
        layout.addWidget(self._strategy_combo)

        layout.addStretch()

        self.start_btn = QPushButton("Start")
        self.start_btn.clicked.connect(self._on_start)
        layout.addWidget(self.start_btn)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)
        layout.addWidget(self.stop_btn)

        return group

    def _build_log_group(self) -> QGroupBox:
        group = QGroupBox("로그")
        layout = QVBoxLayout(group)
        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setMinimumHeight(160)
        layout.addWidget(self.log_edit)
        return group

    # ── Tab 2: Coin list ───────────────────────────────────────────────

    def _build_coin_list_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(8)
        layout.setContentsMargins(8, 8, 8, 8)

        ctrl = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("코인 검색 (예: BTC, ETH, XRP...)")
        self.search_edit.textChanged.connect(self._filter_table)
        ctrl.addWidget(self.search_edit)

        self.refresh_btn = QPushButton("새로고침")
        self.refresh_btn.setFixedWidth(90)
        self.refresh_btn.clicked.connect(self._refresh_coin_list)
        ctrl.addWidget(self.refresh_btn)
        layout.addLayout(ctrl)

        self.coin_table = QTableWidget(0, 4)
        self.coin_table.setHorizontalHeaderLabels(
            ["코인", "현재가 (KRW)", "전일대비 (%)", "거래대금 (KRW)"]
        )
        self.coin_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.coin_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.coin_table.setAlternatingRowColors(True)
        self.coin_table.setSortingEnabled(True)
        self.coin_table.cellDoubleClicked.connect(self._on_coin_double_clicked)
        hdr = self.coin_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        layout.addWidget(self.coin_table)

        hint = QLabel("💡 코인을 더블클릭하면 수동 매수/매도 주문창이 열립니다.")
        hint.setStyleSheet("color: gray; font-size: 11px;")
        layout.addWidget(hint)

        self.coin_status_label = QLabel("코인 목록 탭을 열면 자동으로 불러옵니다.")
        layout.addWidget(self.coin_status_label)

        self._coin_timer = QTimer(self)
        self._coin_timer.setInterval(30_000)
        self._coin_timer.timeout.connect(self._refresh_coin_list)

        return w

    # ── Tab 3: Portfolio ───────────────────────────────────────────────

    def _build_portfolio_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(8)
        layout.setContentsMargins(8, 8, 8, 8)

        # 상단 컨트롤
        ctrl = QHBoxLayout()
        self._pf_status_label = QLabel("보유 코인 탭을 열면 자동으로 조회합니다.")
        self._pf_status_label.setStyleSheet("color: gray;")
        ctrl.addWidget(self._pf_status_label)
        ctrl.addStretch()
        self._pf_refresh_btn = QPushButton("새로고침")
        self._pf_refresh_btn.setFixedWidth(90)
        self._pf_refresh_btn.clicked.connect(self._refresh_portfolio)
        ctrl.addWidget(self._pf_refresh_btn)
        layout.addLayout(ctrl)

        # 보유 코인 테이블
        self._pf_table = QTableWidget(0, 7)
        self._pf_table.setHorizontalHeaderLabels(
            ["코인", "보유수량", "평균매수가(KRW)", "현재가(KRW)", "평가금액(KRW)", "수익률(%)", "수익금액(KRW)"]
        )
        self._pf_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._pf_table.setSelectionBehavior(QTableWidget.SelectRows)
        self._pf_table.setAlternatingRowColors(True)
        self._pf_table.cellDoubleClicked.connect(self._on_portfolio_double_clicked)
        hdr = self._pf_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for i in range(1, 7):
            hdr.setSectionResizeMode(i, QHeaderView.Stretch)
        layout.addWidget(self._pf_table)

        # 요약 섹션
        summary_group = QGroupBox("요약")
        sg = QHBoxLayout(summary_group)

        def summary_col(title: str) -> QLabel:
            col = QVBoxLayout()
            col.addWidget(QLabel(title))
            lbl = QLabel("-")
            lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
            col.addWidget(lbl)
            sg.addLayout(col)
            sg.addStretch()
            return lbl

        self._pf_krw_label        = summary_col("KRW 잔고")
        self._pf_invest_label     = summary_col("총 투자금액")
        self._pf_value_label      = summary_col("현재 평가금액")
        self._pf_profit_label     = summary_col("총 손익")
        self._pf_pct_label        = summary_col("총 수익률")
        layout.addWidget(summary_group)

        hint = QLabel("💡 코인을 더블클릭하면 수동 매수/매도 주문창이 열립니다.")
        hint.setStyleSheet("color: gray; font-size: 11px;")
        layout.addWidget(hint)

        # 30초 자동 갱신 타이머
        self._pf_timer = QTimer(self)
        self._pf_timer.setInterval(30_000)
        self._pf_timer.timeout.connect(self._refresh_portfolio)

        return w

    # ── Tab 4: Investment capacity ─────────────────────────────────────

    def _build_capacity_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(8)
        layout.setContentsMargins(8, 8, 8, 8)

        # 상단 컨트롤
        ctrl = QHBoxLayout()
        self._cap_status_label = QLabel("투자 여력 탭을 열면 자동으로 조회합니다.")
        self._cap_status_label.setStyleSheet("color: gray;")
        ctrl.addWidget(self._cap_status_label)
        ctrl.addStretch()
        self._cap_refresh_btn = QPushButton("새로고침")
        self._cap_refresh_btn.setFixedWidth(90)
        self._cap_refresh_btn.clicked.connect(self._refresh_capacity)
        ctrl.addWidget(self._cap_refresh_btn)
        layout.addLayout(ctrl)

        # 자산 현황
        asset_group = QGroupBox("자산 현황")
        ag = QVBoxLayout(asset_group)

        def asset_row(label: str) -> QLabel:
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            lbl = QLabel("-")
            lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lbl.setStyleSheet("font-weight: bold;")
            row.addWidget(lbl)
            ag.addLayout(row)
            return lbl

        self._cap_krw_label   = asset_row("KRW 잔고:")
        self._cap_coin_label  = asset_row("코인 평가금액:")
        self._cap_total_label = asset_row("총 자산:")

        krw_bar_row = QHBoxLayout()
        krw_bar_row.addWidget(QLabel("KRW 비중:"))
        self._cap_krw_bar = QProgressBar()
        self._cap_krw_bar.setRange(0, 100)
        krw_bar_row.addWidget(self._cap_krw_bar)
        ag.addLayout(krw_bar_row)

        coin_bar_row = QHBoxLayout()
        coin_bar_row.addWidget(QLabel("코인 비중:"))
        self._cap_coin_bar = QProgressBar()
        self._cap_coin_bar.setRange(0, 100)
        coin_bar_row.addWidget(self._cap_coin_bar)
        ag.addLayout(coin_bar_row)

        layout.addWidget(asset_group)

        # 투자 여력
        invest_group = QGroupBox("투자 여력")
        ig = QVBoxLayout(invest_group)
        invest_man = self._invest_amount // 10_000
        ig.addWidget(QLabel(f"1회 투자금액: {invest_man}만원  ({self._invest_amount:,}원)"))
        self._cap_count_label = QLabel("추가 투자 가능: - 회")
        self._cap_count_label.setStyleSheet("font-weight: bold; font-size: 13px;")
        ig.addWidget(self._cap_count_label)
        layout.addWidget(invest_group)

        # 코인별 비중
        alloc_group = QGroupBox("코인별 비중")
        alg = QVBoxLayout(alloc_group)
        self._cap_table = QTableWidget(0, 4)
        self._cap_table.setHorizontalHeaderLabels(["코인", "비중", "평가금액 (KRW)", "수익률"])
        self._cap_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._cap_table.setSelectionBehavior(QTableWidget.SelectRows)
        self._cap_table.setAlternatingRowColors(True)
        hdr = self._cap_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        alg.addWidget(self._cap_table)
        layout.addWidget(alloc_group)

        self._cap_timer = QTimer(self)
        self._cap_timer.setInterval(30_000)
        self._cap_timer.timeout.connect(self._refresh_capacity)

        return w

    # ------------------------------------------------------------------
    # Tab switch
    # ------------------------------------------------------------------

    def _on_tab_changed(self, index: int):
        self._coin_timer.stop()
        self._pf_timer.stop()
        self._cap_timer.stop()
        if index == 1:
            if not self._all_tickers:
                self._refresh_coin_list()
            self._coin_timer.start()
        elif index == 2:
            self._refresh_portfolio()
            self._pf_timer.start()
        elif index == 3:
            self._refresh_capacity()
            self._cap_timer.start()

    # ------------------------------------------------------------------
    # Coin list logic
    # ------------------------------------------------------------------

    def _refresh_coin_list(self):
        if self._coin_thread and self._coin_thread.isRunning():
            return
        self.refresh_btn.setEnabled(False)
        self.coin_status_label.setText("불러오는 중...")
        self._coin_thread = CoinListThread()
        self._coin_thread.tickers_updated.connect(self._on_tickers_updated)
        self._coin_thread.error_occurred.connect(self._on_coin_error)
        self._coin_thread.finished.connect(lambda: self.refresh_btn.setEnabled(True))
        self._coin_thread.start()

    def _on_tickers_updated(self, tickers: list):
        self._all_tickers = tickers
        keyword = self.search_edit.text().strip().upper()
        self._populate_table(
            [t for t in tickers if keyword in t["symbol"]] if keyword else tickers
        )
        ts = datetime.now().strftime("%H:%M:%S")
        self.coin_status_label.setText(
            f"총 {len(tickers)}개 코인  •  마지막 업데이트: {ts}  •  30초마다 자동 갱신"
        )

    def _on_coin_error(self, msg: str):
        self.coin_status_label.setText(f"오류: {msg}")

    # ------------------------------------------------------------------
    # Portfolio logic
    # ------------------------------------------------------------------

    def _refresh_portfolio(self):
        if self._portfolio_thread and self._portfolio_thread.isRunning():
            return
        self._pf_refresh_btn.setEnabled(False)
        self._pf_status_label.setText("조회 중...")
        self._portfolio_thread = PortfolioThread(self._access_key, self._secret_key)
        self._portfolio_thread.portfolio_updated.connect(self._on_portfolio_updated)
        self._portfolio_thread.error_occurred.connect(self._on_portfolio_error)
        self._portfolio_thread.finished.connect(lambda: self._pf_refresh_btn.setEnabled(True))
        self._portfolio_thread.start()

    def _on_portfolio_updated(self, rows: list, krw_free: float):
        self._pf_table.setRowCount(len(rows))

        total_invested = 0.0
        total_value    = 0.0
        total_profit   = 0.0

        def right(text: str) -> QTableWidgetItem:
            it = QTableWidgetItem(text)
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            return it

        for row, d in enumerate(rows):
            rate   = d["profit_rate"]
            color  = "#c0392b" if rate >= 0 else "#2980b9"
            sign   = "+" if rate >= 0 else ""

            self._pf_table.setItem(row, 0, QTableWidgetItem(d["coin"]))
            self._pf_table.setItem(row, 1, right(f"{d['amount']:.8f}"))
            self._pf_table.setItem(row, 2, right(f"{d['avg_buy_price']:,.0f}"))
            self._pf_table.setItem(row, 3, right(f"{d['current_price']:,.0f}"))
            self._pf_table.setItem(row, 4, right(f"{d['value_krw']:,.0f}"))

            rate_item = right(f"{sign}{rate:.2f}%")
            rate_item.setForeground(QColor(color))
            self._pf_table.setItem(row, 5, rate_item)

            profit_item = right(f"{sign}{d['profit_krw']:,.0f}")
            profit_item.setForeground(QColor(color))
            self._pf_table.setItem(row, 6, profit_item)

            invested = d["avg_buy_price"] * d["amount"]
            total_invested += invested
            total_value    += d["value_krw"]
            total_profit   += d["profit_krw"]

        ts = datetime.now().strftime("%H:%M:%S")
        self._pf_status_label.setText(
            f"보유 {len(rows)}종목  •  마지막 업데이트: {ts}  •  30초마다 자동 갱신"
        )

        total_rate = (total_profit / total_invested * 100) if total_invested > 0 else 0.0
        sign = "+" if total_profit >= 0 else ""
        color = "#c0392b" if total_profit >= 0 else "#2980b9"

        self._pf_krw_label.setText(f"{krw_free:,.0f} KRW")
        self._pf_invest_label.setText(f"{total_invested:,.0f} KRW")
        self._pf_value_label.setText(f"{total_value:,.0f} KRW")
        self._pf_profit_label.setText(f"{sign}{total_profit:,.0f} KRW")
        self._pf_profit_label.setStyleSheet(f"font-weight:bold; font-size:13px; color:{color};")
        self._pf_pct_label.setText(f"{sign}{total_rate:.2f}%")
        self._pf_pct_label.setStyleSheet(f"font-weight:bold; font-size:13px; color:{color};")

    def _on_portfolio_error(self, msg: str):
        self._pf_status_label.setText(f"오류: {msg}")

    # ------------------------------------------------------------------
    # Capacity logic
    # ------------------------------------------------------------------

    def _refresh_capacity(self):
        if self._capacity_thread and self._capacity_thread.isRunning():
            return
        self._cap_refresh_btn.setEnabled(False)
        self._cap_status_label.setText("조회 중...")
        self._capacity_thread = PortfolioThread(self._access_key, self._secret_key)
        self._capacity_thread.portfolio_updated.connect(self._on_capacity_updated)
        self._capacity_thread.error_occurred.connect(self._on_capacity_error)
        self._capacity_thread.finished.connect(lambda: self._cap_refresh_btn.setEnabled(True))
        self._capacity_thread.start()

    def _on_capacity_updated(self, rows: list, krw_free: float):
        total_coin = sum(r["value_krw"] for r in rows)
        total = krw_free + total_coin

        self._cap_krw_label.setText(f"{krw_free:,.0f} KRW")
        self._cap_coin_label.setText(f"{total_coin:,.0f} KRW")
        self._cap_total_label.setText(f"{total:,.0f} KRW")

        if total > 0:
            krw_pct  = int(krw_free   / total * 100)
            coin_pct = int(total_coin / total * 100)
        else:
            krw_pct = coin_pct = 0

        self._cap_krw_bar.setValue(krw_pct)
        self._cap_krw_bar.setFormat(f"{krw_pct}%  ({krw_free:,.0f} KRW)")
        self._cap_coin_bar.setValue(coin_pct)
        self._cap_coin_bar.setFormat(f"{coin_pct}%  ({total_coin:,.0f} KRW)")

        count = int(krw_free // self._invest_amount)
        self._cap_count_label.setText(
            f"추가 투자 가능: {count}회  "
            f"({krw_free:,.0f} ÷ {self._invest_amount:,.0f})"
        )

        self._cap_table.setRowCount(len(rows))
        for row, d in enumerate(rows):
            pct  = (d["value_krw"] / total * 100) if total > 0 else 0.0
            rate = d["profit_rate"]
            color = "#c0392b" if rate >= 0 else "#2980b9"
            sign  = "+" if rate >= 0 else ""

            self._cap_table.setItem(row, 0, QTableWidgetItem(d["coin"]))

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(pct))
            bar.setFormat(f"{pct:.1f}%")
            self._cap_table.setCellWidget(row, 1, bar)

            val_item = QTableWidgetItem(f"{d['value_krw']:,.0f}")
            val_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self._cap_table.setItem(row, 2, val_item)

            rate_item = QTableWidgetItem(f"{sign}{rate:.2f}%")
            rate_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            rate_item.setForeground(QColor(color))
            self._cap_table.setItem(row, 3, rate_item)

        ts = datetime.now().strftime("%H:%M:%S")
        self._cap_status_label.setText(
            f"보유 {len(rows)}종목  •  마지막 업데이트: {ts}  •  30초마다 자동 갱신"
        )

    def _on_capacity_error(self, msg: str):
        self._cap_status_label.setText(f"오류: {msg}")

    def _on_portfolio_double_clicked(self, row: int, _col: int):
        coin_item  = self._pf_table.item(row, 0)
        price_item = self._pf_table.item(row, 3)
        if not coin_item or not price_item:
            return
        coin  = coin_item.text()
        try:
            price = float(price_item.text().replace(",", ""))
        except ValueError:
            price = 0.0
        dlg = ManualOrderDialog(coin, price, self._access_key, self._secret_key, self)
        dlg.exec_()

    def _on_coin_double_clicked(self, row: int, _col: int):
        symbol_item = self.coin_table.item(row, 0)
        price_item  = self.coin_table.item(row, 1)
        if not symbol_item or not price_item:
            return
        coin  = symbol_item.text()
        price = price_item.data(Qt.UserRole) or 0.0
        dlg = ManualOrderDialog(coin, price, self._access_key, self._secret_key, self)
        dlg.exec_()

    def _filter_table(self, text: str):
        keyword = text.strip().upper()
        filtered = (
            [t for t in self._all_tickers if keyword in t["symbol"]]
            if keyword else self._all_tickers
        )
        self._populate_table(filtered)

    def _populate_table(self, tickers: list):
        self.coin_table.setSortingEnabled(False)
        self.coin_table.setRowCount(len(tickers))
        for row, t in enumerate(tickers):
            self.coin_table.setItem(row, 0, QTableWidgetItem(t["symbol"]))

            price = t["price"]
            pi = _NumericItem(f"{price:,.0f}")
            pi.setData(Qt.UserRole, price)
            pi.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.coin_table.setItem(row, 1, pi)

            change = t["change"]
            sign = "+" if change > 0 else ""
            ci = _NumericItem(f"{sign}{change:.2f}%")
            ci.setData(Qt.UserRole, change)
            ci.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            ci.setForeground(QColor("#c0392b" if change > 0 else "#2980b9" if change < 0 else "gray"))
            self.coin_table.setItem(row, 2, ci)

            vol = t["volume_krw"]
            if vol >= 1_000_000_000_000:
                vol_str = f"{vol / 1_000_000_000_000:.1f}조"
            elif vol >= 100_000_000:
                vol_str = f"{vol / 100_000_000:.0f}억"
            else:
                vol_str = f"{vol:,.0f}"
            vi = _NumericItem(vol_str)
            vi.setData(Qt.UserRole, vol)
            vi.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.coin_table.setItem(row, 3, vi)

        self.coin_table.setSortingEnabled(True)

    # ------------------------------------------------------------------
    # Balance refresh
    # ------------------------------------------------------------------

    def _refresh_balance(self):
        if self._balance_thread and self._balance_thread.isRunning():
            return
        self._balance_refresh_btn.setEnabled(False)
        self._balance_thread = PortfolioThread(self._access_key, self._secret_key)
        self._balance_thread.portfolio_updated.connect(self._on_balance_refreshed)
        self._balance_thread.error_occurred.connect(
            lambda e: self._balance_refresh_btn.setEnabled(True)
        )
        self._balance_thread.finished.connect(
            lambda: self._balance_refresh_btn.setEnabled(True)
        )
        self._balance_thread.start()

    def _on_balance_refreshed(self, rows: list, krw_free: float):
        coin_total = sum(r["value_krw"] for r in rows)
        self.krw_label.setText(f"{krw_free:,.0f} KRW")
        self.coin_total_label.setText(f"{coin_total:,.0f} KRW")
        self.total_label.setText(f"{krw_free + coin_total:,.0f} KRW")

    # ------------------------------------------------------------------
    # Trader slots
    # ------------------------------------------------------------------

    def _on_start(self):
        strategy = self._strategy_combo.currentText()
        self.thread = TraderThread(
            self._access_key, self._secret_key, self._invest_amount, strategy
        )
        self.thread.coins_updated.connect(self._on_coins_updated)
        self.thread.balance_updated.connect(self._on_balance_updated)
        self.thread.log_message.connect(self._on_log_message)
        self.thread.error_occurred.connect(self._on_error)
        self.thread.finished.connect(self._on_thread_finished)

        self.thread.start()
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self._strategy_combo.setEnabled(False)
        self._on_log_message(f"트레이딩 시작  [전략: {strategy}]")

    def _on_stop(self):
        if self.thread and self.thread.isRunning():
            self.thread.stop()
            self.thread.wait()
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self._strategy_combo.setEnabled(True)

    def _on_coins_updated(self, coin_data: list):
        self.coin_status_table.setRowCount(len(coin_data))
        signal_map = {
            "BULLISH": ("MA7>MA30 ▲", "#c0392b"),
            "BEARISH": ("MA7<MA30 ▼", "#2980b9"),
            "NEUTRAL": ("중립",        "#888888"),
        }

        def center_item(text: str) -> QTableWidgetItem:
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignCenter)
            return item

        def right_item(text: str) -> QTableWidgetItem:
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            return item

        for row, d in enumerate(coin_data):
            held_item = center_item("●" if d.get("held") else "")
            if d.get("held"):
                held_item.setForeground(QColor("#27ae60"))
            self.coin_status_table.setItem(row, 0, held_item)

            self.coin_status_table.setItem(row, 1, QTableWidgetItem(d["coin"]))
            self.coin_status_table.setItem(row, 2, right_item(f"{d['price']:,.0f}"))
            self.coin_status_table.setItem(row, 3, right_item(f"{d['ma7']:,.0f}" if d["ma7"] else "-"))
            self.coin_status_table.setItem(row, 4, right_item(f"{d['ma30']:,.0f}" if d["ma30"] else "-"))

            sig_text, sig_color = signal_map.get(d["signal"], ("알 수 없음", "gray"))
            sig_item = center_item(sig_text)
            sig_item.setForeground(QColor(sig_color))
            self.coin_status_table.setItem(row, 5, sig_item)

            # 수익률 (보유 종목만 표시)
            if d.get("held") and d.get("avg_buy_price", 0) > 0:
                rate = d["profit_rate"]
                krw  = d["profit_krw"]
                sign = "+" if rate >= 0 else ""
                profit_item = center_item(f"{sign}{rate:.2f}%\n({sign}{krw:,.0f}원)")
                profit_item.setForeground(QColor("#c0392b" if rate >= 0 else "#2980b9"))
            else:
                profit_item = center_item("-")
            self.coin_status_table.setItem(row, 6, profit_item)

    def _on_balance_updated(self, krw: float, coin_total: float, coin_balances: dict):
        self.krw_label.setText(f"{krw:,.0f} KRW")
        self.coin_total_label.setText(f"{coin_total:,.0f} KRW")
        self.total_label.setText(f"{krw + coin_total:,.0f} KRW")

    def _on_log_message(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_edit.append(f"[{ts}] {msg}")

    def _on_error(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_edit.append(f'<span style="color:#c0392b;">[{ts}] [ERROR] {msg}</span>')
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self._strategy_combo.setEnabled(True)

    def _on_thread_finished(self):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self._strategy_combo.setEnabled(True)
        self._on_log_message("스레드 종료 완료")

    # ------------------------------------------------------------------
    # Window close
    # ------------------------------------------------------------------

    def closeEvent(self, event):
        self._coin_timer.stop()
        self._pf_timer.stop()
        self._cap_timer.stop()
        if self._coin_thread and self._coin_thread.isRunning():
            self._coin_thread.wait(2000)
        if self._portfolio_thread and self._portfolio_thread.isRunning():
            self._portfolio_thread.wait(2000)
        if self._capacity_thread and self._capacity_thread.isRunning():
            self._capacity_thread.wait(2000)
        if self._balance_thread and self._balance_thread.isRunning():
            self._balance_thread.wait(2000)
        if self.thread and self.thread.isRunning():
            self.thread.stop()
            self.thread.wait(3000)
        event.accept()
