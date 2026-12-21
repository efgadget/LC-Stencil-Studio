"""Desktop login and periodic license validation without persisting passwords."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QTimer,QUrl,Qt
from PySide6.QtGui import QDesktopServices,QPixmap
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QLineEdit,QPushButton,
                               QHBoxLayout)
from account.client import PortalClient,AccessError,normalize_portal
from account.config import portal_settings


class LoginDialog(QDialog):
    def __init__(self, url="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Stencil Studio — Accesso")
        self.setMinimumWidth(440)
        self.client=None
        self.future=None
        self.executor=ThreadPoolExecutor(max_workers=1)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.poll)
        layout=QVBoxLayout(self)
        title=QLabel("STENCIL STUDIO")
        title.setStyleSheet("font-size:24px;font-weight:800;color:#10263d")
        heading=QHBoxLayout()
        logo=QLabel()
        pixmap=QPixmap(str(Path(__file__).resolve().parents[1]/"resources"/"stencil-logo.png"))
        logo.setPixmap(pixmap.scaled(54,54,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        logo.setAccessibleName("Logo Stencil Studio")
        heading.addWidget(logo)
        heading.addWidget(title)
        heading.addStretch()
        layout.addLayout(heading)
        layout.addWidget(QLabel("Accedi con il tuo account e la licenza attiva."))
        for label in ("Indirizzo portale","Email / Username amministratore","Password"):
            layout.addWidget(QLabel(label))
            field=QLineEdit()
            if label=="Indirizzo portale":
                self.url=field
                configured,locked=portal_settings(url)
                field.setText(configured)
                field.setReadOnly(locked)
                field.setPlaceholderText("https://…")
            elif label.startswith("Email"):
                self.identity=field
                field.setMaxLength(254)
            else:
                self.password=field
                field.setEchoMode(QLineEdit.EchoMode.Password)
                field.setMaxLength(512)
            layout.addWidget(field)
        self.status=QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.submit=QPushButton("Accedi")
        self.submit.clicked.connect(self.start_login)
        self.submit.setDefault(True)
        layout.addWidget(self.submit)
        row=QHBoxLayout()
        self.portal=QPushButton("Apri portale / Registrati")
        self.portal.clicked.connect(self.open_portal)
        row.addWidget(self.portal)
        self.cancel=QPushButton("Annulla")
        self.cancel.clicked.connect(self.reject)
        row.addWidget(self.cancel)
        layout.addLayout(row)
        self.setStyleSheet("QDialog{background:#f4f7fa} QLineEdit{background:white;border:1px solid #cbd6e0;padding:9px;border-radius:6px;color:#17243a} QPushButton{padding:9px;border-radius:6px;background:#087e82;color:white} QPushButton:disabled{background:#81949b} QLabel{color:#17243a}")

    def open_portal(self):
        try:
            QDesktopServices.openUrl(QUrl(normalize_portal(self.url.text())))
        except AccessError as exc:
            self.status.setText(str(exc))

    def start_login(self):
        if self.future:
            return
        try:
            client=PortalClient(self.url.text())
            if not self.identity.text().strip() or not self.password.text():
                raise AccessError("Inserisci username/email e password.")
        except AccessError as exc:
            self.status.setText(str(exc))
            return
        self.status.setText("Verifica credenziali e licenza… Il primo avvio può richiedere qualche secondo.")
        for control in (self.submit,self.cancel,self.portal,self.url,self.identity,self.password):
            control.setEnabled(False)
        self.future=self.executor.submit(client.login,self.identity.text(),self.password.text())
        self.password.clear()
        self.timer.start(100)

    def poll(self):
        if self.future is None or not self.future.done():
            return
        self.timer.stop()
        try:
            self.client=self.future.result()
        except AccessError as exc:
            self.status.setText(str(exc))
        except Exception:
            self.status.setText("Impossibile completare l'accesso.")
        self.future=None
        for control in (self.submit,self.cancel,self.portal,self.url,self.identity,self.password):
            control.setEnabled(True)
        if self.client:
            self.accept()

    def reject(self):
        if self.future is None:
            super().reject()

    def done(self,result):
        self.timer.stop()
        self.executor.shutdown(wait=False,cancel_futures=True)
        super().done(result)


class SessionGuard:
    """Fail closed on remote rejection; keep unsaved document until user saves/exits."""
    def __init__(self,window,client):
        self.window=window
        self.client=client
        self.executor=ThreadPoolExecutor(max_workers=1)
        self.future=None
        self.timer=QTimer(window)
        self.timer.timeout.connect(self.check)
        self.timer.start(60_000)
        self.poller=QTimer(window)
        self.poller.timeout.connect(self.poll)
        self.window.setWindowTitle(self.window.windowTitle()+" — "+client.name)

    def check(self):
        if self.future is None:
            self.future=self.executor.submit(self.client.check)
            self.poller.start(100)

    def poll(self):
        if not self.future or not self.future.done():
            return
        self.poller.stop()
        try:
            self.future.result()
            error=None
        except Exception:
            error="Sessione o collegamento non valido. Accedi nuovamente per continuare."
        self.future=None
        if error:
            self.timer.stop()
            self.window.setEnabled(False)
            self.reauthenticate(error)

    def reauthenticate(self,error):
        if not self.window.isVisible():
            return
        dialog=LoginDialog(self.client.url)
        dialog.status.setText(error+" Il progetto aperto non è stato modificato.")
        if dialog.exec()==QDialog.DialogCode.Accepted:
            self.client=dialog.client
            self.window.setEnabled(True)
            self.timer.start(60_000)
        else:
            # Standard close handler offers Save/Discard/Cancel. Refusing
            # close keeps the work intact and the editor locked.
            self.window.setEnabled(True)
            if not self.window.close():
                self.window.setEnabled(False)
                QTimer.singleShot(0,lambda:self.reauthenticate(error))

    def close(self):
        self.timer.stop()
        self.poller.stop()
        self.executor.shutdown(wait=False,cancel_futures=True)
        try:
            self.client.logout()
        except AccessError:
            pass  # Token has a server-side expiry if disconnected.
