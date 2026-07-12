import logging
import sys

from PySide6.QtWidgets import QApplication

from app import config as config_module
from app.ui.main_window import MainWindow


def main():
    logging.basicConfig(level=logging.INFO)
    config_module.seed_credentials_from_env_if_empty()
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
