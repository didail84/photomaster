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
    try:  # socle 3.0 : inscription dans le Carrefour (les autres logiciels peuvent ouvrir PhotoMaster)
        from photomaster import APP_VERSION as _V, socle as _socle
        _socle.inscrire(_V, suite='famille', couleur='#2C5DA8')
    except Exception:
        pass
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
        lien = ""
        try:   # socle commun : le plantage est noté (plantages.json) avec un lien de signalement prérempli
            from photomaster import APP_VERSION, socle
            from photomaster.config import app_data_dir
            v.__traceback__ = tb
            lien = socle.lien_github(socle.noter_plantage(app_data_dir(), v, APP_VERSION))
        except Exception:
            pass
        try:
            box = QMessageBox(QMessageBox.Warning, "Erreur", "".join(traceback.format_exception_only(t, v))[:800]
                              + "\n\nL'erreur est notée dans le journal des plantages. PhotoMaster continue.")
            sig = box.addButton("Signaler sur GitHub", QMessageBox.ActionRole) if lien else None
            box.addButton(QMessageBox.Ok)
            box.exec()
            if sig is not None and box.clickedButton() is sig:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl(lien))
        except Exception:
            pass
    sys.excepthook = excepthook
    from photomaster.ui.main_window import MainWindow
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
