import sys

from PySide6.QtWidgets import QApplication

from ui.windows.main_window import MainWindow
from account.login_dialog import LoginDialog, SessionGuard
from ui.dialogs.new_project_dialog import NewProjectDialog


from core.version import APP_VERSION


def main():

    print("=" * 40)
    print("LC STENCIL STUDIO")
    print(f"Versione {APP_VERSION}")
    print("=" * 40)

    app = QApplication(sys.argv)

    login = LoginDialog()
    if login.exec() != login.DialogCode.Accepted:
        sys.exit()

    dialog = NewProjectDialog()

    if dialog.exec() != dialog.DialogCode.Accepted:
        sys.exit()

    project = dialog.get_project()

    print(project.name)
    print(project.material)

    window = MainWindow(project)

    window.show()
    guard = SessionGuard(window,login.client)
    app.aboutToQuit.connect(guard.close)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()