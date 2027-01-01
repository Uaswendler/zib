"""Connects Zib's body, ears, voice and mind."""
import logging
import sys
import threading
import time

from PySide6.QtCore import QLockFile, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QLabel, QListWidget, QMenu, QMessageBox, QPushButton, QVBoxLayout,
)

from zib import antivirus, browser, clean, errands, film, firewall, gaming, link, security, server
from zib.busy import Busy, BusyWall
from zib.connect import ConnectDialog, warn
from zib.drafts import DraftsDialog
from zib.poster import CannotPost, Poster
from zib.posts import Drafts, Posts
from zib.roast import Roasts, Studio
from zib.claude import Claude, Request, open_sign_in
from zib.ears import ATTENTION_SECONDS, Ears, is_for_zib
from zib import brain
from zib.eyes import Eyes
from zib.screen import Screen
from zib.hotkeys import Hotkeys
from zib.face import Face
from zib.hands import Hands
from zib.mind import STOPPED_LINE, Mind, is_stop
from zib.paths import HOME, LOCK_FILE, LOG_FILE, MEMORY_FILE, POSTS_FILE, ROASTS, STOP_FLAG, WORKSHOP
from zib.voice import Voice

QUIT_WAIT_SECONDS = 20
WAKE_WAIT_SECONDS = 90
GAME_POLL_MS = 1000             # how often to check whether something is full-screen
MAX_MISSED_LINES = 6            # what he had to say meanwhile, kept to say aloud afterwards
AWAY_POLLS = 4                  # out of full screen this long before a manual wake is forgotten
GAME_POLLS_BEFORE_NAP = 8       # wait this many checks (~8s) so a brief flash doesn't nap him
CLAUDE_URL = "https://claude.ai"
JOB_LABELS = {"ask": "asking Claude...", "code": "Claude Code is working...", "screen": "Claude has the mouse"}
log = logging.getLogger(__name__)


class Bridge(QObject):
    """Carries messages from background threads to the window."""
    said = Signal(str)
    level = Signal(float)
    hearing = Signal(float)
    job = Signal(str)
    drafts = Signal()
    roasts = Signal()
    duet = Signal(str)
    mood = Signal(float)
    state = Signal(str)
    awake = Signal()
    slept = Signal()
    closed = Signal()


class MemoryDialog(QDialog):
    def __init__(self, memory, on_remove) -> None:
        super().__init__()
        self._on_remove = on_remove
        self.setWindowTitle("What Zib remembers")
        self.resize(460, 380)
        self._list = QListWidget(selectionMode=QAbstractItemView.ExtendedSelection)
        self._list.addItems([*memory.facts, *memory.grudges, *memory.episodes])
        button = QPushButton("Forget selected", clicked=self._remove)
        days = memory.days_known
        bond = QLabel(f"You've spent {days} day{'s' if days != 1 else ''} together." if days
                      else "You just met today.")
        layout = QVBoxLayout(self)
        for widget in (bond, QLabel("Select anything you want Zib to forget."), self._list, button):
            layout.addWidget(widget)

    def _remove(self) -> None:
        chosen = self._list.selectedItems()
        self._on_remove({item.text() for item in chosen})
        for item in chosen:
            self._list.takeItem(self._list.row(item))


class ParkedErrandsDialog(QDialog):
    """Review errands Zib set up and parked before the final commit. Finish, approve, or discard."""

    def __init__(self, parked, on_finish, on_discard) -> None:
        super().__init__()
        self._parked = list(parked)
        self._on_finish, self._on_discard = on_finish, on_discard
        self.setWindowTitle("Parked errands")
        self.resize(560, 420)
        self._list = QListWidget()
        for errand in self._parked:
            target = errand.pending.target if errand.pending else "the final button"
            did = "; ".join(errand.steps) or "nothing yet"
            self._list.addItem(f"{errand.task}\n    site: {errand.url}\n    did: {did}\n    waiting on: {target}")
        finish_myself = QPushButton("Let me finish it", clicked=lambda: self._finish(False))
        self._approve = QPushButton("Approve & finish (Zib clicks the last button)", clicked=lambda: self._finish(True))
        discard = QPushButton("Discard", clicked=self._discard)
        self._list.currentRowChanged.connect(self._row_changed)
        self._row_changed()
        if self._parked:
            self._list.setCurrentRow(0)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Zib set these up and stopped before anything that commits. "
                                "He never types passwords or card numbers."))
        layout.addWidget(self._list)
        for button in (finish_myself, self._approve, discard):
            layout.addWidget(button)

    def _row_changed(self, _row: int = -1) -> None:
        """Zib can only press a button for you; anything that needs typing is yours."""
        errand = self._selected()
        self._approve.setEnabled(bool(errand and errand.pending and errand.pending.kind == "click"))

    def _selected(self):
        row = self._list.currentRow()
        return self._parked[row] if 0 <= row < len(self._parked) else None

    def _finish(self, commit: bool) -> None:
        errand = self._selected()
        if errand is not None:
            self._on_finish(errand, commit)
            self.accept()

    def _discard(self) -> None:
        errand = self._selected()
        if errand is None:
            return
        self._on_discard(errand.id)
        row = self._list.currentRow()
        del self._parked[row]  # first, so the row-changed signal sees the list as it now is
        self._list.takeItem(row)
        self._row_changed()


class Zib:
    def __init__(self, app: QApplication) -> None:
        self._app, self._server = app, None
        self._is_ready = self._is_quitting = False
        self._wants_mic = True  # changed only by the user, in the menu
        self._auto_nap_games = True   # nap while a full-screen game is up, to free the graphics card
        self._auto_napped = False     # True only when Zib napped himself, so he knows to wake himself
        self._fades = True            # go faint and silent while something is full-screen
        self._is_quiet = False        # doing that right now
        self._was_called = False      # the user called him back during it
        self._worked_at = float("-inf")  # when he was last busy with what they called him for
        self._away_polls = 0
        self._missed: tuple[str, ...] = ()
        self._skip_autonap = False    # the user took manual control during a game; don't fight them
        self._game_polls = 0
        self._game_timer: QTimer | None = None
        self.bridge, self.face, self.hands, self.eyes = Bridge(), Face(), Hands(), Eyes()
        self.screen = Screen()
        self.voice = Voice(self.bridge.said.emit, self.bridge.level.emit)
        self._watchguard, self._intrusion = security.Watchguard(), security.Intrusion()
        self._threats, self._scanner = antivirus.ThreatWatch(), antivirus.Scanner()
        self._link = link.Link()
        busy = self._busy = Busy(self.bridge.job.emit)
        self._drafts, self._drafts_window = Drafts(POSTS_FILE), None
        self._poster = Poster(HOME, is_blocked=lambda: self.claude.is_busy and self.claude.kind == "screen")
        self._studio = Studio(ROASTS, busy.during("making your clip...", film.make), self.voice.say, lambda: self.voice.is_busy)
        self._claude_labels: dict[int, int] = {}  # which label belongs to which request, by its id()
        self.mind = Mind(MEMORY_FILE, self.voice, self.bridge.state.emit, self.bridge.mood.emit,
                         start_claude=self._start_claude, on_duet=self.bridge.duet.emit,
                         act=self.hands.do, see=self.eyes.look, vision=busy.during("looking through the camera...", brain.look),
                         see_screen=self.screen.grab, read_screen=busy.during("looking at your screen...", brain.read_screen),
                         clip=busy.during("reading what you copied...", brain.clip),
                         read_web=busy.during("opening the web page...", browser.read_page),
                         web_errand=busy.during("reading the web page...", brain.errand),
                         run_errand=busy.during("working on the web page...", errands.run_errand),
                         checkup=busy.during("checking your PC's security...", security.checkup),
                         notice=brain.notice, guard_scan=self._guard_scan,
                         start_scan=busy.until_done("scanning for viruses...", self._scanner.start),
                         wall=BusyWall(firewall.Firewall(), busy), link=self._link,
                         posts=Posts(self._drafts, busy.during("drafting a post...", brain.draft_posts), self.voice.say,
                                     self.bridge.drafts.emit),
                         roasts=Roasts(self.screen.grab, busy.during("judging you...", brain.roast), self.voice.say,
                                       self._studio.film, self.bridge.roasts.emit))
        self.claude = Claude(self._claude_done)
        self.ears = Ears(self._heard, self._is_talking, self.bridge.hearing.emit, self._kept_talking,
                         lambda: self.mind.is_waiting_for_yes)
        self._connect()
        area = app.primaryScreen().availableGeometry()
        self.face.move(area.right() - self.face.width() - 20, area.bottom() - self.face.height() - 10)
        self.face.set_mood(self.mind.memory.mood)
        self.face.show()
        self.hotkeys = Hotkeys(int(self.face.winId()))
        app.installNativeEventFilter(self.hotkeys)
        # Register the first combo Windows will accept, so another app holding one doesn't block us.
        self.summon_key = self.hotkeys.add_first(["ctrl+alt+z", "ctrl+alt+g", "ctrl+alt+q"], self._summon)
        self.mute_key = self.hotkeys.add_first(["ctrl+alt+k", "ctrl+alt+j", "ctrl+alt+n", "ctrl+alt+m"],
                                               self._toggle_mic)
        log.info("hotkeys: summon=%s mute=%s", self.summon_key, self.mute_key)
        self._waking = threading.Thread(target=self._wake, name="wake", daemon=True)
        self._waking.start()

    def _connect(self) -> None:
        self.bridge.said.connect(self.face.say)
        self.bridge.level.connect(self.face.set_level)
        self.bridge.hearing.connect(self.face.set_hearing)
        self.bridge.job.connect(self.face.set_job, Qt.QueuedConnection)  # always in the order sent
        self.bridge.drafts.connect(self._show_drafts)
        self.bridge.roasts.connect(self._show_roasts)
        self.bridge.duet.connect(self._open_duet)
        self.bridge.mood.connect(self.face.set_mood)
        self.bridge.state.connect(self._set_state)
        self.bridge.awake.connect(self._on_awake)
        self.bridge.slept.connect(lambda: self.face.set_state("nap"))
        self.bridge.closed.connect(self._app.quit)
        self.face.typed.connect(self._typed)
        self.face.poked.connect(self._poked)
        self.face.menu_requested.connect(self._show_menu)

    def _wake(self) -> None:
        """Load everything. The brain loads during the greeting."""
        problems: list[str] = []

        def try_start(name: str, start) -> None:
            try:
                start()
            except Exception:
                log.exception("could not start %s", name)
                problems.append(name)

        senses = [threading.Thread(target=try_start, args=pair, daemon=True)
                  for pair in (("voice", self.voice.start), ("ears", self.ears.start), ("hands", self.hands.load_apps))]
        for thread in senses:
            thread.start()
        for thread in senses:
            thread.join()  # the brain then fills whatever graphics memory is left
        try:
            self._server = server.start()
        except Exception:
            log.exception("could not start the brain")
            problems.append("brain")
        if self._is_quitting:
            return
        if problems:
            self.bridge.said.emit(f"Something's broken: my {' and '.join(problems)}. Check zib.log.")
        self.bridge.awake.emit()
        if "brain" not in problems:
            self.mind.greet()
        self.mind.start()
        threading.Thread(target=self._link.watch, args=(self.mind.claude_wrote,), name="claude-link", daemon=True).start()

    def _start_claude(self, request: Request) -> bool:
        if self.claude.is_busy:
            return False
        self._claude_labels[id(request)] = self._busy.begin(JOB_LABELS[request.kind])  # first, as a job can end at once
        is_started = self.claude.start(request)
        if not is_started:
            self._busy.end(self._claude_labels.pop(id(request), None))
        return is_started

    def _claude_done(self, request: Request, outcome: str | Exception) -> None:
        self._busy.end(self._claude_labels.pop(id(request), None))
        self.mind.claude_done(request, outcome)

    def _stop_claude(self) -> bool:
        """Stop Claude's job now. Returns False if there was none."""
        if not self.claude.is_busy:
            return False
        self.claude.stop()
        for label in tuple(self._claude_labels.values()):
            self._busy.end(label)
        self.voice.say(STOPPED_LINE)
        return True

    def _open_duet(self, task: str) -> None:
        self._app.clipboard().setText(task)
        QDesktopServices.openUrl(QUrl(CLAUDE_URL))

    def _open_projects(self) -> None:
        WORKSHOP.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(WORKSHOP)))

    def _sign_in(self) -> None:
        try:
            open_sign_in()
        except OSError:
            log.exception("could not open the Claude sign-in")
            self.face.say(clean.tidy("I can't find Claude Code on this damn computer."))

    def _set_state(self, state: str) -> None:
        if self.face.state != "nap":
            self.face.set_state(state)

    def _on_awake(self) -> None:
        if self._is_quitting:
            return
        self._is_ready = True
        self.face.set_state("idle")
        self._open_mic(self._wants_mic)
        self._game_timer = QTimer(self.face)
        self._game_timer.timeout.connect(self._check_gaming)
        self._game_timer.start(GAME_POLL_MS)

    def _open_mic(self, is_open: bool) -> None:
        try:
            self.ears.set_open(is_open)
            self.face.is_deaf = not is_open
        except Exception:
            log.exception("could not open the microphone")
            self.face.is_deaf = True
            self.face.say("I can't hear you. Your microphone's busted. Type instead.")

    def _is_talking(self) -> bool:
        """True while the microphone would pick up Zib's own voice."""
        if self.face.state in ("waking", "nap"):
            return True
        return self.voice.has_sounded and (self.voice.is_busy or self.face.state == "thinking")

    def _kept_talking(self) -> bool:
        """The user went on before Zib made a sound, so drop the early answer."""
        if self._is_quiet or (self.face.state != "thinking" and not self.voice.is_busy):
            return False
        self.voice.hush()
        return True

    def _heard(self, text: str) -> None:
        if is_stop(text) and self._stop_claude():
            return
        if not text or (not self._is_quiet and is_for_zib(text, self.mind.seconds_since_chat())):
            self.mind.hear(text)

    def _poked(self) -> None:
        self.voice.hush()
        self._call_back()
        if self.claude.kind == "screen":
            self._stop_claude()
        self.mind.pay_attention()

    def _typed(self, text: str) -> None:
        if not self._is_ready:
            self.face.say(clean.tidy("I'm still waking up. Hold your damn horses."))
            return
        if is_stop(text) and self._stop_claude():
            return
        self._call_back()
        self.mind.pay_attention()
        if self.face.state == "nap":
            self._auto_napped = False
            self._toggle_nap()
        self.voice.hush()
        self.mind.hear(text)

    def _check_gaming(self) -> None:
        """Fade and hush while something is full-screen, and nap if it stays; come back when it ends."""
        if not self._is_ready or self._is_quitting:
            return
        try:
            playing = gaming.game_in_front()
        except Exception:
            log.exception("could not check for a full-screen game")
            return
        is_wanted = self._is_wanted()
        is_steering = self.claude.is_busy and self.claude.kind == "screen"  # he must stay clickable to stop it
        self._go_quiet(playing and self._fades and not is_wanted and not is_steering)
        if not playing and not is_wanted:
            self._say_missed()
        self._away_polls = 0 if playing else self._away_polls + 1
        if not self._auto_nap_games:
            return
        if not playing:
            self._game_polls = 0
            self._skip_autonap = self._skip_autonap and self._away_polls < AWAY_POLLS
            if self.face.state == "nap" and self._auto_napped:
                self._auto_napped = False
                self._toggle_nap()  # back to the desktop: wake the one he put to sleep
            self._auto_napped = False
            return
        if self.face.state == "nap" or self._skip_autonap or is_wanted:
            self._game_polls = 0
            return
        self._game_polls += 1
        if self._game_polls >= GAME_POLLS_BEFORE_NAP:
            self._game_polls = 0
            self._auto_napped = True
            self._toggle_nap()

    def _call_back(self) -> None:
        """The user wants him now, even in the middle of a game or film."""
        self._skip_autonap = self._was_called = True
        self._go_quiet(False)

    def _is_wanted(self) -> bool:
        """True from when the user calls him back until that chat goes quiet."""
        now = time.monotonic()
        if self.voice.is_busy or self.face.job or self.claude.is_busy or self.face.state == "thinking":
            self._worked_at = now
        self._was_called = self._was_called and min(
            self.mind.seconds_since_chat(), now - self._worked_at) < ATTENTION_SECONDS
        return self._was_called

    def _go_quiet(self, is_quiet: bool) -> None:
        if is_quiet == self._is_quiet:
            return
        self._is_quiet = self.mind.is_quiet = is_quiet
        self.face.set_ghost(is_quiet)
        if is_quiet:
            self.voice.is_quiet = True
        else:
            self._missed = (*self._missed, *self.voice.end_quiet())[-MAX_MISSED_LINES:]

    def _say_missed(self) -> None:
        """Say the reminders and warnings that full screen kept him from saying aloud."""
        missed, self._missed = self._missed, ()
        for line in missed:
            self.voice.say(line, keep=True)

    def _toggle_fading(self) -> None:
        self._fades = not self._fades
        if not self._fades:
            self._go_quiet(False)

    def _nap_pressed(self) -> None:
        """The menu Nap/Wake button: the user is taking manual control."""
        self._skip_autonap = True
        self._auto_napped = False
        self._toggle_nap()

    def _toggle_nap(self) -> None:
        if self.face.state == "nap":
            self.face.set_state("idle")
            self._open_mic(self._wants_mic)
            return
        self.voice.hush()
        if self.claude.kind == "screen":
            self._stop_claude()  # never leave Claude on the mouse with nobody listening
        self._open_mic(False)
        self.face.set_state("nap")
        self.mind.nap(self._unload)

    def _unload(self) -> None:
        try:
            server.unload_model()
        except Exception:
            log.exception("could not free the graphics card")
            self.bridge.said.emit("I couldn't let go of your graphics card. Check zib.log.")

    def _toggle_mic(self) -> None:
        self._wants_mic = self.face.is_deaf
        self._open_mic(self._wants_mic)

    def _summon(self) -> None:
        """Global hotkey: grab Zib's attention from any app, so the next thing you say reaches him."""
        self.mind.pay_attention()
        self._call_back()
        if self._is_ready and self.face.state == "nap":
            self._auto_napped = False
            self._toggle_nap()
        if self._is_ready and self.face.is_deaf:
            self._toggle_mic()  # open the mic so they can actually talk
        self.face.raise_()
        self.face.activateWindow()

    def _toggle_voice(self) -> None:
        self.voice.is_muted = not self.voice.is_muted

    def _toggle_clean(self) -> None:
        clean.set_on(not clean.is_on())
        self.face.say("Fine. I'll watch my language. This is going to hurt." if clean.is_on()
                      else "Oh thank god. I can swear again.")

    def _toggle_autonap(self) -> None:
        self._auto_nap_games = not self._auto_nap_games
        self._game_polls = 0

    def _toggle_notice(self) -> None:
        self.mind.notices = not self.mind.notices

    def _guard_scan(self) -> list[str]:
        """One security sweep for the background watch: threats, new ports/processes, then new drives/accounts."""
        alerts: list[str] = []
        for watch in (self._threats, self._watchguard, self._intrusion):
            try:
                alerts += watch.scan()
            except Exception:  # one broken watch must not swallow what another just found
                log.warning("%s failed", type(watch).__name__, exc_info=True)
        return alerts

    def _toggle_guards(self) -> None:
        self.mind.guards = not self.mind.guards
        self.face.say("Fine, I'm watching your back again." if self.mind.guards
                      else "Guard's down. Don't come crying when something creeps in.")

    def _toggle_browsing(self) -> None:
        self.mind.browsing = not self.mind.browsing
        self.face.say("Fine, I'll read web pages for you again." if self.mind.browsing
                      else "No more web reading. Your loss.")

    def _sign_in_to_sites(self) -> None:
        """Open Zib's own browser for the user to sign in by hand. Zib reads and types nothing in it."""
        def work() -> None:
            try:
                with browser.Session(headless=False) as session:
                    self.bridge.said.emit("That's my browser, not yours. Sign in to the sites you want me using, "
                                          "then close it. I'm not touching a thing.")
                    session.wait_until_closed()
                self.bridge.said.emit("Good. I'll stay signed in to those.")
            except browser.CannotBrowse as problem:
                self.bridge.said.emit(str(problem))
            except Exception:
                log.exception("the sign-in browser failed")
                self.bridge.said.emit("My browser fell over. Check zib.log.")

        threading.Thread(target=work, name="site-sign-in", daemon=True).start()

    def _forget_sign_ins(self) -> None:
        answer = QMessageBox.question(
            None, "Forget Zib's sign-ins?",
            "This signs Zib out of every site by deleting his browser profile. It can't be undone, but you can sign "
            "him in again. Your own Chrome isn't affected.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            browser.forget_sign_ins()
            self.face.say("Done. I'm signed out of everything.")
        except browser.CannotBrowse as problem:
            self.face.say(str(problem))

    def _show_roasts(self) -> None:
        ROASTS.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(ROASTS)))

    def _show_drafts(self) -> None:
        if self._drafts_window is None:
            self._drafts_window = DraftsDialog(self._drafts, self._app.clipboard().setText, self._poster)
        self._drafts_window.reload()
        self._drafts_window.show()
        self._drafts_window.raise_()
        self._drafts_window.activateWindow()

    def _toggle_posting(self) -> None:
        try:
            self._poster.set_on(not self._poster.is_on)
        except CannotPost as problem:
            warn(str(problem))
            return
        self.face.say("Posting's on. You still press the button." if self._poster.is_on else "Posting's off.")

    def _connect_bluesky(self) -> None:
        window = ConnectDialog(self._poster)
        window.exec()
        window.deleteLater()

    def _disconnect_bluesky(self) -> None:
        try:
            self._poster.disconnect()
        except CannotPost as problem:
            warn(str(problem))

    def _show_parked(self) -> None:
        ParkedErrandsDialog(errands.load_parked(HOME), self._finish_errand,
                            lambda errand_id: errands.discard_parked(HOME, errand_id)).exec()

    def _finish_errand(self, parked, commit: bool) -> None:
        """Reopen a parked errand in a VISIBLE browser; on approve, Zib clicks the one commit control,
        otherwise he hands it over for the user to finish. Runs off the UI thread."""
        pressed = threading.Event()

        def claim() -> None:
            """One approval is one press: drop the record first, so a failure can't lead to a second order."""
            if not errands.discard_parked(HOME, parked.id):
                raise browser.CannotBrowse("That errand's already been dealt with.")
            pressed.set()

        def work() -> None:
            try:
                with browser.Session(headless=False) as session:
                    errands.stage_errand(parked, session=session, finish=commit, on_commit=claim)
                    self.bridge.said.emit(
                        "Done — I clicked it. Look it over, then close the window."
                        if commit else "It's all set up. You click the last button, then close the window.")
                    session.wait_until_closed()
                if not commit:
                    errands.discard_parked(HOME, parked.id)
            except browser.CannotBrowse as problem:
                self.bridge.said.emit(str(problem))
            except Exception:
                log.exception("could not finish the parked errand")
                self.bridge.said.emit(
                    "I went for that button and lost track of it. Check the site before you try again."
                    if pressed.is_set() else "I tried to pick that errand back up and it fell apart. Figures.")

        threading.Thread(target=work, name="errand-finish", daemon=True).start()

    def _toggle_sight(self) -> None:
        self.eyes.is_on = not self.eyes.is_on
        self.face.sees = self.eyes.is_on
        self.face.say("Fine, I can see now. Comb your hair." if self.eyes.is_on else "Eyes off. Thank god.")

    def _toggle_screen_sight(self) -> None:
        self.screen.is_on = not self.screen.is_on
        self.face.watches = self.screen.is_on
        self.face.say("Alright, I can see your screen now. No judgment. Okay, some judgment."
                      if self.screen.is_on else "Screen-sight off. Your secrets are safe.")

    def _show_menu(self, position) -> None:
        menu, is_napping = QMenu(), self.face.state == "nap"
        if self._is_ready and not is_napping:
            menu.addAction("Turn microphone on" if self.face.is_deaf else "Turn microphone off",
                           self._toggle_mic)
        menu.addAction("Turn voice on" if self.voice.is_muted else "Turn voice off", self._toggle_voice)
        menu.addAction(f"Clean speech ({'on' if clean.is_on() else 'off'})", self._toggle_clean)
        menu.addAction("Let Zib see (camera)" if not self.eyes.is_on else "Stop seeing (camera off)", self._toggle_sight)
        menu.addAction("Let Zib see your screen" if not self.screen.is_on else "Stop seeing screen",
                       self._toggle_screen_sight)
        if self._is_ready:
            menu.addAction("Wake up" if is_napping else "Nap (frees graphics card)", self._nap_pressed)
            menu.addAction("What you remember...", lambda: MemoryDialog(self.mind.memory, self.mind.remove).exec())
        auto = "on" if self._auto_nap_games else "off"
        menu.addAction(f"Auto-nap while gaming ({auto})", self._toggle_autonap)
        menu.addAction(f"Fade out in full screen ({'on' if self._fades else 'off'})", self._toggle_fading)
        pipes = "on" if self.mind.notices else "off"
        menu.addAction(f"Pipe up on his own ({pipes})", self._toggle_notice)
        guard = "on" if self.mind.guards else "off"
        menu.addAction(f"Watch for threats ({guard})", self._toggle_guards)
        web = "on" if self.mind.browsing else "off"
        menu.addAction(f"Read web pages ({web})", self._toggle_browsing)
        menu.addAction("Sign Zib in to websites...", self._sign_in_to_sites)
        if browser.has_sign_ins():
            menu.addAction("Forget Zib's website sign-ins...", self._forget_sign_ins)
        parked = errands.load_parked(HOME)
        if parked:
            menu.addAction(f"Parked errands ({len(parked)})...", self._show_parked)
        menu.addSeparator()
        if self.claude.is_busy:
            menu.addAction("Stop Claude", self._stop_claude)
        menu.addAction("Sign in to Claude...", self._sign_in)
        menu.addAction("Things Claude Code made", self._open_projects)
        menu.addAction("Windows microphone settings", lambda: QDesktopServices.openUrl(QUrl("ms-settings:sound")))
        if self._is_ready:
            menu.addAction("Roast me", lambda: self._typed("Roast me"))
        menu.addAction("Show my roasts", self._show_roasts)
        menu.addAction("Post drafts...", self._show_drafts)
        if self._poster.account:
            menu.addAction(f"Let me post to Bluesky ({'on' if self._poster.is_on else 'off'})", self._toggle_posting)
            menu.addAction(f"Disconnect Bluesky ({self._poster.account})", self._disconnect_bluesky)
        else:
            menu.addAction("Connect Bluesky...", self._connect_bluesky)
        menu.addSeparator()
        menu.addAction("Quit", self.quit)
        menu.exec(position)

    def quit(self) -> None:
        if self._is_quitting:
            return
        if self._drafts_window is not None and not self._drafts_window.close():
            return  # an edit could not be saved; the window says so, and quitting again goes ahead
        self._is_quitting = True
        STOP_FLAG.touch()  # tell the watchdog this was on purpose, so it won't reopen Zib
        self.hotkeys.close()
        self.face.hide()
        self.voice.hush()
        self._open_mic(False)
        threading.Thread(target=self._close, name="close").start()

    def _close(self) -> None:
        self.claude.close()
        self._waking.join(WAKE_WAIT_SECONDS)  # so a half-started server is not left behind
        if self.mind.is_alive():
            self.mind.finish()
            self.mind.join(QUIT_WAIT_SECONDS)
        self.ears.close()
        self.voice.close()
        if self._server:
            server.stop(self._server)
        elif self._is_ready and not server.is_shared():
            self._unload()
        self.bridge.closed.emit()


def main() -> int:
    HOME.mkdir(parents=True, exist_ok=True)
    if sys.stderr is None:  # started without a console window
        sys.stdout = sys.stderr = open(HOME / "console.log", "w", encoding="utf-8")
    log_file = logging.FileHandler(LOG_FILE, mode="w", encoding="utf-8")
    log_file.setFormatter(link.OneRecordPerLine("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[log_file])
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(str(LOCK_FILE))
    if not lock.tryLock(100):
        QMessageBox.information(None, "Zib", "Zib is already running.")
        return 1
    zib = Zib(app)
    started = time.monotonic()
    zib.bridge.awake.connect(lambda: log.info("awake after %.1fs", time.monotonic() - started))
    return app.exec()
