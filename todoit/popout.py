"""Pop-out task windows: double-click a task and it opens in a small window of its own, which can
be dragged to another screen and stay there (kept on top, if pinned) while you work.

They are ordinary top-level windows sharing the main window's bridge and saved profile. An edit in
one is announced to the main window and to the other pop-outs, and the other way round.
"""
from __future__ import annotations

import ctypes
import re
import sys

from PySide6.QtCore import QEventLoop, QObject, QSettings, Qt, QTimer, QUrl, QUrlQuery, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

SIZE = (440, 700)
MIN_SIZE = (280, 220)
# what a pop-out may ask the window for; everything else a page can call is the task service
_OPEN = {"app.open_path"}
_READS = re.compile(r"(^|\.)(list|get|status|search|parse|today|week|month|day|history|pages|insights"
                    r"|suggestions|info|agenda|all|path)$")
_NOT_EDITS = ("app.", "window.", "license.", "m365.", "phone.", "pop.")


def edited(method: str, raw: str) -> bool:
    """Did this call change something? (raw is the reply)"""
    return raw.startswith('{"ok": true') and not method.startswith(_NOT_EDITS) and not _READS.search(method)


class PopBridge(QObject):
    """`api` for one pop-out page."""
    event = Signal(str)

    def __init__(self, win: "PopWindow"):
        super().__init__(win)
        self.win = win

    @Slot(str, str, result=str)
    def call(self, method: str, payload: str) -> str:
        w = self.win
        if method.startswith("pop."):
            return w.hook(method, payload)
        if method.startswith(_NOT_EDITS) and method not in _OPEN:
            return '{"ok": false, "error": "not available here"}'
        raw = w.pops.bridge.run(method, payload)
        if edited(method, raw):
            w.pops.edited(w)
        return raw

    @Slot()
    def ready(self):
        pass


class PopWindow(QWidget):
    def __init__(self, pops: "Popouts", task_id: str, occ: str | None):
        super().__init__(None, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.pops, self.task_id, self.occ = pops, task_id, occ
        self.pinned = False
        self.setWindowTitle("ToDo It")
        self.setWindowIcon(pops.main.windowIcon())
        self.setMinimumSize(*MIN_SIZE)
        self.setStyleSheet(f"PopWindow{{background:{pops.color}}}")
        self.view = QWebEngineView(self)
        self.page = pops.make_page(self.view)
        self.page.setBackgroundColor(QColor(pops.color))
        self.view.setPage(self.page)
        self.view.setAcceptDrops(False)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)
        self.api = PopBridge(self)
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("api", self.api)
        self.page.setWebChannel(self.channel)
        url = QUrl.fromLocalFile(str(pops.ui_dir / "pop.html"))
        q = QUrlQuery()
        q.addQueryItem("id", task_id)
        if occ:
            q.addQueryItem("occ", occ)
        url.setQuery(q)
        self.view.load(url)

    def hook(self, method: str, payload: str) -> str:
        import json
        args = json.loads(payload or "{}")
        if method == "pop.title":
            self.setWindowTitle(str(args.get("title") or "ToDo It")[:120])
        elif method == "pop.pin":
            self.pin(bool(args.get("on")))
        elif method == "pop.close":
            QTimer.singleShot(0, self.close)
        elif method == "pop.main":
            self.pops.show_in_main(self.task_id, self.occ)
        else:
            return '{"ok": false, "error": "unknown method"}'
        return '{"ok": true, "data": true}'

    def pin(self, on: bool):
        self.pinned = on
        if sys.platform == "win32":
            # changing Qt's window flag would rebuild the window and reload the page
            swp = ctypes.windll.user32.SetWindowPos
            swp.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
            swp(int(self.winId()), -1 if on else -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def closeEvent(self, ev):
        self.pops.remember(self)
        # text typed in the last moment: let the page hand it over before it goes
        self.page.runJavaScript("window.flushNow && window.flushNow()")
        self.hide()
        self.pops.settle()
        self.pops.forget(self)
        super().closeEvent(ev)


class Popouts:
    def __init__(self, main, bridge, make_page, ui_dir, tint):
        self.main, self.bridge, self.make_page, self.ui_dir, self.tint = main, bridge, make_page, ui_dir, tint
        self.color, self.dark = "#00050F", True
        self.open: dict[str, PopWindow] = {}
        # changes that didn't come from a page: ticked off on the phone, a reminder's repeat rolling over
        bridge.event.connect(lambda raw: self._tell(None) if self.open and raw.startswith('{"type": "changed"') else None)
        bridge.on_edit = lambda method, raw: self._tell(None) if self.open and edited(method, raw) else None

    # ---- opening and placing
    def show(self, id: str, occ: str | None = None) -> bool:
        w = self.open.get(id)
        if w is not None and occ and w.occ and w.occ != occ:   # another date of the same repeating task
            w.close()
            w = None
        if w is None:
            w = PopWindow(self, id, occ or None)
            self._place(w)
            self.open[id] = w
        w.setWindowState(w.windowState() & ~Qt.WindowState.WindowMinimized)
        w.show()
        self.tint(int(w.winId()), self.color, self.dark)
        # after the click that opened it has finished, or the main window comes back in front
        QTimer.singleShot(0, lambda: (w.raise_(), w.activateWindow()) if self.open.get(id) is w else None)
        return True

    def _place(self, w: PopWindow):
        st = QSettings("ToDoIt", "window")
        geo = st.value(f"pop/{w.task_id}")
        if geo is not None and w.restoreGeometry(geo):   # Qt brings it back on screen if that monitor is gone
            return
        size = st.value("pop_size")
        w.resize(size) if size is not None else w.resize(*SIZE)
        n = len(self.open) % 6
        area = self.main.screen().availableGeometry()
        x = self.main.x() + (self.main.width() - w.width()) // 2 + 34 * n
        y = self.main.y() + 90 + 34 * n
        w.move(max(area.left(), min(x, area.right() - w.width())), max(area.top() + 32, min(y, area.bottom() - w.height())))

    def remember(self, w: PopWindow):
        st = QSettings("ToDoIt", "window")
        st.setValue(f"pop/{w.task_id}", w.saveGeometry())
        if not w.isMaximized():
            st.setValue("pop_size", w.size())

    def forget(self, w: PopWindow):
        if self.open.get(w.task_id) is w:
            del self.open[w.task_id]

    @staticmethod
    def settle(ms: int = 150):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def close_all(self):
        for w in list(self.open.values()):
            w.close()

    # ---- keeping every window in step
    def edited(self, source: PopWindow):
        self.bridge.push({"type": "edited", "id": source.task_id})
        self._tell(source)

    def _tell(self, source):
        for w in list(self.open.values()):
            if w is not source:
                w.api.event.emit('{"type": "edited"}')

    def show_in_main(self, id: str, occ: str | None):
        self.main.bring_to_front()
        self.bridge.push({"type": "open", "id": id, "occ": occ})

    def theme(self, color: str, dark: bool):
        self.color, self.dark = color, dark
        for w in self.open.values():
            w.setStyleSheet(f"PopWindow{{background:{color}}}")
            w.page.setBackgroundColor(QColor(color))
            self.tint(int(w.winId()), color, dark)
            w.api.event.emit('{"type": "theme"}')
