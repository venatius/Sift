"""SIFT's desktop color and surface styles."""

STYLE = """
QMainWindow, QDialog { background: #101419; }
QWidget { color: #e6edf3; font-size: 13px; }
QLabel#eyebrow { color: #8de2c3; font-size: 12px; font-weight: 700; }
QLabel#pageTitle { font-size: 28px; font-weight: 650; }
QLabel#preview { background: #192128; border-radius: 10px; color: #aabcc9; }
QPushButton, QToolButton, QComboBox, QLineEdit {
    background: #1b242c; border: 1px solid #344350; border-radius: 7px;
    padding: 7px 11px;
}
QPushButton:hover, QToolButton:hover, QComboBox:hover { background: #283741; }
QPushButton:focus, QToolButton:focus, QComboBox:focus, QLineEdit:focus,
QListWidget:focus, QTreeWidget:focus { border: 1px solid #8de2c3; }
QPushButton[primary="true"] { background: #8de2c3; color: #102c24; font-weight: 700; }
QPushButton[primary="true"]:hover { background: #b2f2dc; }
QPushButton:disabled, QToolButton:disabled, QComboBox:disabled {
    color: #91a0aa; background: #192027;
}
QComboBox QAbstractItemView { background: #1b242c; selection-background-color: #235347; }
QListWidget, QTreeWidget, QPlainTextEdit {
    background: #151c23; alternate-background-color: #1b242c;
    border: 1px solid #344350; border-radius: 8px;
    selection-background-color: #235347; selection-color: #ffffff;
}
QListWidget::item { border-radius: 8px; padding: 5px; }
QListWidget::item:hover { background: #24363c; }
QListWidget::item:selected { background: #235347; }
QHeaderView::section { background: #1b242c; color: #e6edf3; padding: 6px; }
QTabBar::tab { color: #b9c8d2; padding: 10px 16px; border-bottom: 2px solid #344350; }
QTabBar::tab:selected { color: #8de2c3; border-bottom-color: #8de2c3; }
QTabBar::tab:focus { border-bottom-color: #ffffff; }
QSplitter::handle { background: #344350; }
"""
