from __future__ import annotations

from PySide6.QtWidgets import QPushButton

RED = "#D32F2F"
RED_DARK = "#B71C1C"
RED_LIGHT = "#FDECEC"

STYLESHEET = """
QWidget {
    background-color: #FFFFFF;
    color: #1F1F1F;
    font-family: "Segoe UI", "SF Pro Text", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
}
QMainWindow, QDialog { background-color: #FFFFFF; }

QLabel#title { font-size: 26px; font-weight: 700; color: #1F1F1F; }
QLabel#subtitle { font-size: 13px; color: #777777; }
QLabel#hint { color: #777777; font-size: 12px; }
QLabel#dialogTitle { font-size: 18px; font-weight: 700; }
QLabel#recordTimer { font-size: 34px; font-weight: 700; color: #D32F2F; }
QLabel#statusPill {
    background-color: #FDECEC;
    color: #B71C1C;
    border-radius: 12px;
    padding: 5px 12px;
    font-weight: 600;
}

QTabWidget::pane {
    border: 1px solid #EEEEEE;
    border-radius: 12px;
    background: #FFFFFF;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: #666666;
    padding: 10px 20px;
    margin-right: 4px;
    border-radius: 8px;
    font-weight: 600;
}
QTabBar::tab:hover { color: #D32F2F; }
QTabBar::tab:selected { color: #D32F2F; background: #FDECEC; }

QGroupBox {
    border: 1px solid #EEEEEE;
    border-radius: 12px;
    margin-top: 16px;
    padding: 16px 14px 14px 14px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    padding: 0 6px;
    color: #D32F2F;
    background: #FFFFFF;
}

QPushButton {
    background: #FFFFFF;
    border: 1px solid #D32F2F;
    color: #D32F2F;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 600;
}
QPushButton:hover { background: #FDECEC; }
QPushButton:pressed { background: #F8D7D7; }
QPushButton:disabled { border-color: #E0E0E0; color: #BDBDBD; background: #FAFAFA; }
QPushButton#primary { background: #D32F2F; color: #FFFFFF; border: 1px solid #D32F2F; }
QPushButton#primary:hover { background: #B71C1C; border-color: #B71C1C; }
QPushButton#primary:pressed { background: #8E0000; }
QPushButton#primary:disabled { background: #EF9A9A; border-color: #EF9A9A; color: #FFFFFF; }

QLineEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #FFFFFF;
    border: 1px solid #E0E0E0;
    border-radius: 8px;
    padding: 6px 8px;
    selection-background-color: #EF5350;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid #D32F2F; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView {
    border: 1px solid #EEEEEE;
    selection-background-color: #FDECEC;
    selection-color: #B71C1C;
}
QTextEdit#inputText { border: none; background: transparent; padding: 4px; }
QFrame#inputBar { border: 1px solid #E8E8E8; border-radius: 12px; background: #FAFAFA; }
QFrame#cableBanner { background: #FDECEC; border: 1px solid #F5C6C6; border-radius: 10px; }

QListWidget { border: 1px solid #EEEEEE; border-radius: 10px; padding: 4px; background: #FFFFFF; }
QListWidget::item { padding: 8px 10px; border-radius: 6px; }
QListWidget::item:hover { background: #FAFAFA; }
QListWidget::item:selected { background: #FDECEC; color: #B71C1C; }

QSlider::groove:horizontal { height: 4px; background: #F3DCDC; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #D32F2F; border-radius: 2px; }
QSlider::handle:horizontal { background: #D32F2F; width: 16px; margin: -6px 0; border-radius: 8px; }

QProgressBar { border: 1px solid #EEEEEE; border-radius: 6px; background: #FAFAFA; text-align: center; }
QProgressBar::chunk { background: #D32F2F; border-radius: 5px; }

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #CFCFCF;
    border-radius: 4px;
    background: #FFFFFF;
}
QCheckBox::indicator:checked { background: #D32F2F; border-color: #D32F2F; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #E0E0E0; border-radius: 5px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #D32F2F; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def primary_button(text: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("primary")
    return button
