import sys
import os
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

from ui.windows.main_window import MainWindow
from account.login_dialog import LoginDialog, SessionGuard
from account.client import AccessError
from ui.dialogs.new_project_dialog import NewProjectDialog


from core.version import APP_VERSION


def main():

    print("=" * 40)
    print("LC STENCIL STUDIO")
    print(f"Versione {APP_VERSION}")
    print("=" * 40)

    # Non-interactive packaging diagnostic. No user-facing editor or auth bypass.
    if sys.argv[1:] == ["--self-test"]:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        return self_test()

    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent/"resources"/"stencil.ico")))

    login = LoginDialog()
    if login.exec() != login.DialogCode.Accepted:
        sys.exit()

    dialog = NewProjectDialog()

    if dialog.exec() != dialog.DialogCode.Accepted:
        try:
            login.client.logout()
        except AccessError:
            pass
        return 0

    project = dialog.get_project()

    print(project.name)
    print(project.material)

    window = MainWindow(project)

    window.show()
    guard = SessionGuard(window,login.client)
    app.aboutToQuit.connect(guard.close)

    return app.exec()


def self_test():
    """Check Qt startup, resources, geometry dependency, and default portal."""
    from core.material_library import MaterialLibrary
    from core.project import Project
    from account.config import PORTAL_URL, portal_settings
    from shapely.geometry import Point
    app = QApplication.instance() or QApplication([])
    icon=QIcon(str(Path(__file__).resolve().parent/"resources"/"stencil.ico"))
    if icon.isNull():
        return 4
    app.setWindowIcon(icon)
    library = MaterialLibrary()
    if not library.materials or Point(0, 0).buffer(1).area <= 0:
        return 2
    if getattr(sys, "frozen", False) and portal_settings("http://localhost:5000") != (PORTAL_URL, True):
        return 3
    window = MainWindow(Project("Packaging diagnostic", library.materials[0]))
    app.processEvents()
    window.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
