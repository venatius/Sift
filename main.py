import sys

from PySide6.QtWidgets import QApplication

from sift.appearance import STYLE
from sift.ui import MainWindow

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
window = MainWindow()
window.show()
sys.exit(app.exec())
