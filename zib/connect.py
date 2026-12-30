"""The windows for connecting Bluesky and for confirming a post, and a way to do slow work behind them."""
import logging
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout

from zib.poster import APP_PASSWORDS, CannotPost, Poster

log = logging.getLogger("zib.connect")


class Background(QObject):
    """Runs slow work off the window's thread. `finished` gives its result, and the problem in words if it failed."""
    finished = Signal(object, str)

    def start(self, work: Callable[[], object]) -> None:
        threading.Thread(target=self._run, args=(work,), name="posting", daemon=True).start()

    def _run(self, work: Callable[[], object]) -> None:
        try:
            result, problem = work(), ""
        except CannotPost as reason:
            result, problem = None, str(reason)
        except Exception:
            log.exception("posting work failed")
            result, problem = None, "Something broke. Check zib.log, and look at your Bluesky page before trying again."
        self.finished.emit(result, problem)


class ConfirmPost(QDialog):
    """Shows the exact words before they become public. Only a mouse click can say yes, because Zib can press keys."""

    def __init__(self, text: str, account: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Post this publicly?")
        self.resize(460, 300)
        words = QPlainTextEdit(text, readOnly=True)
        words.setFocusPolicy(Qt.NoFocus)
        cancel, post = QPushButton("Cancel", clicked=self.reject), QPushButton("Post it now", clicked=self.accept)
        post.setFocusPolicy(Qt.NoFocus)
        post.setAutoDefault(False)
        cancel.setDefault(True)
        cancel.setFocus()
        layout, buttons = QVBoxLayout(self), QHBoxLayout()
        heading = QLabel(f"This goes out to everyone on Bluesky, as {account}:")
        heading.setTextFormat(Qt.PlainText)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(words)
        buttons.addWidget(cancel)
        buttons.addWidget(post)
        layout.addLayout(buttons)


def confirm_post(text: str, account: str, parent=None) -> bool:
    return ConfirmPost(text, account, parent).exec() == QDialog.DialogCode.Accepted


class ConnectDialog(QDialog):
    def __init__(self, poster: Poster) -> None:
        super().__init__()
        self._poster, self._is_checking = poster, False
        self.setWindowTitle("Connect Bluesky")
        self._name = QLineEdit(placeholderText="name.bsky.social")
        self._password = QLineEdit(placeholderText="abcd-efgh-ijkl-mnop", echoMode=QLineEdit.Password)
        self._told = QLabel()
        self._told.setWordWrap(True)
        intro = QLabel(f'Make an app password at <a href="{APP_PASSWORDS}">{APP_PASSWORDS}</a> and paste it here. Leave "allow access to your '
                       "direct messages\" unticked. Don't use your real password.<br><br>It's kept in Windows' own secure storage. "
                       "You can cancel it on that page at any time.")
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        self._buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._buttons.button(QDialogButtonBox.Ok).setText("Connect")
        self._buttons.accepted.connect(self._connect)
        self._buttons.rejected.connect(self.reject)
        form, layout = QFormLayout(), QVBoxLayout(self)
        form.addRow("Your Bluesky name", self._name)
        form.addRow("App password", self._password)
        layout.addWidget(intro)
        layout.addLayout(form)
        layout.addWidget(self._told)
        layout.addWidget(self._buttons)
        self._work = Background(self)
        self._work.finished.connect(self._connected)

    def _connect(self) -> None:
        poster, name, password = self._poster, self._name.text(), self._password.text()  # the thread must not hold this window
        self._is_checking = True
        self._buttons.setEnabled(False)
        self._told.setText("Checking with Bluesky...")
        self._work.start(lambda: poster.connect(name, password))

    def _connected(self, _result, problem: str) -> None:
        self._is_checking = False
        self._buttons.setEnabled(True)
        self._told.setText(problem)
        if not problem:
            self._password.clear()
            self.accept()

    def done(self, result: int) -> None:
        """Stay open while checking: closing would not stop it, and the account would connect unseen."""
        if not self._is_checking:
            super().done(result)


def warn(problem: str) -> None:
    QMessageBox.warning(None, "Zib and Bluesky", problem)
