import sys
from PyQt5.QtWidgets import QApplication, QDialog
from login_dialog import LoginDialog
from trader_window import TraderWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    dialog = LoginDialog()
    if dialog.exec_() != QDialog.Accepted:
        sys.exit(0)

    window = TraderWindow(
        access_key=dialog.access_key(),
        secret_key=dialog.secret_key(),
        invest_amount=dialog.invest_amount_krw(),
    )
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
