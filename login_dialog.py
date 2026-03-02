from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QDoubleSpinBox, QPushButton, QMessageBox,
)
from PyQt5.QtCore import Qt
import config


class LoginDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Upbit API 키 설정")
        self.setFixedWidth(420)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self._init_ui()
        self._load()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)

        layout.addWidget(QLabel("<b>Upbit API 키를 입력하세요.</b>"))

        form = QFormLayout()
        form.setSpacing(8)

        self.access_key_edit = QLineEdit()
        self.access_key_edit.setPlaceholderText("Access Key")
        self.access_key_edit.textChanged.connect(self._autosave)
        form.addRow("Access Key:", self.access_key_edit)

        self.secret_key_edit = QLineEdit()
        self.secret_key_edit.setPlaceholderText("Secret Key")
        self.secret_key_edit.setEchoMode(QLineEdit.Password)
        self.secret_key_edit.textChanged.connect(self._autosave)
        form.addRow("Secret Key:", self.secret_key_edit)

        self.invest_spin = QDoubleSpinBox()
        self.invest_spin.setRange(1, 1_000)
        self.invest_spin.setValue(10)
        self.invest_spin.setSingleStep(1)
        self.invest_spin.setDecimals(0)
        self.invest_spin.setSuffix(" 만원  (코인당 투자금액)")
        self.invest_spin.valueChanged.connect(self._autosave)
        form.addRow("투자금액:", self.invest_spin)

        layout.addLayout(form)

        btn_row = QHBoxLayout()
        confirm_btn = QPushButton("확인")
        confirm_btn.setDefault(True)
        confirm_btn.clicked.connect(self._on_confirm)
        btn_row.addStretch()
        btn_row.addWidget(confirm_btn)
        layout.addLayout(btn_row)

    def _load(self):
        cfg = config.load()
        if cfg.get("access_key"):
            self.access_key_edit.setText(cfg["access_key"])
        if cfg.get("secret_key"):
            self.secret_key_edit.setText(cfg["secret_key"])
        if cfg.get("invest_amount"):
            self.invest_spin.setValue(cfg["invest_amount"])

    def _autosave(self):
        """입력값이 바뀔 때마다 config 파일에 즉시 저장."""
        config.save({
            "access_key":    self.access_key_edit.text().strip(),
            "secret_key":    self.secret_key_edit.text().strip(),
            "invest_amount": int(self.invest_spin.value()),
        })

    def _on_confirm(self):
        if not self.access_key_edit.text().strip() or not self.secret_key_edit.text().strip():
            QMessageBox.warning(self, "입력 오류", "Access Key와 Secret Key를 모두 입력하세요.")
            return
        self._autosave()
        self.accept()

    # 호출 측에서 자격증명을 가져가는 메서드
    def access_key(self) -> str:
        return self.access_key_edit.text().strip()

    def secret_key(self) -> str:
        return self.secret_key_edit.text().strip()

    def invest_amount_krw(self) -> int:
        return int(self.invest_spin.value()) * 10_000
