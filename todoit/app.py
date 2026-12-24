"""ToDo It desktop app: a native window hosting the web UI, backed by todoit.core."""
from __future__ import annotations

import ctypes
import json
import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QPropertyAnimation, QRectF, QSettings, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QGraphicsOpacityEffect, QMainWindow, QWidget

from todoit import __version__
from todoit.bridge import Bridge
from todoit.dropper import DropCatcher
from todoit import m365, mailhub, phonehub, popout, winremind
from todoit.core import paths
from todoit.core.scheduler import Scheduler

APP_ID = "ToDoIt.SecondBrain"
INSTANCE_KEY = "ToDoIt-single-instance-v24"
if os.environ.get("TODOIT_DATA_DIR"):
    # runs against a separate data folder (development, QA) never collide with the user's open app
    import hashlib
    INSTANCE_KEY += "-dev-" + hashlib.sha1(os.environ["TODOIT_DATA_DIR"].encode()).hexdigest()[:10]
DEV = os.environ.get("TODOIT_DEV") == "1" and not getattr(sys, "frozen", False)


def resource_dir() -> Path:
    """Folder holding ui/ and the icon, both from source and from a PyInstaller build."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "todoit"
    return Path(__file__).resolve().parent


def setup_logging() -> None:
    log_file = paths.data_dir() / "todoit.log"
    handlers = [logging.FileHandler(log_file, encoding="utf-8")]
    if not getattr(sys, "frozen", False):
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def set_open_animation(hwnd: int, on: bool) -> None:
    """Windows fades a new window in from a light snapshot before the app has painted anything,
    which shows as a white flash. Turn that transition off while the window first appears."""
    if sys.platform != "win32":
        return
    try:
        val = ctypes.c_int(0 if on else 1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 3, ctypes.byref(val), ctypes.sizeof(val))  # DWMWA_TRANSITIONS_FORCEDISABLED
    except Exception:
        pass


def set_titlebar(hwnd: int, color_hex: str, dark: bool = True) -> None:
    """Windows 11: dark title bar tinted to the theme (no-op elsewhere)."""
    if sys.platform != "win32":
        return
    try:
        dwm = ctypes.windll.dwmapi
        val = ctypes.c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))  # immersive dark mode
        c = QColor(color_hex)
        colorref = ctypes.c_uint(c.red() | (c.green() << 8) | (c.blue() << 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))  # caption color
    except Exception:
        logging.getLogger("todoit").debug("title bar tint unavailable", exc_info=True)


class Splash(QWidget):
    """Native cover drawn by the window itself, above the web view, until the page says its
    first screen is fully painted. Chromium can't paint half-built frames through it."""

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        g = QRadialGradient(w * 0.3, h * 0.2, max(w, h) * 0.75)
        g.setColorAt(0, QColor("#06223a"))
        g.setColorAt(1, QColor("#00050F"))
        p.fillRect(self.rect(), g)
        f = QFont("Georgia", 22)
        p.setFont(f)
        tw = p.fontMetrics().horizontalAdvance("ToDo It")
        x0 = (w - (46 + 14 + tw)) / 2
        y0 = h / 2 - 23
        mark = QLinearGradient(x0, y0, x0 + 46, y0 + 46)
        mark.setColorAt(0, QColor("#19E3FF"))
        mark.setColorAt(1, QColor("#0A6C9E"))
        path = QPainterPath()
        path.addRoundedRect(QRectF(x0, y0, 46, 46), 13, 13)
        p.fillPath(path, mark)
        pen = QPen(QColor("#00121f"), 3.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        tick = QPainterPath()
        tick.moveTo(x0 + 14, y0 + 23)
        tick.lineTo(x0 + 20.5, y0 + 29.5)
        tick.lineTo(x0 + 32, y0 + 17)
        p.drawPath(tick)
        p.setPen(QColor("#EAF6FF"))
        p.drawText(QRectF(x0 + 60, y0, tw + 4, 46), Qt.AlignmentFlag.AlignVCenter, "ToDo It")


class Page(QWebEnginePage):
    """Keeps navigation inside the app; external links open in the user's browser."""

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def javaScriptConsoleMessage(self, level, message, line, source):
        logging.getLogger("todoit.js").log(
            logging.ERROR if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel
            else logging.DEBUG, "%s (%s:%s)", message, source, line)


class MainWindow(QMainWindow):
    purchase_done = Signal(str)  # emitted from the purchase worker thread, handled on the UI thread
    mail_done = Signal(object)  # Microsoft 365 worker results, handled on the UI thread
    phone_done = Signal(object)  # phone sync worker results, handled on the UI thread

    def __init__(self, service, scheduler: Scheduler):
        super().__init__()
        self.service = service
        self._buying = False
        self.setWindowTitle("ToDo It")
        icon = resource_dir() / "ui" / "assets" / "app.ico"
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))
        self.setMinimumSize(1180, 740)
        self.resize(1440, 900)
        self.setStyleSheet("QMainWindow{background:#00050F}")

        self.view = QWebEngineView(self)
        # A saved profile, so page storage (focus timer, display choices) survives restarts.
        # Qt's default profile is off-the-record and forgets everything on exit. Parented to
        # the application so it outlives the page.
        prof = QWebEngineProfile("ToDoIt", QApplication.instance())
        web = paths.data_dir() / "web"
        prof.setPersistentStoragePath(str(web / "storage"))
        prof.setCachePath(str(web / "cache"))
        prof.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
        self._profile = prof
        self.page = self._make_page(self.view)
        self.page.setBackgroundColor(QColor("#00050F"))  # no white flash while loading
        self.view.setPage(self.page)
        if not DEV:
            self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self.bridge = Bridge(service, scheduler, window_hooks={
            "window.titlebar": self._titlebar,
            "window.pop": lambda id, occ=None: self.pops.show(id, occ),
            "app.info": self._info,
            "app.open_data_folder": self._open_data_folder,
            "app.pick_save": self._pick_save,
            "app.pick_file": self._pick_file,
            "app.pick_folder": self._pick_folder,
            "app.pick_files": self._pick_files,
            "app.pick": self._pick_async,
            "app.reveal": self._reveal,
            "app.open_path": self._open_path,
            "license.purchase": self._purchase,
            "m365.status": self._m365_status,
            "m365.connect": self._m365_connect,
            "m365.disconnect": self._m365_disconnect,
            "m365.search": self._m365_search,
            "m365.attach": self._m365_attach,
            "m365.sync": self._m365_sync,
            "m365.allow_send": self._m365_allow_send,
            "m365.digest_now": lambda: self._m365_digest(force=True),
            "m365.allow_calendar": self._m365_allow_calendar,
            "m365.calendar_off": self._m365_calendar_off,
            "m365.calendar_sync": self._m365_calendar,
            "phone.status": lambda: self.phone.status(),
            "phone.connect": lambda: self.phone.connect(self._phone_bg, int(self.winId())),
            "phone.disconnect": lambda: self.phone.disconnect(self._phone_bg),
            "phone.sync": lambda: self.phone.start(self._phone_bg),
        }, parent=self)
        # reminders Windows shows while ToDo It is closed (installed app only)
        self.reminders = winremind.Reminders(service)
        self._open_next = None  # a task to open once the page is up (from a clicked reminder)
        self.bridge.on_tick = self._on_tick
        self.pops = popout.Popouts(self, self.bridge, self._make_page, resource_dir() / "ui", set_titlebar)
        # Microsoft 365: attached emails follow their thread (read-only, on a worker thread)
        self.mail = mailhub.MailHub(service, m365.make(paths.data_dir()), self.bridge.push,
                                    paths.data_dir() / "dropped")
        self._mail_syncing = False
        self._cal_syncing = False
        self.mail_done.connect(self._on_mail)
        self._mail_timer = QTimer(self)
        self._mail_timer.setInterval(mailhub.SYNC_EVERY_MS)
        self._mail_timer.timeout.connect(lambda: (self._m365_sync(quiet=True), self._m365_calendar(), self._m365_digest()))
        self._mail_timer.start()
        QTimer.singleShot(6000, lambda: (self._m365_sync(quiet=True), self._m365_calendar(), self._m365_digest()))
        # phone sync: the phone app reads a snapshot from the person's own OneDrive and sends back taps
        from todoit import __version__
        self.phone = phonehub.PhoneHub(service, phonehub.make_account(paths.data_dir()), __version__)
        self.phone_done.connect(self._on_phone)
        self._phone_timer = QTimer(self)
        self._phone_timer.setInterval(phonehub.SYNC_EVERY_MS)
        self._phone_timer.timeout.connect(lambda: self.phone.start(self._phone_bg))
        self._phone_timer.start()
        QTimer.singleShot(8000, lambda: self.phone.start(self._phone_bg))
        self.purchase_done.connect(self._on_purchase_done)
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("api", self.bridge)
        self.page.setWebChannel(self.channel)

        # files and Outlook emails dragged onto the window
        self._drops = DropCatcher(self.bridge.push, self)
        self._drop_target = None
        self.view.setAcceptDrops(True)
        self.view.loadFinished.connect(self._hook_drops)
        self.view.load(QUrl.fromLocalFile(str(resource_dir() / "ui" / "index.html")))
        self.setCentralWidget(self.view)
        self._splash = Splash(self)
        self._splash.setGeometry(self.rect())
        self._splash.raise_()
        QTimer.singleShot(10000, self._reveal)  # never leave it up if the page fails to say so
        self._restore()

    def _make_page(self, parent) -> Page:
        page = Page(self._profile, parent)
        s = page.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
        return page

    # hooks the UI can call
    def _titlebar(self, color: str = "#00050F", dark: bool = True):
        set_titlebar(int(self.winId()), color, dark)
        self.setStyleSheet(f"QMainWindow{{background:{color}}}")
        self.page.setBackgroundColor(QColor(color))
        self.pops.theme(color, dark)
        return True

    def _info(self):
        remote = False
        try:
            remote = bool(ctypes.windll.user32.GetSystemMetrics(0x1000))  # SM_REMOTESESSION
        except Exception:
            pass
        return {"version": __version__, "data_dir": str(paths.data_dir()), "dev": DEV, "remote": remote, "popout": True,
                "reminders": self.reminders.status()}

    def _open_data_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.data_dir())))
        return True

    def _pick_save(self, name: str = "ToDo It export.xlsx"):
        from PySide6.QtWidgets import QFileDialog
        start = str(Path.home() / "Documents" / name)
        path, _ = QFileDialog.getSaveFileName(self, "Export to Excel", start, "Excel workbook (*.xlsx)")
        return path or None

    def _pick_file(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Attach a file", str(Path.home() / "Documents"))
        return path or None

    def _hook_drops(self, _ok=True):
        fp = self.view.focusProxy()
        if fp is not None and fp is not self._drop_target:
            fp.installEventFilter(self._drops)
            self._drop_target = fp

    def _pick_files(self):
        from PySide6.QtWidgets import QFileDialog
        files, _ = QFileDialog.getOpenFileNames(
            self, "Attach documents or emails", str(Path.home() / "Documents"),
            "All files (*.*);;Emails (*.msg *.eml);;Documents (*.pdf *.docx *.xlsx *.pptx *.txt *.csv)")
        return files or []

    def _pick_async(self, kind: str = "files", token: str = ""):
        """Open a file/folder picker without blocking the window; the answer arrives as a
        {"type": "picked"} event. (A blocking dialog froze the page while Windows browsed
        network shares, and the closing click fell through onto the page.)"""
        from PySide6.QtWidgets import QFileDialog
        dlg = QFileDialog(self, "Choose a folder (network folders work too)" if kind == "folder"
                          else "Attach documents or emails", str(Path.home() / "Documents"))
        if kind == "folder":
            dlg.setFileMode(QFileDialog.FileMode.Directory)
            dlg.setOption(QFileDialog.Option.ShowDirsOnly, True)
        else:
            dlg.setFileMode(QFileDialog.FileMode.ExistingFiles)
            dlg.setNameFilters(["All files (*.*)", "Emails (*.msg *.eml)",
                                "Documents (*.pdf *.docx *.xlsx *.pptx *.txt *.csv)"])
        self._dialogs = getattr(self, "_dialogs", set())
        self._dialogs.add(dlg)

        def done(result):
            paths = [str(Path(f)) for f in dlg.selectedFiles()] if result else []
            self.bridge.push({"type": "picked", "token": token, "paths": paths})
            self._dialogs.discard(dlg)
            dlg.deleteLater()
        dlg.finished.connect(done)
        dlg.open()
        return {"token": token}

    def _pick_folder(self):
        from PySide6.QtWidgets import QFileDialog
        return QFileDialog.getExistingDirectory(self, "Link a folder", str(Path.home() / "Documents")) or None

    def _open_path(self, target: str):
        t = (target or "").strip()
        if not t:
            return False
        url = QUrl(t) if t.lower().startswith(("http://", "https://", "mailto:")) else QUrl.fromLocalFile(t)
        return bool(QDesktopServices.openUrl(url))

    def _purchase(self):
        """Open the Microsoft Store subscription dialog without blocking the window."""
        if self._buying:
            return {"status": "busy"}
        import threading
        from todoit.core import licensing
        hwnd = int(self.winId())
        self._buying = True

        def work():
            res = licensing.purchase(hwnd)
            self.purchase_done.emit(json.dumps(res))
        threading.Thread(target=work, name="store-purchase", daemon=True).start()
        return {"status": "started"}

    @Slot(str)
    # ---- phone sync (network on a worker thread, database on this one)
    def _phone_bg(self, tag: str, fn, *args, **ctx):
        import threading

        def work():
            self.phone_done.emit((tag, phonehub.run(fn, *args), ctx))
        threading.Thread(target=work, daemon=True, name=f"phone-{tag}").start()

    def _on_phone(self, payload):
        tag, res, ctx = payload
        for e in self.phone.on_result(tag, res, ctx, self._phone_bg):
            self.bridge.push(e)

    # ---- Microsoft 365 (network on a worker thread, database on this one)
    def _mail_bg(self, tag: str, fn, *args, **ctx):
        import threading

        def work():
            self.mail_done.emit((tag, mailhub.run(fn, *args), ctx))
        threading.Thread(target=work, daemon=True, name=f"m365-{tag}").start()

    def _on_mail(self, payload):
        tag, res, ctx = payload
        evs: list = []
        try:
            if tag == "signin":
                evs = self.mail.apply_sign_in(res, ctx.get("cal", False))
                if res.get("ok"):
                    QTimer.singleShot(100, lambda: self._m365_calendar(quiet=False))
                    QTimer.singleShot(300, lambda: self._m365_sync(quiet=False))
            elif tag == "signout":
                evs = self.mail.apply_sign_out()
            elif tag == "calendar":
                self._cal_syncing = False
                evs = self.mail.apply_calendar(res, ctx.get("quiet", True))
            elif tag == "sync":
                self._mail_syncing = False
                evs = self.mail.apply_sync(res, ctx.get("quiet", True))
            elif tag == "search":
                if res.get("signed_out"):
                    self.mail.m.sign_out()
                    evs.append({"type": "m365", **self.mail.status()})
                evs.append({"type": "m365.results", "token": ctx.get("token"), "ok": bool(res.get("ok")),
                            "items": res.get("data") or [], "error": res.get("error")})
            elif tag == "digest":
                evs = self.mail.apply_digest(res, quiet=not ctx.get("force"))
            elif tag == "fetch":
                a, evs = self.mail.apply_attach(res, ctx["task"], ctx["message"])
                if a:
                    QTimer.singleShot(100, lambda: self._m365_sync(att_id=a["id"], quiet=True))
        except Exception:
            logging.getLogger("todoit").exception("Microsoft 365 result failed")
        for e in evs:
            self.bridge.push(e)

    def _m365_status(self):
        return self.mail.status()

    def _m365_connect(self):
        # reconnecting with the calendar already switched on asks for it again in the same sign-in
        self._mail_bg("signin", self.mail.net_sign_in, int(self.winId()), False, self.mail.status()["cal_on"])
        return {"started": True}

    def _m365_allow_calendar(self):
        self._mail_bg("signin", self.mail.net_sign_in, int(self.winId()), False, True, cal=True)
        return {"started": True}

    def _m365_calendar_off(self):
        st = self.mail.calendar_off()
        self.bridge.push({"type": "m365", **st})
        return st

    def _m365_calendar(self, quiet: bool = True):
        span = None if self._cal_syncing else self.mail.calendar_window()
        if not span:
            return {"started": False}
        self._cal_syncing = True
        self._mail_bg("calendar", self.mail.net_calendar, *span, quiet=quiet)
        return {"started": True}

    def _m365_allow_send(self):
        self._mail_bg("signin", self.mail.net_sign_in, int(self.winId()), True)
        return {"started": True}

    def _m365_digest(self, force: bool = False):
        from todoit.core import digest
        now = self.service.now()
        d = digest.build(self.service) if force and self.mail.status()["signed_in"] else self.mail.digest_due(now)
        if not d:
            return {"started": False}
        self._mail_bg("digest", self.mail.net_digest, d, force=force)
        return {"started": True}

    def _m365_disconnect(self):
        self._mail_bg("signout", self.mail.net_sign_out)
        return {"started": True}

    def _m365_search(self, q: str = "", token: str = ""):
        self._mail_bg("search", self.mail.net_search, q, token=token)
        return {"started": True}

    def _m365_attach(self, id: str, message: dict, occ: str | None = None, shared: bool = False):
        self._mail_bg("fetch", self.mail.net_fetch, message,
                      task={"id": id, "occ": occ, "shared": shared}, message=message)
        return {"started": True}

    def _m365_sync(self, att_id: str | None = None, quiet: bool = True):
        if not self.mail.status()["signed_in"] or (self._mail_syncing and not att_id):
            return {"started": False}
        items = self.mail.to_sync(att_id)
        if not items:
            return {"started": False}
        if not att_id:
            self._mail_syncing = True
        self._mail_bg("sync", self.mail.net_sync, items, quiet=quiet)
        return {"started": True}

    def _on_purchase_done(self, raw: str):
        self._buying = False
        res = json.loads(raw)
        log = logging.getLogger("todoit")
        log.info("purchase result: %s", res)
        st = res.get("status")
        text = {"succeeded": "Welcome to Premium. Thank you for supporting ToDo It!",
                "already": "You're already a Premium member. Everything is unlocked.",
                "canceled": None,
                "not_packaged": "Purchases work in the Microsoft Store version of ToDo It.",
                "not_configured": "The subscription isn't available yet. Please try again later.",
                }.get(st, "The Store couldn't finish the purchase. Please try again.")
        if text:
            self.bridge.push({"type": "toast", "icon": "ti-crown", "text": text})
        self.bridge.push({"type": "license", "purchase": st})

    # window geometry persistence
    def _restore(self):
        geo = QSettings("ToDoIt", "window").value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if getattr(self, "_splash", None) is not None:
            self._splash.setGeometry(self.rect())

    def _reveal(self):
        sp = getattr(self, "_splash", None)
        if sp is None:
            return True
        self._splash = None
        eff = QGraphicsOpacityEffect(sp)
        sp.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", sp)
        anim.setDuration(320)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.finished.connect(sp.deleteLater)
        anim.start()
        return True

    def closeEvent(self, ev):
        self.pops.close_all()
        self.reminders.sync(self.isActiveWindow())
        QSettings("ToDoIt", "window").setValue("geometry", self.saveGeometry())
        super().closeEvent(ev)

    def showEvent(self, ev):
        super().showEvent(ev)
        set_titlebar(int(self.winId()), "#00050F", True)

    def _on_tick(self):
        self.reminders.sync(QApplication.activeWindow() is not None)
        if self._open_next:
            target, self._open_next = self._open_next, None
            self.open_link(target)

    def open_link(self, target: dict):
        """A clicked Windows reminder: open its task, or just the app if it is gone."""
        row = target.get("id") and self.service.conn.execute(
            "SELECT 1 FROM items WHERE id = ? AND deleted_at IS NULL", (target["id"],)).fetchone()
        if row:
            self.bridge.push({"type": "open", "id": target["id"], "occ": target.get("occ")})

    def bring_to_front(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()


def already_running(arg: str = "") -> bool:
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(300):
        try:  # we were just clicked, so we may pass the right to come forward to the open window
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        except Exception:
            pass
        sock.write(arg.encode() or b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        return True
    return False


def build_service():
    """Open the database, wipe pre-v24 data once, seed on first run."""
    from todoit.core.service import create_service

    service = create_service()  # opens todoit.db, wipes pre-v24 files once, seeds first run
    return service, Scheduler(service)


def _record(app, win, cfg: dict):
    """Developer-only: play a JS demo in the window and save timestamped JPEG frames.

    cfg: {"script": path to JS, "out": frames dir, "size": [w, h], "fps": 30, "start_ms": 7000}
    Writes frames/f00000.jpg… and frames/timing.txt (an ffmpeg concat list with real durations).
    """
    import queue
    import threading
    import time
    from PySide6.QtCore import QTimer

    w, h = cfg.get("size", [1920, 1080])
    win.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    win.show()
    win.setGeometry(0, 0, w, h)
    win.view.setFixedSize(w, h)
    out = Path(cfg["out"])
    out.mkdir(parents=True, exist_ok=True)
    script = Path(cfg["script"]).read_text(encoding="utf-8")
    q: queue.Queue = queue.Queue(maxsize=90)

    def writer():
        while True:
            item = q.get()
            if item is None:
                return
            i, img = item
            img.save(str(out / f"f{i:05d}.jpg"), "JPG", 93)

    th = threading.Thread(target=writer, daemon=True)
    th.start()
    stamps: list[float] = []
    timer = QTimer()
    timer.setInterval(max(1, int(1000 / cfg.get("fps", 30))))
    state = {"finishing": False}

    def finish():
        if state["finishing"]:
            return
        state["finishing"] = True
        timer.stop()
        q.put(None)
        th.join()
        lines = []
        for i, t in enumerate(stamps):
            dur = (stamps[i + 1] - t) if i + 1 < len(stamps) else 0.04
            lines.append(f"file 'f{i:05d}.jpg'\nduration {dur:.4f}")
        lines.append(f"file 'f{len(stamps) - 1:05d}.jpg'")
        (out / "timing.txt").write_text("\n".join(lines), encoding="utf-8")
        app.quit()

    def tick():
        stamps.append(time.perf_counter())
        if cfg.get("grab", True):  # "grab": false runs the script only (film the screen from outside)
            q.put((len(stamps) - 1, win.view.grab().toImage()))
        if len(stamps) % 15 == 0:
            win.page.runJavaScript("window.__demoDone === true", 0, lambda v: v and finish())
        if len(stamps) > cfg.get("max_frames", 3000):
            finish()

    timer.timeout.connect(tick)

    def start():
        win.page.runJavaScript(script)
        timer.start()
    QTimer.singleShot(int(cfg.get("start_ms", 7000)), start)


def main() -> int:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-logging")
    app = QApplication(sys.argv)
    app.setApplicationName("ToDo It")
    app.setOrganizationName("ToDoIt")

    clicked = next((a for a in sys.argv[1:] if winremind.from_link(a)), "")
    if already_running(clicked):
        return 0

    setup_logging()
    log = logging.getLogger("todoit")
    log.info("ToDo It %s starting (data: %s)", __version__, paths.data_dir())

    service, scheduler = build_service()
    win = MainWindow(service, scheduler)
    win._open_next = winremind.from_link(clicked)

    server = QLocalServer()
    QLocalServer.removeServer(INSTANCE_KEY)
    server.listen(INSTANCE_KEY)

    def on_second_start():
        c = server.nextPendingConnection()
        c.waitForReadyRead(300)
        target = winremind.from_link(bytes(c.readAll()).decode("utf-8", "replace"))
        win.bring_to_front()
        if target:
            win.open_link(target)
    server.newConnection.connect(on_second_start)

    from PySide6.QtCore import QTimer
    hwnd = int(win.winId())  # creates the native window, dark, before it is ever shown
    set_open_animation(hwnd, False)
    # Invisible until the navy splash has really been painted: Windows otherwise shows the bare
    # (white) window for a frame first.
    win.setWindowOpacity(0.0)
    win.show()
    app.processEvents()
    win.repaint()
    QTimer.singleShot(60, lambda: win.setWindowOpacity(1.0))
    QTimer.singleShot(1500, lambda: set_open_animation(hwnd, True))  # normal minimize/restore animations after

    snap = os.environ.get("TODOIT_SNAPSHOT") if DEV else None
    plan_file = os.environ.get("TODOIT_SNAPSHOT_PLAN") if DEV else None
    rec_file = os.environ.get("TODOIT_RECORD") if DEV else None
    if rec_file:  # developer: run a JS demo script and record frames (for the Store trailer)
        _record(app, win, json.loads(Path(rec_file).read_text(encoding="utf-8")))
    elif plan_file:  # developer QA / Store screenshots: run JS steps, save one PNG per step, quit
        from PySide6.QtCore import QTimer
        plan = json.loads(Path(plan_file).read_text(encoding="utf-8"))
        w, h = plan.get("size", [1920, 1080])
        # no title bar, pinned to the top-left: Windows won't shrink a framed window to fit the screen
        win.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        win.show()
        win.setGeometry(0, 0, w, h)
        win.view.setFixedSize(w, h)
        out_dir = Path(plan["out"])
        out_dir.mkdir(parents=True, exist_ok=True)
        steps = list(plan["shots"])

        def step():
            if not steps:
                app.quit()
                return
            shot = steps.pop(0)
            win.page.runJavaScript(shot.get("js", ""))

            def save():
                win.view.grab().save(str(out_dir / f"{shot['name']}.png"))
                step()
            QTimer.singleShot(int(shot.get("wait", 1800)), save)
        QTimer.singleShot(int(plan.get("start_ms", 6000)), step)
    elif snap:  # developer QA: save a picture of the window after it settles, then quit
        from PySide6.QtCore import QTimer

        def grab():
            win.grab().save(snap)
            app.quit()
        QTimer.singleShot(int(os.environ.get("TODOIT_SNAPSHOT_MS", "6000")), grab)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
