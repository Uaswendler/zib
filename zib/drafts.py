"""The window where the user edits, approves and deletes the posts Zib drafted."""
import logging
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout

from zib.connect import Background, confirm_post
from zib.poster import CannotPost, Poster
from zib.posts import Draft, Drafts, limit_for

log = logging.getLogger("zib.drafts")
PREVIEW_LETTERS = 60
UNSAVED = "Couldn't save that: the drafts file is locked or unreadable. Your text is still here, so try again in a moment."
CLOSE_ANYWAY = "Couldn't save your last edit. Copy it if you need it, then close again to leave without saving."


class DraftsDialog(QDialog):
    def __init__(self, drafts: Drafts, copy: Callable[[str], None], poster: Poster | None = None,
                 confirm: Callable[[str, str], bool] | None = None) -> None:
        super().__init__()
        self._poster, self._confirm = poster, confirm or (lambda text, account: confirm_post(text, account, self))
        self._sending: Draft | None = None  # the one being posted right now
        self._work = Background(self)
        self._work.finished.connect(self._sent)
        self._drafts, self._copy = drafts, copy
        self._shown: Draft | None = None  # the one in the box, as last saved
        self._has_warned = False  # about closing with an edit that would not save
        self.setWindowTitle("Zib's post drafts")
        self.resize(560, 480)
        self._list = QListWidget()
        self._text = QPlainTextEdit(placeholderText="Pick a draft to read and edit it.")
        self._count, self._told = QLabel(), QLabel()
        self._told.setWordWrap(True)
        self._approve = QPushButton("Approve and copy", clicked=self._approved)
        self._post = QPushButton("Post to Bluesky...", clicked=self._post_pressed)
        self._post.setFocusPolicy(Qt.NoFocus)  # mouse only: Zib can press keys
        self._post.setVisible(poster is not None)
        self._delete = QPushButton("Delete", clicked=self._deleted)
        layout, buttons = QVBoxLayout(self), QHBoxLayout()
        intro = QLabel("Zib never posts by himself. Approve a draft to copy it and paste it anywhere, or post it to Bluesky with the button. "
                       "He learns your style from the ones you approve. Check the facts first: he can make things up. "
                       "Fill in anything in [brackets].")
        intro.setWordWrap(True)
        for widget in (intro, self._list, self._text, self._count, self._told):
            layout.addWidget(widget)
        for button in (self._approve, self._post, self._delete):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self._list.currentRowChanged.connect(self._moved)
        self._text.textChanged.connect(self._counted)
        self.reload()

    def reload(self) -> None:
        """Show what is saved now, newest first, staying on the same draft if it is still there."""
        if not self._keep_edit():
            return
        items = self._try(lambda: tuple(reversed(self._drafts.all())))
        if items is None:
            return
        chosen, self._shown = self._shown, None
        self._list.blockSignals(True)
        self._list.clear()
        for draft in items:
            self._list.addItem(self._item(draft))
        ids = [draft.id for draft in items]
        self._list.setCurrentRow(ids.index(chosen.id) if chosen and chosen.id in ids else 0 if items else -1)
        self._list.blockSignals(False)
        self._load()

    @staticmethod
    def _item(draft: Draft) -> QListWidgetItem:
        text = " ".join(draft.text.split())
        preview = text[:PREVIEW_LETTERS] + ("..." if len(text) > PREVIEW_LETTERS else "")
        item = QListWidgetItem(f"{'Posted: ' if draft.posted else 'Approved: ' if draft.is_ready else ''}{f'[{draft.site}] ' if draft.site else ''}{preview}")
        item.setToolTip(f"About: {draft.topic}")
        item.setData(Qt.UserRole, draft)
        if draft.is_ready:
            item.setForeground(QColor("#2e7d32"))
        return item

    def _selected(self) -> Draft | None:
        item = self._list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _try(self, work: Callable):
        """Do something with the drafts file. On failure say so in the window and return None."""
        try:
            return work()
        except OSError:
            log.exception("could not use the drafts file")
            self._told.setText(UNSAVED)
            return None

    def _moved(self, _row: int) -> None:
        self._told.clear()
        if self._keep_edit():
            self._load()
            return
        self._list.blockSignals(True)  # stay on the draft whose edit is still unsaved
        self._list.setCurrentRow(self._row_of(self._shown))
        self._list.blockSignals(False)

    def _row_of(self, draft: Draft) -> int:
        return next((row for row in range(self._list.count()) if self._list.item(row).data(Qt.UserRole).id == draft.id), -1)

    def _load(self) -> None:
        self._shown = self._selected()
        self._text.setPlainText(self._shown.text if self._shown else "")
        for widget in (self._text, self._approve, self._delete):
            widget.setEnabled(self._shown is not None)
        self._allow_posting()

    def _keep_edit(self) -> bool:
        """Save what is in the box; False if that failed. An emptied box is ignored: Delete is the way to lose a draft."""
        text = self._text.toPlainText().strip()
        if self._shown is None or not text or text == self._shown.text:
            return True
        return self._keep(replace(self._shown, text=text))

    def _keep(self, draft: Draft) -> bool:
        if self._try(lambda: self._drafts.keep(draft) or True) is None:
            return False
        self._shown, self._has_warned = draft, False
        item, fresh = self._list.item(self._row_of(draft)), self._item(draft)
        item.setText(fresh.text())
        item.setData(Qt.UserRole, draft)
        return True

    def _counted(self) -> None:
        length, limit = len(self._text.toPlainText().strip()), limit_for(self._shown.site) if self._shown else 0
        is_over = bool(limit) and length > limit
        self._count.setText("" if not self._shown else f"{length} of {limit} letters" + (" - too long" if is_over else "")
                            if limit else f"{length} letters")
        self._count.setStyleSheet("color:#c62828;font-weight:bold" if is_over else "")

    def _approved(self) -> None:
        text = self._text.toPlainText().strip()
        if self._shown is None or not text or not self._keep(replace(self._shown, text=text, is_ready=True)):
            return
        self._copy(text)
        self.reload()
        self._told.setText("Copied. Paste it wherever you're posting it.")

    @property
    def _is_posting(self) -> bool:
        return self._sending is not None

    def _allow_posting(self) -> None:
        self._post.setEnabled(self._shown is not None and not self._shown.posted and not self._is_posting)

    def _post_pressed(self) -> None:
        """Ask with the exact words, then post those words and no others."""
        text = self._text.toPlainText().strip()
        if self._shown is None or self._is_posting or not self._keep_edit():
            return
        draft = self._shown
        try:
            problem = self._poster.problem_with(draft.id, text)
        except CannotPost as reason:
            problem = str(reason)
        if problem:
            self._told.setText(problem)
            return
        if not self._confirm(text, self._poster.account):
            return
        self._sending = replace(draft, text=text)
        self._allow_posting()
        self._told.setText("Posting...")
        poster = self._poster  # the thread must not hold this window
        self._work.start(lambda: poster.post(draft.id, text))

    def _sent(self, url: str | None, problem: str) -> None:
        sent, self._sending = self._sending, None
        if problem:
            self._told.setText(problem)
            self._allow_posting()
            return
        if self._keep_edit():  # they may have typed on while it was going out
            saved = self._try(lambda: next((d for d in self._drafts.all() if d.id == sent.id), None))
            if saved is not None:
                marked = replace(saved, posted=url, is_ready=True)
                self._try(lambda: self._drafts.keep(marked))
                if self._shown is not None and self._shown.id == sent.id:
                    self._shown = marked
            self.reload()
        self._told.setTextFormat(Qt.PlainText)
        self._told.setText(f"Posted: {url}")

    def _deleted(self) -> None:
        if self._shown is None or self._try(lambda: self._drafts.remove(self._shown.id) or True) is None:
            return
        self._told.clear()
        self._shown = None
        self.reload()

    def done(self, result: int) -> None:
        """Closing saves the edit. If that fails, stay open once so the words are not lost unseen."""
        if not self._keep_edit() and not self._has_warned:
            self._has_warned = True
            self._told.setText(CLOSE_ANYWAY)
            return
        super().done(result)
