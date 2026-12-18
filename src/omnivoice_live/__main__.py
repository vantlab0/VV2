from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QDialog

from .config import AppConfig, app_data_dir, configure_hf_home
from .setup_ui import WelcomeDialog, ensure_model_ready
from .ui import MainWindow
from .voices import VoiceStore


def main() -> int:
    config = AppConfig.load()
    configure_hf_home(config.hf_endpoint)
    app = QApplication(sys.argv)
    app.setApplicationName("vv2")

    if not config.welcome_done or not config.consent_accepted:
        welcome = WelcomeDialog()
        if welcome.exec() != QDialog.Accepted:
            return 1
        config.welcome_done = True
        config.consent_accepted = True
        config.save()

    if not ensure_model_ready():
        return 1

    voices = VoiceStore(app_data_dir() / "voices")
    window = MainWindow(config, voices)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
