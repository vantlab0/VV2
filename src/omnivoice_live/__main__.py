from __future__ import annotations

import sys
import threading
import traceback

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from .config import AppConfig, app_data_dir, configure_hf_home
from .setup_ui import WelcomeDialog, ensure_model_ready
from .ui import MainWindow
from .voices import VoiceStore


def _install_error_hooks() -> None:
    """Log uncaught exceptions (the packaged app has no console) and show them."""
    log_path = app_data_dir() / "error.log"

    def handle(exc_type, exc_value, exc_tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except OSError:
            pass
        if threading.current_thread() is not threading.main_thread():
            return  # never touch Qt widgets from a worker thread
        try:
            QMessageBox.critical(
                None,
                "vv2 error",
                f"{exc_value}\n\nDetails were saved to:\n{log_path}",
            )
        except Exception:  # noqa: BLE001 - never fail inside the handler
            pass

    sys.excepthook = handle
    threading.excepthook = lambda args: handle(
        args.exc_type, args.exc_value, args.exc_traceback
    )


def main() -> int:
    config = AppConfig.load()
    configure_hf_home(config.hf_endpoint)
    app = QApplication(sys.argv)
    app.setApplicationName("vv2")
    _install_error_hooks()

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
