"""PhotoMaster — lancement de l'application.

    python main.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    from PySide6.QtCore import Qt, QCoreApplication
    from PySide6.QtWidgets import QApplication
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)   # requis par la carte (QtWebEngine)
    from photomaster import APP_NAME
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    # boutons standard de Qt en français (« Annuler », « Oui »…)
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    QLocale.setDefault(QLocale(QLocale.French, QLocale.France))
    _tr = QTranslator(app)
    if _tr.load("qtbase_fr", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(_tr)
    import sqlite3
    import traceback
    from PySide6.QtWidgets import QMessageBox

    def excepthook(t, v, tb):
        if isinstance(v, sqlite3.OperationalError) and "readonly" in str(v):
            QMessageBox.information(None, "Lecture seule", "Cette bibliothèque est ouverte en lecture seule : "
                                    "la modification n'a pas été enregistrée.")
            return
        traceback.print_exception(t, v, tb)
        try:
            QMessageBox.warning(None, "Erreur", "".join(traceback.format_exception_only(t, v))[:800])
        except Exception:
            pass
    sys.excepthook = excepthook
    from photomaster.ui.main_window import MainWindow
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
