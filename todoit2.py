import sys
import sqlite3
import bcrypt
import logging
import os
import requests
import re  # For email validation
import smtplib  # For sending email reminders
from dateutil.relativedelta import relativedelta  # For recurrence calculations
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QTimeEdit, QButtonGroup, QRadioButton, QSizePolicy, QDialogButtonBox, QLayout, QGraphicsOpacityEffect, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QToolButton, QLineEdit, QTextEdit, QLabel, QMessageBox,
    QCalendarWidget, QMenuBar, QMenu, QDialog, QFormLayout, QComboBox, QTabWidget, QTableWidget, QTableWidgetItem,
    QStatusBar, QInputDialog, QFileDialog, QProgressBar, QToolBar, QStyleFactory, QSplitter, QCheckBox, QGroupBox, QScrollArea, QStyle, QFrame, QAbstractItemView, QStackedWidget, QHeaderView, QListWidget, QListWidgetItem, QGridLayout, QGraphicsDropShadowEffect, QTreeWidget, QTreeWidgetItem, QDateEdit
)
from PySide6.QtCore import QTimer, QDateTime, Qt, QSize, QPropertyAnimation, QEasingCurve, QFileSystemWatcher, QDate, QThread, Signal, QSettings, QUrl, QMimeData, QTime, QSharedMemory, QDir, QFile, QIODevice, QObject, Signal, Slot, QUrl, QMimeData
from PySide6.QtGui import QFont, QTextOption, QTextDocument, QColor, QPalette, QIcon, QAction, QLinearGradient,  QShortcut, QBrush, QPainter, QPixmap, QKeySequence, QDrag, QDragEnterEvent, QDropEvent, QDesktopServices, QTextCharFormat, QTextDocument
from PySide6.QtCharts import QChart, QChartView, QBarSet, QBarSeries, QValueAxis, QBarCategoryAxis, QPieSeries, QPieSlice, QLineSeries
from PyPDF2 import PdfReader
from docx import Document
import json
import pandas as pd
import threading
from functools import partial
import re
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side



# ============================================================
# LOGGING
# ============================================================
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# ============================================================
# CONSTANTS (UNCHANGED)
# ============================================================
HOLIDAYS = {
    "2025-01-01": "New Year's Day",
    "2025-07-04": "Independence Day",
    "2025-12-25": "Christmas Day",
}

TASK_FIELDS = {
    "task_id": 0,
    "task_name": 1,
    "frequency": 2,
    "tech_poc": 3,
    "ppm_poc": 4,
    "start_work_date": 5,
    "due_date": 6,
    "status": 7,
    "comments": 8,
    "completed_date": 9,
    "steps": 10,
}

# ============================================================
# MSIX-SAFE DATABASE PATH
# ============================================================
import os
import sqlite3
import threading
from pathlib import Path

def get_database_path():
    """
    Returns a writable path for MSIX (LocalState).
    Falls back to cwd when running normally.
    """
    local_appdata = os.getenv("LOCALAPPDATA")
    if local_appdata:
        packages_dir = Path(local_appdata) / "Packages"
        if packages_dir.exists():
            for pkg in packages_dir.iterdir():
                # CHANGE THIS if your package name contains something different than "dott"
                if "dott" in pkg.name.lower():
                    local_state = pkg / "LocalState"
                    local_state.mkdir(exist_ok=True)
                    return str(local_state / "dynamic_todo10.db")

    # Non-MSIX fallback
    return str(Path.cwd() / "dynamic_todo10.db")

DB_PATH = get_database_path()

# ============================================================
# GLOBAL DB CONNECTION + LOCK (UNCHANGED, just path updated)
# ============================================================
conn = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
conn.execute('PRAGMA journal_mode=WAL;')
db_lock = threading.Lock()

# ============================================================
# EXECUTE QUERY (UNCHANGED, just DB path updated)
# ============================================================
# GLOBAL: conn, db_lock already exist above

def execute_query(query, params=None, fetch=True):
    """Execute a DB query using a single shared connection (FAST)."""
    with db_lock:
        try:
            cur = conn.cursor()
            if params is None:
                cur.execute(query)
            else:
                cur.execute(query, params)

            # Only commit for writes
            is_select = query.lstrip().upper().startswith("SELECT")
            if not is_select:
                conn.commit()

            if fetch:
                return cur.fetchall() if is_select else []
            return []
        except sqlite3.Error as e:
            logging.error(f"Database error: {e} | SQL={query} | params={params}")
            return None
        finally:
            try:
                cur.close()
            except Exception:
                pass


# ============================================================
# HELPER (UNCHANGED)
# ============================================================
def get_series_id_from_task(task_id):
    result = execute_query("SELECT series_id FROM tasks WHERE task_id=?", (task_id,))
    return result[0][0] if result and result[0][0] else None

# ============================================================
# POPUP (UNCHANGED)
# ============================================================
def show_popup(message):
    msg = QMessageBox()
    msg.setText(message)
    msg.exec()

# ============================================================
# DATABASE THREAD (UNCHANGED except DB_PATH)
# ============================================================
class DatabaseThread(QThread):
    """Thread for executing database operations asynchronously."""
    operation_complete = Signal(object)

    def __init__(self, query, params=None):
        super().__init__()
        self.query = query
        self.params = params

    def run(self):
        try:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()

            if self.params:
                c.execute(self.query, self.params)
            else:
                c.execute(self.query)

            conn.commit()

            if self.query.strip().upper().startswith("SELECT"):
                self.operation_complete.emit(c.fetchall())
            else:
                self.operation_complete.emit(True)

        except sqlite3.Error as e:
            logging.error(f"Database error: {e}")
            self.operation_complete.emit(None)

        finally:
            conn.close()

# ============================================================
# CREATE TABLES (UNCHANGED except DB_PATH)
# ============================================================
def create_tables():
    """Initialize the SQLite database and create tables if they don't exist."""
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()

        # -------- USERS --------
        c.execute('''CREATE TABLE IF NOT EXISTS users
                     (user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                     username TEXT UNIQUE,
                     password_hash TEXT,
                     points INTEGER DEFAULT 0)''')

        # -------- TASKS --------
        c.execute('''CREATE TABLE IF NOT EXISTS tasks (
                    task_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    series_id TEXT,
                    task_name TEXT,
                    task_type TEXT,
                    frequency TEXT,
                    tech_poc TEXT,
                    document_path TEXT,
                    steps TEXT,
                    ppm_poc TEXT,
                    due_date DATE,
                    status TEXT,
                    comments TEXT,
                    start_work_date DATE,
                    reminder_10_days TEXT,
                    reminder_5_days TEXT,
                    reminder_3_days TEXT,
                    reminder_1_day TEXT,
                    completed_date TEXT,
                    is_weekend_holiday TEXT,
                    priority INTEGER,
                    category TEXT,
                    tags TEXT,
                    recurrence_end_date TEXT,
                    last_modified TEXT,
                    created_at TEXT,
                    folder_link TEXT,
                    FOREIGN KEY (user_id) REFERENCES users(user_id)
                )''')

        c.execute("CREATE INDEX IF NOT EXISTS idx_tasks_user_due_status ON tasks(user_id, due_date, status)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_tasks_series ON tasks(series_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_tasks_user_frequency ON tasks(user_id, frequency)")


        # -------- NOTES --------
        c.execute('''CREATE TABLE IF NOT EXISTS notes (
                     note_id INTEGER PRIMARY KEY AUTOINCREMENT,
                     note_title TEXT,
                     note_text TEXT,
                     timestamp TEXT,
                     user_id INTEGER,
                     FOREIGN KEY (user_id) REFERENCES users(user_id))''')

        # -------- LONG TERM REMINDERS --------
        c.execute('''CREATE TABLE IF NOT EXISTS long_term_reminders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        notebook TEXT,
                        category TEXT,
                        title TEXT,
                        content TEXT,
                        fields TEXT,
                        attachments TEXT,
                        tags TEXT,
                        page_number INTEGER,
                        is_favorite BOOLEAN DEFAULT 0,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (user_id) REFERENCES users(user_id)
                    )''')

        # -------- KANBAN --------
        c.execute('''CREATE TABLE IF NOT EXISTS kanban_board (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        task_id INTEGER,
                        column_name TEXT,
                        position INTEGER,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')

        # -------- SENT REMINDERS --------
        c.execute('''CREATE TABLE IF NOT EXISTS sent_reminders (
                     sent_reminder_id INTEGER PRIMARY KEY AUTOINCREMENT,
                     task_id INTEGER,
                     reminder_date TEXT,
                     FOREIGN KEY (task_id) REFERENCES tasks(task_id))''')

        # -------- CORRESPONDENCE --------
        c.execute('''CREATE TABLE IF NOT EXISTS correspondence (
                     corr_id INTEGER PRIMARY KEY AUTOINCREMENT,
                     task_id INTEGER,
                     corr_text TEXT,
                     timestamp TEXT,
                     FOREIGN KEY (task_id) REFERENCES tasks(task_id))''')

        # -------- PROGRESS HISTORY --------
        c.execute('''CREATE TABLE IF NOT EXISTS progress_history (
                     progress_id INTEGER PRIMARY KEY AUTOINCREMENT,
                     task_id INTEGER,
                     progress INTEGER,
                     timestamp TEXT,
                     FOREIGN KEY (task_id) REFERENCES tasks(task_id))''')

        # -------- PREFS --------
        c.execute('''CREATE TABLE IF NOT EXISTS user_preferences (
                     user_id INTEGER,
                     preference_name TEXT,
                     preference_value TEXT,
                     theme TEXT,
                     PRIMARY KEY (user_id, preference_name),
                     FOREIGN KEY (user_id) REFERENCES users(user_id))''')

        # -------- NOTIFICATIONS --------
        c.execute('''CREATE TABLE IF NOT EXISTS notifications (
                     notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
                     user_id INTEGER,
                     date TEXT,
                     message TEXT,
                     is_read INTEGER DEFAULT 0,
                     FOREIGN KEY (user_id) REFERENCES users(user_id))''')

        # -------- TASK HISTORY --------
        c.execute('''CREATE TABLE IF NOT EXISTS task_history (
                    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER,
                    task_name TEXT,
                    status TEXT,
                    completed_date DATE,
                    comments TEXT,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id))''')

        # -------- PAST DUE --------
        c.execute('''CREATE TABLE IF NOT EXISTS past_due_tasks (
                    task_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    task_name TEXT,
                    task_type TEXT,
                    frequency TEXT,
                    tech_poc TEXT,
                    document_path TEXT,
                    steps TEXT,
                    ppm_poc TEXT,
                    due_date DATE,
                    status TEXT,
                    comments TEXT,
                    start_work_date DATE,
                    reminder_10_days TEXT,
                    reminder_5_days TEXT,
                    reminder_3_days TEXT,
                    reminder_1_day TEXT,
                    completed_date TEXT,
                    is_weekend_holiday TEXT,
                    priority INTEGER,
                    category TEXT,
                    tags TEXT,
                    recurrence_end_date TEXT,
                    last_modified TEXT,
                    created_at TEXT,
                    folder_link TEXT,
                    email_references TEXT,
                    original_due_date DATE,
                    past_due_reason TEXT,
                    FOREIGN KEY (user_id) REFERENCES users(user_id))''')

        # -------- QUICK TASKS --------
        c.execute('''CREATE TABLE IF NOT EXISTS quick_tasks (
                    quick_task_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    description TEXT,
                    completed INTEGER DEFAULT 0,
                    timestamp TEXT,
                    is_recurring INTEGER,
                    last_checked TEXT,
                    reset_time TEXT,
                    FOREIGN KEY (user_id) REFERENCES users(user_id))''')

        # -------- SUMMARIES --------
        c.execute('''CREATE TABLE IF NOT EXISTS summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    title TEXT,
                    content TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')

        # -------- WEEKLY PLAN --------
        c.execute('''CREATE TABLE IF NOT EXISTS weekly_plan (
                        plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        task_id INTEGER,
                        quick_task_id INTEGER,
                        day_of_week TEXT,
                        position INTEGER,
                        notes TEXT,
                        completed BOOLEAN DEFAULT 0,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (user_id) REFERENCES users(user_id),
                        FOREIGN KEY (task_id) REFERENCES tasks(task_id),
                        FOREIGN KEY (quick_task_id) REFERENCES quick_tasks(quick_task_id)
                    )''')

        conn.commit()
        
        logging.info("Database tables created successfully.")

    except sqlite3.Error as e:
        logging.error(f"Database error: {e}")

    finally:
        conn.close()

# ============================================================
# EXECUTE MANY (UNCHANGED except DB_PATH)
# ============================================================
def execute_many(sql, list_of_tuples):
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.executemany(sql, list_of_tuples)
        conn.commit()
    except Exception as e:
        logging.error(f"DB error (execute_many): {e}")
    finally:
        conn.close()

# ============================================================
# NOTIFICATION LOGIC (UNCHANGED)
# ============================================================
def show_notification(message):
    """Optional: Use Qt's built-in system for occasional important notifications"""
    try:
        if "Past Due" in message or "due tomorrow" in message or "due today" in message:
            from PySide6.QtWidgets import QSystemTrayIcon
            if QSystemTrayIcon.isSystemTrayAvailable():
                tray_icon = QSystemTrayIcon()
                tray_icon.show()
                tray_icon.showMessage(
                    "Task Reminder",
                    message,
                    QSystemTrayIcon.Warning,
                    3000
                )
    except Exception:
        logging.info(f"Notification: {message}")


    
class DateTableWidgetItem(QTableWidgetItem):
    def __lt__(self, other):
        """
        Override the less-than operator to compare dates instead of strings.
        """
        return QDate.fromString(self.text(), "yyyy-MM-dd") < QDate.fromString(other.text(), "yyyy-MM-dd")
    
class CommentsWidget(QWidget):
    """
    Comments widget rewritten for SERIES-WIDE comments.
    All instances of a task (same series_id) share the same comment thread.
    """

    def __init__(self, task_id, parent=None):
        super().__init__(parent)
        self.task_id = task_id
        self.series_id = get_series_id_from_task(task_id)
        if not self.series_id:
            self.series_id = f"legacy-{task_id}"

        layout = QVBoxLayout(self)
        self.setLayout(layout)

        # --------------------------------------------------
        # Search Bar
        # --------------------------------------------------
        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText("Search comments...")
        self.search_bar.textChanged.connect(self.filter_comments)
        layout.addWidget(self.search_bar)

        # --------------------------------------------------
        # Comment List - UPDATED FOR CUSTOM WIDGETS
        # --------------------------------------------------
        self.comments_list = QListWidget()
        self.comments_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.comments_list.setWordWrap(True)
        self.comments_list.setUniformItemSizes(False)  # Keep False for variable heights
        
        # ✅ Remove minimum height for list - let items determine height
        # self.comments_list.setMinimumHeight(200)  # REMOVE THIS LINE
        
        # ✅ UPDATED STYLING - SIMPLER, FOCUS ON VISIBILITY
        self.comments_list.setStyleSheet("""
            QListWidget {
                background-color: white;
                color: black;
                border: 2px solid #CCCCCC;
                border-radius: 10px;
                padding: 10px;  /* Reduced padding */
                outline: none;  /* Remove focus outline */
            }
            /* This styling applies to the ITEM BACKGROUND when custom widgets are used */
            QListWidget::item {
                background-color: white;
                border-bottom: 1px solid #EEEEEE;
                border-radius: 4px;
                margin: 4px 0px;  /* Space between items */
            }
            QListWidget::item:hover {
                background-color: #F5F5F5;
            }
            QListWidget::item:selected {
                background-color: #E3F2FD;  /* Light blue for selection */
                border: 1px solid #2196F3;
            }
        """)
        
        # ✅ IMPORTANT: Set selection behavior to ensure items can be selected
        self.comments_list.setSelectionMode(QListWidget.SingleSelection)
        self.comments_list.setSelectionBehavior(QListWidget.SelectRows)
        
        self.comments_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.comments_list.customContextMenuRequested.connect(self.show_context_menu)
        self.comments_list.itemClicked.connect(self.toggle_comment_expansion)
        layout.addWidget(self.comments_list, stretch=2)

        # --------------------------------------------------
        # Comment Input (no internal button)
        # --------------------------------------------------
        self.comment_input = QTextEdit()
        self.comment_input.setPlaceholderText("Add a comment or note...")
        self.comment_input.setStyleSheet("""
            QTextEdit {
                background-color: #FFFFFF;
                color: black;
                font-size: 14px;
                padding: 6px;
                border: 1px solid #CCCCCC;
                border-radius: 6px;
            }
        """)
        layout.addWidget(self.comment_input, stretch=1)

        # Load comments for series
        self.load_comments()

    # ======================================================
    # 🔵 External entry point called by TaskDetailsDialog
    # ======================================================
    def add_external_comment(self):
        """Called from the dialog’s Add Comment button."""
        text = self.comment_input.toHtml().strip()
        if not text:
            return

        timestamp = QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
        self.add_comment_to_list(text, timestamp)
        self.save_comments_series_wide()
        self.comment_input.clear()

    # ------------------------------------------------------
    # Load comments series-wide
    # ------------------------------------------------------
    def load_comments(self):
        result = execute_query(
            "SELECT comments FROM tasks WHERE series_id=? ORDER BY task_id LIMIT 1",
            (self.series_id,)
        )
        if result and result[0][0]:
            try:
                comments_list = json.loads(result[0][0])
            except Exception:
                comments_list = []
        else:
            comments_list = []

        for comment in comments_list:
            self.add_comment_to_list(comment["text"], comment.get("timestamp", ""))

    # ------------------------------------------------------
    # Add a comment UI widget
    # ------------------------------------------------------
    def add_comment_to_list(self, text, timestamp):
        widget = QWidget()
        widget.setMaximumWidth(420)
        widget.setStyleSheet("background-color: transparent;")

        layout = QVBoxLayout(widget)
        layout.setContentsMargins(4, 8, 4, 8)
        layout.setSpacing(2)

        # Preview text
        preview_label = QLabel()
        preview_label.setStyleSheet("""
            color: black;
            font-size: 13px;
            font-weight: normal;
            background: transparent;
            padding: 0px;
            margin: 0px;
        """)
        preview_label.setWordWrap(True)
        preview_label.setText(self.get_preview_text(text))

        # Full text (hidden initially)
        full_comment = QTextEdit()
        full_comment.setHtml(text)
        full_comment.setReadOnly(True)
        full_comment.setVisible(False)
        full_comment.setStyleSheet("""
            QTextEdit {
                color: black;
                font-size: 12px;
                background-color: #F9F9F9;
                border: 1px solid #DDDDDD;
                border-radius: 4px;
                padding: 6px;
            }
        """)

        # Timestamp
        if timestamp:
            timestamp_label = QLabel(f"<small style='color: gray;'>{timestamp}</small>")
            timestamp_label.setStyleSheet("background: transparent; color: #666666; font-size: 11px;")
        else:
            timestamp_label = QLabel("")

        # Delete button (RED X, no circle)
        delete_button = QPushButton("✕")
        delete_button.setFixedSize(18, 18)
        delete_button.setCursor(Qt.PointingHandCursor)
        delete_button.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                color: #E53935;      /* red X */
                font-size: 14px;
                font-weight: 900;
                padding: 0px;
                margin: 0px;
            }
            QPushButton:hover {
                color: #B71C1C;
            }
        """)
        delete_button.clicked.connect(lambda: self.delete_comment_by_widget(widget))
        delete_button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        # IMPORTANT: prevent click from bubbling into list item toggle
        delete_button.setFocusPolicy(Qt.NoFocus)

        # Header layout (keep delete X pinned top-right even when expanded)
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(6)
        header_layout.setAlignment(Qt.AlignTop)  # ✅ critical

        header_layout.addWidget(preview_label, 1, Qt.AlignTop)
        header_layout.addWidget(delete_button, 0, Qt.AlignTop | Qt.AlignRight)  # ✅ critical


        layout.addLayout(header_layout)
        layout.addWidget(full_comment)
        layout.addWidget(timestamp_label)

        # Create list item
        item = QListWidgetItem()

        # ✅ DO NOT hardcode 50px; let Qt compute the real height
        item.setSizeHint(QSize(400, 1))

        item.setBackground(QColor("white"))

        self.comments_list.addItem(item)
        self.comments_list.setItemWidget(item, widget)

        # Store references
        item.setData(Qt.UserRole, {"preview": preview_label, "full": full_comment})

        # ✅ Force correct size after widget is attached (fixes initial cutoff)
        QTimer.singleShot(0, lambda it=item, w=widget: self._resize_comment_item(it, w))


    # ------------------------------------------------------
    def get_preview_text(self, text):
        doc = QTextDocument()
        doc.setHtml(text)
        plain = doc.toPlainText()
        return plain[:60] + ("..." if len(plain) > 60 else "")

    # ------------------------------------------------------
    def toggle_comment_expansion(self, item):
        widget = self.comments_list.itemWidget(item)
        if not widget:
            return

        data = item.data(Qt.UserRole) or {}
        full = data.get("full")
        preview = data.get("preview")
        if not full or not preview:
            return

        # Toggle visibility
        expanding = not full.isVisible()
        full.setVisible(expanding)
        preview.setVisible(not expanding)

        # Resize item correctly after toggle
        self._resize_comment_item(item, widget)


    # ------------------------------------------------------
    def delete_comment_by_widget(self, widget):
        for i in range(self.comments_list.count()):
            item = self.comments_list.item(i)
            if self.comments_list.itemWidget(item) == widget:
                self.comments_list.takeItem(i)
                self.save_comments_series_wide()
                return

    # ------------------------------------------------------
    def save_comments_series_wide(self):
        comments = []
        for i in range(self.comments_list.count()):
            item = self.comments_list.item(i)
            data = item.data(Qt.UserRole)
            full = data["full"]
            comments.append({
                "text": full.toHtml(),
                "timestamp": QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
            })

        execute_query(
            "UPDATE tasks SET comments=? WHERE series_id=?",
            (json.dumps(comments), self.series_id)
        )

    # ------------------------------------------------------
    def get_comments(self):
        """Used by Save Changes in TaskDetailsDialog."""
        comments = []
        for i in range(self.comments_list.count()):
            item = self.comments_list.item(i)
            data = item.data(Qt.UserRole)
            full = data["full"]
            comments.append({
                "text": full.toHtml(),
                "timestamp": QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
            })
        return json.dumps(comments)

    # ------------------------------------------------------
    def filter_comments(self):
        search = self.search_bar.text().lower()
        for i in range(self.comments_list.count()):
            item = self.comments_list.item(i)
            data = item.data(Qt.UserRole)
            full = data["full"]
            item.setHidden(search not in full.toPlainText().lower())

    # ------------------------------------------------------
    def show_context_menu(self, position):
        item = self.comments_list.itemAt(position)
        if not item:
            return

        menu = QMenu()
        edit_action = QAction("Edit Comment", self)
        delete_action = QAction("Delete Comment", self)
        menu.addAction(edit_action)
        menu.addAction(delete_action)

        edit_action.triggered.connect(lambda: self.edit_comment(item))
        delete_action.triggered.connect(
            lambda: self.delete_comment_by_widget(self.comments_list.itemWidget(item))
        )

        menu.exec(self.comments_list.mapToGlobal(position))

    # ------------------------------------------------------
    def edit_comment(self, item):
        """Inline editor dialog for a single comment."""
        data = item.data(Qt.UserRole)
        full = data["full"]
        preview = data["preview"]

        # Current HTML
        current_html = full.toHtml()

        # Small dialog with QTextEdit
        dlg = QDialog(self)
        dlg.setWindowTitle("Edit Comment")
        dlg.resize(500, 300)

        vbox = QVBoxLayout(dlg)
        editor = QTextEdit()
        editor.setHtml(current_html)
        vbox.addWidget(editor)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        ok_btn = QPushButton("Save")
        cancel_btn = QPushButton("Cancel")
        btn_row.addWidget(ok_btn)
        btn_row.addWidget(cancel_btn)
        vbox.addLayout(btn_row)

        ok_btn.clicked.connect(dlg.accept)
        cancel_btn.clicked.connect(dlg.reject)

        if dlg.exec() == QDialog.Accepted:
            new_html = editor.toHtml()
            full.setHtml(new_html)
            preview.setText(self.get_preview_text(new_html))
            self.save_comments_series_wide()

    def _resize_comment_item(self, item, widget):
        """Ensures the QListWidgetItem height matches the custom widget (fixes cutoff)."""
        if not item or not widget:
            return

        # Make wordwrap compute correctly based on list viewport width
        viewport_w = self.comments_list.viewport().width()
        widget.setFixedWidth(min(420, max(320, viewport_w - 30)))

        widget.adjustSize()
        item.setSizeHint(widget.sizeHint())
        self.comments_list.doItemsLayout()



class TaskDetailsDialog(QDialog):
    def __init__(self, task_id, task, parent=None, dialog_index=0):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        # ADD THIS LINE to ensure normal window behavior
        self.setWindowFlags(Qt.Dialog | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)

        self.task_id = task_id
        self.task = task
        self.parent_window = parent
        self.series_id = get_series_id_from_task(task_id)  # Get series_id for shared steps

        # -------------------------------------------------------------------
        # WINDOW SETUP
        # -------------------------------------------------------------------
        self.setWindowTitle("Task Details")
        self.resize(800, 700)

        pastel = ["lightblue", "lightcoral", "lightyellow", "lightgreen", "lightpink"]

        # ✅ global cycling that persists across opens/closes
        if not hasattr(TaskDetailsDialog, "_next_pastel_index"):
            TaskDetailsDialog._next_pastel_index = 0

        bg = pastel[TaskDetailsDialog._next_pastel_index % len(pastel)]
        TaskDetailsDialog._next_pastel_index += 1


        if self.parent_window:
            parent_pos = self.parent_window.pos()
            offset = 40 * dialog_index  # 40px cascade per window
            self.move(parent_pos.x() + offset, parent_pos.y() + offset)


        # -------------------------------------------------------------------
        # STYLESHEET
        # -------------------------------------------------------------------
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {bg};
            }}
            QLabel {{
                color: black !important;
                font-family: 'Segoe UI';
                font-size: 15px;
                font-weight: bold;
            }}
            QLineEdit, QTextEdit, QComboBox, QDateEdit, QListWidget {{
                background: white !important;
                color: black !important;
                border: 1px solid #666;
                border-radius: 6px;
                padding: 4px;
                font-size: 15px;
            }}
            QPushButton {{
                background-color: #5A8FFF;
                color: white !important;
                font-size: 15px;
                font-weight: bold;
                padding: 7px 14px;
                border-radius: 6px;
            }}
            QPushButton:hover {{
                background-color: #3F6EDB;
            }}
        """)

        # -------------------------------------------------------------------
        # ROOT LAYOUT
        # -------------------------------------------------------------------
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)

        # ===================================================================
        # TOP SPLIT (LEFT FORM SCROLLABLE | RIGHT COMMENTS)
        # ===================================================================
        split_layout = QHBoxLayout()

        # ===============================================================
        # LEFT SCROLL AREA
        # ===============================================================
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_container = QWidget()
        scroll_layout = QFormLayout(scroll_container)
        scroll_layout.setSpacing(10)

        scroll.setWidget(scroll_container)

        # Make the left panel consistent and readable
        scroll_container.setStyleSheet("""
            QWidget {
                background-color: #1E1E1E;   /* smooth dark */
                color: #FFFFFF;              /* readable labels */
                font-size: 14px;
            }
            QLabel {
                background-color: transparent;
                color: #FFFFFF;
                font-weight: 500;
            }
            QLineEdit, QDateEdit, QComboBox, QListWidget {
                background-color: #2C2C2C;
                color: white;
                border: 1px solid #555;
                border-radius: 6px;
                padding: 4px;
            }
            QScrollArea {
                background-color: #1E1E1E;
                border: none;
            }
        """)


        # --------------------------
        # Task Name
        self.task_name_edit = QLineEdit(self.task[3] or "")
        self.task_name_edit.setCursorPosition(0)
        scroll_layout.addRow("Task Name:", self.task_name_edit)

        # Type
        scroll_layout.addRow("Type:", QLabel(self.task[4] or ""))

        # Frequency
        scroll_layout.addRow("Frequency:", QLabel(self.task[5] or ""))

        # Tech POC
        self.tech_poc_edit = QLineEdit(self.task[6] or "")
        scroll_layout.addRow("Tech POC:", self.tech_poc_edit)

        # PPM POC
        self.ppm_poc_edit = QLineEdit(self.task[9] or "")
        scroll_layout.addRow("PPM POC:", self.ppm_poc_edit)

        # Due Date
        self.due_date_edit = QDateEdit()
        self.due_date_edit.setCalendarPopup(True)
        if self.task[10]:
            self.due_date_edit.setDate(QDate.fromString(self.task[10], "yyyy-MM-dd"))
        scroll_layout.addRow("Due Date:", self.due_date_edit)

        # Status
        self.status_dropdown = QComboBox()
        self.status_dropdown.addItems(["Pending", "In Progress", "Completed"])
        if self.task[11]:
            self.status_dropdown.setCurrentText(self.task[11])
        scroll_layout.addRow("Status:", self.status_dropdown)

        # Start Work Date
        self.start_work_date_edit = QDateEdit()
        self.start_work_date_edit.setCalendarPopup(True)
        if self.task[13]:
            self.start_work_date_edit.setDate(QDate.fromString(self.task[13], "yyyy-MM-dd"))
        scroll_layout.addRow("Start Work Date:", self.start_work_date_edit)

        # --------------------------
        # Folder Link (FIXED)
        # --------------------------
        folder_path = self.task[26] if len(self.task) > 26 else None
        if folder_path and isinstance(folder_path, str) and folder_path.strip() != "":
            cleaned = folder_path.strip('"')
            link_label = QLabel(f"<a href='file:///{cleaned}'>{cleaned}</a>")
            link_label.setOpenExternalLinks(True)
            link_label.setWordWrap(True)
            scroll_layout.addRow("Folder Link:", link_label)

        # --------------------------
        # Steps Section - MODIFIED FOR SHARED STEPS WITH WHITE BACKGROUND
        # --------------------------
        scroll_layout.addRow(QLabel("Steps:"))

        # Load shared step definitions for the series
        self.shared_steps = self.load_shared_steps()

        # Load individual completion status for this task instance
        self.individual_completions = self.load_individual_completions()

        self.steps_list = QListWidget()
        self.steps_list.setMinimumHeight(180)

        # OVERRIDE DARK THEME - Force white background for better readability
        self.steps_list.setStyleSheet("""
            QListWidget {
                background-color: white;
                color: black;
                border: 2px solid #CCCCCC;
                border-radius: 8px;
                padding: 8px;
                font-size: 14px;
            }
            QListWidget::item {
                background-color: white;
                color: black;
                padding: 8px 12px;
                margin: 2px;
                border-radius: 4px;
                border: 1px solid #EEEEEE;
            }
            QListWidget::item:hover {
                background-color: #F5F5F5;
                border: 1px solid #DDDDDD;
            }
            QListWidget::item:selected {
                background-color: #E3F2FD;
                color: black;
                border: 1px solid #2196F3;
            }
            QListWidget::item:checked {
                background-color: #E8F5E8;
                color: #2E7D32;
                text-decoration: line-through;
                border: 1px solid #C8E6C9;
            }
            QListWidget::item:checked:hover {
                background-color: #DCEDC8;
                border: 1px solid #AED581;
            }
        """)

        # Display steps with individual completion status
        for step in self.shared_steps:
            item = QListWidgetItem(step["name"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            
            # Use individual completion status, default to False if not found
            completed = self.individual_completions.get(step["name"], False)
            item.setCheckState(Qt.Checked if completed else Qt.Unchecked)
            
            self.steps_list.addItem(item)

        scroll_layout.addRow(self.steps_list)

        # Add/remove buttons with matching styling
        step_buttons = QHBoxLayout()
        b1 = QPushButton("Add Step")
        b1.clicked.connect(self.add_step)
        b2 = QPushButton("Remove Step")
        b2.clicked.connect(self.remove_step)

        # Style buttons to match the white theme
        button_style = """
            QPushButton {
                background-color: #2196F3;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1976D2;
            }
            QPushButton:pressed {
                background-color: #0D47A1;
            }
        """

        b1.setStyleSheet(button_style)
        b2.setStyleSheet(button_style)

        step_buttons.addWidget(b1)
        step_buttons.addWidget(b2)
        scroll_layout.addRow(step_buttons)

        # Add scroll area
        split_layout.addWidget(scroll, 4)

        # ===============================================================
        # RIGHT SIDE COMMENTS
        # ===============================================================
        right_box = QVBoxLayout()
        right_box.addWidget(QLabel("Comments / Notes:"))

        self.comments_widget = CommentsWidget(self.task_id)
        right_box.addWidget(self.comments_widget)

        # Add Comment button (external, calls widget)
        self.add_comment_button = QPushButton("Add Comment")
        self.add_comment_button.clicked.connect(self.comments_widget.add_external_comment)
        right_box.addWidget(self.add_comment_button)

        split_layout.addLayout(right_box, 4)
        main_layout.addLayout(split_layout)

        # ===============================================================
        # BOTTOM BAR (Save Only)
        # ===============================================================
        bottom = QHBoxLayout()
        bottom.addStretch()

        save_btn = QPushButton("Save Changes")
        save_btn.clicked.connect(self.save_task_changes)
        bottom.addWidget(save_btn)

        main_layout.addLayout(bottom)

    def load_shared_steps(self):
        """Load shared step definitions for the entire series"""
        try:
            # Get steps from any task in the series (they should be the same)
            result = execute_query(
                "SELECT steps FROM tasks WHERE series_id=? LIMIT 1", 
                (self.series_id,)
            )
            if result and result[0][0]:
                steps_json = result[0][0]
                steps_data = json.loads(steps_json) if steps_json else []
                # Ensure we return list of step objects with names
                return [step if isinstance(step, dict) else {"name": step, "completed": False} for step in steps_data]
            return []
        except Exception as e:
            logging.error(f"Error loading shared steps: {e}")
            return []

    def load_individual_completions(self):
        """Load individual completion status for this specific task instance"""
        try:
            steps_json = self.task[8]  # steps column
            if steps_json:
                steps = json.loads(steps_json)
                # Convert to dict: step_name -> completion_status
                completions = {}
                for step in steps:
                    if isinstance(step, dict):
                        completions[step["name"]] = step.get("completed", False)
                    else:
                        completions[step] = False
                return completions
        except Exception as e:
            logging.error(f"Error loading individual completions: {e}")
        return {}

    # ----------------------------------------------------
    # Step Handling - MODIFIED FOR SHARED STEPS
    # ----------------------------------------------------
    def add_step(self):
        text, ok = QInputDialog.getText(self, "Add Step", "Enter step:")
        if ok and text.strip():
            step_name = text.strip()
            
            # Check if step already exists
            existing_step_names = [step["name"] if isinstance(step, dict) else step for step in self.shared_steps]
            if step_name in existing_step_names:
                show_popup("This step already exists!")
                return
            
            # Add to shared steps (all instances)
            new_step = {"name": step_name}
            self.shared_steps.append(new_step)
            self.save_shared_steps_to_all_instances()
            
            # Add to UI with unchecked by default
            item = QListWidgetItem(step_name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            self.steps_list.addItem(item)
            
            show_popup(f"Step '{step_name}' added to all task instances!")

    def remove_step(self):
        idx = self.steps_list.currentRow()
        if idx >= 0:
            step_name = self.steps_list.item(idx).text()
            
            reply = QMessageBox.question(
                self, 
                "Remove Step", 
                f"Remove '{step_name}' from ALL task instances?",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                # Remove from shared steps
                self.shared_steps = [
                    step for step in self.shared_steps 
                    if (step["name"] if isinstance(step, dict) else step) != step_name
                ]
                self.save_shared_steps_to_all_instances()
                
                # Remove from UI
                self.steps_list.takeItem(idx)
                
                show_popup(f"Step '{step_name}' removed from all task instances!")

    def save_shared_steps_to_all_instances(self):
        """Save shared step definitions to all tasks in the series - OPTIMIZED"""
        try:
            # 1. Get all tasks in the series ONCE
            series_tasks = execute_query(
                "SELECT task_id, steps FROM tasks WHERE series_id=?", 
                (self.series_id,)
            )
            
            if not series_tasks:
                return
                
            # 2. Prepare ALL updates in memory first
            updates = []
            for task_id, current_steps_json in series_tasks:
                # Get current individual completions for this task
                individual_completions = {}
                if current_steps_json:
                    try:
                        current_steps = json.loads(current_steps_json)
                        for step in current_steps:
                            if isinstance(step, dict):
                                individual_completions[step["name"]] = step.get("completed", False)
                    except:
                        pass
                
                # Merge shared steps with individual completions
                merged_steps = []
                for shared_step in self.shared_steps:
                    step_name = shared_step["name"] if isinstance(shared_step, dict) else shared_step
                    completed = individual_completions.get(step_name, False)
                    merged_steps.append({
                        "name": step_name,
                        "completed": completed
                    })
                
                # Add to batch updates
                updates.append((json.dumps(merged_steps), task_id))
            
            # 3. ⚡ EXECUTE ALL UPDATES IN SINGLE TRANSACTION
            if updates:
                # Use executemany for batch update
                execute_many(
                    "UPDATE tasks SET steps=? WHERE task_id=?",
                    updates
                )
                    
        except Exception as e:
            logging.error(f"Error saving shared steps to all instances: {e}")
            show_popup(f"Error updating all task instances: {e}")

    def save_task_changes(self):
        try:
            new_name = self.task_name_edit.text().strip()
            new_status = self.status_dropdown.currentText()
            new_tech = self.tech_poc_edit.text().strip()
            new_ppm = self.ppm_poc_edit.text().strip()
            new_start = self.start_work_date_edit.date().toString("yyyy-MM-dd")
            new_due = self.due_date_edit.date().toString("yyyy-MM-dd")

            # Build steps with current completion status from UI
            steps = []
            for i in range(self.steps_list.count()):
                it = self.steps_list.item(i)
                steps.append({
                    "name": it.text(),
                    "completed": (it.checkState() == Qt.Checked)
                })

            comments_json = self.comments_widget.get_comments()

            completed_date = (
                QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
                if new_status == "Completed"
                else None
            )

            # Update only this specific task instance
            execute_query("""
                UPDATE tasks SET
                    task_name=?, tech_poc=?, ppm_poc=?, start_work_date=?,
                    due_date=?, steps=?, comments=?, status=?, completed_date=?,
                    last_modified=DATETIME('now')
                WHERE task_id=?;
            """, (
                new_name, new_tech, new_ppm, new_start,
                new_due, json.dumps(steps), comments_json,
                new_status, completed_date, self.task_id
            ))

            # ⭐ NEW GLOBAL REFRESH
            if self.parent_window:
                self.parent_window.global_refresh_signal.emit()

            show_popup("Task updated successfully!")

        except Exception as e:
            logging.error(f"Error saving task: {e}")
            show_popup(f"Error: {e}")

# ------------------------------------------------
# SLEEK DAY CELL (unchanged appearance, smaller cell width for main window fit)
# ------------------------------------------------
class SleekDayCellWidget(QWidget):
    MAX_VISIBLE_TASKS = 5

    def __init__(self, date: QDate, calendar_parent):
        super().__init__()
        self.date = date
        self.calendar_parent = calendar_parent

        self.all_tasks = []
        self.is_today = (date == QDate.currentDate())
        self.is_current_month = (
            date.month() == calendar_parent.current_month.month()
            and date.year() == calendar_parent.current_month.year()
        )
        self.is_weekend = date.dayOfWeek() in (6, 7)
        self.is_selected = False

        # Ambiance palette
        self.text_primary = "#E0E0E0"
        self.text_muted = "#7A7A7A"
        self.accent_blue = "#88C0D0"
        self.accent_green = "#4EC9B0"
        self.accent_orange = "#D08770"
        self.accent_red = "#F44747"
        self.border_soft = "rgba(255,255,255,0.06)"

        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self.setMinimumSize(150, 130)   # << SMALLER WIDTH FOR MAIN WINDOW

        self.shadow_effect = QGraphicsDropShadowEffect(self)
        self.shadow_effect.setBlurRadius(20)
        self.shadow_effect.setXOffset(0)
        self.shadow_effect.setYOffset(4)
        self.shadow_effect.setColor(QColor(0, 0, 0, 160))
        self.setGraphicsEffect(self.shadow_effect)

        self._build_ui()
        self.apply_styling()

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(3)

        header_widget = QWidget(self)
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(2, 0, 2, 0)
        header_layout.setSpacing(2)

        self.day_label = QLabel(str(self.date.day()), header_widget)
        self.day_label.setAlignment(Qt.AlignCenter)
        self.day_label.setFixedSize(26, 26)

        self.task_badge = QLabel("0", header_widget)
        self.task_badge.setAlignment(Qt.AlignCenter)
        self.task_badge.setFixedHeight(18)
        self.task_badge.setMinimumWidth(20)
        self.task_badge.setVisible(False)

        header_layout.addWidget(self.day_label)
        header_layout.addStretch()
        header_layout.addWidget(self.task_badge)

        self.tasks_container = QWidget(self)
        self.tasks_layout = QVBoxLayout(self.tasks_container)
        self.tasks_layout.setContentsMargins(2, 1, 2, 1)
        self.tasks_layout.setSpacing(2)
        self.tasks_layout.addStretch()

        main_layout.addWidget(header_widget)
        main_layout.addWidget(self.tasks_container)

    def apply_styling(self):
        # Get theme colors - ADD THIS
        theme = {}
        if (self.calendar_parent and 
            hasattr(self.calendar_parent, 'main_window') and 
            self.calendar_parent.main_window):
            theme = self.calendar_parent.main_window.get_theme_colors()
        
        # Use theme colors if available, otherwise use your original colors
        text_primary = theme.get("text_color", "#E0E0E0")
        accent_blue = theme.get("accent", "#88C0D0")
        accent_green = theme.get("accent_green", "#4EC9B0")
        accent_orange = theme.get("accent_orange", "#D08770")
        accent_red = theme.get("accent_red", "#F44747")
        border_soft = theme.get("border_color", "rgba(255,255,255,0.06)")

        # KEEP ALL YOUR EXISTING LOGIC, just use the theme variables
        background = "rgba(35,35,35,0.9)"
        border_color = border_soft  # Use theme border color
        border_width = 1
        hover_bg = "rgba(45,45,45,0.95)"

        if not self.is_current_month:
            background = "rgba(25,25,25,0.35)"
            border_color = "rgba(140,140,140,0.20)"

        if self.is_today:
            background = f"qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {accent_blue}20, stop:1 {accent_blue}10)"
            border_color = f"{accent_blue}80"

        if self.is_selected:
            background = f"qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {accent_blue}40, stop:1 {accent_blue}30)"
            border_color = f"{accent_blue}95"
            border_width = 2
            self.shadow_effect.setBlurRadius(26)
        else:
            self.shadow_effect.setBlurRadius(20)

        self.setStyleSheet(f"""
            QWidget {{
                background: {background};
                border-radius: 10px;
                border: {border_width}px solid {border_color};
            }}
            QWidget:hover {{
                background: {hover_bg};
            }}
        """)

        self.day_label.setStyleSheet(f"""
            QLabel {{
                color: {text_primary};
                background: rgba(100,100,100,0.20);
                border-radius: 6px;
                border: 1px solid rgba(140,140,140,0.35);
                font-size: 12px;
                font-weight: 600;
            }}
        """)

        # Keep your original task_badge style - it's fine
        self.task_badge.setStyleSheet("""
            QLabel {
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #DB4F4F, stop:1 #F07E3B);
                color: white;
                border-radius: 6px;
                font-size: 9px;
                font-weight: bold;
                padding: 1px 4px;
            }
        """)

    def set_selected(self, selected: bool):
        if self.is_selected != selected:
            self.is_selected = selected
            self.apply_styling()

    def add_task(self, task_data: dict):
        self.all_tasks.append(task_data)
        self._refresh_visible_tasks()

    def _refresh_visible_tasks(self):
        for i in reversed(range(self.tasks_layout.count() - 1)):
            w = self.tasks_layout.itemAt(i).widget()
            if w:
                w.deleteLater()

        total = len(self.all_tasks)
        visible = self.all_tasks[:self.MAX_VISIBLE_TASKS]

        for t in visible:
            self._add_task_widget(t)

        if total > self.MAX_VISIBLE_TASKS:
            more_btn = QPushButton(f"+ {total - self.MAX_VISIBLE_TASKS} more")
            more_btn.setFixedHeight(20)
            more_btn.setCursor(Qt.PointingHandCursor)
            more_btn.clicked.connect(self._show_full_task_list)
            more_btn.setStyleSheet("""
                QPushButton {
                    background: rgba(120,120,120,0.28);
                    color: #D0D0D0;
                    border-radius: 6px;
                    border: 1px solid rgba(180,180,180,0.35);
                    font-size: 9px;
                }
            """)
            self.tasks_layout.insertWidget(self.tasks_layout.count() - 1, more_btn)

        self.task_badge.setVisible(total > 0)
        self.task_badge.setText(str(total))

    def _add_task_widget(self, t):
        # Get theme colors - ADD THIS
        theme = {}
        if (self.calendar_parent and 
            hasattr(self.calendar_parent, 'main_window') and 
            self.calendar_parent.main_window):
            theme = self.calendar_parent.main_window.get_theme_colors()
        
        text_primary = theme.get("text_color", "#E0E0E0")
        accent_blue = theme.get("accent", "#88C0D0")
        accent_green = theme.get("accent_green", "#4EC9B0")
        accent_orange = theme.get("accent_orange", "#D08770")
        accent_red = theme.get("accent_red", "#F44747")

        row = QWidget()
        row.setFixedHeight(20)
        row.setCursor(Qt.PointingHandCursor)

        h = QHBoxLayout(row)
        h.setContentsMargins(4, 1, 4, 1)
        h.setSpacing(4)

        indicator = QWidget()
        indicator.setFixedSize(7, 7)

        status_color = {
            "Completed": accent_green,
            "In Progress": accent_orange, 
            "Past Due": accent_red,
            "Pending": accent_blue,
        }.get(t.get("status"), accent_blue)

        indicator.setStyleSheet(f"""
            QWidget {{
                background: {status_color};
                border-radius: 4px;
                border: 1px solid rgba(255,255,255,0.25);
            }}
        """)

        name = t["name"]
        is_completed = t.get("is_completed", False)
        decoration = "line-through" if is_completed else "none"
        color = "#A3BE8C" if is_completed else text_primary  # Use theme text color

        label = QLabel(name[:20] + ("…" if len(name) > 20 else ""))
        label.setToolTip(name)
        label.setStyleSheet(f"""
            QLabel {{
                color: {color};
                font-size: 9px;
                text-decoration: {decoration};
            }}
        """)

        h.addWidget(indicator)
        h.addWidget(label, 1)

        tid = t.get("task_id")
        def click(event):
            if event.button() == Qt.LeftButton:
                self.calendar_parent.open_task_dialog(tid)
        row.mousePressEvent = click

        self.tasks_layout.insertWidget(self.tasks_layout.count() - 1, row)

    def _show_full_task_list(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(self.date.toString("MMMM d"))
        dlg.resize(350, 240)
        v = QVBoxLayout(dlg)

        for t in self.all_tasks:
            btn = QPushButton(t["name"])
            btn.setCursor(Qt.PointingHandCursor)
            tid = t["task_id"]
            btn.clicked.connect(lambda _, x=tid: (dlg.close(), self.calendar_parent.open_task_dialog(x)))
            v.addWidget(btn)

        dlg.exec()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.calendar_parent.on_day_clicked(self.date)
        super().mousePressEvent(e)
# ------------------------------------------------
# MODERN CALENDAR WIDGET — EMBEDDED VERSION (QWidget)
# ------------------------------------------------
class ModernCalendarWidget(QWidget):
    def __init__(self, user_id, parent=None):
        super().__init__(parent)
        self.user_id = user_id
        self.main_window = parent
        self.setFocusPolicy(Qt.StrongFocus) 

        self.current_month = QDate.currentDate()
        self.selected_date = QDate.currentDate()
        self.day_cells = {}

        self._setup_window()
        self._setup_ui()
        self.load_tasks()
        self.build_calendar()
        self.refresh_calendar_colors()   # <<<<<< MOVE THIS TO LAST

    def _setup_window(self):
        self.setStyleSheet("""
            QWidget {
                background: #1A1A1A;
                color: #E0E0E0;
                font-family: 'Segoe UI';
            }
        """)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # HEADER
        header = QWidget(self)
        h = QHBoxLayout(header)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)

        prev = QPushButton("‹")
        next = QPushButton("›")
        prev.setFixedSize(40, 34)
        next.setFixedSize(40, 34)
        prev.clicked.connect(self.prev_month)
        next.clicked.connect(self.next_month)

        # 🟢 REMOVE: prev.setStyleSheet(self._nav_btn_style())
        # 🟢 REMOVE: next.setStyleSheet(self._nav_btn_style())

        self.month_label = QLabel(self.current_month.toString("MMMM yyyy"))
        self.month_label.setAlignment(Qt.AlignCenter)
        # 🟢 REMOVE: self.month_label.setStyleSheet("font-size: 22px; font-weight: 300;")

        today = QPushButton("Today")
        today.setFixedHeight(30)
        today.clicked.connect(self.go_to_today)
        # 🟢 REMOVE: today.setStyleSheet("""...""")

        h.addWidget(prev)
        h.addWidget(self.month_label, 1)
        h.addWidget(next)
        h.addWidget(today)

        layout.addWidget(header)

        # DAY NAME ROW
        day_names = QWidget(self)
        dn = QHBoxLayout(day_names)
        dn.setContentsMargins(0, 0, 0, 0)
        dn.setSpacing(4)

        for d in ["SUN","MON","TUE","WED","THU","FRI","SAT"]:
            lbl = QLabel(d)
            lbl.setAlignment(Qt.AlignCenter)
            # 🟢 REMOVE: lbl.setStyleSheet("""...""")
            dn.addWidget(lbl)

        layout.addWidget(day_names)

        # SCROLL AREA
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        # 🟢 REMOVE: scroll.setStyleSheet("""QScrollArea { background: transparent; }""")

        self.container = QWidget()
        self.grid = QGridLayout(self.container)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setSpacing(6)

        scroll.setWidget(self.container)
        layout.addWidget(scroll, 1)

    def _nav_btn_style(self):
        return """
            QPushButton {
                background: rgba(80,80,80,0.30);
                color: #DDDDDD;
                border-radius: 8px;
                border: 1px solid rgba(140,140,140,0.40);
                font-size: 16px;
            }
            QPushButton:hover {
                background: rgba(120,120,120,0.35);
            }
        """

    def refresh_calendar_colors(self):
        """Apply main window theme to ALL calendar elements"""
        if not self.main_window:
            return

        theme = self.main_window.get_theme_colors()
        
        bg = theme.get("background", "#1A1A1A")
        text = theme.get("text_color", "#E0E0E0")
        border = theme.get("border_color", "#4C566A")
        header_bg = theme.get("header_background", "#4C566A")
        accent = theme.get("accent", "#5E81AC")

        # Apply theme to ALL calendar elements
        self.setStyleSheet(f"""
            ModernCalendarWidget {{
                background-color: {bg};
                color: {text};
                font-family: 'Segoe UI';
                border-radius: 12px;
            }}
            QPushButton {{
                background-color: {header_bg};
                color: {text};
                border: 1px solid {border};
                border-radius: 8px;
                font-size: 16px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {accent};
            }}
            QLabel {{
                color: {text};
                background: transparent;
            }}
            /* Month label */
            QLabel[objectName="month_header"] {{
                font-size: 22px;
                font-weight: 300;
            }}
            /* Day headers */
            QLabel[objectName="day_header"] {{
                background: {header_bg};
                color: {text};
                padding: 4px 0;
                border-radius: 6px;
                font-size: 11px;
            }}
            QScrollArea {{
                background: transparent;
                border: none;
            }}
        """)

        # Set object names for specific styling
        self.month_label.setObjectName("month_header")
        
        # Set object names for day headers
        for header in self.findChildren(QLabel):
            if header.text() in ["SUN","MON","TUE","WED","THU","FRI","SAT"]:
                header.setObjectName("day_header")
        
        # Refresh day cells
        for date, cell in self.day_cells.items():
            if hasattr(cell, 'apply_styling'):
                cell.apply_styling()

    # -------- DATA --------
    def load_tasks(self):
        self.tasks_by_date = {}

        rows = execute_query("""
            SELECT task_id, task_name, due_date, status, completed_date, priority
            FROM tasks
            WHERE due_date IS NOT NULL AND user_id = ?
        """, (self.user_id,))

        for tid, name, due, status, completed, priority in rows:
            d = QDate.fromString(due, "yyyy-MM-dd")
            if not d.isValid(): continue

            t = {
                "task_id": tid,
                "name": name,
                "status": status,
                "completed_date": completed,
                "priority": priority,
                "is_completed": status == "Completed",
            }
            self.tasks_by_date.setdefault(d, []).append(t)

    # -------- BUILD CALENDAR --------
    def build_calendar(self):
        while self.grid.count():
            i = self.grid.takeAt(0)
            w = i.widget()
            if w: w.deleteLater()

        self.day_cells.clear()
        self.month_label.setText(self.current_month.toString("MMMM yyyy"))

        first = QDate(self.current_month.year(), self.current_month.month(), 1)
        days = first.daysInMonth()
        start_col = first.dayOfWeek() % 7  # Sunday=0

        row = 0
        col = start_col

        for d in range(1, days + 1):
            date = QDate(self.current_month.year(), self.current_month.month(), d)
            cell = SleekDayCellWidget(date, self)

            for t in self.tasks_by_date.get(date, []):
                cell.add_task(t)

            self.grid.addWidget(cell, row, col)
            self.day_cells[date] = cell

            col += 1
            if col > 6:
                col = 0
                row += 1

        self._sync_selection()

    def _sync_selection(self):
        for date, cell in self.day_cells.items():
            cell.set_selected(date == self.selected_date)

    # -------- INTERACTION --------
    def on_day_clicked(self, date):
        self.selected_date = date
        self._sync_selection()

    def open_task_dialog(self, tid):
        rows = execute_query("SELECT * FROM tasks WHERE task_id = ?", (tid,))
        if rows:
            dlg = TaskDetailsDialog(tid, rows[0], self.main_window, 0)
            dlg.show()

    # -------- MONTH NAV --------
    def prev_month(self):
        self.current_month = self.current_month.addMonths(-1)
        self.build_calendar()

    def next_month(self):
        self.current_month = self.current_month.addMonths(1)
        self.build_calendar()

    def go_to_today(self):
        today = QDate.currentDate()
        self.current_month = today
        self.selected_date = today
        self.build_calendar()



class AssistantButton(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.setup_ui()
        self.setup_timers()
        self.load_usage_data()

    def setup_ui(self):
        # Floating Button
        self.button = QPushButton(":)", self)
        self.button.setFixedSize(50, 50)
        self.button.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                border-radius: 25px;
                font-size: 20px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        self.button.clicked.connect(self.toggle_chatbot)

        # Chatbot UI (initially hidden)
        self.chatbot_dialog = QDialog(self.parent)
        self.chatbot_dialog.setWindowTitle("Assistant")
        self.chatbot_dialog.setFixedSize(300, 400)
        self.chatbot_dialog.setStyleSheet("background-color: #2E3440; color: white;")

        layout = QVBoxLayout(self.chatbot_dialog)
        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        self.chat_display.setStyleSheet("background-color: #3B4252; color: white;")
        layout.addWidget(self.chat_display)

        self.user_input = QTextEdit()
        self.user_input.setMaximumHeight(50)
        self.user_input.setPlaceholderText("Type your question here...")
        self.user_input.setStyleSheet("background-color: #4C566A; color: white;")
        layout.addWidget(self.user_input)

        send_button = QPushButton("Send")
        send_button.clicked.connect(self.handle_user_input)
        layout.addWidget(send_button)

        # Position the button in the bottom right corner
        self.update_button_position()

    def setup_timers(self):
        # Timer for hourly reminders
        self.hourly_timer = QTimer(self)
        self.hourly_timer.timeout.connect(self.show_hourly_reminder)
        self.hourly_timer.start(10800000)  # 1 hour

        # Timer for daily greeting
        self.daily_timer = QTimer(self)
        self.daily_timer.timeout.connect(self.show_daily_greeting)
        self.daily_timer.start(86400000)  # 24 hours

    def load_usage_data(self):
        if hasattr(self.parent, "settings"):
            # Use QSettings methods instead of dictionary-style access
            self.usage_days = int(self.parent.settings.value("usage_days", 0))  # Default to 0 if not found
            last_used_date = self.parent.settings.value("last_used_date", "")   # Default to empty string if not found
            today = QDate.currentDate().toString("yyyy-MM-dd")

            if last_used_date != today:
                self.usage_days += 1
                self.parent.settings.setValue("usage_days", self.usage_days)  # Use setValue to store data
                self.parent.settings.setValue("last_used_date", today)

    def update_button_position(self):
        """Reposition the button in the bottom-right corner of the parent window."""
        if self.parent:
            parent_rect = self.parent.geometry()
            self.move(parent_rect.width() - 70, parent_rect.height() - 70)

    def toggle_chatbot(self):
        if self.chatbot_dialog.isVisible():
            self.chatbot_dialog.hide()
        else:
            self.chatbot_dialog.show()
            self.chat_display.append("Assistant: How may I help you?")
            self.check_notifications()

    def handle_user_input(self):
        user_text = self.user_input.toPlainText().strip()
        if user_text:
            self.chat_display.append(f"You: {user_text}")
            self.user_input.clear()
            self.process_user_query(user_text)

    def process_user_query(self, query):
        """Process user queries and provide appropriate responses."""
        query = query.lower()

        # Check for "tasks due this week"
        if "tasks due this week" in query:
            tasks = self.fetch_tasks_due_this_week()
            self.chat_display.append(f"Assistant: Tasks due this week:\n{tasks}")
            return

        # Check for "tasks due this month"
        if "tasks due this month" in query:
            tasks = self.fetch_tasks_due_this_month()
            self.chat_display.append(f"Assistant: Tasks due this month:\n{tasks}")
            return

        # Check for "tasks due next month"
        if "tasks due next month" in query:
            tasks = self.fetch_tasks_due_next_month()
            self.chat_display.append(f"Assistant: Tasks due next month:\n{tasks}")
            return

        # Check for "tasks due in [month]"
        month_match = re.search(r"tasks due in (\w+)", query)
        if month_match:
            month_name = month_match.group(1)
            tasks = self.fetch_tasks_due_in_month(month_name)
            self.chat_display.append(f"Assistant: Tasks due in {month_name.capitalize()}:\n{tasks}")
            return

        # Check for "tasks due on [date]"
        date_match = re.search(r"tasks due on (\d{4}-\d{2}-\d{2})", query)
        if date_match:
            date = date_match.group(1)
            tasks = self.fetch_tasks_due_on_date(date)
            self.chat_display.append(f"Assistant: Tasks due on {date}:\n{tasks}")
            return

        # Check for "reminders about [keyword]"
        if "reminders about" in query:
            keyword = query.replace("reminders about", "").strip()
            reminders = self.fetch_long_term_reminders(keyword)
            self.chat_display.append(f"Assistant: Reminders about '{keyword}':\n{reminders}")
            return

        # Check for "comments for [task name]"
        if "comments for" in query:
            task_name = query.replace("comments for", "").strip()
            comments = self.fetch_task_comments(task_name)
            self.chat_display.append(f"Assistant: Comments for '{task_name}':\n{comments}")
            return

        # Default response for unrecognized queries
        self.chat_display.append("Assistant: I'm sorry, I don't understand that query.")

    def fetch_tasks_due_next_month(self):
        """Fetch tasks due next month."""
        today = QDate.currentDate()
        start_of_next_month = today.addMonths(1).toString("yyyy-MM-01")
        end_of_next_month = today.addMonths(2).toString("yyyy-MM-01")
        tasks = execute_query("""
            SELECT task_name, due_date, status 
            FROM tasks 
            WHERE due_date BETWEEN ? AND ?
            ORDER BY due_date
        """, (start_of_next_month, end_of_next_month))
        return "\n".join([f"• {task[0]} (Due: {task[1]}, Status: {task[2]})" for task in tasks])
    
    def fetch_tasks_due_in_month(self, month_name):
        """Fetch tasks due in a specific month."""
        month_map = {
            "january": 1, "february": 2, "march": 3, "april": 4,
            "may": 5, "june": 6, "july": 7, "august": 8,
            "september": 9, "october": 10, "november": 11, "december": 12
        }
        month_number = month_map.get(month_name.lower())
        if not month_number:
            return "Invalid month name."

        today = QDate.currentDate()
        year = today.year() if today.month() <= month_number else today.year() + 1
        start_of_month = QDate(year, month_number, 1).toString("yyyy-MM-dd")
        end_of_month = QDate(year, month_number, QDate(year, month_number, 1).daysInMonth()).toString("yyyy-MM-dd")

        tasks = execute_query("""
            SELECT task_name, due_date, status 
            FROM tasks 
            WHERE due_date BETWEEN ? AND ?
            ORDER BY due_date
        """, (start_of_month, end_of_month))
        return "\n".join([f"• {task[0]} (Due: {task[1]}, Status: {task[2]})" for task in tasks])

    def fetch_tasks_due_this_week(self):
        """Fetch tasks due this week."""
        start_of_week = QDate.currentDate().toString("yyyy-MM-dd")
        end_of_week = QDate.currentDate().addDays(6).toString("yyyy-MM-dd")
        tasks = execute_query("""
            SELECT task_name, due_date, status 
            FROM tasks 
            WHERE due_date BETWEEN ? AND ?
            ORDER BY due_date
        """, (start_of_week, end_of_week))
        return "\n".join([f"• {task[0]} (Due: {task[1]}, Status: {task[2]})" for task in tasks])

    def fetch_tasks_due_this_month(self):
        """Fetch tasks due this month."""
        start_of_month = QDate.currentDate().toString("yyyy-MM-01")
        end_of_month = QDate.currentDate().addMonths(1).toString("yyyy-MM-01")
        tasks = execute_query("""
            SELECT task_name, due_date, status 
            FROM tasks 
            WHERE due_date BETWEEN ? AND ?
            ORDER BY due_date
        """, (start_of_month, end_of_month))
        return "\n".join([f"• {task[0]} (Due: {task[1]}, Status: {task[2]})" for task in tasks])

    def fetch_tasks_due_on_date(self, date):
        """Fetch tasks due on a specific date."""
        tasks = execute_query("""
            SELECT task_name, due_date, status 
            FROM tasks 
            WHERE due_date = ?
            ORDER BY due_date
        """, (date,))
        return "\n".join([f"• {task[0]} (Due: {task[1]}, Status: {task[2]})" for task in tasks])

    def fetch_long_term_reminders(self, keyword):
        """Fetch long-term reminders by keyword."""
        reminders = execute_query("""
            SELECT title, content 
            FROM long_term_reminders 
            WHERE category LIKE ? OR tags LIKE ?
        """, (f"%{keyword}%", f"%{keyword}%"))
        return "\n".join([f"• {reminder[0]}: {reminder[1]}" for reminder in reminders])

    def fetch_task_comments(self, task_name):
        """Fetch comments for a specific task."""
        task = execute_query("SELECT comments FROM tasks WHERE task_name=?", (task_name,))
        if task:
            comments = json.loads(task[0][0]) if task[0][0] else []
            return "\n".join([f"• {c.get('text', 'No comment')}" for c in comments])
        return "No comments found."

    def show_daily_greeting(self):
        self.parent.add_notification_to_assistant("Assistant: Hello, it's a great day to have a great day!")
        self.button.setStyleSheet("QPushButton { background-color: #FFA500; }")  # Orange badge

    def show_hourly_reminder(self):
        reminders = [
            "Take a break, you've been staring at the screen too long!",
            "Drink an extra glass of water.",
            "Write down something you are grateful for."
        ]
        reminder = reminders[self.usage_days % len(reminders)]
        self.parent.add_notification_to_assistant(f"Assistant: {reminder}")
        self.button.setStyleSheet("QPushButton { background-color: #FFA500; }")  # Orange badge

    def check_notifications(self):
        # Clear badge when chatbot is opened
        self.button.setStyleSheet("QPushButton { background-color: #4CAF50; }")


class CollapsibleSection(QWidget):
    def __init__(self, title, background_color="#ffffff", parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(5, 5, 5, 5)
        self.layout.setSpacing(5)

        # Set background color
        self.setStyleSheet(f"background-color: {background_color}; border-radius: 5px; padding: 5px;")

        # Toggle Button
        self.toggle_button = QPushButton(title)
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(True)
        self.toggle_button.setStyleSheet("""
            QPushButton {
                text-align: left;
                font-weight: bold;
                font-size: 14px;
                padding: 5px;
                border: none;
            }
            QPushButton:hover {
                background-color: #f0f0f0;
            }
        """)
        self.toggle_button.clicked.connect(self.toggle)

        # Task List
        self.task_list = QListWidget()
        self.task_list.setStyleSheet("""
            QListWidget {
                border: 1px solid #ccc;
                border-radius: 5px;
                background-color: white;
                color: black;  /* Set the text color to black */
            }
            QListWidget::item {
                padding: 5px;
            }
            QListWidget::item:hover {
                background-color: #f0f0f0;
            }
        """)
        self.task_list.setVisible(True)

        # Add widgets to layout
        self.layout.addWidget(self.toggle_button)
        self.layout.addWidget(self.task_list)

    def toggle(self):
        """Toggle the visibility of the task list."""
        self.task_list.setVisible(self.toggle_button.isChecked())

    def filter_tasks(self, text):
        """Filter tasks in all sections based on the search bar input."""
        for section in self.sections.values():
            for index in range(section.task_list.count()):
                item = section.task_list.item(index)
                item.setHidden(text.lower() not in item.text().lower())

class KanbanListWidget(QListWidget):
    def __init__(self, column_name, parent=None):
        super().__init__(parent)
        self.column_name = column_name
        self.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)

    def dropEvent(self, event):
        super().dropEvent(event)
        self.update_task_positions()

    def update_task_positions(self):
        """Update the positions of tasks in the database."""
        for index in range(self.count()):
            item = self.item(index)
            task_details = item.data(Qt.UserRole)
            if task_details:
                task_id = task_details['task_id']
                execute_query("""
                    UPDATE tasks
                    SET position=?
                    WHERE task_id=?
                """, (index, task_id))
                logging.info(f"Updated task {task_id} position to {index} in column {self.column_name}")

    def update_task_positions(self):
        """Update the positions of tasks in the database."""
        for index in range(self.count()):
            item = self.item(index)
            task_details = item.data(Qt.UserRole)
            if task_details:
                task_id = task_details[0]
                execute_query("""
                    UPDATE kanban_board
                    SET column_name=?, position=?
                    WHERE task_id=?
                """, (self.column_name, index, task_id))
                logging.info(f"Updated task {task_id} in column {self.column_name} to position {index}")


class EditableListWidget(QListWidget):
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
            self.clearFocus()  # This will trigger the itemChanged signal
        else:
            super().keyPressEvent(event)

# ============================================================
# REMINDERS TAB — CLEAN, MODERN, LONG-TERM REMINDERS ONLY
# ============================================================
class RemindersTab(QWidget):
    def __init__(self, main_window):
        super().__init__(main_window)
        self.main = main_window
        self.user_id = main_window.user_id
        self.current_notebook = "All"
        self.current_category = "All"

        # Master layout
        self.layout = QHBoxLayout(self)  # Changed to horizontal for sidebar
        self.layout.setContentsMargins(10, 10, 10, 10)
        self.layout.setSpacing(10)

        # Build UI
        self.setup_notebook_ui()
        self.load_notebooks_data()

    def setup_notebook_ui(self):
        theme = self.main.get_theme_colors()

        # ============================================
        # LEFT SIDEBAR - NOTEBOOKS & CATEGORIES
        # ============================================
        sidebar = QWidget()
        sidebar.setFixedWidth(250)
        sidebar_layout = QVBoxLayout(sidebar)
        
        # Notebooks title
        notebooks_title = QLabel("Notebooks")
        notebooks_title.setStyleSheet(f"""
            font-size: 18px; 
            font-weight: bold; 
            color: {theme['text_color']};
            margin-bottom: 10px;
        """)
        sidebar_layout.addWidget(notebooks_title)

        # Notebooks list
        self.notebooks_list = QListWidget()
        self.notebooks_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {theme['card_background']};
                color: {theme['text_color']};
                border: 1px solid {theme['border_color']};
                border-radius: 8px;
                font-size: 14px;
            }}
            QListWidget::item {{
                padding: 10px;
                border-bottom: 1px solid {theme['border_color']};
            }}
            QListWidget::item:selected {{
                background-color: {theme['selected_background']};
                color: {theme['selected_text_color']};
            }}
        """)
        self.notebooks_list.currentItemChanged.connect(self.on_notebook_selected)
        sidebar_layout.addWidget(self.notebooks_list)

        # Categories title
        categories_title = QLabel("Categories")
        categories_title.setStyleSheet(f"""
            font-size: 18px; 
            font-weight: bold; 
            color: {theme['text_color']};
            margin-top: 20px;
            margin-bottom: 10px;
        """)
        sidebar_layout.addWidget(categories_title)

        # Categories list
        self.categories_list = QListWidget()
        self.categories_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {theme['card_background']};
                color: {theme['text_color']};
                border: 1px solid {theme['border_color']};
                border-radius: 8px;
                font-size: 14px;
            }}
            QListWidget::item {{
                padding: 8px;
                border-bottom: 1px solid {theme['border_color']};
            }}
            QListWidget::item:selected {{
                background-color: {theme['selected_background']};
                color: {theme['selected_text_color']};
            }}
        """)
        self.categories_list.currentItemChanged.connect(self.on_category_selected)
        sidebar_layout.addWidget(self.categories_list)

        sidebar_layout.addStretch()

        # Add sidebar to main layout
        self.layout.addWidget(sidebar)

        # ============================================
        # RIGHT PANEL - CONTENT AREA
        # ============================================
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)

        # Search and controls
        controls_layout = QHBoxLayout()
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search across all notebooks...")
        self.search_input.textChanged.connect(self.filter_content)
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {theme['input_background']};
                color: {theme['text_color']};
                border: 1px solid {theme['border_color']};
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 14px;
            }}
        """)
        controls_layout.addWidget(self.search_input)

        # New Notebook button
        self.new_notebook_btn = QPushButton("New Notebook")
        self.new_notebook_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['button_background']};
                color: {theme['button_text_color']};
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 14px;
                border: 1px solid {theme['border_color']};
            }}
            QPushButton:hover {{
                background-color: {theme['button_hover_background']};
            }}
        """)
        self.new_notebook_btn.clicked.connect(self.create_new_notebook)
        controls_layout.addWidget(self.new_notebook_btn)

        # New Entry button
        self.new_entry_btn = QPushButton("New Entry")
        self.new_entry_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme['accent']};
                color: {theme['selected_text_color']};
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 14px;
                border: none;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {theme['accent_hover']};
            }}
        """)
        self.new_entry_btn.clicked.connect(self.create_new_entry)
        controls_layout.addWidget(self.new_entry_btn)

        right_layout.addLayout(controls_layout)

        # Content area - Using a table for now, could be enhanced with custom widgets
        self.content_table = QTableWidget()
        self.content_table.setColumnCount(5)
        self.content_table.setHorizontalHeaderLabels(["Title", "Category", "Preview", "Tags", "Actions"])
        
        # Table styling
        self.content_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {theme['card_background']};
                color: {theme['text_color']};
                gridline-color: {theme['border_color']};
                font-size: 14px;
                border: 1px solid {theme['border_color']};
                border-radius: 8px;
            }}
            QHeaderView::section {{
                background-color: {theme['header_background']};
                color: {theme['header_text_color']};
                padding: 12px;
                font-size: 14px;
                font-weight: bold;
                border: 1px solid {theme['border_color']};
            }}
            QTableWidget::item {{
                padding: 10px;
                border-bottom: 1px solid {theme['border_color']};
            }}
            QTableWidget::item:selected {{
                background-color: {theme['selected_background']};
                color: {theme['selected_text_color']};
            }}
        """)
        
        self.content_table.setAlternatingRowColors(True)
        self.content_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.content_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.content_table.cellDoubleClicked.connect(self.open_entry_details)
        
        # Resize columns
        header = self.content_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)  # Title
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)  # Category
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)  # Preview
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)  # Tags
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)  # Actions

        right_layout.addWidget(self.content_table)
        self.layout.addWidget(right_panel, 1)  # Give right panel more space

    def load_notebooks_data(self):
        """Load notebooks, categories, and content"""
        try:
            # Load notebooks
            notebooks = execute_query("""
                SELECT DISTINCT notebook 
                FROM long_term_reminders 
                WHERE user_id = ? 
                ORDER BY notebook
            """, (self.user_id,))
            
            self.notebooks_list.clear()
            self.notebooks_list.addItem("All Notebooks")
            
            for notebook in notebooks:
                if notebook[0]:  # Only add non-empty notebooks
                    self.notebooks_list.addItem(notebook[0])
            
            # Load initial content
            self.load_content()
            
        except Exception as e:
            logging.error(f"Error loading notebooks: {e}")

    def load_content(self, notebook="All", category="All"):
        """Load content based on selected notebook and category"""
        try:
            query = """
                SELECT id, notebook, category, title, content, fields, tags, created_at
                FROM long_term_reminders 
                WHERE user_id = ?
            """
            params = [self.user_id]
            
            if notebook != "All":
                query += " AND notebook = ?"
                params.append(notebook)
            
            if category != "All":
                query += " AND category = ?"
                params.append(category)
            
            query += " ORDER BY created_at DESC"
            
            entries = execute_query(query, params)
            
            self.content_table.setRowCount(len(entries))
            
            for row, entry in enumerate(entries):
                entry_id, notebook, category, title, content, fields, tags, created_at = entry
                
                # Title
                title_item = QTableWidgetItem(title or "Untitled")
                title_item.setData(Qt.UserRole, entry_id)
                self.content_table.setItem(row, 0, title_item)
                
                # Category
                category_item = QTableWidgetItem(category or "Uncategorized")
                self.content_table.setItem(row, 1, category_item)
                
                # Preview (first 50 chars of content)
                preview = (content or "")[:50] + "..." if content and len(content) > 50 else (content or "")
                preview_item = QTableWidgetItem(preview)
                self.content_table.setItem(row, 2, preview_item)
                
                # Tags
                tags_text = ""
                if tags:
                    try:
                        tags_list = json.loads(tags)
                        tags_text = ", ".join(tags_list) if isinstance(tags_list, list) else tags
                    except:
                        tags_text = tags
                tags_item = QTableWidgetItem(tags_text)
                self.content_table.setItem(row, 3, tags_item)
                
                # Actions
                actions_widget = QWidget()
                actions_layout = QHBoxLayout(actions_widget)
                actions_layout.setContentsMargins(5, 2, 5, 2)
                
                edit_btn = QPushButton("Edit")
                edit_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #4CAF50;
                        color: white;
                        border: none;
                        padding: 5px 10px;
                        border-radius: 3px;
                        font-size: 12px;
                    }
                    QPushButton:hover {
                        background-color: #45a049;
                    }
                """)
                edit_btn.clicked.connect(lambda _, eid=entry_id: self.edit_entry(eid))
                
                delete_btn = QPushButton("Delete")
                delete_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #f44336;
                        color: white;
                        border: none;
                        padding: 5px 10px;
                        border-radius: 3px;
                        font-size: 12px;
                    }
                    QPushButton:hover {
                        background-color: #da190b;
                    }
                """)
                delete_btn.clicked.connect(lambda _, eid=entry_id: self.delete_entry(eid))
                
                actions_layout.addWidget(edit_btn)
                actions_layout.addWidget(delete_btn)
                actions_layout.addStretch()
                
                self.content_table.setCellWidget(row, 4, actions_widget)
                
        except Exception as e:
            logging.error(f"Error loading content: {e}")

    def on_notebook_selected(self, current, previous):
        """Handle notebook selection"""
        if current:
            self.current_notebook = current.text() if current.text() != "All Notebooks" else "All"
            self.update_categories_list()
            self.load_content(self.current_notebook, self.current_category)

    def update_categories_list(self):
        """Update categories based on selected notebook"""
        try:
            query = """
                SELECT DISTINCT category 
                FROM long_term_reminders 
                WHERE user_id = ?
            """
            params = [self.user_id]
            
            if self.current_notebook != "All":
                query += " AND notebook = ?"
                params.append(self.current_notebook)
            
            query += " ORDER BY category"
            
            categories = execute_query(query, params)
            
            self.categories_list.clear()
            self.categories_list.addItem("All Categories")
            
            for category in categories:
                if category[0]:  # Only add non-empty categories
                    self.categories_list.addItem(category[0])
                    
        except Exception as e:
            logging.error(f"Error updating categories: {e}")

    def on_category_selected(self, current, previous):
        """Handle category selection"""
        if current:
            self.current_category = current.text() if current.text() != "All Categories" else "All"
            self.load_content(self.current_notebook, self.current_category)

    def filter_content(self, text):
        """Filter content based on search text"""
        text = text.lower()
        for row in range(self.content_table.rowCount()):
            match = False
            for col in range(self.content_table.columnCount() - 1):  # Exclude actions column
                item = self.content_table.item(row, col)
                if item and text in item.text().lower():
                    match = True
                    break
            self.content_table.setRowHidden(row, not match)

    def create_new_notebook(self):
        """Create a new notebook"""
        name, ok = QInputDialog.getText(self, "New Notebook", "Notebook name:")
        if ok and name.strip():
            # Notebooks are created implicitly when adding entries
            # We'll create a sample entry to establish the notebook
            execute_query("""
                INSERT INTO long_term_reminders 
                (user_id, notebook, category, title, content, fields, tags)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                self.user_id, 
                name.strip(), 
                "General", 
                f"Welcome to {name.strip()}",
                "This is your first page in this notebook. Start adding your content!",
                json.dumps([]),
                json.dumps(["welcome"])
            ))
            self.load_notebooks_data()

    def create_new_entry(self):
        """Create a new notebook entry with enhanced dialog"""
        dialog = NotebookEntryDialog(self.main, self.user_id)
        if dialog.exec() == QDialog.Accepted:
            self.load_content(self.current_notebook, self.current_category)

    def edit_entry(self, entry_id):
        """Edit an existing entry"""
        dialog = NotebookEntryDialog(self.main, self.user_id, entry_id)
        if dialog.exec() == QDialog.Accepted:
            self.load_content(self.current_notebook, self.current_category)

    def delete_entry(self, entry_id):
        """Delete an entry"""
        reply = QMessageBox.question(self, "Delete Entry", 
                                   "Are you sure you want to delete this entry?",
                                   QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            execute_query("DELETE FROM long_term_reminders WHERE id = ?", (entry_id,))
            self.load_content(self.current_notebook, self.current_category)

    def open_entry_details(self, row, column):
        """Open entry details on double-click"""
        entry_id_item = self.content_table.item(row, 0)
        if entry_id_item:
            entry_id = entry_id_item.data(Qt.UserRole)
            self.edit_entry(entry_id)

class NotebookEntryDialog(QDialog):
    def __init__(self, main_window, user_id, entry_id=None):
        super().__init__(main_window)
        self.main_window = main_window
        self.user_id = user_id
        self.entry_id = entry_id
        self.fields_data = []
        
        self.setWindowTitle("Notebook Entry" if entry_id else "New Notebook Entry")
        self.resize(700, 600)
        
        self.setup_ui()
        if entry_id:
            self.load_entry_data()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        
        # Form layout
        form_layout = QFormLayout()
        
        # Notebook
        self.notebook_combo = QComboBox()
        self.load_notebooks()
        form_layout.addRow("Notebook:", self.notebook_combo)
        
        # Category
        self.category_input = QLineEdit()
        self.category_input.setPlaceholderText("e.g., Bank Accounts, SQL Queries, API Keys")
        form_layout.addRow("Category:", self.category_input)
        
        # Title
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Entry title")
        form_layout.addRow("Title:", self.title_input)
        
        # Custom Fields Section
        fields_group = QGroupBox("Custom Fields")
        fields_layout = QVBoxLayout(fields_group)
        
        self.fields_table = QTableWidget()
        self.fields_table.setColumnCount(2)
        self.fields_table.setHorizontalHeaderLabels(["Field Name", "Value"])
        self.fields_table.horizontalHeader().setStretchLastSection(True)
        fields_layout.addWidget(self.fields_table)
        
        # Fields buttons
        fields_buttons = QHBoxLayout()
        add_field_btn = QPushButton("Add Field")
        add_field_btn.clicked.connect(self.add_field_row)
        remove_field_btn = QPushButton("Remove Field")
        remove_field_btn.clicked.connect(self.remove_field_row)
        fields_buttons.addWidget(add_field_btn)
        fields_buttons.addWidget(remove_field_btn)
        fields_layout.addLayout(fields_buttons)
        
        form_layout.addRow(fields_group)
        
        # Content
        self.content_input = QTextEdit()
        self.content_input.setPlaceholderText("Main content...")
        form_layout.addRow("Content:", self.content_input)
        
        # Tags
        self.tags_input = QLineEdit()
        self.tags_input.setPlaceholderText("Comma-separated tags")
        form_layout.addRow("Tags:", self.tags_input)
        
        layout.addLayout(form_layout)
        
        # Buttons
        button_layout = QHBoxLayout()
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self.save_entry)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(save_btn)
        button_layout.addWidget(cancel_btn)
        layout.addLayout(button_layout)

    def load_notebooks(self):
        """Load existing notebooks"""
        notebooks = execute_query("""
            SELECT DISTINCT notebook FROM long_term_reminders 
            WHERE user_id = ? AND notebook IS NOT NULL
            ORDER BY notebook
        """, (self.user_id,))
        
        for notebook in notebooks:
            self.notebook_combo.addItem(notebook[0])
        
        # Add option to create new notebook
        self.notebook_combo.addItem("+ Create New Notebook")

    def add_field_row(self):
        """Add a new field row"""
        row = self.fields_table.rowCount()
        self.fields_table.insertRow(row)
        
        name_item = QTableWidgetItem("")
        value_item = QTableWidgetItem("")
        
        self.fields_table.setItem(row, 0, name_item)
        self.fields_table.setItem(row, 1, value_item)

    def remove_field_row(self):
        """Remove selected field row"""
        current_row = self.fields_table.currentRow()
        if current_row >= 0:
            self.fields_table.removeRow(current_row)

    def load_entry_data(self):
        """Load existing entry data"""
        entry = execute_query("""
            SELECT notebook, category, title, content, fields, tags
            FROM long_term_reminders WHERE id = ?
        """, (self.entry_id,))
        
        if entry:
            notebook, category, title, content, fields_json, tags_json = entry[0]
            
            # Set basic fields
            index = self.notebook_combo.findText(notebook)
            if index >= 0:
                self.notebook_combo.setCurrentIndex(index)
            self.category_input.setText(category or "")
            self.title_input.setText(title or "")
            self.content_input.setPlainText(content or "")
            
            # Load fields
            if fields_json:
                try:
                    fields = json.loads(fields_json)
                    self.fields_table.setRowCount(0)
                    for field in fields:
                        row = self.fields_table.rowCount()
                        self.fields_table.insertRow(row)
                        self.fields_table.setItem(row, 0, QTableWidgetItem(field.get('name', '')))
                        self.fields_table.setItem(row, 1, QTableWidgetItem(field.get('value', '')))
                except:
                    pass
            
            # Load tags
            if tags_json:
                try:
                    tags = json.loads(tags_json)
                    if isinstance(tags, list):
                        self.tags_input.setText(", ".join(tags))
                except:
                    self.tags_input.setText(tags_json)

    def save_entry(self):
        """Save the notebook entry"""
        try:
            # Get notebook (handle new notebook creation)
            notebook = self.notebook_combo.currentText()
            if notebook == "+ Create New Notebook":
                notebook, ok = QInputDialog.getText(self, "New Notebook", "Enter notebook name:")
                if not ok or not notebook.strip():
                    return
            
            # Collect fields data
            fields = []
            for row in range(self.fields_table.rowCount()):
                name_item = self.fields_table.item(row, 0)
                value_item = self.fields_table.item(row, 1)
                if name_item and name_item.text().strip():
                    fields.append({
                        'name': name_item.text().strip(),
                        'value': value_item.text() if value_item else ""
                    })
            
            # Process tags
            tags_text = self.tags_input.text().strip()
            tags = [tag.strip() for tag in tags_text.split(',')] if tags_text else []
            
            if self.entry_id:
                # Update existing entry
                execute_query("""
                    UPDATE long_term_reminders 
                    SET notebook=?, category=?, title=?, content=?, fields=?, tags=?, updated_at=?
                    WHERE id=?
                """, (
                    notebook, 
                    self.category_input.text().strip(),
                    self.title_input.text().strip(),
                    self.content_input.toPlainText(),
                    json.dumps(fields),
                    json.dumps(tags),
                    QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss"),
                    self.entry_id
                ))
            else:
                # Create new entry
                execute_query("""
                    INSERT INTO long_term_reminders 
                    (user_id, notebook, category, title, content, fields, tags)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    self.user_id, 
                    notebook,
                    self.category_input.text().strip(),
                    self.title_input.text().strip(),
                    self.content_input.toPlainText(),
                    json.dumps(fields),
                    json.dumps(tags)
                ))
            
            self.accept()
            
        except Exception as e:
            logging.error(f"Error saving notebook entry: {e}")
            QMessageBox.warning(self, "Error", f"Failed to save entry: {e}")


class DashboardTab(QWidget):
    """
    Dashboard:
      - Tabs: Active | Quick Tasks | Completed | Urgent
      - Quick tasks support:
          * daily recurring
          * one-off
          * optional reminder time (reset_time, 'HH:mm')
      - Midnight:
          * daily recurring: completed -> 0
          * one-off AND completed=1 -> deleted
      - Reminder timer:
          * shows popup at reset_time based on last_checked
    """

    def __init__(self, user_id, execute_query, show_popup, get_theme_colors, parent=None):
        super().__init__(parent)
        self.user_id = user_id
        self.db = execute_query
        self.show_popup = show_popup
        self.get_theme_colors = get_theme_colors
        self.main_window = parent  # Store reference to main window

        self.daily_reset_timer = QTimer(self)
        self.reminder_timer = QTimer(self)

        self._build_ui()
        self.update_dashboard()
        self._setup_daily_reset_timer()
        self._setup_reminder_timer()

    # ==========================================================
    # UI BUILD
    # ==========================================================
    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # -------- Active tab --------
        self.active_tab = QWidget()
        self.active_tab_layout = QVBoxLayout(self.active_tab)
        self.active_tasks_list = QListWidget()
        self._style_list(self.active_tasks_list)
        self.active_tab_layout.addWidget(self.active_tasks_list)
        self.tabs.addTab(self.active_tab, "Active")

        # -------- Quick Tasks tab --------
        self.quick_tab = QWidget()
        self._build_quick_tab()
        self.tabs.addTab(self.quick_tab, "Quick Tasks")

        # -------- Completed tab --------
        self.completed_tab = QWidget()
        self.completed_tab_layout = QVBoxLayout(self.completed_tab)
        self.completed_list = QListWidget()
        self._style_list(self.completed_list)
        self.completed_tab_layout.addWidget(self.completed_list)
        self.tabs.addTab(self.completed_tab, "Completed")

        # -------- Urgent tab --------
        self.urgent_tab = QWidget()
        self.urgent_tab_layout = QVBoxLayout(self.urgent_tab)
        self.urgent_list = QListWidget()
        self._style_list(self.urgent_list)
        self.urgent_tab_layout.addWidget(self.urgent_list)
        self.tabs.addTab(self.urgent_tab, "Urgent")

    def _build_quick_tab(self):
        layout = QVBoxLayout(self.quick_tab)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        # ---- Search bar ----
        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText("Search quick tasks…")
        self.search_bar.textChanged.connect(self.filter_quick_tasks)
        layout.addWidget(self.search_bar)

        # ---- Daily Recurring section ----
        layout.addWidget(self._section_header("Daily Recurring Tasks"))
        self.daily_list = QListWidget()
        self._style_list(self.daily_list)
        self.daily_list.setDragDropMode(QListWidget.InternalMove)
        layout.addWidget(self.daily_list)

        # ---- Today section ----
        layout.addWidget(self._section_header("Today / This Month"))
        self.today_list = QListWidget()
        self._style_list(self.today_list)
        self.today_list.setDragDropMode(QListWidget.InternalMove)
        layout.addWidget(self.today_list)

        # ---- Input row (add quick task) ----
        input_row = QHBoxLayout()

        self.quick_input = QLineEdit()
        self.quick_input.setPlaceholderText("Add a quick task…")
        input_row.addWidget(self.quick_input, 2)

        self.recurring_check = QCheckBox("Daily")
        input_row.addWidget(self.recurring_check)

        # Optional time-of-day for reminder
        self.use_time_check = QCheckBox("Time?")
        input_row.addWidget(self.use_time_check)

        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setTime(QTime(9, 0))  # default 9 AM
        self.time_edit.setEnabled(False)
        input_row.addWidget(self.time_edit)

        self.use_time_check.toggled.connect(self.time_edit.setEnabled)

        add_btn = QPushButton("Add")
        add_btn.clicked.connect(self.add_quick_task)
        input_row.addWidget(add_btn)

        # Delete button
        del_btn = QPushButton("Delete Selected")
        del_btn.clicked.connect(self.delete_quick_task)
        input_row.addWidget(del_btn)

        layout.addLayout(input_row)

        # Signals for editing / checkbox toggle
        self.daily_list.itemChanged.connect(self.quick_item_changed)
        self.today_list.itemChanged.connect(self.quick_item_changed)
        self.daily_list.itemDoubleClicked.connect(self.enable_edit)
        self.today_list.itemDoubleClicked.connect(self.enable_edit)

    # ==========================================================
    # THEME METHODS
    # ==========================================================
    def refresh_theme(self):
        """Apply current theme colors to all dashboard widgets"""
        try:
            # Style all list widgets
            self._style_list(self.active_tasks_list)
            self._style_list(self.daily_list)
            self._style_list(self.today_list)
            self._style_list(self.completed_list)
            self._style_list(self.urgent_list)
            
            # Style search bar and input
            theme = self.get_theme_colors()
            
            # Style search bar
            self.search_bar.setStyleSheet(f"""
                QLineEdit {{
                    background-color: {theme.get('input_background', '#2E3440')};
                    color: {theme.get('text_color', '#ECEFF4')};
                    border: 1px solid {theme.get('border_color', '#4C566A')};
                    border-radius: 6px;
                    padding: 6px 10px;
                    font-size: 13px;
                }}
                QLineEdit:focus {{
                    border: 1px solid {theme.get('hover_border_color', '#5E81AC')};
                }}
            """)
            
            # Style quick input
            self.quick_input.setStyleSheet(f"""
                QLineEdit {{
                    background-color: {theme.get('input_background', '#2E3440')};
                    color: {theme.get('text_color', '#ECEFF4')};
                    border: 1px solid {theme.get('border_color', '#4C566A')};
                    border-radius: 6px;
                    padding: 6px 10px;
                    font-size: 13px;
                }}
                QLineEdit:focus {{
                    border: 1px solid {theme.get('hover_border_color', '#5E81AC')};
                }}
            """)
            
            # Style buttons
            button_style = f"""
                QPushButton {{
                    background-color: {theme.get('button_background', '#4C566A')};
                    color: {theme.get('button_text_color', '#FFFFFF')};
                    border: 1px solid {theme.get('border_color', '#4C566A')};
                    border-radius: 6px;
                    padding: 6px 12px;
                    font-size: 13px;
                    font-weight: 500;
                }}
                QPushButton:hover {{
                    background-color: {theme.get('button_hover_background', '#5E81AC')};
                    border-color: {theme.get('hover_border_color', '#5E81AC')};
                }}
                QPushButton:pressed {{
                    background-color: {theme.get('button_pressed_background', '#2E3440')};
                }}
            """
            
            # Apply to all buttons in quick tab
            for child in self.quick_tab.findChildren(QPushButton):
                child.setStyleSheet(button_style)
            
            # Style checkboxes
            checkbox_style = f"""
                QCheckBox {{
                    color: {theme.get('text_color', '#ECEFF4')};
                    font-size: 13px;
                }}
                QCheckBox::indicator {{
                    width: 16px;
                    height: 16px;
                }}
                QCheckBox::indicator:unchecked {{
                    border: 1px solid {theme.get('border_color', '#4C566A')};
                    background-color: {theme.get('input_background', '#2E3440')};
                }}
                QCheckBox::indicator:checked {{
                    border: 1px solid {theme.get('accent', '#5E81AC')};
                    background-color: {theme.get('accent', '#5E81AC')};
                }}
            """
            
            self.recurring_check.setStyleSheet(checkbox_style)
            self.use_time_check.setStyleSheet(checkbox_style)
            
            # Style time edit
            self.time_edit.setStyleSheet(f"""
                QTimeEdit {{
                    background-color: {theme.get('input_background', '#2E3440')};
                    color: {theme.get('text_color', '#ECEFF4')};
                    border: 1px solid {theme.get('border_color', '#4C566A')};
                    border-radius: 6px;
                    padding: 4px;
                }}
                QTimeEdit::up-button, QTimeEdit::down-button {{
                    background-color: {theme.get('button_background', '#4C566A')};
                    border: 1px solid {theme.get('border_color', '#4C566A')};
                    border-radius: 3px;
                }}
            """)
            
            # Style tab widget
            self.tabs.setStyleSheet(f"""
                QTabWidget::pane {{
                    background-color: {theme.get('panel_background', '#232833')};
                    border: 1px solid {theme.get('border_color', '#4C566A')};
                    border-radius: 6px;
                }}
                QTabBar::tab {{
                    background-color: {theme.get('button_background', '#4C566A')};
                    color: {theme.get('button_text_color', '#FFFFFF')};
                    padding: 8px 16px;
                    margin-right: 2px;
                    border-top-left-radius: 6px;
                    border-top-right-radius: 6px;
                }}
                QTabBar::tab:selected {{
                    background-color: {theme.get('selected_background', '#5E81AC')};
                    color: {theme.get('selected_text_color', '#FFFFFF')};
                }}
                QTabBar::tab:hover {{
                    background-color: {theme.get('button_hover_background', '#5E81AC')};
                }}
            """)
            
            # Style section headers
            section_style = f"""
                QLabel {{
                    color: {theme.get('text_color', '#ECEFF4')};
                    font-weight: bold;
                    font-size: 14px;
                    margin-top: 4px;
                    margin-bottom: 2px;
                    padding: 4px 0px;
                    border-bottom: 1px solid {theme.get('border_color', '#4C566A')};
                }}
            """
            
            for child in self.quick_tab.findChildren(QLabel):
                if "Daily Recurring Tasks" in child.text() or "Today / This Month" in child.text():
                    child.setStyleSheet(section_style)
            
            # Set background for the entire dashboard
            self.setStyleSheet(f"""
                QWidget {{
                    background-color: {theme.get('panel_background', '#232833')};
                }}
            """)
            
            # Refresh the widget
            self.update()
            
        except Exception as e:
            logging.error(f"Error refreshing dashboard theme: {e}")

    # ==========================================================
    # STYLE HELPERS
    # ==========================================================
    def _style_list(self, widget):
        theme = self.get_theme_colors()
        bg = theme.get("card_background", "#2E3440")
        border = theme.get("border_color", "#4C566A")
        text = theme.get("text_color", "#ECEFF4")
        selected_bg = theme.get("selected_background", "#81A1C1")
        selected_text = theme.get("selected_text_color", "#2E3440")

        widget.setStyleSheet(f"""
            QListWidget {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 4px;
                color: {text};
                font-size: 13px;
                outline: none;
            }}
            QListWidget::item {{
                padding: 6px;
                margin: 3px;
                border-radius: 6px;
                background-color: transparent;
            }}
            QListWidget::item:selected {{
                background-color: {selected_bg};
                color: {selected_text};
            }}
            QListWidget::item:hover {{
                background-color: {theme.get('hover_background', 'rgba(255,255,255,0.05)')};
            }}
        """)
        widget.setSpacing(3)

    def _section_header(self, text):
        theme = self.get_theme_colors()
        lbl = QLabel(text)
        lbl.setStyleSheet(f"""
            QLabel {{
                color: {theme.get('text_color', '#ECEFF4')};
                font-weight: bold;
                font-size: 14px;
                margin-top: 4px;
                margin-bottom: 2px;
                padding: 4px 0px;
                border-bottom: 1px solid {theme.get('border_color', '#4C566A')};
            }}
        """)
        return lbl

    # ==========================================================
    # PUBLIC REFRESH
    # ==========================================================
    def update_dashboard(self):
        self.load_active_tasks()
        self.load_quick_tasks()
        self.load_completed_tasks()
        self.load_urgent_tasks()

    # ==========================================================
    # ACTIVE TASKS (DUE THIS MONTH)
    # ==========================================================
    def load_active_tasks(self):
        try:
            self.active_tasks_list.clear()

            today = QDate.currentDate()
            first = QDate(today.year(), today.month(), 1)
            last = first.addMonths(1).addDays(-1)

            rows = self.db("""
                SELECT task_name, due_date, status
                FROM tasks
                WHERE user_id = ?
                  AND status != 'Completed'
                  AND due_date BETWEEN ? AND ?
                ORDER BY due_date ASC
            """, (
                self.user_id,
                first.toString("yyyy-MM-dd"),
                last.toString("yyyy-MM-dd"),
            ))

            for task_name, due_date, status in rows:
                item = QListWidgetItem(f"{task_name} (Due: {due_date})")
                due_q = QDate.fromString(due_date, "yyyy-MM-dd")
                if status != "Completed" and due_q < today:
                    item.setForeground(QColor("#FF5555"))
                self.active_tasks_list.addItem(item)

        except Exception as e:
            logging.error(f"Error in load_active_tasks: {e}")

    # ==========================================================
    # QUICK TASKS (DAILY + TODAY)
    # ==========================================================
    def load_quick_tasks(self):
        try:
            # Avoid firing itemChanged while we rebuild
            self.daily_list.blockSignals(True)
            self.today_list.blockSignals(True)
            self.daily_list.clear()
            self.today_list.clear()

            # ---- Daily recurring quick tasks ----
            daily_rows = self.db("""
                SELECT quick_task_id, description, completed, reset_time
                FROM quick_tasks
                WHERE user_id = ? AND is_recurring = 1
                ORDER BY timestamp DESC
            """, (self.user_id,))

            for quick_task_id, description, completed, reset_time in daily_rows:
                label = description
                if reset_time:
                    label += f"  @ {reset_time}"
                item = QListWidgetItem(label)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
                item.setCheckState(Qt.Checked if completed else Qt.Unchecked)
                # kind "daily" = recurring quick task
                item.setData(Qt.UserRole, ("daily", quick_task_id))
                self.daily_list.addItem(item)

            # ---- One-off quick tasks (non-recurring) ----
            quick_rows = self.db("""
                SELECT quick_task_id, description, completed, reset_time
                FROM quick_tasks
                WHERE user_id = ? AND is_recurring = 0
                ORDER BY timestamp DESC
            """, (self.user_id,))

            for quick_task_id, description, completed, reset_time in quick_rows:
                label = description
                if reset_time:
                    label += f"  @ {reset_time}"
                item = QListWidgetItem(label)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
                item.setCheckState(Qt.Checked if completed else Qt.Unchecked)
                # kind "quick" = one-off quick task
                item.setData(Qt.UserRole, ("quick", quick_task_id))
                self.today_list.addItem(item)

            # ---- Active tasks due THIS MONTH also appear in Today list as informational ----
            today = QDate.currentDate()
            first = QDate(today.year(), today.month(), 1)
            last = first.addMonths(1).addDays(-1)

            active_rows = self.db("""
                SELECT task_name, due_date
                FROM tasks
                WHERE user_id = ?
                  AND status != 'Completed'
                  AND due_date BETWEEN ? AND ?
                ORDER BY due_date ASC
            """, (
                self.user_id,
                first.toString("yyyy-MM-dd"),
                last.toString("yyyy-MM-dd"),
            ))

            for task_name, due_date in active_rows:
                text = f"{task_name} (Due: {due_date})"
                item = QListWidgetItem(text)
                item.setFlags(Qt.ItemIsEnabled)  # informational, not checkable
                item.setData(Qt.UserRole, ("active", None))
                self.today_list.addItem(item)

        except Exception as e:
            logging.error(f"Error in load_quick_tasks: {e}")
            self.show_popup(f"Error loading quick tasks: {e}")
        finally:
            self.daily_list.blockSignals(False)
            self.today_list.blockSignals(False)

    def filter_quick_tasks(self, text):
        text = text.strip().lower()

        def apply_filter(lst: QListWidget):
            for i in range(lst.count()):
                item = lst.item(i)
                item.setHidden(False if not text else text not in item.text().lower())

        apply_filter(self.daily_list)
        apply_filter(self.today_list)

    def add_quick_task(self):
        try:
            description = self.quick_input.text().strip()
            if not description:
                self.show_popup("Task description cannot be empty.")
                return

            is_recurring = 1 if self.recurring_check.isChecked() else 0
            reset_time = self.time_edit.time().toString("HH:mm:ss") if self.use_time_check.isChecked() else None
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # 1) Insert new quick task
            self.db("""
                INSERT INTO quick_tasks (user_id, description, completed, timestamp, is_recurring, reset_time)
                VALUES (?, ?, 0, ?, ?, ?)
            """, (self.user_id, description, timestamp, is_recurring, reset_time))

            # 2) Get the new quick_task_id
            quick_task_id = self.db("SELECT last_insert_rowid()", ())[0][0]

            # 3) Get the WeeklyPlanTab instance
            wp = self.main_window.weekly_plan_tab

            # 4) FIRST: write to weekly_plan
            if is_recurring:
                wp.auto_add_recurring_task(quick_task_id, description)
            else:
                wp.auto_add_one_time_quick_task(quick_task_id, description)

            # 5) THEN refresh all UIs so the new entry shows immediately
            wp.load_weekly_plan()
            wp.load_available_tasks()
            self.load_quick_tasks()

            # 6) Clear inputs
            self.quick_input.clear()
            self.recurring_check.setChecked(False)
            self.use_time_check.setChecked(False)

            self.show_popup("Quick Task added!")

        except Exception as e:
            logging.error(f"Error adding quick task: {e}")
            self.show_popup(f"Error: {e}")

    def delete_quick_task(self):
        """Delete selected quick task from both quick_tasks AND weekly_plan"""
        selected_item = self.today_list.currentItem() or self.daily_list.currentItem()
        if not selected_item:
            self.show_popup("No quick task selected for deletion.")
            return

        kind, quick_task_id = selected_item.data(Qt.UserRole) or (None, None)
        if quick_task_id is None or kind not in ("daily", "quick"):
            self.show_popup("Selected item is not a deletable quick task.")
            return

        try:
            # 🆕 FIRST: Delete from weekly_plan
            self.db("DELETE FROM weekly_plan WHERE quick_task_id = ?", (quick_task_id,))
            
            # THEN: Delete from quick_tasks
            self.db("DELETE FROM quick_tasks WHERE quick_task_id = ?", (quick_task_id,))
            
            # Refresh both displays
            self.load_quick_tasks()
            
            # 🆕 Also refresh weekly plan if it's visible
            if hasattr(self.main_window, 'weekly_plan_tab'):
                self.main_window.weekly_plan_tab.load_weekly_plan()
                
        except Exception as e:
            logging.error(f"Error deleting quick task: {e}")
            self.show_popup(f"Error deleting quick task: {e}")

    def enable_edit(self, item):
        lst = item.listWidget()
        if lst:
            lst.editItem(item)

    def quick_item_changed(self, item):
        """
        Handles checkbox + description edits for quick_tasks rows only.
        Active tasks (from main tasks table) are ignored.
        """
        data = item.data(Qt.UserRole)
        if not data:
            return

        kind, quick_task_id = data
        if quick_task_id is None or kind not in ("daily", "quick"):
            return  # ignore main active tasks

        completed = 1 if item.checkState() == Qt.Checked else 0
        # Strip "@ HH:mm" part back out of text for DB description
        text = item.text()
        # If we appended "  @ HH:MM", we can optionally leave description as-is
        # but to keep it simple we'll save the full text as description.
        description = text

        try:
            self.db("""
                UPDATE quick_tasks
                SET description = ?, completed = ?
                WHERE quick_task_id = ?
            """, (description, completed, quick_task_id))
        except Exception as e:
            logging.error(f"Error updating quick task: {e}")
            self.show_popup(f"Error updating quick task: {e}")

    # ==========================================================
    # MIDNIGHT RESET + REMINDER TIMER
    # ==========================================================
    def _setup_daily_reset_timer(self):
        """Setup timer for 12:15 AM reset of daily tasks"""
        now = QDateTime.currentDateTime()

        # Target reset time is 12:15 AM today
        today_reset = QDateTime(now.date(), QTime(0, 15))

        if now < today_reset:
            # It's before 12:15 → schedule for today
            next_reset = today_reset
        else:
            # It's after 12:15 → schedule for tomorrow at 12:15
            next_reset = QDateTime(now.date().addDays(1), QTime(0, 15))

        msecs = now.msecsTo(next_reset)
        logging.info(
            f"Daily reset scheduled for: {next_reset.toString('yyyy-MM-dd hh:mm:ss')}, "
            f"in {msecs} ms"
        )

        self.daily_reset_timer.timeout.connect(self._midnight_reset)
        self.daily_reset_timer.start(msecs)

    def _midnight_reset(self):
        """Reset daily tasks at 12:15 AM and roll over incomplete tasks"""
        try:
            # Reset all daily recurring tasks
            self.db("""
                UPDATE quick_tasks
                SET completed = 0
                WHERE is_recurring = 1
            """)

            # Delete completed one-off tasks
            self.db("""
                DELETE FROM quick_tasks
                WHERE is_recurring = 0 AND completed = 1
            """)

            # Roll over incomplete one-time tasks to next day
            if hasattr(self, "main_window") and hasattr(self.main_window, "weekly_plan_tab"):
                self.main_window.weekly_plan_tab.rollover_incomplete_tasks()

            # Reload UI
            self.load_quick_tasks()
            logging.info("Daily reset + rollover completed successfully.")

        except Exception as e:
            logging.error(f"Error during midnight reset: {e}")

        # 🔁 Reschedule next 12:15 AM
        now = QDateTime.currentDateTime()
        next_reset = QDateTime(now.date().addDays(1), QTime(0, 15))
        msecs = now.msecsTo(next_reset)

        logging.info(
            f"Next daily reset scheduled for: {next_reset.toString('yyyy-MM-dd hh:mm:ss')}, "
            f"in {msecs} ms"
        )

        self.daily_reset_timer.start(msecs)

    def _setup_reminder_timer(self):
        """Check every 60 seconds for quick_tasks whose reset_time == current time."""
        self.reminder_timer.timeout.connect(self._check_quick_reminders)
        self.reminder_timer.start(60 * 1000)  # every 60 seconds

    def _check_quick_reminders(self):
        now = QDateTime.currentDateTime()
        current_time_str = now.toString("HH:mm")
        today_str = now.date().toString("yyyy-MM-dd")

        try:
            rows = self.db("""
                SELECT quick_task_id, description, is_recurring, reset_time, last_checked
                FROM quick_tasks
                WHERE user_id = ?
                  AND reset_time IS NOT NULL
            """, (self.user_id,))

            for quick_task_id, description, is_recurring, reset_time, last_checked in rows:
                if not reset_time:
                    continue
                if reset_time != current_time_str:
                    continue

                # Parse last_checked to avoid duplicate notifications
                notify = False

                if last_checked is None:
                    notify = True
                else:
                    last_dt = QDateTime.fromString(last_checked, "yyyy-MM-dd HH:mm:ss")
                    if is_recurring == 1:
                        # Daily recurring: only once per day
                        # if already today, skip
                        if last_dt.isValid() and last_dt.date().toString("yyyy-MM-dd") != today_str:
                            notify = True
                    else:
                        # One-off: only once ever
                        # last_checked not None -> already notified
                        notify = False

                if notify:
                    # Show popup reminder
                    self.show_popup(f"Reminder: {description}")

                    # Update last_checked
                    self.db("""
                        UPDATE quick_tasks
                        SET last_checked = ?
                        WHERE quick_task_id = ?
                    """, (
                        now.toString("yyyy-MM-dd HH:mm:ss"),
                        quick_task_id,
                    ))

        except Exception as e:
            logging.error(f"Error checking quick reminders: {e}")

    # ==========================================================
    # COMPLETED / URGENT
    # ==========================================================
    def load_completed_tasks(self):
        try:
            self.completed_list.clear()

            rows = self.db("""
                SELECT task_name, completed_date, due_date
                FROM tasks
                WHERE user_id = ? AND status = 'Completed'
                ORDER BY completed_date DESC, due_date DESC
            """, (self.user_id,))

            for task_name, completed_date, due_date in rows:
                text = f"{task_name} (Completed: {completed_date or 'N/A'}, Due: {due_date})"
                item = QListWidgetItem(text)
                item.setForeground(QColor("#808080"))
                self.completed_list.addItem(item)

        except Exception as e:
            logging.error(f"Error loading completed tasks: {e}")

    def load_urgent_tasks(self):
        try:
            self.urgent_list.clear()
            today = QDate.currentDate()

            rows = self.db("""
                SELECT task_name, due_date, status
                FROM tasks
                WHERE user_id = ? AND priority = 1
                ORDER BY due_date ASC
            """, (self.user_id,))

            if not rows:
                self.urgent_list.addItem("No urgent tasks.")
                return

            for task_name, due_date, status in rows:
                text = f"{task_name} (Due: {due_date}, Status: {status})"
                item = QListWidgetItem(text)
                due_q = QDate.fromString(due_date, "yyyy-MM-dd")

                if status == "Completed":
                    item.setForeground(QColor("#808080"))
                elif due_q < today:
                    item.setForeground(QColor("#FF0000"))
                else:
                    item.setForeground(QColor("#FFA500"))

                self.urgent_list.addItem(item)

        except Exception as e:
            logging.error(f"Error loading urgent tasks: {e}")
            self.show_popup(f"Error loading urgent tasks: {e}")

    def _setup_weekly_reset_timer(self):
        """Backup weekly reset timer in DashboardTab"""
        now = QDateTime.currentDateTime()
        
        # Find next Sunday at midnight
        days_until_sunday = 7 - now.date().dayOfWeek()
        if days_until_sunday == 0 and now.time() > QTime(0, 0):
            days_until_sunday = 7
        
        next_sunday = now.date().addDays(days_until_sunday)
        next_reset = QDateTime(next_sunday, QTime(0, 0))
        msecs = now.msecsTo(next_reset)
        
        self.weekly_timer = QTimer(self)
        self.weekly_timer.timeout.connect(self._weekly_reset)
        self.weekly_timer.start(msecs)

    def _weekly_reset(self):
        """Weekly reset logic for dashboard"""
        try:
            # Your weekly reset logic here
            logging.info("Dashboard weekly reset performed")
            
            # Reschedule
            self._setup_weekly_reset_timer()
        except Exception as e:
            logging.error(f"Error in dashboard weekly reset: {e}")


class QuickTasksTab(QWidget):
    """
    Standalone Quick Tasks tab with daily recurring and one-off tasks
    """
    def __init__(self, user_id, execute_query, show_popup, get_theme_colors, main_window, parent=None):
        super().__init__(parent)
        self.main_window = main_window

        self.user_id = user_id
        self.db = execute_query
        self.show_popup = show_popup
        self.get_theme_colors = get_theme_colors
        self.weekly_plan_tab = None 

        self.daily_reset_timer = QTimer(self)
        self.reminder_timer = QTimer(self)

        self._build_ui()
        self.load_quick_tasks()
        self._setup_daily_reset_timer()
        self._setup_reminder_timer()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Title
        title = QLabel("Quick Tasks")
        title.setStyleSheet("font-size: 24px; font-weight: bold; margin-bottom: 10px;")
        layout.addWidget(title)

        # Search bar
        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText("Search quick tasks...")
        self.search_bar.textChanged.connect(self.filter_quick_tasks)
        layout.addWidget(self.search_bar)

        # Main container with two columns
        columns_layout = QHBoxLayout()
        
        # Left column - Daily Recurring
        daily_group = QGroupBox("Daily Recurring Tasks")
        daily_layout = QVBoxLayout(daily_group)
        
        self.daily_list = QListWidget()
        self._style_list(self.daily_list)
        self.daily_list.setDragDropMode(QListWidget.InternalMove)
        daily_layout.addWidget(self.daily_list)
        
        columns_layout.addWidget(daily_group)

        # Right column - Today / One-off
        today_group = QGroupBox("Today / One-off Tasks")
        today_layout = QVBoxLayout(today_group)
        
        self.today_list = QListWidget()
        self._style_list(self.today_list)
        self.today_list.setDragDropMode(QListWidget.InternalMove)
        today_layout.addWidget(self.today_list)
        
        columns_layout.addWidget(today_group)

        layout.addLayout(columns_layout)

        # Input section
        input_group = QGroupBox("Add Quick Task")
        input_layout = QHBoxLayout(input_group)

        self.quick_input = QLineEdit()
        self.quick_input.setPlaceholderText("Enter a quick task...")
        input_layout.addWidget(self.quick_input, 2)

        self.recurring_check = QCheckBox("Daily Recurring")
        input_layout.addWidget(self.recurring_check)

        self.use_time_check = QCheckBox("Set Reminder Time")
        input_layout.addWidget(self.use_time_check)

        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setTime(QTime(9, 0))
        self.time_edit.setEnabled(False)
        input_layout.addWidget(self.time_edit)

        self.use_time_check.toggled.connect(self.time_edit.setEnabled)

        add_btn = QPushButton("Add Task")
        add_btn.clicked.connect(self.add_quick_task)
        input_layout.addWidget(add_btn)

        layout.addWidget(input_group)

        # Control buttons
        button_layout = QHBoxLayout()
        
        delete_btn = QPushButton("Delete Selected")
        delete_btn.clicked.connect(self.delete_quick_task)
        button_layout.addWidget(delete_btn)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.load_quick_tasks)
        button_layout.addWidget(refresh_btn)

        button_layout.addStretch()
        layout.addLayout(button_layout)

        # Connect signals
        self.daily_list.itemChanged.connect(self.quick_item_changed)
        self.today_list.itemChanged.connect(self.quick_item_changed)
        self.daily_list.itemDoubleClicked.connect(self.enable_edit)
        self.today_list.itemDoubleClicked.connect(self.enable_edit)

    def _style_list(self, widget):
        """Keep dark theme but with brighter, more visible checkmarks"""
        theme = self.get_theme_colors()
        bg = theme.get("card_background", "#2E3440")
        border = theme.get("border_color", "#4C566A")
        text = theme.get("text_color", "#ECEFF4")

        widget.setStyleSheet(f"""
            QListWidget {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 4px;
                color: {text};
                font-size: 13px;
            }}
            QListWidget::item {{
                padding: 8px 12px;
                margin: 3px;
                border-radius: 6px;
                background-color: {bg};
                border: 1px solid {border};
            }}
            QListWidget::item:hover {{
                background-color: #3B4252;
                border: 1px solid #4C566A;
            }}
            QListWidget::item:selected {{
                background-color: #81A1C1;
                color: #2E3440;
            }}
            QListWidget::item:checked {{
                background-color: #2E5A2E;
                color: #A3BE8C;
                border: 1px solid #A3BE8C;
            }}
            /* Bright, high-contrast checkmarks */
            QListWidget::indicator {{
                width: 18px;
                height: 18px;
                border-radius: 3px;
                border: 2px solid #88C0D0;
                background: #2E3440;
            }}
            QListWidget::indicator:checked {{
                background: #A3BE8C;
                border: 2px solid #A3BE8C;
                image: none;
            }}
            QListWidget::indicator:checked:hover {{
                background: #B5D19B;
                border: 2px solid #B5D19B;
            }}
        """)
        widget.setSpacing(3)

    def filter_quick_tasks(self, text):
        """Filter quick tasks based on search text"""
        text = text.strip().lower()

        def apply_filter(lst: QListWidget):
            for i in range(lst.count()):
                item = lst.item(i)
                item.setHidden(False if not text else text not in item.text().lower())

        apply_filter(self.daily_list)
        apply_filter(self.today_list)

    # ==========================================================
    # QUICK TASKS (DAILY + TODAY)
    # ==========================================================
    def load_quick_tasks(self):
        try:
            # Avoid firing itemChanged while we rebuild
            self.daily_list.blockSignals(True)
            self.today_list.blockSignals(True)
            self.daily_list.clear()
            self.today_list.clear()

            # ---- Daily recurring quick tasks ----
            daily_rows = self.db("""
                SELECT quick_task_id, description, completed, reset_time
                FROM quick_tasks
                WHERE user_id = ? AND is_recurring = 1
                ORDER BY timestamp DESC
            """, (self.user_id,))

            for quick_task_id, description, completed, reset_time in daily_rows:
                label = description
                if reset_time:
                    label += f"  @ {reset_time}"
                item = QListWidgetItem(label)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
                item.setCheckState(Qt.Checked if completed else Qt.Unchecked)
                # kind "daily" = recurring quick task
                item.setData(Qt.UserRole, ("daily", quick_task_id))
                self.daily_list.addItem(item)

            # ---- One-off quick tasks (non-recurring) ----
            quick_rows = self.db("""
                SELECT quick_task_id, description, completed, reset_time
                FROM quick_tasks
                WHERE user_id = ? AND is_recurring = 0
                ORDER BY timestamp DESC
            """, (self.user_id,))

            for quick_task_id, description, completed, reset_time in quick_rows:
                label = description
                if reset_time:
                    label += f"  @ {reset_time}"
                item = QListWidgetItem(label)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
                item.setCheckState(Qt.Checked if completed else Qt.Unchecked)
                # kind "quick" = one-off quick task
                item.setData(Qt.UserRole, ("quick", quick_task_id))
                self.today_list.addItem(item)

            # ---- Active tasks due THIS MONTH also appear in Today list as informational ----
            today = QDate.currentDate()
            first = QDate(today.year(), today.month(), 1)
            last = first.addMonths(1).addDays(-1)

            active_rows = self.db("""
                SELECT task_name, due_date
                FROM tasks
                WHERE user_id = ?
                  AND status != 'Completed'
                  AND due_date BETWEEN ? AND ?
                ORDER BY due_date ASC
            """, (
                self.user_id,
                first.toString("yyyy-MM-dd"),
                last.toString("yyyy-MM-dd"),
            ))

            for task_name, due_date in active_rows:
                text = f"{task_name} (Due: {due_date})"
                item = QListWidgetItem(text)
                item.setFlags(Qt.ItemIsEnabled)  # informational, not checkable
                item.setData(Qt.UserRole, ("active", None))
                self.today_list.addItem(item)

        except Exception as e:
            logging.error(f"Error in load_quick_tasks: {e}")
            self.show_popup(f"Error loading quick tasks: {e}")
        finally:
            self.daily_list.blockSignals(False)
            self.today_list.blockSignals(False)


    def add_quick_task(self):
        try:
            print("=== DEBUG add_quick_task ===")

            description = self.quick_input.text().strip()
            print(f"Description: {description}")

            if not description:
                self.show_popup("Description cannot be empty.")
                return

            is_recurring = 1 if self.recurring_check.isChecked() else 0
            print(f"Is recurring: {is_recurring}")

            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # ---------------------------------------------------
            # 1) INSERT THE NEW QUICK TASK
            # ---------------------------------------------------
            self.db("""
                INSERT INTO quick_tasks 
                    (user_id, description, completed, timestamp, is_recurring, reset_time)
                VALUES 
                    (?, ?, 0, ?, ?, ?)
            """, (self.user_id, description, timestamp, is_recurring, None))

            # ---------------------------------------------------
            # 2) GET THE CORRECT ID USING MAX() (WORKS IN YOUR APP)
            # ---------------------------------------------------
            row = self.db(
                "SELECT MAX(quick_task_id) FROM quick_tasks WHERE user_id=?",
                (self.user_id,)
            )
            quick_task_id = row[0][0] if row else None

            print(f"Inserted quick_task_id: {quick_task_id}")

            if not quick_task_id or quick_task_id == 0:
                print("ERROR: quick_task_id invalid!")
                self.show_popup("Error: quick_task_id invalid (0)")
                return

            # ---------------------------------------------------
            # 3) ACCESS WEEKLY PLAN TAB
            # ---------------------------------------------------
            if not hasattr(self.main_window, "weekly_plan_tab"):
                print("ERROR: weekly_plan_tab not found!")
                return

            wp = self.main_window.weekly_plan_tab
            print(f"WeeklyPlanTab found: {type(wp)}")

            # ---------------------------------------------------
            # 4) AUTO-ADD TO WEEKLY PLAN (RECURRING OR ONE-TIME)
            # ---------------------------------------------------
            if is_recurring:
                print(f"Calling auto_add_recurring_task({quick_task_id}, {description})")
                wp.auto_add_recurring_task(quick_task_id, description)
            else:
                print(f"Calling auto_add_one_time_quick_task({quick_task_id}, {description})")
                wp.auto_add_one_time_quick_task(quick_task_id, description)

            # ---------------------------------------------------
            # 5) REFRESH THIS TAB
            # ---------------------------------------------------
            self.load_quick_tasks()

            # ---------------------------------------------------
            # 6) REFRESH WEEKLY PLAN TAB
            # ---------------------------------------------------
            wp.load_weekly_plan()
            wp.load_available_tasks()

            # ---------------------------------------------------
            # 7) GLOBAL REFRESH (TASK TABLE, CALENDAR, DASHBOARD, ETC.)
            # ---------------------------------------------------
            if hasattr(self.main_window, "refresh_everything"):
                self.main_window.refresh_everything()

            # ---------------------------------------------------
            # 8) CLEANUP + FEEDBACK
            # ---------------------------------------------------
            self.quick_input.clear()
            self.show_popup("Quick Task added!")

            print("=== DEBUG COMPLETE ===")

        except Exception as e:
            print(f"ERROR in add_quick_task: {e}")
            logging.error(f"Error adding quick task: {e}")
            self.show_popup(f"Error: {e}")


    def delete_quick_task(self):
        """Delete selected quick task from both quick_tasks AND weekly_plan"""
        selected_item = self.today_list.currentItem() or self.daily_list.currentItem()
        if not selected_item:
            self.show_popup("No quick task selected for deletion.")
            return

        kind, quick_task_id = selected_item.data(Qt.UserRole) or (None, None)
        if quick_task_id is None or kind not in ("daily", "quick"):
            self.show_popup("Selected item is not a deletable quick task.")
            return

        try:
            # 🆕 FIRST: Delete from weekly_plan
            self.db("DELETE FROM weekly_plan WHERE quick_task_id = ?", (quick_task_id,))
            
            # THEN: Delete from quick_tasks
            self.db("DELETE FROM quick_tasks WHERE quick_task_id = ?", (quick_task_id,))
            
            # Refresh both displays
            self.load_quick_tasks()
            
            # 🆕 Also refresh weekly plan if it's visible
            if hasattr(self.main_window, 'weekly_plan_tab'):
                self.main_window.weekly_plan_tab.load_weekly_plan()
                
        except Exception as e:
            logging.error(f"Error deleting quick task: {e}")
            self.show_popup(f"Error deleting quick task: {e}")

    def enable_edit(self, item):
        """Enable editing of a quick task"""
        lst = item.listWidget()
        if lst:
            lst.editItem(item)

    def quick_item_changed(self, item):
        """Handle checkbox toggle and text edits for quick tasks"""
        data = item.data(Qt.UserRole)
        if not data:
            return

        kind, quick_task_id = data
        if quick_task_id is None or kind not in ("daily", "quick"):
            return

        completed = 1 if item.checkState() == Qt.Checked else 0
        description = item.text()

        try:
            self.db("""
                UPDATE quick_tasks
                SET description = ?, completed = ?
                WHERE quick_task_id = ?
            """, (description, completed, quick_task_id))

            # 🔥🔥 KEY FIX: trigger global refresh
            parent = self.parent()
            if parent and hasattr(parent, "refresh_everything"):
                parent.refresh_everything()

        except Exception as e:
            logging.error(f"Error updating quick task: {e}")
            self.show_popup(f"Error updating quick task: {e}")


    def _setup_daily_reset_timer(self):
        """Setup timer for midnight reset of daily tasks"""
        now = QDateTime.currentDateTime()
        next_midnight = QDateTime(now.date().addDays(1), QTime(0, 0))
        msecs = now.msecsTo(next_midnight)

        self.daily_reset_timer.timeout.connect(self._midnight_reset)
        self.daily_reset_timer.start(msecs)

    def _midnight_reset(self):
        """Reset daily tasks at midnight and roll over incomplete tasks"""
        try:
            # Reset all daily recurring to unchecked
            self.db("""
                UPDATE quick_tasks
                SET completed = 0
                WHERE is_recurring = 1
            """)

            # Delete completed one-off quick tasks
            self.db("""
                DELETE FROM quick_tasks
                WHERE is_recurring = 0 AND completed = 1
            """)
            
            # 🆕 Roll over incomplete one-time tasks to next day
            if hasattr(self.main_window, 'weekly_plan_tab'):
                self.main_window.weekly_plan_tab.rollover_incomplete_tasks()

            self.load_quick_tasks()
        except Exception as e:
            logging.error(f"Error during midnight reset: {e}")

        # Reschedule next midnight
        now = QDateTime.currentDateTime()
        next_midnight = QDateTime(now.date().addDays(1), QTime(0, 0))
        self.daily_reset_timer.start(now.msecsTo(next_midnight))

    def _setup_reminder_timer(self):
        """Setup timer for quick task reminders"""
        self.reminder_timer.timeout.connect(self._check_quick_reminders)
        self.reminder_timer.start(60 * 1000)  # every 60 seconds

    def _check_quick_reminders(self):
        """Check for quick task reminders"""
        now = QDateTime.currentDateTime()
        current_time_str = now.toString("HH:mm")
        today_str = now.date().toString("yyyy-MM-dd")

        try:
            rows = self.db("""
                SELECT quick_task_id, description, is_recurring, reset_time, last_checked
                FROM quick_tasks
                WHERE user_id = ?
                  AND reset_time IS NOT NULL
            """, (self.user_id,))

            for quick_task_id, description, is_recurring, reset_time, last_checked in rows:
                if not reset_time:
                    continue
                if reset_time != current_time_str:
                    continue

                # Parse last_checked to avoid duplicate notifications
                notify = False

                if last_checked is None:
                    notify = True
                else:
                    last_dt = QDateTime.fromString(last_checked, "yyyy-MM-dd HH:mm:ss")
                    if is_recurring == 1:
                        # Daily recurring: only once per day
                        if last_dt.isValid() and last_dt.date().toString("yyyy-MM-dd") != today_str:
                            notify = True
                    else:
                        # One-off: only once ever
                        notify = False

                if notify:
                    # Show popup reminder
                    self.show_popup(f"Reminder: {description}")

                    # Update last_checked
                    self.db("""
                        UPDATE quick_tasks
                        SET last_checked = ?
                        WHERE quick_task_id = ?
                    """, (
                        now.toString("yyyy-MM-dd HH:mm:ss"),
                        quick_task_id,
                    ))

        except Exception as e:
            logging.error(f"Error checking quick reminders: {e}")

class MultiDaySelectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Days")
        self.resize(300, 240)

        layout = QVBoxLayout(self)

        label = QLabel("Select which days to add this task to:")
        layout.addWidget(label)

        self.days = {
            "Monday": QCheckBox("Monday"),
            "Tuesday": QCheckBox("Tuesday"),
            "Wednesday": QCheckBox("Wednesday"),
            "Thursday": QCheckBox("Thursday"),
            "Friday": QCheckBox("Friday")
        }

        for cb in self.days.values():
            layout.addWidget(cb)

        btns = QHBoxLayout()
        ok_btn = QPushButton("Add")
        cancel_btn = QPushButton("Cancel")
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)

        layout.addLayout(btns)

    def selected_days(self):
        """Return a list of selected day names."""
        return [day for day, cb in self.days.items() if cb.isChecked()]


class WeeklyPlanTab(QWidget):
    def __init__(self, user_id, execute_query, show_popup, get_theme_colors, quick_tasks_tab, parent=None):
        super().__init__(parent)
        self.user_id = user_id
        self.db = execute_query
        self.show_popup = show_popup
        self.main_window = parent   # parent is MainWindow
        self.parent_window = parent
        self.quick_tasks_tab = quick_tasks_tab
        self.expanded_state = {}  # {plan_id: True/False}
        self.collapsed_days = {}

        # Add this after other initializations
        self._last_past_due_check = ""

        # Call the check (will run on startup)
        QTimer.singleShot(1000, self.check_daily_past_due_tasks)

        # Daily rollover timer (runs at midnight)
        self.daily_rollover_timer = QTimer(self)
        self.daily_rollover_timer.timeout.connect(self.rollover_incomplete_tasks)
        self.setup_daily_rollover_timer()

        # Weekly reset timer
        self.weekly_reset_timer = QTimer(self)
        self.weekly_reset_timer.timeout.connect(self.weekly_reset)
        self.setup_weekly_reset_timer()
        self.daily_notes_cache = {}  # {plan_id: notes}

        self.fix_day_name_discrepancy()
        self.setup_ui()
        # TEST HOTKEY: CTRL+R to refresh weekly plan
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.debug_refresh_weekly_plan)

        self.load_weekly_plan()
        self.apply_weekly_plan_theme()
        self.check_daily_past_due_tasks()  # Add this line
        self.debug_weekly_plan_discrepancy()
        self.load_available_tasks()
        self.add_past_due_to_weekly_plan()
        self.load_weekly_plan()

        # Enable double-click on day items
        for day_list in self.day_columns.values():
            if isinstance(day_list, QListWidget):
                day_list.itemDoubleClicked.connect(self.on_day_item_double_clicked)

        # Excel auto-update timer
        self.excel_timer = QTimer(self)
        self.excel_timer.timeout.connect(self.auto_update_excel)
        self.excel_timer.start(300000)  # 5 minutes = 300,000 ms
        
        # Track last export to avoid unnecessary updates
        self.last_export_hash = None

    def debug_refresh_weekly_plan(self):
        print("DEBUG: Manual weekly refresh triggered")

        self.inject_weekly_recurring_tasks()
        self.load_weekly_plan()


    def fix_day_name_discrepancy(self):
        """Fix the day name mismatch between database and UI"""
        try:
            print("=== FIXING DAY NAME DISCREPANCY ===")
            
            # Map of incorrect day names to correct ones
            day_name_fixes = {
                "MON": "Monday",
                "TUES": "Tuesday", 
                "WED": "Wednesday",
                "THURS": "Thursday",
                "FRI": "Friday",
                "SAT": "Saturday", 
                "SUN": "Sunday"
            }
            
            # Get all unique day names currently in database
            current_days = self.db("""
                SELECT DISTINCT day_of_week FROM weekly_plan WHERE user_id = ?
            """, (self.user_id,))
            
            print("Current day names in database:")
            for day, in current_days:
                print(f"  '{day}'")
                
            # Fix any incorrect day names
            fixed_count = 0
            for wrong_day, correct_day in day_name_fixes.items():
                result = self.db("""
                    UPDATE weekly_plan 
                    SET day_of_week = ? 
                    WHERE user_id = ? AND day_of_week = ?
                """, (correct_day, self.user_id, wrong_day))
                
                if result and result.rowcount() > 0:
                    fixed_count += result.rowcount()
                    print(f"Fixed {result.rowcount()} entries from '{wrong_day}' to '{correct_day}'")
            
            print(f"=== FIXED {fixed_count} DAY NAME ENTRIES ===")
            
            # Verify fix
            if fixed_count > 0:
                updated_days = self.db("""
                    SELECT DISTINCT day_of_week FROM weekly_plan WHERE user_id = ?
                """, (self.user_id,))
                
                print("Day names after fix:")
                for day, in updated_days:
                    print(f"  '{day}'")
                    
        except Exception as e:
            print(f"Error fixing day names: {e}")

    def debug_weekly_plan_discrepancy(self):
        """Debug why tasks are in database but not showing in UI"""
        try:
            print("=== DEBUG: WEEKLY PLAN DISCREPANCY INVESTIGATION ===")
            
            # 1. Get ALL weekly plan entries from database
            db_entries = self.db("""
                SELECT wp.plan_id, wp.day_of_week, wp.task_id, wp.quick_task_id,
                    COALESCE(t.task_name, qt.description) AS item_name,
                    wp.completed, wp.position
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id = ?
                ORDER BY wp.day_of_week, wp.position
            """, (self.user_id,))
            
            print(f"Database has {len(db_entries)} weekly plan entries:")
            for plan_id, day, task_id, quick_id, name, completed, pos in db_entries:
                item_type = "TASK" if task_id else "QUICK_TASK"
                print(f"  DB: {day} pos{pos}: {name} ({item_type}) - completed: {completed}")
            
            # 2. Check what the UI is actually displaying
            print("\nUI Display Status:")
            for day_name, day_list in self.day_columns.items():
                count = day_list.count()
                print(f"  {day_name}: {count} items displayed")
                
                # List each item in the UI
                for i in range(count):
                    item = day_list.item(i)
                    if item:
                        data = item.data(Qt.UserRole)
                        if data:
                            print(f"    UI Item {i}: {data.get('type')} id:{data.get('id')} plan_id:{data.get('plan_id')}")
                        else:
                            print(f"    UI Item {i}: NO DATA")
            
            # 3. Look for specific missing tasks
            print("\nLooking for tasks that are in DB but not in UI:")
            missing_tasks = []
            for plan_id, day, task_id, quick_id, name, completed, pos in db_entries:
                found_in_ui = False
                
                # Check if this plan_id exists in any day's UI
                for day_name, day_list in self.day_columns.items():
                    for i in range(day_list.count()):
                        item = day_list.item(i)
                        if item and item.data(Qt.UserRole):
                            item_plan_id = item.data(Qt.UserRole).get('plan_id')
                            if item_plan_id == plan_id:
                                found_in_ui = True
                                break
                    if found_in_ui:
                        break
                
                if not found_in_ui:
                    missing_tasks.append((plan_id, day, name))
                    print(f"  MISSING: plan_id {plan_id} - {name} should be in {day}")
            
            print(f"=== FOUND {len(missing_tasks)} MISSING TASKS IN UI ===")
            return missing_tasks
            
        except Exception as e:
            print(f"DEBUG error: {e}")
            return []
    
    def debug_weekly_plan_contents(self):
        """Debug method to show current weekly plan contents"""
        try:
            contents = self.db("""
                SELECT wp.day_of_week, t.task_name, t.due_date, wp.completed
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                WHERE wp.user_id = ?
                ORDER BY wp.day_of_week, wp.position
            """, (self.user_id,))
            
            print("DEBUG: Current Weekly Plan Contents:")
            for day, task, due, completed in contents:
                status = "✅" if completed else "⏳"
                print(f"  {day}: {task} (Due: {due}) {status}")
        except Exception as e:
            print(f"DEBUG error: {e}")   

    def _extract_plain_comments(self, raw):
        """Extract readable text from HTML or fallback to plain text."""
        if not raw:
            return ""

        try:
            # Remove HTML tags
            cleaned = re.sub('<[^<]+?>', '', raw)

            # Convert HTML newline breaks to actual \n
            cleaned = cleaned.replace("&nbsp;", " ").replace("<br>", "\n").replace("<br/>", "\n")

            return cleaned.strip()
        except:
            return raw


    def export_weekly_plan_simple(self):
        """Export weekly plan with proper notes, muted day colors, separators, and
        completion timestamps pulled ONLY from quick_tasks.last_checked."""
        try:
            today = QDate.currentDate()
            day_of_week = today.dayOfWeek()

            # -----------------------------
            # SUNDAY RESET
            # -----------------------------
            if day_of_week == 7:
                try:
                    if os.path.exists("weekly_plan_simple.xlsx"):
                        self.archive_completed_tasks()
                        os.remove("weekly_plan_simple.xlsx")
                        return "weekly_plan_simple.xlsx"
                except Exception as e:
                    print(f"SUNDAY CLEAR ERROR: {e}")

            # -----------------------------
            # COMPLETION HISTORY TAB (unchanged)
            # -----------------------------
            completion_stats = self.db("""
                SELECT task_name, COUNT(*), GROUP_CONCAT(completed_date)
                FROM tasks
                WHERE user_id = ? AND completed_date IS NOT NULL
                GROUP BY task_name
            """, (self.user_id,))

            # -----------------------------
            # WEEKLY PLAN (CORE QUERY)
            # -----------------------------
            # COMPLETION DATE RULE:
            # - ALWAYS use quick_tasks.last_checked
            #
            plan_data = self.db("""
                SELECT
                    wp.day_of_week,
                    COALESCE(t.task_name, qt.description) AS item_name,

                    -- Weekly Plan Notes stored in weekly_plan table
                    COALESCE(wp.notes, '') AS weekly_notes,

                    -- Pull comments from task table, "N/A" for quick tasks
                    CASE
                        WHEN wp.task_id IS NOT NULL THEN COALESCE(t.comments, '')
                        ELSE 'N/A'
                    END AS comments,

                    COALESCE(t.due_date, '') AS due_date,
                    wp.completed,

                    -- ✔ COMPLETION DATE ALWAYS FROM quick_tasks.last_checked
                    qt.last_checked AS completion_date,

                    CASE
                        WHEN wp.task_id IS NOT NULL THEN 'Main Task'
                        WHEN wp.quick_task_id IS NOT NULL THEN 'Quick Task'
                        ELSE 'Unknown'
                    END AS task_type

                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id = ?
                ORDER BY
                    CASE wp.day_of_week
                        WHEN 'Monday' THEN 1
                        WHEN 'Tuesday' THEN 2
                        WHEN 'Wednesday' THEN 3
                        WHEN 'Thursday' THEN 4
                        WHEN 'Friday' THEN 5
                        WHEN 'Saturday' THEN 6
                        WHEN 'Sunday' THEN 7
                    END,
                    wp.position
            """, (self.user_id,))

            if not plan_data:
                return None

            # -----------------------------
            # BUILD DATAFRAME
            # -----------------------------
            df = pd.DataFrame(plan_data, columns=[
                'Day', 'Task/Filing Name', 'Notes', 'Comments',
                'Due Date', 'Completed', 'Completion Date', 'Task Type'
            ])

            # Extract plain text from comments
            df["Comments"] = df["Comments"].astype(str)
            df["Notes"] = df["Notes"].astype(str)

            # Add editable fields
            df["Planned Time"] = ""
            df["Actual Time"] = ""

            df = df[['Day', 'Task/Filing Name', 'Notes', 'Comments',
                    'Due Date', 'Planned Time', 'Actual Time',
                    'Completed', 'Completion Date', 'Task Type']]

            file_path = "weekly_plan_simple.xlsx"

            # -----------------------------
            # WRITE TO EXCEL
            # -----------------------------
            with pd.ExcelWriter(file_path, engine='openpyxl') as writer:

                # MAIN WEEKLY PLAN SHEET
                df.to_excel(writer, sheet_name="Weekly Plan", index=False)

                # COMPLETION HISTORY SHEET
                if completion_stats:
                    ch = pd.DataFrame(
                        completion_stats,
                        columns=["Task Name", "Times Completed", "Completion Dates"]
                    )
                else:
                    ch = pd.DataFrame(columns=["Task Name", "Times Completed", "Completion Dates"])

                ch.to_excel(writer, sheet_name="Completion History", index=False)

                # Now apply Excel formatting
                workbook = writer.book
                ws = writer.sheets["Weekly Plan"]

                # ----------------------------------------------
                # HEADER FORMATTING
                # ----------------------------------------------
                header_font = Font(bold=True, color="FFFFFF")
                header_fill = PatternFill("solid", fgColor="2E3440")

                for col in range(1, 11):
                    cell = ws.cell(1, col)
                    cell.font = header_font
                    cell.fill = header_fill
                    cell.alignment = Alignment(horizontal='center')

                # Column widths
                widths = {
                    1: 12, 2: 35, 3: 25, 4: 25,
                    5: 12, 6: 15, 7: 15,
                    8: 12, 9: 18, 10: 12
                }
                for col, width in widths.items():
                    ws.column_dimensions[chr(64 + col)].width = width

                # ----------------------------------------------
                # DAY COLOR BLOCKS + SEPARATORS
                # ----------------------------------------------
                day_colors = {
                    "Monday": "F3F3F3",
                    "Tuesday": "F8F2E8",
                    "Wednesday": "E9F7EF",
                    "Thursday": "E8F1FA",
                    "Friday": "F5EAF7",
                    "Saturday": "ECECEC",
                    "Sunday": "ECECEC",
                }

                current_day = None

                for row in range(2, len(df) + 2):
                    day_name = ws.cell(row=row, column=1).value

                    # Separator line between days
                    if day_name != current_day:
                        if current_day is not None:  # Not first day
                            for col in range(1, 11):
                                ws.cell(row=row, column=col).border = Border(
                                    top=Side(style='thick', color="000000")
                                )
                        current_day = day_name

                    row_fill = PatternFill("solid", fgColor=day_colors.get(current_day, "FFFFFF"))

                    for col in range(1, 11):
                        ws.cell(row=row, column=col).fill = row_fill

                    # ----------------------------------------------
                    # ✔ COMPLETED COLUMN (ONLY COLUMN H)
                    # ----------------------------------------------
                    completed_val = ws.cell(row=row, column=8).value
                    status_cell = ws.cell(row=row, column=8)

                    if completed_val == 1:
                        status_cell.value = "✅"
                        status_cell.fill = PatternFill("solid", fgColor="C6E7C8")  # muted green
                    else:
                        status_cell.value = "⏳"
                        status_cell.fill = PatternFill("solid", fgColor="F7D6D6")  # muted red

            return file_path

        except Exception as e:
            logging.error(f"Error exporting weekly plan simple: {e}")
            return None


    def archive_completed_tasks(self):
        """Archive completed tasks using current date as completion timestamp"""
        try:
            # Get completed tasks from weekly_plan and use current date as completion date
            completed_tasks = self.db("""
                SELECT 
                    COALESCE(t.task_name, qt.description) AS task_name,
                    CASE 
                        WHEN wp.task_id IS NOT NULL THEN 'Main Task'
                        WHEN wp.quick_task_id IS NOT NULL THEN 'Quick Task'
                        ELSE 'Unknown'
                    END AS task_type,
                    COALESCE(t.frequency, 'One-time') AS frequency,
                    datetime('now') AS completion_date,  -- Use current date/time
                    wp.day_of_week,
                    wp.notes
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id = ? AND wp.completed = 1
                ORDER BY wp.day_of_week
            """, (self.user_id,))
            
            if not completed_tasks:
                return
            
            # Create archive DataFrame
            archive_df = pd.DataFrame(completed_tasks, columns=[
                'Task Name', 'Type', 'Frequency', 'Completion Date', 'Day Completed', 'Notes'
            ])
            
            # Archive file path with timestamp
            archive_path = f"task_completion_archive_{QDate.currentDate().toString('yyyy_MM_dd')}.xlsx"
            
            # Check if archive file already exists for today
            if os.path.exists(archive_path):
                # Append to existing file
                with pd.ExcelWriter(archive_path, engine='openpyxl', mode='a', if_sheet_exists='replace') as writer:
                    archive_df.to_excel(writer, sheet_name='Completed Tasks', index=False)
            else:
                # Create new archive file
                with pd.ExcelWriter(archive_path, engine='openpyxl') as writer:
                    archive_df.to_excel(writer, sheet_name='Completed Tasks', index=False)
            
            print(f"Completed tasks archived to: {archive_path}")
            
        except Exception as e:
            logging.error(f"Error archiving completed tasks: {e}")

    def manual_export_excel(self):
        """Manual Excel export - use the enhanced version"""
        file_path = self.export_weekly_plan_simple()  # Use enhanced version
        if file_path:
            today = QDate.currentDate()
            if today.dayOfWeek() == 7:  # Sunday
                self.show_popup("Weekly plan cleared (Sunday reset)\nCompleted tasks archived to separate file.")
            else:
                self.show_popup(f"Weekly plan exported to:\n{file_path}\n\nIncludes completion tracking!")
            
            # Show preview of what was exported
            preview_data = self.db("""
                SELECT day_of_week, 
                    COALESCE(t.task_name, qt.description) as task_name,
                    wp.completed
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id = ?
                ORDER BY day_of_week, wp.position
                LIMIT 10
            """, (self.user_id,))
            
            preview_text = "First few tasks:\n"
            for day, task, completed in preview_data:
                status = "✅" if completed else "⏳"
                preview_text += f"{day}: {task} {status}\n"
            
            self.show_popup(f"{preview_text}\nFile: {file_path}")
            
            # Optionally open the file
            reply = QMessageBox.question(
                self, "Open Excel File", 
                "Would you like to open the Excel file now?",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(file_path))
        else:
            self.show_popup("Error exporting to Excel")

    def auto_update_excel(self):
        """Auto-update Excel file every 5 minutes if changes detected"""
        try:
            current_hash = self.get_weekly_plan_hash()
            
            # Only export if data has changed
            if current_hash != self.last_export_hash:
                file_path = self.export_weekly_plan_to_excel()
                if file_path:
                    print(f"Auto-updated Excel file: {file_path}")
                    self.last_export_hash = current_hash
                else:
                    print("Excel export failed")
            else:
                print("No changes detected, skipping Excel update")
                
        except Exception as e:
            logging.error(f"Error in auto Excel update: {e}")

    def get_weekly_plan_hash(self):
        """Generate hash of current weekly plan data to detect changes"""
        try:
            data = self.db("""
                SELECT 
                    day_of_week, position, task_id, quick_task_id, 
                    completed, notes, plan_id
                FROM weekly_plan 
                WHERE user_id = ?
                ORDER BY plan_id
            """, (self.user_id,))
            
            # Create a simple hash of the data
            import hashlib
            data_str = str(data)
            return hashlib.md5(data_str.encode()).hexdigest()
            
        except Exception as e:
            logging.error(f"Error generating weekly plan hash: {e}")
            return None

    def apply_weekly_plan_theme(self):
        theme = self.main_window.get_theme_colors()

        self.setStyleSheet(f"""
            QWidget {{
                background-color: {theme['card_background']};
                color: {theme['text_color']};
                font-family: 'Segoe UI';
            }}

            QLabel {{
                color: {theme['text_color']};
                background-color: transparent;
            }}

            QPushButton {{
                background-color: {theme['card_background']};
                color: {theme['text_color']};
                border-radius: 8px;
                border: 1px solid {theme['border_color']};
            }}

            QPushButton:hover {{
                background-color: {theme['selected_background']};
                color: {theme['selected_text_color']};
            }}

            QListWidget {{
                background-color: {theme['card_background']};
                color: {theme['text_color']};
                border: 1px solid {theme['border_color']};
            }}

            QListWidget::item:selected {{
                background-color: {theme['selected_background']};
                color: {theme['selected_text_color']};
            }}

            QScrollArea {{
                background-color: {theme['card_background']};
            }}
        """)


    def update_day_column_states(self):
        """Collapse past days, highlight today, allow click-to-toggle."""
        today_index = QDate.currentDate().dayOfWeek()  # 1=Mon ... 7=Sun
        days_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

        for i, day in enumerate(days_order, start=1):
            widget = self.day_widgets[day]
            task_list = self.day_columns[day]
            header = widget.findChild(QLabel)  # day header at top

            # Make header clickable
            header.mousePressEvent = lambda e, d=day: self.toggle_day_column(d)

            # --- TODAY ---
            if i == today_index:
                widget.setMinimumWidth(260)
                widget.setMaximumWidth(260)
                widget.setStyleSheet("""
                    QWidget#dayColumn {
                        border: 2px solid #38BDF8;
                        border-radius: 16px;
                    }
                """)
                task_list.show()
                self.collapsed_days[day] = False
                continue

            # --- FUTURE DAYS ---
            if i > today_index:
                widget.setMinimumWidth(260)
                widget.setMaximumWidth(260)
                widget.setStyleSheet("""
                    QWidget#dayColumn {
                        border-radius: 16px;
                    }
                """)
                task_list.show()
                self.collapsed_days[day] = False
                continue

            # --- PAST DAYS (auto-collapse unless user expanded manually) ---
            if self.collapsed_days.get(day, False):
                # collapsed
                widget.setMinimumWidth(70)
                widget.setMaximumWidth(70)
                task_list.hide()
                widget.setStyleSheet("""
                    QWidget#dayColumn {
                        background-color: #1E293B;
                        border: 1px solid #334155;
                        border-radius: 12px;
                    }
                """)
            else:
                # expanded
                widget.setMinimumWidth(260)
                widget.setMaximumWidth(260)
                task_list.show()
                widget.setStyleSheet("""
                    QWidget#dayColumn {
                        border-radius: 16px;
                    }
                """)

    def toggle_day_column(self, day):
        """User manually expands/collapses a past day."""
        today_index = QDate.currentDate().dayOfWeek()
        days_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        day_index = days_order.index(day) + 1

        # Only past days are collapsible
        if day_index < today_index:
            self.collapsed_days[day] = not self.collapsed_days[day]
            self.update_day_column_states()



    def _get_theme_palette(self):
        theme = self.main_window.get_theme_colors() or {}

        bg = theme.get("background", "#0B1120")
        surface = theme.get("card_background", "#020617")
        surface_alt = theme.get("surface_alt", "#020617")
        border = theme.get("border_color", "#1E293B")
        text = theme.get("text_color", "#E5E7EB")
        muted = theme.get("muted_text", "#9CA3AF")
        accent = theme.get("accent", "#38BDF8")
        accent_soft = theme.get("accent_soft", "#0EA5E9")
        danger = theme.get("danger", "#EF4444")
        sidebar_bg = theme.get("sidebar_background", "rgba(15,23,42,245)")
        chip_bg = theme.get("chip_background", "#111827")

        return {
            "bg": bg,
            "surface": surface,
            "surface_alt": surface_alt,
            "border": border,
            "text": text,
            "muted": muted,
            "accent": accent,
            "accent_soft": accent_soft,
            "danger": danger,
            "sidebar_bg": sidebar_bg,
            "chip_bg": chip_bg,
        }


    # ---------------- EXISTING LOGIC BELOW (VISUALS UPGRADED ONLY) ----------------

    def setup_daily_rollover_timer(self):
        """Setup timer to run daily rollover at midnight."""
        now = QDateTime.currentDateTime()
        
        # Calculate milliseconds until next midnight
        next_midnight = QDateTime(now.date().addDays(1), QTime(0, 0))
        msecs_until_midnight = now.msecsTo(next_midnight)
        
        # Start timer
        self.daily_rollover_timer.start(msecs_until_midnight)
        print(f"Daily rollover scheduled for: {next_midnight.toString('yyyy-MM-dd hh:mm:ss')}")
    

    def setup_weekly_reset_timer(self):
        """Setup timer to reset weekly plan every Sunday at midnight"""
        now = QDateTime.currentDateTime()
        
        # FIRST: Check if we missed a reset (app was closed over weekend)
        self.check_missed_weekly_reset()
        
        # THEN: Setup the next timer as before
        # Find next Sunday
        days_until_sunday = 7 - now.date().dayOfWeek()
        if days_until_sunday == 0:  # If today is Sunday
            days_until_sunday = 7

        next_sunday = now.date().addDays(days_until_sunday)
        next_reset = QDateTime(next_sunday, QTime(0, 0))  # Sunday at midnight

        # Calculate milliseconds until next reset
        msecs_until_reset = now.msecsTo(next_reset)

        print(f"Next weekly reset scheduled for: {next_reset.toString('yyyy-MM-dd hh:mm:ss')}")
        print(f"Milliseconds until reset: {msecs_until_reset}")

        # Start the timer
        self.weekly_reset_timer.start(msecs_until_reset)

    def check_missed_weekly_reset(self):
        """Check if a weekly reset was missed while app was closed"""
        try:
            # Get the last reset date from settings or database
            last_reset_str = self.db("""
                SELECT preference_value FROM user_preferences 
                WHERE user_id = ? AND preference_name = 'last_weekly_reset'
            """, (self.user_id,))
            
            last_reset_date = None
            if last_reset_str and last_reset_str[0][0]:
                last_reset_date = QDate.fromString(last_reset_str[0][0], "yyyy-MM-dd")
            
            today = QDate.currentDate()
            
            # If no last reset date, set it to today and don't reset
            if not last_reset_date or not last_reset_date.isValid():
                self.db("""
                    INSERT OR REPLACE INTO user_preferences 
                    (user_id, preference_name, preference_value) 
                    VALUES (?, 'last_weekly_reset', ?)
                """, (self.user_id, today.toString("yyyy-MM-dd")))
                return
            
            # Check if we're on a new week (Sunday or Monday)
            current_week = today.year() * 100 + today.weekNumber()[0]  # yyyyww format
            last_reset_week = last_reset_date.year() * 100 + last_reset_date.weekNumber()[0]
            
            # If it's a new week AND (it's Sunday or Monday), do the reset
            if current_week > last_reset_week and today.dayOfWeek() in [1, 7]:  # Monday or Sunday
                print(f"Missed weekly reset detected! Last: {last_reset_date.toString('yyyy-MM-dd')}, Today: {today.toString('yyyy-MM-dd')}")
                self.weekly_reset()
            
            # Update last reset date
            self.db("""
                INSERT OR REPLACE INTO user_preferences 
                (user_id, preference_name, preference_value) 
                VALUES (?, 'last_weekly_reset', ?)
            """, (self.user_id, today.toString("yyyy-MM-dd")))
            
        except Exception as e:
            logging.error(f"Error checking missed weekly reset: {e}")

    def weekly_reset(self):
        """SMART weekly reset - NEVER clears the pending bucket."""
        try:
            print("=== SMART WEEKLY RESET START ===")
            
            # 1️⃣ Clear ALL checkboxes for recurring tasks (weekly and daily)
            # BUT NOT for tasks in Pending bucket!
            self.db("""
                UPDATE weekly_plan 
                SET completed = 0 
                WHERE user_id = ? 
                AND day_of_week != 'Pending'  -- ⬅️ CRITICAL: DON'T TOUCH PENDING
                AND (
                    -- Weekly recurring tasks
                    task_id IN (SELECT task_id FROM tasks WHERE user_id = ? AND LOWER(frequency) = 'weekly')
                    OR
                    -- Daily recurring quick tasks
                    quick_task_id IN (SELECT quick_task_id FROM quick_tasks WHERE user_id = ? AND is_recurring = 1)
                )
            """, (self.user_id, self.user_id, self.user_id))
            print("  Cleared checkboxes for all recurring tasks (except Pending)")
            
            # 2️⃣ Remove completed weekly recurring tasks (keep only upcoming)
            # Get all completed weekly recurring tasks (EXCLUDING PENDING)
            completed_weekly = self.db("""
                SELECT wp.plan_id, t.task_id, t.due_date
                FROM weekly_plan wp
                JOIN tasks t ON wp.task_id = t.task_id
                WHERE wp.user_id = ?
                AND wp.day_of_week != 'Pending'  -- ⬅️ DON'T TOUCH PENDING
                AND LOWER(t.frequency) = 'weekly'
                AND wp.completed = 1
            """, (self.user_id,))
            
            for plan_id, task_id, due_date in completed_weekly:
                # Check if there's a future instance this week
                today = QDate.currentDate()
                due_qdate = QDate.fromString(due_date, "yyyy-MM-dd") if due_date else None
                
                if due_qdate and due_qdate.isValid():
                    days_since = today.daysTo(due_qdate)
                    if days_since < 0:  # Past due (should already be in Monday)
                        # Keep it if it's in Monday (past due handling)
                        wp_check = self.db("""
                            SELECT day_of_week FROM weekly_plan WHERE plan_id = ?
                        """, (plan_id,))
                        if wp_check and wp_check[0][0] != "Monday":
                            self.db("DELETE FROM weekly_plan WHERE plan_id = ?", (plan_id,))
                            print(f"  Removed past completed weekly task (ID: {task_id})")
                    elif days_since >= 7:  # More than a week away (shouldn't be in this week)
                        self.db("DELETE FROM weekly_plan WHERE plan_id = ?", (plan_id,))
                        print(f"  Removed future weekly task not due this week (ID: {task_id})")
            
            # 3️⃣ Move incomplete non-recurring tasks to Monday (EXCLUDING PENDING)
            incomplete_tasks = self.db("""
                SELECT wp.plan_id, wp.task_id, wp.quick_task_id, wp.day_of_week, 
                    COALESCE(t.task_name, qt.description) as item_name,
                    wp.notes, wp.position, 
                    CASE WHEN t.frequency IS NOT NULL THEN 'task' ELSE 'quick_task' END as item_type
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id = ? 
                AND wp.day_of_week != 'Pending'  -- ⬅️ DON'T MOVE PENDING TASKS
                AND wp.completed = 0
                AND (
                    -- Non-recurring tasks
                    (t.task_id IS NOT NULL AND LOWER(t.frequency) NOT IN ('weekly', 'daily'))
                    OR
                    -- Non-recurring quick tasks
                    (qt.quick_task_id IS NOT NULL AND qt.is_recurring = 0)
                    OR
                    -- One-time quick tasks
                    (qt.quick_task_id IS NOT NULL AND (qt.is_recurring IS NULL OR qt.is_recurring = 0))
                )
            """, (self.user_id,))
            
            if incomplete_tasks:
                print(f"  Found {len(incomplete_tasks)} incomplete non-recurring tasks to preserve")
                
                # Reset positions for Monday
                monday_count = self.db("""
                    SELECT COUNT(*) FROM weekly_plan 
                    WHERE user_id = ? AND day_of_week = 'Monday'
                """, (self.user_id,))[0][0]
                
                # Move each incomplete task to Monday
                for i, task in enumerate(incomplete_tasks):
                    plan_id, task_id, quick_id, old_day, name, notes, old_pos, item_type = task
                    
                    # Update to Monday, preserve completion status (0)
                    self.db("""
                        UPDATE weekly_plan 
                        SET day_of_week = 'Monday', position = ?, 
                            notes = CONCAT('Carried over from ', ?, ': ', COALESCE(notes, ''))
                        WHERE plan_id = ?
                    """, (monday_count + i + 1, old_day, plan_id))
                    print(f"  Moved '{name}' from {old_day} to Monday")
            
            # 4️⃣ Clear completed one-time tasks (non-recurring) - NOT FROM PENDING
            self.db("""
                DELETE FROM weekly_plan 
                WHERE user_id = ? 
                AND day_of_week != 'Pending'  -- ⬅️ NEVER DELETE FROM PENDING
                AND completed = 1
                AND (
                    -- Completed non-recurring tasks
                    (task_id IN (SELECT task_id FROM tasks WHERE user_id = ? AND LOWER(frequency) NOT IN ('weekly', 'daily')))
                    OR
                    -- Completed non-recurring quick tasks
                    (quick_task_id IN (SELECT quick_task_id FROM quick_tasks WHERE user_id = ? AND (is_recurring = 0 OR is_recurring IS NULL)))
                )
            """, (self.user_id, self.user_id, self.user_id))
            print("  Cleared completed one-time tasks (except Pending)")
            
            # 5️⃣ Handle past due weekly tasks (move to Monday) - NOT FROM PENDING
            today = QDate.currentDate()
            start_of_week = today.addDays(-today.dayOfWeek() + 1)  # Monday of current week
            
            past_due_weekly = self.db("""
                SELECT wp.plan_id, t.task_id, t.task_name, t.due_date
                FROM weekly_plan wp
                JOIN tasks t ON wp.task_id = t.task_id
                WHERE wp.user_id = ?
                AND wp.day_of_week != 'Pending'  -- ⬅️ DON'T MOVE PENDING TASKS
                AND LOWER(t.frequency) = 'weekly'
                AND t.due_date < ?
                AND wp.completed = 0
                AND wp.day_of_week != 'Monday'
            """, (self.user_id, start_of_week.toString("yyyy-MM-dd")))
            
            for plan_id, task_id, task_name, due_date in past_due_weekly:
                # Move to Monday
                new_position = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1
                    FROM weekly_plan
                    WHERE user_id = ? AND day_of_week = 'Monday'
                """, (self.user_id,))[0][0]
                
                self.db("""
                    UPDATE weekly_plan 
                    SET day_of_week = 'Monday', position = ?,
                        notes = CONCAT('Past due from ', due_date, ': ', COALESCE(notes, ''))
                    WHERE plan_id = ?
                """, (new_position, plan_id))
                print(f"  Moved past due weekly task '{task_name}' to Monday")
            
            # 6️⃣ Re-inject weekly recurring tasks for new week
            self.inject_weekly_recurring_tasks()
            
            # 7️⃣ Reload everything
            self.load_weekly_plan()
            self.load_available_tasks()
            
            # 8️⃣ Show summary
            incomplete_count = len(incomplete_tasks) if incomplete_tasks else 0
            past_due_count = len(past_due_weekly) if past_due_weekly else 0
            
            summary_msg = f"""Weekly reset complete!
            
            • Recurring tasks: Checkboxes cleared (Pending preserved)
            • Incomplete tasks moved to Monday: {incomplete_count}
            • Past due weekly tasks moved: {past_due_count}
            • Pending Bucket: Untouched
            • New recurring tasks injected for this week
            
            Ready for the new week! 🗓️"""
            
            self.show_popup(summary_msg)
            
            # 9️⃣ Reschedule for next Sunday
            self.setup_weekly_reset_timer()

        except Exception as e:
            logging.error(f"Error during weekly reset: {e}")
            print(f"Reset error: {e}")

    def create_pending_bucket_section(self):
        """Create a collapsible Pending Bucket section that accepts drags."""
        try:
            palette = self._get_theme_palette()
            surface = palette["surface"]
            border = palette["border"]
            text = palette["text"]
            accent = palette["accent"]
            
            # Container
            pending_container = QWidget()
            pending_container.setObjectName("pendingBucket")
            pending_container.setAcceptDrops(True)  # Enable drag drops
            
            pending_container.setStyleSheet(f"""
                QWidget#pendingBucket {{
                    background-color: {surface};
                    border: 2px dashed {border};
                    border-radius: 12px;
                    padding: 10px;
                    margin: 10px 0px;
                }}
            """)
            
            layout = QVBoxLayout(pending_container)
            layout.setContentsMargins(10, 10, 10, 10)
            layout.setSpacing(8)
            
            # Header with visible notes button
            header_layout = QHBoxLayout()
            
            # Toggle button
            self.pending_toggle_btn = QPushButton("▼ Pending Bucket")
            self.pending_toggle_btn.setFixedSize(140, 30)
            self.pending_toggle_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {accent};
                    color: white;
                    border: none;
                    border-radius: 6px;
                    font-weight: bold;
                    font-size: 12px;
                }}
                QPushButton:hover {{
                    background-color: #81A1C1;
                }}
            """)
            self.pending_toggle_btn.clicked.connect(self.toggle_pending_bucket)
            header_layout.addWidget(self.pending_toggle_btn)
            
            # VISIBLE Notes/Edit button
            self.pending_notes_btn = QPushButton("📝 Edit/Notes")
            self.pending_notes_btn.setFixedSize(100, 30)
            self.pending_notes_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {palette.get("accent_soft", "#5E81AC")};
                    color: white;
                    border: none;
                    border-radius: 6px;
                    font-size: 11px;
                }}
                QPushButton:hover {{
                    background-color: {palette.get("accent", "#4C6793")};
                }}
            """)
            self.pending_notes_btn.clicked.connect(self.show_pending_bucket_notes)
            self.pending_notes_btn.setToolTip("Edit tasks or add notes in Pending Bucket")
            header_layout.addWidget(self.pending_notes_btn)
            
            header_layout.addStretch()
            
            # Add Task button
            add_pending_btn = QPushButton("+ Add to Pending")
            add_pending_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {accent};
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 6px 12px;
                    font-size: 12px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: #81A1C1;
                }}
            """)
            add_pending_btn.clicked.connect(lambda: self.show_add_task_dialog("Pending"))
            header_layout.addWidget(add_pending_btn)
            
            # Move to Day button
            move_to_day_btn = QPushButton("Move to Day...")
            move_to_day_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {palette.get("accent_soft", "#81A1C1")};
                    color: white;
                    border: none;
                    border-radius: 6px;
                    padding: 6px 12px;
                    font-size: 12px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: {palette.get("accent", "#5E81AC")};
                }}
            """)
            move_to_day_btn.clicked.connect(self.move_pending_to_day)
            header_layout.addWidget(move_to_day_btn)
            
            layout.addLayout(header_layout)
            
            # Pending tasks list with drag-drop enabled
            self.pending_tasks_list = QListWidget()
            self.pending_tasks_list.setObjectName("pendingTasksList")
            self.pending_tasks_list.setDragDropMode(QListWidget.DragDrop)
            self.pending_tasks_list.setAcceptDrops(True)
            self.pending_tasks_list.setDefaultDropAction(Qt.MoveAction)
            
            # Custom drop event for pending bucket
            self.pending_tasks_list.dropEvent = lambda event: self.handle_pending_drop_event(event)
            
            self.pending_tasks_list.setStyleSheet(f"""
                QListWidget#pendingTasksList {{
                    background-color: {palette.get("surface_alt", "#2E3440")};
                    border: 2px dashed {border};
                    border-radius: 8px;
                    padding: 6px;
                    color: {text};
                    min-height: 100px;
                    max-height: 300px;
                }}
                QListWidget::item {{
                    background-color: {palette.get("card_background", "#3B4252")};
                    border-radius: 6px;
                    border: 1px solid {border};
                    padding: 8px;
                    margin: 4px;
                }}
                QListWidget::item:hover {{
                    border-color: {accent};
                }}
            """)
            
            # Context menu for pending items
            self.pending_tasks_list.setContextMenuPolicy(Qt.CustomContextMenu)
            self.pending_tasks_list.customContextMenuRequested.connect(
                lambda pos: self.show_pending_context_menu(pos)
            )
            
            self.pending_tasks_list.hide()  # Start collapsed
            
            layout.addWidget(self.pending_tasks_list)
            
            # Drop hint label
            drop_hint = QLabel("✨ Drag tasks here to move to Pending Bucket")
            drop_hint.setAlignment(Qt.AlignCenter)
            drop_hint.setStyleSheet(f"""
                QLabel {{
                    color: {palette.get("muted", "#9CA3AF")};
                    font-size: 11px;
                    font-style: italic;
                    padding: 5px;
                }}
            """)
            layout.addWidget(drop_hint)
            
            return pending_container
            
        except Exception as e:
            logging.error(f"Error creating pending bucket: {e}")
            return QLabel("Pending bucket could not be created")

    def show_pending_bucket_notes(self):
        """Show/edit notes for all tasks in pending bucket."""
        try:
            if not hasattr(self, 'pending_tasks_list') or self.pending_tasks_list.count() == 0:
                self.show_popup("Pending Bucket is empty")
                return
            
            # Get all pending tasks
            pending_tasks = self.db("""
                SELECT wp.plan_id, wp.notes, 
                    COALESCE(t.task_name, qt.description) as item_name
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id = ? AND wp.day_of_week = 'Pending'
                ORDER BY wp.position
            """, (self.user_id,))
            
            if not pending_tasks:
                return
            
            # Create dialog
            dialog = QDialog(self)
            dialog.setWindowTitle("Pending Bucket Notes")
            dialog.resize(500, 400)
            
            layout = QVBoxLayout(dialog)
            
            # Title
            title = QLabel(f"📥 Pending Bucket ({len(pending_tasks)} tasks)")
            title.setStyleSheet("font-size: 14px; font-weight: bold; color: #88C0D0;")
            layout.addWidget(title)
            
            # Scroll area for all tasks
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll_widget = QWidget()
            scroll_layout = QVBoxLayout(scroll_widget)
            scroll_layout.setSpacing(10)
            
            # Store note edits for each task
            note_edits = {}
            
            for plan_id, notes, item_name in pending_tasks:
                # Task frame
                frame = QFrame()
                frame.setFrameStyle(QFrame.Box)
                frame.setStyleSheet("""
                    QFrame {
                        background-color: #3B4252;
                        border: 1px solid #4C566A;
                        border-radius: 5px;
                        padding: 8px;
                    }
                """)
                
                frame_layout = QVBoxLayout(frame)
                
                # Task name
                name_label = QLabel(f"• {item_name}")
                name_label.setStyleSheet("color: white; font-weight: bold;")
                frame_layout.addWidget(name_label)
                
                # Notes edit
                notes_edit = QTextEdit()
                notes_edit.setMaximumHeight(80)
                notes_edit.setPlaceholderText("Add notes for this pending task...")
                notes_edit.setStyleSheet("""
                    QTextEdit {
                        background-color: #2E3440;
                        border: 1px solid #4C566A;
                        border-radius: 3px;
                        color: white;
                        font-size: 11px;
                        padding: 4px;
                    }
                """)
                notes_edit.setText(notes if notes else "")
                frame_layout.addWidget(notes_edit)
                
                note_edits[plan_id] = notes_edit
                scroll_layout.addWidget(frame)
            
            scroll.setWidget(scroll_widget)
            layout.addWidget(scroll)
            
            # Buttons
            button_box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            button_box.accepted.connect(dialog.accept)
            button_box.rejected.connect(dialog.reject)
            layout.addWidget(button_box)
            
            if dialog.exec():
                # Save all notes
                for plan_id, notes_edit in note_edits.items():
                    new_notes = notes_edit.toPlainText().strip()
                    self.db("UPDATE weekly_plan SET notes=? WHERE plan_id=?", (new_notes, plan_id))
                
                self.show_popup(f"Saved notes for {len(note_edits)} pending tasks")
                self.load_weekly_plan()  # Refresh to show updated notes
            
        except Exception as e:
            logging.error(f"Error showing pending bucket notes: {e}")

    def handle_pending_drop_event(self, event):
        """Handle drops into the pending bucket from available tasks or day columns."""
        try:
            source = event.source()
            
            # Handle drop from available tasks list
            if source == self.available_tasks_list:
                items = source.selectedItems()
                if items:
                    item = items[0]
                    item_data = item.data(Qt.UserRole)
                    
                    if item_data:
                        # Add to pending bucket
                        self.add_task_to_pending(item_data)
                        event.acceptProposedAction()
                        return
            
            # Handle drop from day columns
            elif source in self.day_columns.values():
                items = source.selectedItems()
                if items:
                    item = items[0]
                    item_data = item.data(Qt.UserRole)
                    
                    if item_data and "plan_id" in item_data:
                        # Move task from day to pending
                        self.move_task_to_pending(item_data["plan_id"])
                        event.acceptProposedAction()
                        return
            
            event.ignore()
            
        except Exception as e:
            logging.error(f"Error handling pending drop event: {e}")
            event.ignore()

    def add_task_to_pending(self, item_data):
        """Add a task from available list to pending bucket."""
        try:
            item_type = item_data["type"]
            item_id = item_data["id"]
            
            if item_type == "task":
                task_data = self.db("SELECT task_name FROM tasks WHERE task_id = ?", (item_id,))
                item_name = task_data[0][0] if task_data else "Unknown Task"
                
                # Add to pending in database
                position = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1 
                    FROM weekly_plan 
                    WHERE user_id = ? AND day_of_week = 'Pending'
                """, (self.user_id,))[0][0]
                
                self.db("""
                    INSERT INTO weekly_plan (user_id, task_id, day_of_week, position, completed, notes)
                    VALUES (?, ?, 'Pending', ?, 0, 'Added to pending from available tasks')
                """, (self.user_id, item_id, position))
                
            elif item_type == "quick_task":
                task_data = self.db("SELECT description FROM quick_tasks WHERE quick_task_id = ?", (item_id,))
                item_name = task_data[0][0] if task_data else "Unknown Quick Task"
                
                position = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1 
                    FROM weekly_plan 
                    WHERE user_id = ? AND day_of_week = 'Pending'
                """, (self.user_id,))[0][0]
                
                self.db("""
                    INSERT INTO weekly_plan (user_id, quick_task_id, day_of_week, position, completed, notes)
                    VALUES (?, ?, 'Pending', ?, 0, 'Added to pending from available tasks')
                """, (self.user_id, item_id, position))
            
            # Refresh
            self.load_weekly_plan()
            self.show_popup(f"Task '{item_name}' added to Pending Bucket")
            
        except Exception as e:
            logging.error(f"Error adding task to pending: {e}")

    def move_task_to_pending(self, plan_id):
        """Move a task from a day column to pending bucket - PRESERVE NOTES."""
        try:
            # Get current notes before moving
            current_notes = self.db("SELECT notes FROM weekly_plan WHERE plan_id = ?", (plan_id,))
            notes = current_notes[0][0] if current_notes and current_notes[0] else ""
            
            # Update day_of_week to 'Pending' with preserved notes
            new_position = self.db("""
                SELECT COALESCE(MAX(position), 0) + 1
                FROM weekly_plan
                WHERE user_id = ? AND day_of_week = 'Pending'
            """, (self.user_id,))[0][0]
            
            self.db("""
                UPDATE weekly_plan 
                SET day_of_week = 'Pending', position = ?, notes = ?
                WHERE plan_id = ?
            """, (new_position, notes, plan_id))
            
            # Refresh
            self.load_weekly_plan()
            self.show_popup("Task moved to Pending Bucket (notes preserved)")
            
        except Exception as e:
            logging.error(f"Error moving task to pending: {e}")

    def inject_weekly_recurring_tasks(self):
        """Inject ONLY weekly recurring tasks with due dates in the CURRENT week."""
        try:
            print("=== WEEKLY RECURRING TASK INJECTION (CURRENT WEEK ONLY) ===")
            
            # Get current week range (Monday to Sunday)
            today = QDate.currentDate()
            start_of_week = today.addDays(-today.dayOfWeek() + 1)  # Monday
            end_of_week = start_of_week.addDays(6)  # Sunday
            
            print(f"Current week: {start_of_week.toString('yyyy-MM-dd')} to {end_of_week.toString('yyyy-MM-dd')}")
            
            # Get weekly recurring tasks due THIS WEEK only
            weekly_tasks = self.db("""
                SELECT t.task_id, t.task_name, t.due_date
                FROM tasks t
                WHERE t.user_id = ?
                AND LOWER(t.frequency) = 'weekly'
                AND t.due_date BETWEEN ? AND ?
                AND t.task_id NOT IN (
                    SELECT wp.task_id 
                    FROM weekly_plan wp 
                    WHERE wp.user_id = ? 
                    AND wp.task_id = t.task_id
                    AND wp.day_of_week IN ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday')
                )
            """, (self.user_id, start_of_week.toString("yyyy-MM-dd"), 
                end_of_week.toString("yyyy-MM-dd"), self.user_id))

            print(f"Found {len(weekly_tasks)} weekly recurring tasks due this week.")

            injected_count = 0

            for task_id, name, due_date in weekly_tasks:
                if not due_date:
                    continue

                # Convert due_date to day name
                dt = QDate.fromString(due_date, "yyyy-MM-dd")
                if not dt.isValid():
                    continue

                target_day = self.get_day_name_from_date(dt)
                
                # Don't inject for weekend days - move to Monday
                if target_day in ["Saturday", "Sunday"]:
                    target_day = "Monday"
                    print(f"  Weekend task '{name}' moved to Monday")

                # Get next position for target day
                new_position = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1
                    FROM weekly_plan
                    WHERE user_id = ? AND day_of_week = ?
                """, (self.user_id, target_day))[0][0]

                # Insert the weekly instance
                self.db("""
                    INSERT INTO weekly_plan (user_id, task_id, day_of_week, position, completed, notes)
                    VALUES (?, ?, ?, ?, 0, 'Weekly recurring task')
                """, (self.user_id, task_id, target_day, new_position))

                print(f"  Injected: {name} → {target_day} (Due {due_date})")
                injected_count += 1

            print(f"=== WEEKLY INJECTION COMPLETE: {injected_count} injected ===")
            

        except Exception as e:
            logging.error(f"Error injecting weekly recurring tasks: {e}")



    def refresh_available_tasks(self):
        """Manual refresh of available tasks"""
        self.load_available_tasks()
        self.show_popup("Available tasks refreshed!")

    def on_day_item_double_clicked(self, item):
        data = item.data(Qt.UserRole)
        if not data:
            return

        item_type = data["type"]
        item_id = data["id"]
        plan_id = data["plan_id"]

        # --------------------------
        # REGULAR TASK (dragged in)
        # --------------------------
        if item_type == "task":
            task = self.get_task_by_id(item_id)

            dlg = TaskDetailsDialog(
                task_id=item_id,
                task=task,
                parent=self.main_window
            )
            dlg.exec()   # NOT exec_()
            self.load_weekly_plan()
            return

        # --------------------------
        # QUICK TASK (local weekly plan editor)
        # --------------------------
        if item_type == "quick_task":
            self.edit_weekly_plan_item(plan_id, item_type, item_id)
            return



    def edit_quick_task_details(self, quick_task_id, plan_id):
        """Open quick task edit dialog (description only, no DB notes)."""
        try:
            # Fetch quick task details (no notes column in table)
            quick_task = self.db("""
                SELECT description 
                FROM quick_tasks 
                WHERE quick_task_id = ?
            """, (quick_task_id,))
            
            if not quick_task:
                return
            
            description = quick_task[0][0]

            # --- Dialog UI ---
            dialog = QDialog(self)
            dialog.setWindowTitle("Edit Quick Task")
            dialog.setFixedSize(400, 200)
            dialog.setStyleSheet("""
                QDialog {
                    background-color: #2E3440;
                    color: #D8DEE9;
                }
            """)

            layout = QVBoxLayout(dialog)

            # Title field
            title_label = QLabel("Title:")
            title_label.setStyleSheet("color: #88C0D0; font-weight: bold;")
            title_edit = QLineEdit(description)
            title_edit.setStyleSheet("""
                QLineEdit {
                    background-color: #3B4252;
                    border: 1px solid #4C566A;
                    border-radius: 3px;
                    color: white;
                    padding: 5px;
                }
            """)
            layout.addWidget(title_label)
            layout.addWidget(title_edit)

            # Info text so it's clear nothing else is being saved
            info = QLabel("This dialog only updates the quick task title.\n"
                        "Daily notes stay local to the weekly plan view.")
            info.setStyleSheet("color: #9CA3AF; font-size: 11px;")
            info.setWordWrap(True)
            layout.addWidget(info)

            # Buttons
            button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            button_box.setStyleSheet("""
                QPushButton {
                    background-color: #434C5E;
                    color: #D8DEE9;
                    border: 1px solid #4C566A;
                    border-radius: 3px;
                    padding: 5px 15px;
                }
                QPushButton:hover {
                    background-color: #4C566A;
                }
            """)
            button_box.accepted.connect(dialog.accept)
            button_box.rejected.connect(dialog.reject)
            layout.addWidget(button_box)

            if dialog.exec_() == QDialog.Accepted:
                # Update only the description in quick_tasks
                self.db("""
                    UPDATE quick_tasks 
                    SET description = ?
                    WHERE quick_task_id = ?
                """, (title_edit.text(), quick_task_id))

                # Refresh weekly plan to reflect new title
                self.load_weekly_plan()
                self.main_window.refresh_everything()

        except Exception as e:
            logging.error(f"Error editing quick task: {e}")

    def edit_weekly_plan_item(self, plan_id, item_type, item_id):
        """Editor for weekly plan items: title + TRUE persistent notes (saved to DB)."""
        try:
            # -----------------------------
            # Load original title
            # -----------------------------
            if item_type == "task":
                rec = self.db("SELECT task_name FROM tasks WHERE task_id = ?", (item_id,))
            else:
                rec = self.db("SELECT description FROM quick_tasks WHERE quick_task_id = ?", (item_id,))

            if not rec:
                return

            original_title = rec[0][0]

            # -----------------------------
            # Load existing weekly notes (REAL DB notes)
            # -----------------------------
            wp_rec = self.db("SELECT notes FROM weekly_plan WHERE plan_id = ?", (plan_id,))
            existing_notes = wp_rec[0][0] if wp_rec and wp_rec[0][0] else ""

            # -----------------------------
            # Build dialog UI
            # -----------------------------
            dlg = QDialog(self)
            dlg.setWindowTitle("Edit Weekly Plan Item")
            dlg.resize(500, 400)
            dlg.setStyleSheet("""
                QDialog {
                    background-color: #2E3440;
                    color: #D8DEE9;
                }
            """)

            layout = QVBoxLayout(dlg)

            # Title
            layout.addWidget(QLabel("Title:"))
            title_edit = QLineEdit(original_title)
            title_edit.setStyleSheet("""
                QLineEdit {
                    background-color: #3B4252;
                    border: 1px solid #4C566A;
                    border-radius: 3px;
                    color: white;
                    padding: 5px;
                }
            """)
            layout.addWidget(title_edit)

            # Notes
            layout.addWidget(QLabel("Weekly Notes:"))
            notes_edit = QTextEdit()
            notes_edit.setPlainText(existing_notes)
            notes_edit.setStyleSheet("""
                QTextEdit {
                    background-color: #3B4252;
                    border: 1px solid #4C566A;
                    border-radius: 3px;
                    color: white;
                    padding: 6px;
                }
            """)
            notes_edit.setMinimumHeight(150)
            layout.addWidget(notes_edit)

            # Buttons
            buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            layout.addWidget(buttons)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)

            # -----------------------------
            # Save
            # -----------------------------
            if dlg.exec_() == QDialog.Accepted:

                new_title = title_edit.text()
                new_notes = notes_edit.toPlainText()

                # Update title in DB only if changed
                if item_type == "task":
                    self.db("UPDATE tasks SET task_name=? WHERE task_id=?", (new_title, item_id))
                else:
                    self.db("UPDATE quick_tasks SET description=? WHERE quick_task_id=?", (new_title, item_id))

                # SAVE NOTES TO DATABASE (the missing piece!)
                self.db("""
                    UPDATE weekly_plan
                    SET notes = ?
                    WHERE plan_id = ?
                """, (new_notes, plan_id))

                # Refresh UI
                self.load_weekly_plan()
                self.main_window.refresh_everything()

        except Exception as e:
            logging.error(f"Error in edit_weekly_plan_item: {e}")


    def setup_ui(self):
        palette = self._get_theme_palette()
        bg = palette["bg"]
        surface = palette["surface"]
        border = palette["border"]
        text = palette["text"]
        muted = palette["muted"]
        accent = palette["accent"]
        accent_soft = palette["accent_soft"]
        sidebar_bg = palette["sidebar_bg"]

        # ==============================
        # OUTER SCROLL AREA (main page)
        # ==============================
        outer_scroll = QScrollArea()
        outer_scroll.setWidgetResizable(True)
        outer_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        outer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer_scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: {bg};
                border: none;
            }}
            QScrollBar:vertical, QScrollBar:horizontal {{
                background: transparent;
            }}
        """)

        outer_widget = QWidget()
        outer_widget.setObjectName("weeklyOuter")
        layout = QVBoxLayout(outer_widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        outer_widget.setStyleSheet(f"""
            QWidget#weeklyOuter {{
                background-color: {bg};
            }}
        """)

        outer_scroll.setWidget(outer_widget)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(outer_scroll)

        # =====================================
        # TOP BAR – TITLE / REFRESH / TOGGLE
        # =====================================
        title_layout = QHBoxLayout()
        title_layout.setSpacing(10)

        title = QLabel("Weekly Plan")
        title.setStyleSheet(f"""
            QLabel {{
                font-size: 22px;
                font-weight: 700;
                color: {text};
                letter-spacing: 0.5px;
            }}
        """)
        title_layout.addWidget(title)
        title_layout.addStretch()

           # ✅ ADD SORT/FILTER BUTTONS
        self.filter_available_btn = QPushButton("👁️ Show All")
        self.filter_available_btn.setCheckable(True)
        self.filter_available_btn.setChecked(True)  # Default: show all
        self.filter_available_btn.setToolTip("Toggle between showing all tasks or only those not yet in weekly plan")
        self.filter_available_btn.clicked.connect(self.toggle_available_filter)
        
        self.sort_btn = QPushButton("Sort: A-Z")  # Change to self.sort_btn
        self.sort_btn.clicked.connect(self.toggle_sort_order)
        
        # ========== MOVE THESE FUNCTION DEFINITIONS UP HERE ==========
        # Generic button style functions - MUST BE DEFINED BEFORE USE
        def style_primary(btn: QPushButton):
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {accent};
                    color: #F9FAFB;
                    border: none;
                    border-radius: 8px;
                    padding: 6px 14px;
                    font-size: 12px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: {accent_soft};
                }}
                QPushButton:pressed {{
                    background-color: {accent};
                }}
            """)

        def style_secondary(btn: QPushButton):
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #111827;
                    color: {text};
                    border: 1px solid {border};
                    border-radius: 8px;
                    padding: 6px 10px;
                    font-size: 12px;
                    font-weight: 500;
                }}
                QPushButton:hover {{
                    background-color: #020617;
                    border-color: {accent_soft};
                }}
            """)

        def style_danger(btn: QPushButton):
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #B91C1C;
                    color: #FEE2E2;
                    border: none;
                    border-radius: 8px;
                    padding: 6px 10px;
                    font-size: 12px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: #DC2626;
                }}
            """)
        # ========== END OF MOVED FUNCTIONS ==========
        
        # Apply styling (NOW the functions are defined)
        style_secondary(self.filter_available_btn)
        style_secondary(self.sort_btn)  # Changed to self.sort_btn
        
        title_layout.addWidget(self.filter_available_btn)
        title_layout.addWidget(self.sort_btn)  # Changed to self.sort_btn

        # Refresh Available Tasks
        refresh_btn = QPushButton("🔄 Refresh")
        style_primary(refresh_btn)
        refresh_btn.clicked.connect(self.refresh_available_tasks)
        title_layout.addWidget(refresh_btn)

        # TOGGLE AVAILABLE TASKS PANEL
        self.toggle_available_btn = QPushButton("📌 Show Tasks")
        style_secondary(self.toggle_available_btn)
        self.toggle_available_btn.clicked.connect(self.toggle_available_tasks_panel)
        title_layout.addWidget(self.toggle_available_btn)

        # CLEAR ALL
        delete_btn = QPushButton("🗑️ Clear All")
        style_danger(delete_btn)
        delete_btn.clicked.connect(self.clear_all_planned_tasks)
        title_layout.addWidget(delete_btn)

        layout.addLayout(title_layout)

        # Add Excel export button to toolbar
        excel_btn = QPushButton("📊 Export Excel")
        excel_btn.setStyleSheet("""
            QPushButton {
                background-color: #2E5A2E;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 12px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #3A6B3A;
            }
        """)
        excel_btn.clicked.connect(self.manual_export_excel)
        
        # Add it to your title_layout or wherever you have buttons
        title_layout.addWidget(excel_btn)

        # DESCRIPTION
        desc = QLabel("Click ''Show/Hide Tasks - Drag tasks to day(s) of the week to work on items from main task list."
                      "Click 'Add Task' to add a quick task to a day.  Drag tasks between days or same day to change order")
        desc.setWordWrap(True)
        desc.setStyleSheet(f"""
            QLabel {{
                font-size: 12px;
                color: {muted};
                margin-bottom: 6px;
            }}
        """)
        layout.addWidget(desc)

        # =============================
        # WEEKLY DAYS ROW
        # =============================
        days_container = QWidget()
        days_layout = QHBoxLayout(days_container)
        days_layout.setSpacing(16)
        days_layout.setContentsMargins(0, 4, 0, 0)

        self.day_columns = {}
        self.day_widgets = {}

        for day in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]:
            day_widget, task_list = self.create_day_column(day)
            self.day_widgets[day] = day_widget
            self.day_columns[day] = task_list
            days_layout.addWidget(day_widget)

            self.collapsed_days = {
                "Monday": False,
                "Tuesday": False,
                "Wednesday": False,
                "Thursday": False,
                "Friday": False
            }
            


        # --- Horizontal scroll area for the weekly columns ---
        days_scroll = QScrollArea()
        days_scroll.setWidgetResizable(True)
        days_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        days_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # IMPORTANT
        days_scroll.setStyleSheet("border: none;")

        days_scroll.setWidget(days_container)

        layout.addWidget(days_scroll)

        # In setup_ui(), after the days_scroll section:
        layout.addWidget(days_scroll)

        # Add the Pending Bucket
        self.pending_bucket = self.create_pending_bucket_section()
        layout.addWidget(self.pending_bucket)


        # ====================================
        # ENABLE DRAG / DROP ON ALL COLUMNS
        # ====================================
        for day_list in self.day_columns.values():
            day_list.setAcceptDrops(True)
            day_list.setDragDropMode(QListWidget.DragDrop)
            day_list.dropEvent = lambda event, d=day_list: self.handle_day_drop_event(event, d)


        # ============================================================
        # SLIDE-OUT AVAILABLE TASKS SIDEBAR (OVERLAY LEFT)
        # ============================================================
        self.available_sidebar = QWidget(self)
        self.available_sidebar.setFixedWidth(320)  # Slightly wider for search
        self.available_sidebar.setStyleSheet(f"""
            QWidget {{
                background-color: {sidebar_bg};
                border-right: 1px solid {border};
            }}
        """)
        self.available_sidebar.hide()  # Start hidden

        sidebar_layout = QVBoxLayout(self.available_sidebar)
        sidebar_layout.setContentsMargins(10, 10, 10, 10)
        sidebar_layout.setSpacing(8)

        header = QLabel("Available Tasks")
        header.setStyleSheet(f"""
            QLabel {{
                font-size: 16px;
                font-weight: 600;
                color: {text};
            }}
        """)
        sidebar_layout.addWidget(header)

        # ✅ ADD SEARCH BAR
        search_container = QWidget()
        search_layout = QHBoxLayout(search_container)
        search_layout.setContentsMargins(0, 0, 0, 0)
        
        self.available_search = QLineEdit()
        self.available_search.setPlaceholderText("Search tasks...")
        self.available_search.textChanged.connect(self.filter_available_tasks)
        self.available_search.setStyleSheet(f"""
            QLineEdit {{
                background-color: {surface};
                color: {text};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 12px;
            }}
        """)
        search_layout.addWidget(self.available_search)
        
        # Clear search button
        clear_search_btn = QPushButton("✕")
        clear_search_btn.setFixedSize(24, 24)
        clear_search_btn.setToolTip("Clear search")
        clear_search_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {muted};
                border: none;
                font-size: 12px;
            }}
            QPushButton:hover {{
                color: {text};
            }}
        """)
        clear_search_btn.clicked.connect(lambda: self.available_search.clear())
        search_layout.addWidget(clear_search_btn)
        
        sidebar_layout.addWidget(search_container)

        hint = QLabel("Drag a task to a day.\nDrop once, then choose which days to clone it to.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"""
            QLabel {{
                font-size: 11px;
                color: {muted};
            }}
        """)
        sidebar_layout.addWidget(hint)
    
    # ... rest of existing sidebar code ...

        # Scrollable list inside sidebar
        sidebar_scroll = QScrollArea()
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setStyleSheet("border: none;")
        sidebar_layout.addWidget(sidebar_scroll)

        inner_sidebar = QWidget()
        inner_sidebar_layout = QVBoxLayout(inner_sidebar)
        inner_sidebar_layout.setContentsMargins(0, 0, 0, 0)
        inner_sidebar_layout.setSpacing(6)

        # Reuse the same available_tasks_list you already depend on elsewhere
        self.available_tasks_list = QListWidget()
        self.available_tasks_list.setDragDropMode(QListWidget.DragOnly)
        self.available_tasks_list.setDefaultDropAction(Qt.MoveAction)
        self.available_tasks_list.setSpacing(4)
        self.available_tasks_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {surface};
                border: 1px solid {border};
                border-radius: 10px;
                font-size: 11px;
                padding: 4px;
            }}
            QListWidget::item {{
                background-color: #020617;
                border: 1px solid {border};
                border-radius: 8px;
                padding: 6px 8px;
                margin: 3px;
                color: {text};
            }}
            QListWidget::item:hover {{
                background-color: #020617;
                border-color: {accent_soft};
            }}
            QListWidget::item:selected {{
                background-color: {accent_soft};
                color: #0B1120;
            }}
        """)
        inner_sidebar_layout.addWidget(self.available_tasks_list)

        sidebar_scroll.setWidget(inner_sidebar)
        

        # Ensure it floats above the weekly plan when shown
        self.available_sidebar.raise_()

        QTimer.singleShot(10, self.update_day_column_states)

    def filter_available_tasks(self):
        """Filter available tasks list based on search text"""
        search_text = self.available_search.text().lower()
        
        for i in range(self.available_tasks_list.count()):
            item = self.available_tasks_list.item(i)
            widget = self.available_tasks_list.itemWidget(item)
            
            if not widget:
                continue
                
            # Find the task label in the widget
            task_label = None
            for child in widget.findChildren(QLabel):
                # Look for the main task label (not status badge, not indicator)
                if child.text() and "Due:" in child.text():
                    task_label = child
                    break
            
            if task_label:
                task_text = task_label.text().lower()
                item.setHidden(search_text not in task_text and search_text != "")

    def toggle_available_tasks_panel(self):
        """Show/hide the slide-out Available Tasks sidebar."""
        if self.available_sidebar.isVisible():
            self.available_sidebar.hide()
            self.toggle_available_btn.setText("📌 Show Tasks")
        else:
            self.available_sidebar.show()
            # Position it at the left edge of this tab
            self.available_sidebar.move(0, 0)
            self.available_sidebar.setFixedHeight(self.height())
            self.available_sidebar.raise_()
            self.toggle_available_btn.setText("📌 Hide Tasks")

    def toggle_available_filter(self):
        """Toggle between showing all tasks or only unassigned tasks"""
        try:
            if self.filter_available_btn.isChecked():
                self.filter_available_btn.setText("👁️ Show All")
                # Show all tasks
                self.load_available_tasks(show_all=True)
            else:
                self.filter_available_btn.setText("👁️ Unassigned Only")
                # Show only tasks not in weekly plan
                self.load_available_tasks(show_all=False)
                
        except Exception as e:
            logging.error(f"Error toggling available filter: {e}")

    def resizeEvent(self, event):
        """Keep the sidebar height synced when resizing."""
        super().resizeEvent(event)
        if hasattr(self, "available_sidebar") and self.available_sidebar.isVisible():
            self.available_sidebar.setFixedHeight(self.height())

    def create_day_column(self, day_name):
        palette = self._get_theme_palette()
        surface = palette["surface"]
        surface_alt = palette["surface_alt"]
        border = palette["border"]
        text = palette["text"]
        accent = palette["accent"]
        accent_soft = palette["accent_soft"]
        chip_bg = palette["chip_bg"]

        # ==============================
        # OUTER DAY CARD (fixed width)
        # ==============================
        day_widget = QWidget()
        day_widget.setObjectName("dayColumn")
        day_widget.setMinimumWidth(240)
        day_widget.setMaximumWidth(260)
        day_widget.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        day_widget.setStyleSheet(f"""
            QWidget#dayColumn {{
                background-color: {surface};
                border-radius: 16px;
                border: 1px solid {border};
            }}
        """)

        day_layout = QVBoxLayout(day_widget)
        day_layout.setSpacing(8)
        day_layout.setContentsMargins(10, 10, 10, 10)

        # ==============================
        # HEADER CHIP
        # ==============================
        header = QLabel(day_name)
        header.setAlignment(Qt.AlignCenter)
        header.setStyleSheet(f"""
            QLabel {{
                background-color: {chip_bg};
                border: 1px solid {border};
                border-radius: 10px;
                padding: 8px 12px;
                color: {text};
                font-weight: 600;
                font-size: 14px;
            }}
        """)
        day_layout.addWidget(header)

        # ==============================
        # TASK LIST
        # ==============================
        task_list = QListWidget()
        task_list.setObjectName("dayTaskList")
        task_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        task_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        # ADD THIS ↓↓↓
        task_list.setContextMenuPolicy(Qt.CustomContextMenu)
        task_list.customContextMenuRequested.connect(
            lambda pos, d=day_name: self.show_day_context_menu(pos, d)
        )

        # MOST IMPORTANT FIXES:
        task_list.setSizeAdjustPolicy(QListWidget.AdjustToContents)
        task_list.setResizeMode(QListWidget.Adjust)
        task_list.setUniformItemSizes(False)

        task_list.setDragDropMode(QListWidget.DragDrop)
        task_list.setDefaultDropAction(Qt.MoveAction)
        task_list.setAcceptDrops(True)
        task_list.setDropIndicatorShown(True)
        task_list.setSelectionMode(QListWidget.SingleSelection)
        task_list.setSpacing(2)

        task_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {surface_alt};
                border-radius: 12px;
                border: 1px solid {border};
                padding: 6px;
            }}
            QListWidget::item {{
                background: transparent;
                margin: 4px 0;
            }}
        """)

        day_layout.addWidget(task_list)

        # ==============================
        # ADD TASK BUTTON
        # ==============================
        add_btn = QPushButton("+ Add Task")
        add_btn.setMinimumHeight(34)
        add_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {chip_bg};
                color: {text};
                border-radius: 10px;
                border: 1px solid {border};
                padding: 6px 10px;
                font-weight: 600;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {surface};
                border-color: {accent_soft};
            }}
        """)
        add_btn.clicked.connect(lambda _, day=day_name: self.show_add_task_dialog(day))
        day_layout.addWidget(add_btn)

        return day_widget, task_list

    def add_past_due_to_weekly_plan(self):
        """Automatically place all unresolved past-due tasks into the Weekly Plan with proper day logic."""
        try:
            today = QDate.currentDate()
            today_str = today.toString("yyyy-MM-dd")
            
            # Get day of week (1=Monday, 7=Sunday)
            day_of_week = today.dayOfWeek()
            
            print(f"DEBUG: Today is {today_str}, day {day_of_week} of week")
            
            # Determine target day based on your business rules:
            # - If past due on Thu, add to Thu (same day)
            # - If past due on Fri/Sat/Sun, add to Monday
            if day_of_week in [6, 7]:  # Saturday (6) or Sunday (7)
                target_day = "Monday"
                print("DEBUG: Weekend detected - targeting Monday")
            else:
                # For weekdays, use current day
                day_map = {
                    1: "Monday",
                    2: "Tuesday", 
                    3: "Wednesday",
                    4: "Thursday",
                    5: "Friday"
                }
                target_day = day_map.get(day_of_week, "Monday")
                print(f"DEBUG: Weekday detected - targeting {target_day}")
            
            # Find past-due tasks that should be added TODAY
            past_due_tasks = self.db("""
                SELECT task_id, task_name, due_date, status
                FROM tasks
                WHERE user_id = ?
                AND due_date < DATE('now')  -- Truly past due
                AND status NOT IN ('Completed', 'Cancelled')  -- Not finished
                AND task_id NOT IN (
                    -- Exclude tasks already in weekly_plan for any day
                    SELECT task_id FROM weekly_plan 
                    WHERE user_id = ? AND task_id IS NOT NULL
                )
            """, (self.user_id, self.user_id))

            print(f"DEBUG: Found {len(past_due_tasks)} past due tasks to process")
            
            added_count = 0
            skipped_count = 0
            
            for task_id, name, due_date, status in past_due_tasks:
                print(f"DEBUG: Processing task '{name}' (ID: {task_id}, Due: {due_date}, Status: {status})")
                
                # Additional check: verify this task should be added today
                due_qdate = QDate.fromString(due_date, "yyyy-MM-dd") if due_date else None
                if due_qdate and due_qdate.isValid():
                    days_past_due = due_qdate.daysTo(today)
                    print(f"DEBUG: Task '{name}' is {days_past_due} days past due")
                    
                    # Your specific logic: only add on first day past due
                    # If due Wed, add on Thu; if due Fri/Sat/Sun, add on Mon
                    should_add_today = False
                    
                    if due_qdate.dayOfWeek() in [1, 2, 3, 4]:  # Mon-Thu
                        # Add the next day
                        should_add_today = (days_past_due == 1)
                    elif due_qdate.dayOfWeek() in [5, 6, 7]:  # Fri-Sun
                        # Add on next Monday
                        days_since_monday = today.dayOfWeek() - 1  # 0=Mon, 1=Tue, etc.
                        should_add_today = (days_past_due >= 1 and days_since_monday == 0)
                    
                    if not should_add_today:
                        print(f"DEBUG: SKIPPING '{name}' - not first past-due day for this task")
                        skipped_count += 1
                        continue
                
                # Calculate proper position
                position_result = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1
                    FROM weekly_plan
                    WHERE user_id = ? AND day_of_week = ?
                """, (self.user_id, target_day))
                position = position_result[0][0] if position_result else 1

                # Insert into target day
                self.db("""
                    INSERT INTO weekly_plan (user_id, task_id, day_of_week, position, notes, completed)
                    VALUES (?, ?, ?, ?, ?, 0)
                """, (self.user_id, task_id, target_day, position, f"Past due task - was due {due_date}"))

                added_count += 1
                print(f"DEBUG: ADDED '{name}' to {target_day} at position {position}")

            print(f"Past-due tasks: {added_count} added, {skipped_count} skipped")

            # Refresh UI if we added anything
            if added_count > 0:
                self.load_weekly_plan()
                if hasattr(self.main_window, 'refresh_everything'):
                    self.main_window.refresh_everything()
                    
            # DEBUG: Show current weekly plan contents
            self.debug_weekly_plan_contents()

        except Exception as e:
            logging.error(f"Error adding past-due tasks to weekly plan: {e}")
            print(f"ERROR: {e}")

    def check_daily_past_due_tasks(self):
        """Check for past due tasks daily - call this from your main window refresh"""
        try:
            # Only run once per day
            today = QDate.currentDate().toString("yyyy-MM-dd")
            last_run = getattr(self, '_last_past_due_check', '')
            
            if last_run != today:
                self.add_past_due_to_weekly_plan()
                self._last_past_due_check = today
        except Exception as e:
            logging.error(f"Error in daily past due check: {e}")

    def style_list_widget(self, widget):
        palette = self._get_theme_palette()
        surface = palette["surface"]
        surface_alt = palette["surface_alt"]
        border = palette["border"]
        text = palette["text"]
        accent_soft = palette["accent_soft"]

        widget.setStyleSheet(f"""
            QListWidget {{
                background-color: {surface_alt};
                border-radius: 10px;
                border: 1px solid {border};
                padding: 6px;
                color: {text};
            }}

            QListWidget::item {{
                background-color: {surface};
                border-radius: 8px;
                border: 1px solid {border};
                padding: 6px 8px;
                margin: 4px;
            }}

            QListWidget::item:hover {{
                border-color: {accent_soft};
            }}

            QListWidget::item:selected {{
                background-color: {accent_soft};
                color: #0B1120;
            }}
        """)

    def load_available_tasks(self, show_all=True):
        """Load tasks that are active in the current week - with filtering option"""
        try:
            self.available_tasks_list.clear()
            
            # Save scroll position before clearing
            if hasattr(self, '_last_scroll_position'):
                old_scroll = self._last_scroll_position
            else:
                old_scroll = 0
            
            # Get current week range (Monday to Friday) - SAME AS DASHBOARD
            today = QDate.currentDate()
            start_of_week = today.addDays(-today.dayOfWeek() + 1)  # Monday
            end_of_week = start_of_week.addDays(6)  # Sunday
            
            print(f"Looking for tasks between {start_of_week.toString('yyyy-MM-dd')} and {end_of_week.toString('yyyy-MM-dd')}")
            
            # BASE QUERY - get active tasks
            base_query = """
                SELECT 
                    MIN(t.task_id) AS task_id,
                    t.task_name,
                    MIN(t.due_date) AS due_date,
                    t.status,
                    t.task_type,
                    CASE WHEN wp.task_id IS NOT NULL THEN 1 ELSE 0 END as already_assigned
                FROM tasks t
                LEFT JOIN weekly_plan wp ON t.task_id = wp.task_id AND wp.user_id = t.user_id
                WHERE t.user_id = ?
                AND t.status != 'Completed'
                AND (
                        (t.due_date BETWEEN ? AND ?) OR
                        (t.start_work_date BETWEEN ? AND ?) OR
                        (t.start_work_date <= ? AND (t.due_date >= ? OR t.due_date IS NULL)) OR
                        (t.priority = 1 AND t.status = 'Pending') OR
                        (t.created_at >= DATE('now', '-7 days'))
                    )
                GROUP BY t.series_id
            """
            
            # Add filter based on show_all parameter
            if not show_all:
                base_query += " HAVING already_assigned = 0"
            
            # Add sorting based on current sort order
            sort_dir = "ASC" if getattr(self, '_available_tasks_sort_order', 'asc') == 'asc' else "DESC"
            base_query += f"""
                ORDER BY
                    already_assigned ASC,  -- Unassigned tasks first
                    CASE WHEN t.due_date IS NULL THEN 1 ELSE 0 END,
                    t.due_date {sort_dir},
                    t.priority {sort_dir},
                    t.task_name {sort_dir}
            """
            
            tasks = self.db(base_query, (
                self.user_id,
                start_of_week.toString("yyyy-MM-dd"), 
                end_of_week.toString("yyyy-MM-dd"),
                start_of_week.toString("yyyy-MM-dd"), 
                end_of_week.toString("yyyy-MM-dd"),
                end_of_week.toString("yyyy-MM-dd"),
                start_of_week.toString("yyyy-MM-dd")
            ))
            
            # Check if tasks is None (database error)
            if tasks is None:
                print("Database query returned None - SQL error likely")
                # Add error item to list
                error_item = QListWidgetItem("Database error loading tasks")
                error_item.setForeground(QColor("#FF5555"))
                error_item.setFlags(error_item.flags() & ~Qt.ItemIsDragEnabled)
                self.available_tasks_list.addItem(error_item)
                return
            
            print(f"Found {len(tasks)} relevant tasks for this week (show_all={show_all})")
            
            if not tasks:
                # Add a helpful message if no tasks found
                item = QListWidgetItem("No active tasks found for this week. Add tasks in the Tasks tab!")
                item.setFlags(item.flags() & ~Qt.ItemIsDragEnabled)  # Not draggable
                self.available_tasks_list.addItem(item)
            
            for task_id, task_name, due_date, status, task_type, already_assigned in tasks:
                # Create a custom widget for each task with visual indicator
                item_widget = QWidget()
                layout = QHBoxLayout(item_widget)
                layout.setContentsMargins(8, 6, 8, 6)
                
                # ✅ VISUAL INDICATOR if already assigned
                if already_assigned:
                    assigned_indicator = QLabel("✓")
                    assigned_indicator.setStyleSheet("color: #A3BE8C; font-size: 14px; font-weight: bold;")
                    assigned_indicator.setToolTip("Already in weekly plan")
                    layout.addWidget(assigned_indicator)
                
                # Priority indicator (if high priority)
                if self.is_task_high_priority(task_id):
                    priority_indicator = QLabel("⚡")
                    priority_indicator.setStyleSheet("color: #FFA500; font-size: 14px;")
                    layout.addWidget(priority_indicator)
                
                # Task text with due date
                due_display = "Today" if due_date == today.toString("yyyy-MM-dd") else due_date if due_date else "No date"
                
                # Color coding based on due date
                due_color = "#FFFFFF"  # default white
                if due_date:
                    due_qdate = QDate.fromString(due_date, "yyyy-MM-dd")
                    days_until = today.daysTo(due_qdate)
                    if days_until < 0:
                        due_color = "#FF5555"  # red for overdue
                    elif days_until == 0:
                        due_color = "#FFFF00"  # yellow for today
                    elif days_until == 1:
                        due_color = "#FFA500"  # orange for tomorrow
                
                task_text = f"{task_name}"
                if due_date:
                    task_text += f" (Due: {due_display})"
                    
                task_label = QLabel(task_text)
                task_label.setStyleSheet(f"""
                    color: {due_color}; 
                    font-size: 12px; 
                    font-weight: 500;
                    {'opacity: 0.7;' if already_assigned else ''}
                """)
                task_label.setWordWrap(True)
                layout.addWidget(task_label, 1)
                
                layout.addStretch()
                
                # Status badge
                status_badge = QLabel(status)
                status_badge.setStyleSheet(f"""
                    QLabel {{
                        background-color: {self.get_status_color(status)};
                        color: white;
                        padding: 2px 6px;
                        border-radius: 3px;
                        font-size: 10px;
                        font-weight: bold;
                    }}
                """)
                status_badge.setAlignment(Qt.AlignCenter)
                status_badge.setFixedSize(60, 20)
                layout.addWidget(status_badge)
                
                # Info button for quick details
                info_btn = QPushButton("ℹ️")
                info_btn.setFixedSize(24, 24)
                info_btn.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        border: none;
                        font-size: 12px;
                    }
                    QPushButton:hover {
                        background: rgba(255,255,255,0.2);
                        border-radius: 4px;
                    }
                """)
                info_btn.clicked.connect(lambda checked, tid=task_id: self.show_task_preview(tid))
                layout.addWidget(info_btn)
                
                # Create list item
                item = QListWidgetItem()
                item.setSizeHint(item_widget.sizeHint())
                item.setData(Qt.UserRole, {"type": "task", "id": task_id})
                
                # Make already-assigned tasks non-draggable if filtering is off
                if already_assigned and not show_all:
                    item.setFlags(item.flags() & ~Qt.ItemIsDragEnabled)
                    item.setBackground(QColor("#2E3440"))  # Darker background
                else:
                    item.setFlags(item.flags() | Qt.ItemIsDragEnabled)
                
                self.available_tasks_list.addItem(item)
                self.available_tasks_list.setItemWidget(item, item_widget)
            
            # ✅ RESTORE SCROLL POSITION AFTER LOADING
            QTimer.singleShot(50, lambda: self.available_tasks_list.verticalScrollBar().setValue(old_scroll))
            
            # Save current scroll position for next time
            self._last_scroll_position = old_scroll
                
        except Exception as e:
            logging.error(f"Error loading available tasks: {e}")
            print(f"Error details: {e}")
            # Add error item to list
            error_item = QListWidgetItem(f"Error loading tasks: {str(e)}")
            error_item.setForeground(QColor("#FF5555"))
            error_item.setFlags(error_item.flags() & ~Qt.ItemIsDragEnabled)
            self.available_tasks_list.addItem(error_item)

    def _build_quick_task_widget(self, description, is_recurring, reset_time):
        palette = self._get_theme_palette()
        text = palette["text"]
        accent = palette["accent_soft"]

        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 6, 8, 6)

        # icon
        icon = QLabel("🔁" if is_recurring else "📌")
        icon.setStyleSheet("font-size: 14px;")
        lay.addWidget(icon)

        # name
        label = QLabel(description if not reset_time else f"{description}  •  {reset_time}")
        label.setStyleSheet(f"""
            QLabel {{
                color: {accent};
                font-size: 12px;
                font-style: italic;
                font-weight: 500;
            }}
        """)
        label.setWordWrap(True)
        lay.addWidget(label, 1)

        return w


    # ADD THESE HELPER METHODS TO MATCH DASHBOARD FUNCTIONALITY
    def is_task_high_priority(self, task_id):
        """Check if task is high priority - SAME AS DASHBOARD"""
        result = self.db("SELECT priority FROM tasks WHERE task_id = ?", (task_id,))
        return result and result[0][0] == 1

    def get_status_color(self, status):
        """Get color for status badge - SAME AS DASHBOARD"""
        colors = {
            "Completed": "#32CD32",  # Green
            "In Progress": "#FFD700",  # Yellow
            "Pending": "#87CEEB",     # Light Blue
            "Past Due": "#FF6347",    # Red
        }
        return colors.get(status, "#4C566A")  # Default gray

    def auto_add_recurring_task(self, quick_task_id, description):
        """Auto-add a recurring quick task to every weekday (Mon–Fri)."""
        try:
            weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

            for day_name in weekdays:

                # Check if already exists
                exists = self.db("""
                    SELECT COUNT(*)
                    FROM weekly_plan
                    WHERE user_id = ? AND quick_task_id = ? AND day_of_week = ?
                """, (self.user_id, quick_task_id, day_name))

                if exists[0][0] != 0:
                    continue

                # Determine next position
                position = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1
                    FROM weekly_plan
                    WHERE user_id = ? AND day_of_week = ?
                """, (self.user_id, day_name))[0][0]

                # Insert record
                self.db("""
                    INSERT INTO weekly_plan (user_id, quick_task_id, day_of_week, position, notes)
                    VALUES (?, ?, ?, ?, ?)
                """, (self.user_id, quick_task_id, day_name, position, "Daily recurring quick task"))

            print(f"[WeeklyPlan] Added recurring quick task '{description}' → Mon–Fri")

        except Exception as e:
            logging.error(f"Error auto-adding recurring quick task: {e}")


    def auto_add_one_time_quick_task(self, quick_task_id, description):
        """Auto-add a one-time quick task to the day it was created."""
        try:
            print(f"=== DEBUG auto_add_one_time_quick_task ===")
            print(f"quick_task_id: {quick_task_id}, description: '{description}'")
            
            # Safety check
            if not quick_task_id or quick_task_id == 0:
                print(f"ERROR: Invalid quick_task_id: {quick_task_id}")
                return

            # Use current date instead of creation date from DB
            created_date = QDate.currentDate()
            print(f"Using current date: {created_date.toString('yyyy-MM-dd')}")
            
            dow = created_date.dayOfWeek()   # 1=Mon … 7=Sun
            print(f"dayOfWeek(): {dow}")

            # Day mapping (Sat/Sun → Monday)
            day_map = {
                1: "Monday",
                2: "Tuesday", 
                3: "Wednesday",
                4: "Thursday",
                5: "Friday",
                6: "Monday",  # Saturday
                7: "Monday"   # Sunday
            }
            day_name = day_map.get(dow, "Monday")
            print(f"Mapped day_name: {day_name}")

            # Check if already assigned
            exists = self.db("""
                SELECT COUNT(*) 
                FROM weekly_plan
                WHERE user_id = ? AND quick_task_id = ? AND day_of_week = ?
            """, (self.user_id, quick_task_id, day_name))

            print(f"Already exists check: {exists[0][0]}")

            if exists[0][0] != 0:
                print("Task already exists in weekly plan, skipping...")
                return

            # Determine next position
            position = self.db("""
                SELECT COALESCE(MAX(position), 0) + 1
                FROM weekly_plan
                WHERE user_id = ? AND day_of_week = ?
            """, (self.user_id, day_name))[0][0]

            print(f"Next position: {position}")

            # Insert record
            self.db("""
                INSERT INTO weekly_plan (user_id, quick_task_id, day_of_week, position, notes)
                VALUES (?, ?, ?, ?, ?)
            """, (self.user_id, quick_task_id, day_name, position, "One-time quick task"))

            print(f"SUCCESS: Added one-time quick task '{description}' → {day_name} at position {position}")
            
            # 🔥 CRITICAL: Refresh the weekly plan display
            self.load_weekly_plan()
            self.main_window.refresh_everything()
            
            print("=== DEBUG COMPLETE ===")

        except Exception as e:
            print(f"ERROR in auto_add_one_time_quick_task: {e}")
            import traceback
            traceback.print_exc()
            logging.error(f"Error auto-adding one-time quick task: {e}")

    def rollover_incomplete_tasks(self):
        """Daily rollover for Monday-Thursday only with proper task type handling."""
        try:
            today = QDate.currentDate()
            today_name = self.get_day_name_from_date(today)
            
            print(f"=== DAILY ROLLOVER for {today_name} ===")
            
            # Only run Monday-Thursday
            if today_name in ["Friday", "Saturday", "Sunday", "Pending"]:
                print(f"  No rollover on {today_name}")
                return
            
            # Get tomorrow's day name
            tomorrow = today.addDays(1)
            tomorrow_name = self.get_day_name_from_date(tomorrow)
            
            if tomorrow_name == "Saturday":  # Friday to Monday
                tomorrow_name = "Monday"
            
            print(f"  Rolling tasks from {today_name} to {tomorrow_name}")
            
            # Get incomplete tasks from today (EXCLUDE daily recurring tasks)
            incomplete_tasks = self.db("""
                SELECT wp.plan_id, wp.task_id, wp.quick_task_id,
                    COALESCE(t.task_name, qt.description) as item_name,
                    t.due_date, qt.is_recurring,
                    CASE 
                        WHEN wp.task_id IS NOT NULL THEN 'task'
                        ELSE 'quick_task'
                    END as item_type
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id = ?
                AND wp.day_of_week = ?
                AND wp.completed = 0
                AND (
                    -- Non-recurring tasks
                    (t.task_id IS NOT NULL AND LOWER(t.frequency) NOT IN ('daily'))
                    OR
                    -- Non-recurring quick tasks
                    (qt.quick_task_id IS NOT NULL AND (qt.is_recurring = 0 OR qt.is_recurring IS NULL))
                    OR
                    -- Tasks without frequency info
                    (t.task_id IS NOT NULL AND (t.frequency IS NULL OR t.frequency = ''))
                )
            """, (self.user_id, today_name))
            
            if not incomplete_tasks:
                print(f"  No incomplete non-recurring tasks to roll from {today_name}")
                return
            
            print(f"  Found {len(incomplete_tasks)} tasks to roll to {tomorrow_name}")
            
            for task in incomplete_tasks:
                plan_id, task_id, quick_id, name, due_date, is_recurring, item_type = task
                
                # Check if already exists in tomorrow
                if item_type == "task" and task_id:
                    exists = self.db("""
                        SELECT COUNT(*) FROM weekly_plan 
                        WHERE user_id = ? AND task_id = ? AND day_of_week = ?
                    """, (self.user_id, task_id, tomorrow_name))
                else:
                    exists = self.db("""
                        SELECT COUNT(*) FROM weekly_plan 
                        WHERE user_id = ? AND quick_task_id = ? AND day_of_week = ?
                    """, (self.user_id, quick_id, tomorrow_name))
                
                if exists[0][0] > 0:
                    print(f"  Task '{name}' already exists in {tomorrow_name}, skipping")
                    continue
                
                # Get new position
                new_position = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1
                    FROM weekly_plan
                    WHERE user_id = ? AND day_of_week = ?
                """, (self.user_id, tomorrow_name))[0][0]
                
                if item_type == "task":
                    # Update existing task to tomorrow
                    self.db("""
                        UPDATE weekly_plan 
                        SET day_of_week = ?, position = ?,
                            notes = CONCAT('Rolled over from ', ?, ': ', COALESCE(notes, ''))
                        WHERE plan_id = ?
                    """, (tomorrow_name, new_position, today_name, plan_id))
                else:
                    # For quick tasks, create new entry
                    self.db("""
                        INSERT INTO weekly_plan (user_id, quick_task_id, day_of_week, position, completed, notes)
                        VALUES (?, ?, ?, ?, 0, CONCAT('Rolled over from ', ?, ': ', COALESCE(?, '')))
                    """, (self.user_id, quick_id, tomorrow_name, new_position, today_name, "One-time quick task"))
                
                print(f"  Rolled '{name}' to {tomorrow_name}")
            
            # Refresh UI
            self.load_weekly_plan()
            print(f"=== DAILY ROLLOVER COMPLETE ===")
            
        except Exception as e:
            logging.error(f"Error in daily rollover: {e}")



    def get_day_name_from_date(self, date):
        """Convert QDate to day name"""
        day_map = {
            1: "Monday",
            2: "Tuesday", 
            3: "Wednesday",
            4: "Thursday", 
            5: "Friday"
        }
        return day_map.get(date.dayOfWeek(), "Monday")

    def show_task_preview(self, task_id):
        """Show a quick preview of task details"""
        task = self.get_task_by_id(task_id)
        if task:
            # Create a preview dialog
            preview = QDialog(self)
            preview.setWindowTitle("Task Preview")
            preview.setFixedSize(400, 300)
            
            layout = QVBoxLayout(preview)
            
            # Task name
            name_label = QLabel(f"<b>{task[3]}</b>")  # task_name
            name_label.setStyleSheet("font-size: 16px; color: white;")
            layout.addWidget(name_label)
            
            # Due date
            due_label = QLabel(f"Due: {task[10] or 'No date'}")  # due_date
            due_label.setStyleSheet("color: #CCCCCC;")
            layout.addWidget(due_label)
            
            # Comments preview
            comments = task[12]  # comments field
            if comments:
                try:
                    comments_json = json.loads(comments)
                    if comments_json:
                        comment_text = QTextEdit()
                        comment_text.setHtml(comments_json[0].get("text", "No comments"))
                        comment_text.setReadOnly(True)
                        comment_text.setMaximumHeight(100)
                        layout.addWidget(QLabel("Latest Comment:"))
                        layout.addWidget(comment_text)
                except:
                    pass
            
            # Steps preview
            steps = task[8]  # steps field
            if steps:
                try:
                    steps_json = json.loads(steps)
                    if steps_json:
                        steps_text = "\n".join([f"• {step.get('name', '')}" for step in steps_json[:3]])  # First 3 steps
                        if len(steps_json) > 3:
                            steps_text += f"\n... and {len(steps_json) - 3} more"
                        steps_label = QLabel(steps_text)
                        steps_label.setStyleSheet("color: #CCCCCC; font-size: 12px;")
                        layout.addWidget(QLabel("Steps:"))
                        layout.addWidget(steps_label)
                except:
                    pass
            
            # Close button
            close_btn = QPushButton("Close")
            close_btn.clicked.connect(preview.accept)
            layout.addWidget(close_btn)
            
            preview.exec()

    def get_task_by_id(self, task_id: int):
        """Get task by ID - same as MainWindow method"""
        try:
            row = self.db("""
                SELECT
                    task_id, user_id, series_id, task_name, task_type, frequency,
                    tech_poc, document_path, steps, ppm_poc, due_date, status,
                    comments, start_work_date, reminder_10_days, reminder_5_days,
                    reminder_3_days, reminder_1_day, completed_date, is_weekend_holiday,
                    priority, category, tags, recurrence_end_date, last_modified,
                    created_at, folder_link
                FROM tasks
                WHERE task_id = ?
                LIMIT 1
            """, (task_id,))
            if row and len(row) > 0:
                return row[0]
            else:
                logging.error(f"No task found with ID {task_id}")
                return None
        except Exception as e:
            logging.error(f"Error fetching task {task_id}: {e}")
            return None
    def build_weekly_plan_item_widget(self, plan_id, item_name, item_type, notes, completed, due_date, is_recurring=False, reset_time=None):
        item_widget = QWidget()
        layout = QVBoxLayout(item_widget)
        layout.setSizeConstraint(QLayout.SetMinAndMaxSize)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(3)

        top_layout = QHBoxLayout()
        top_layout.setContentsMargins(0, 0, 0, 0)

        checkbox = QCheckBox()
        checkbox.setChecked(bool(completed))
        checkbox.toggled.connect(
            lambda checked, pid=plan_id, w=item_widget:
                (self.toggle_daily_completion(pid, checked),
                self.apply_completion_style(w, checked))
        )
        top_layout.addWidget(checkbox)

        display_name = item_name if len(item_name) <= 25 else item_name[:25] + "…"
        name_label = QLabel(display_name)
        name_label.setWordWrap(True)
        top_layout.addWidget(name_label, 1)

        expand_btn = QPushButton("▼")
        expand_btn.setFixedSize(20, 20)
        expand_btn.clicked.connect(lambda _, wid=item_widget, pid=plan_id: self.toggle_expand_state(wid, pid))
        top_layout.addWidget(expand_btn)

        layout.addLayout(top_layout)

        daily_notes_widget = QWidget()
        dn_layout = QVBoxLayout(daily_notes_widget)
        dn_edit = QTextEdit()
        dn_edit.setText(notes if notes else "")
        dn_layout.addWidget(dn_edit)
        daily_notes_widget.setVisible(False)
        layout.addWidget(daily_notes_widget)

        item_widget.daily_notes_section = daily_notes_widget
        item_widget.expand_btn = expand_btn

        item = QListWidgetItem()
        item.setData(Qt.UserRole, {"plan_id": plan_id, "expanded": False})
        return item_widget, item
        

    def load_weekly_plan(self):
        """Load existing weekly plan items - FIXED VERSION."""
        try:
            print("=== DEBUG: LOADING WEEKLY PLAN ===")

            # ---- Clear UI columns ----
            for day_list in self.day_columns.values():
                if isinstance(day_list, QListWidget):
                    day_list.clear()

            # ---- Clear pending bucket if it exists ----
            if hasattr(self, "pending_tasks_list"):
                self.pending_tasks_list.clear()

            # ---- Fetch plan items ----
            plan_items = self.db("""
                SELECT wp.plan_id, wp.day_of_week, wp.task_id, wp.quick_task_id,
                    wp.notes, wp.completed,
                    COALESCE(t.task_name, qt.description) AS item_name,
                    CASE
                        WHEN wp.task_id IS NOT NULL THEN 'task'
                        WHEN wp.quick_task_id IS NOT NULL THEN 'quick_task'
                        ELSE 'unknown'
                    END AS item_type,
                    t.due_date,
                    qt.is_recurring,
                    qt.reset_time
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id = ?
                ORDER BY
                    CASE wp.day_of_week
                        WHEN 'Monday' THEN 1
                        WHEN 'Tuesday' THEN 2
                        WHEN 'Wednesday' THEN 3
                        WHEN 'Thursday' THEN 4
                        WHEN 'Friday' THEN 5
                        WHEN 'Pending' THEN 6
                        ELSE 7
                    END,
                    wp.completed ASC,
                    wp.position ASC
            """, (self.user_id,))

            print(f"DEBUG: Retrieved {len(plan_items) if plan_items else 0} items from database")

            if not plan_items:
                plan_items = []
                print("DEBUG: No plan items found in database")

            # ---- Populate days ----
            items_processed = 0
            for (plan_id, day_of_week, task_id, quick_task_id,
                notes, completed, item_name, item_type, due_date,
                is_recurring, reset_time) in plan_items:

                print(f"DEBUG: Processing item - plan_id:{plan_id}, day:{day_of_week}, "
                    f"name:'{item_name}', type:{item_type}, recurring:{is_recurring}")

                # Pick the correct list widget target
                if day_of_week == "Pending" and hasattr(self, "pending_tasks_list"):
                    day_list = self.pending_tasks_list
                else:
                    if day_of_week not in self.day_columns:
                        print(f"DEBUG: SKIPPING - day '{day_of_week}' not in day_columns")
                        continue
                    day_list = self.day_columns[day_of_week]

                if not item_name:
                    item_name = "(Unnamed Task)"
                    print(f"DEBUG: WARNING - empty item name for plan_id {plan_id}")

                # ================================================
                # CREATE TASK BOX WIDGET
                # ================================================
                item_widget = QWidget()
                layout = QVBoxLayout(item_widget)
                layout.setSizeConstraint(QLayout.SetMinAndMaxSize)
                layout.setContentsMargins(6, 6, 6, 6)
                layout.setSpacing(3)

                # Top row
                top_layout = QHBoxLayout()
                top_layout.setContentsMargins(0, 0, 0, 0)

                # Checkbox - FIXED: Simple lambda with default arguments
                checkbox = QCheckBox()
                checkbox.setChecked(bool(completed))
                
                # FIX FOR CHECKBOX BUG: Use lambda with default args
                checkbox.toggled.connect(
                    lambda checked, pid=plan_id, wid=item_widget: self.handle_checkbox_toggle(checked, pid, wid)
                )
                
                checkbox.setStyleSheet("""
                    QCheckBox { spacing: 8px; }
                    QCheckBox::indicator {
                        width: 18px; height: 18px;
                        border-radius: 4px;
                        border: 2px solid #88C0D0;
                        background-color: #2E3440;
                    }
                    QCheckBox::indicator:hover {
                        border: 2px solid #A3BE8C;
                    }
                    QCheckBox::indicator:checked {
                        background-color: #A3BE8C;
                        border: 2px solid #A3BE8C;
                    }
                """)
                top_layout.addWidget(checkbox)

                # Task name
                display_name = item_name if len(item_name) <= 25 else item_name[:25] + "…"
                name_label = QLabel(display_name)
                name_label.setWordWrap(True)
                name_label.setStyleSheet(f"""
                    color: {'#808080' if completed else 'white'};
                    font-size: 11px;
                    font-weight: {'normal' if completed else 'bold'};
                    {'text-decoration: line-through;' if completed else ''}
                """)
                top_layout.addWidget(name_label, 1)

                # VISIBLE EDIT BUTTON - ONLY FOR QUICK TASKS
                if item_type == "quick_task":
                    edit_btn = QPushButton("Edit")
                    edit_btn.setFixedSize(35, 22)
                    edit_btn.setStyleSheet("""
                        QPushButton {
                            background: #4C566A;
                            border: 1px solid #88C0D0;
                            border-radius: 3px;
                            color: white;
                            font-size: 9px;
                            padding: 1px;
                        }
                        QPushButton:hover {
                            background: #5E81AC;
                        }
                    """)
                    edit_btn.setToolTip("Edit quick task")
                    
                    # FIX: Simple lambda with default args
                    edit_btn.clicked.connect(
                        lambda _, pid=plan_id, itype=item_type, iid=quick_task_id: 
                        self.edit_weekly_plan_item(pid, itype, iid)
                    )
                    top_layout.addWidget(edit_btn)

                # Expand Button
                expand_btn = QPushButton("▼")
                expand_btn.setFixedSize(22, 22)
                expand_btn.setStyleSheet("""
                    QPushButton {
                        background: #4C566A;
                        border: 1px solid #88C0D0;
                        border-radius: 3px;
                        color: #88C0D0;
                        font-size: 10px;
                        font-weight: bold;
                    }
                    QPushButton:hover {
                        background: #5E81AC;
                        color: white;
                    }
                """)
                
                # FIX: Simple lambda with default args
                expand_btn.clicked.connect(
                    lambda _, wid=item_widget, pid=plan_id: self.toggle_expand_state(wid, pid)
                )
                top_layout.addWidget(expand_btn)

                layout.addLayout(top_layout)

                # Optional Due Date
                if item_type == "task" and due_date:
                    due_label = QLabel(f"📅 {due_date}")
                    due_label.setStyleSheet("color: #88C0D0; font-size: 9px;")
                    layout.addWidget(due_label)

                # SYSTEM MESSAGE LABEL (greyed out, non-editable)
                if notes and notes.strip():
                    system_messages = [
                        "Planned for this day",
                        "Rolled over from",
                        "Carried over from",
                        "Daily recurring task",
                        "Weekly recurring task",
                        "Past due from",
                        "Moved to pending",
                        "Added to pending",
                        "One-time quick task",
                        "Past due task - was due"
                    ]
                    
                    # Check if it's a system message
                    is_system_msg = False
                    for msg in system_messages:
                        if notes.strip().startswith(msg):
                            is_system_msg = True
                            break
                    
                    if is_system_msg:
                        # Show system message in grey, italic
                        short_notes = notes.strip()
                        if len(short_notes) > 40:
                            short_notes = short_notes[:40] + "…"
                        system_label = QLabel(f"📌 {short_notes}")
                        system_label.setStyleSheet("color:#9CA3AF; font-size:9px; font-style:italic;")
                        system_label.setWordWrap(True)
                        layout.addWidget(system_label)
                    else:
                        # Show user notes normally
                        short_notes = notes.strip()
                        if len(short_notes) > 30:
                            short_notes = short_notes[:30] + "…"
                        notes_label = QLabel(f"📝 {short_notes}")
                        notes_label.setStyleSheet("color:#D8DEE9; font-size:9px; font-style:italic;")
                        notes_label.setWordWrap(True)
                        layout.addWidget(notes_label)

                # ================================================
                # EXPANDABLE DAILY NOTES SECTION
                # ================================================
                daily_notes_widget = QWidget()
                dn_layout = QVBoxLayout(daily_notes_widget)
                dn_layout.setContentsMargins(0, 5, 0, 0)

                dn_label = QLabel("Daily Notes:")
                dn_label.setStyleSheet("color:#A3BE8C; font-size:9px; font-weight:bold;")
                dn_layout.addWidget(dn_label)

                dn_edit = QTextEdit()
                dn_edit.setMaximumHeight(60)
                dn_edit.setPlaceholderText("Add notes, steps, or comments…")
                dn_edit.setStyleSheet("""
                    QTextEdit {
                        background-color:#3B4252;
                        border:1px solid #4C566A;
                        border-radius:3px;
                        color:white;
                        font-size:9px;
                        padding:4px;
                    }
                """)
                
                # SIMPLE FIX: Filter out system messages
                if notes and notes.strip():
                    system_messages = [
                        "Planned for this day",
                        "Rolled over from",
                        "Carried over from",
                        "Daily recurring task",
                        "Weekly recurring task",
                        "Past due from",
                        "Moved to pending",
                        "Added to pending",
                        "One-time quick task",
                        "Past due task - was due"
                    ]
                    
                    # Check if it's a system message
                    is_system = False
                    for msg in system_messages:
                        if notes.strip().startswith(msg):
                            is_system = True
                            break
                    
                    if is_system:
                        # System message - check for user text after colon
                        if ":" in notes:
                            parts = notes.split(":", 1)
                            if len(parts) > 1 and parts[1].strip():
                                # Has user text after system message
                                dn_edit.setText(parts[1].strip())
                            else:
                                # System message only
                                dn_edit.setText("")
                        else:
                            # System message only (no colon)
                            dn_edit.setText("")
                    else:
                        # Not a system message
                        dn_edit.setText(notes.strip())
                else:
                    dn_edit.setText("")

                # Auto-save timer - SIMPLE FIX
                timer = QTimer()
                timer.setSingleShot(True)
                # Use lambda with default args
                timer.timeout.connect(
                    lambda pid=plan_id, edit=dn_edit, orig=notes: self.save_notes_simple(pid, edit.toPlainText(), orig)
                )
                dn_edit.textChanged.connect(lambda: timer.start(300))

                dn_layout.addWidget(dn_edit)

                if is_recurring:
                    recurring_text = "🔁 Recurring"
                    if reset_time:
                        recurring_text += f" ({reset_time})"
                    recurring_label = QLabel(recurring_text)
                    recurring_label.setStyleSheet("color: #81A1C1; font-size: 9px;")
                    dn_layout.addWidget(recurring_label)

                daily_notes_widget.setVisible(False)
                layout.addWidget(daily_notes_widget)

                # Type icon
                type_icon = "🔁" if item_type == "quick_task" else "📋"
                type_label = QLabel(type_icon)
                type_label.setStyleSheet("font-size: 10px;")
                layout.addWidget(type_label)

                # Store widget refs
                item_widget.daily_notes_section = daily_notes_widget
                item_widget.expand_btn = expand_btn
                if item_type == "quick_task":
                    item_widget.edit_btn = edit_btn

                # QListWidgetItem payload
                item = QListWidgetItem()
                item.setData(Qt.UserRole, {
                    "plan_id": plan_id,
                    "type": item_type,
                    "id": task_id or quick_task_id,
                    "completed": completed,
                    "expanded": False,
                    "is_recurring": is_recurring
                })

                # Restore expanded state
                is_expanded = self.expanded_state.get(plan_id, False)
                item_data = item.data(Qt.UserRole)
                item_data["expanded"] = is_expanded
                item.setData(Qt.UserRole, item_data)

                if is_expanded:
                    item_widget.daily_notes_section.setVisible(True)
                    item_widget.expand_btn.setText("▲")
                    item.setSizeHint(QSize(200, 160))
                else:
                    item_widget.daily_notes_section.setVisible(False)
                    item_widget.expand_btn.setText("▼")
                    item.setSizeHint(QSize(200, 80))

                # Add to UI
                day_list.addItem(item)
                day_list.setItemWidget(item, item_widget)
                items_processed += 1

            print(f"DEBUG: Successfully processed {items_processed} items into UI")

            # Update pending bucket toggle text
            if hasattr(self, "pending_tasks_list") and hasattr(self, "pending_toggle_btn"):
                pending_count = self.pending_tasks_list.count()
                if pending_count > 0:
                    self.pending_toggle_btn.setText(f"▼ ({pending_count})")
                else:
                    self.pending_toggle_btn.setText("▼")

        except Exception as e:
            logging.error(f"Error loading weekly plan: {e}")
            print(f"DEBUG: ERROR in load_weekly_plan: {e}")

        self.update_day_column_states()

    def handle_checkbox_toggle(self, checked, plan_id, widget):
        """Handle checkbox toggle with immediate resorting."""
        try:
            print(f"DEBUG: Toggling plan_id={plan_id}, checked={checked}")
            
            # 1. Save notes for THIS widget only
            if widget:
                self.save_widget_notes(widget, plan_id)
            
            # 2. Update database
            self.db("""
                UPDATE weekly_plan 
                SET completed = ?
                WHERE plan_id = ?
            """, (1 if checked else 0, plan_id))
            
            # 3. Update widget style immediately
            if widget:
                self.apply_completion_style(widget, checked)
            
            # 4. Find which day this is in and resort THAT DAY ONLY
            day_name = self.find_day_for_item(widget)
            if day_name and day_name in self.day_columns:
                self.resort_day_column_smart(day_name, plan_id, checked)
            
        except Exception as e:
            logging.error(f"Error in handle_checkbox_toggle: {e}")

    def save_widget_notes(self, widget, plan_id):
        """Save notes from a specific widget."""
        try:
            text_edit = self.find_text_edit_in_widget(widget)
            if text_edit:
                notes_text = text_edit.toPlainText()
                self.db("""
                    UPDATE weekly_plan 
                    SET notes = ?
                    WHERE plan_id = ?
                """, (notes_text, plan_id))
                print(f"DEBUG: Saved notes for plan_id {plan_id}")
        except Exception as e:
            print(f"Error saving widget notes: {e}")

    def find_day_for_item(self, widget):
        """Find which day column contains this widget."""
        if not widget:
            return None
        
        for day_name, day_list in self.day_columns.items():
            for i in range(day_list.count()):
                item = day_list.item(i)
                if item and day_list.itemWidget(item) == widget:
                    return day_name
        return None

    def resort_day_column_smart(self, day_name, changed_plan_id, new_completed_status):
        """Smart resort of a single day column - preserves UI state."""
        day_list = self.day_columns[day_name]
        
        # Store all items with their current state
        items_data = []
        for i in range(day_list.count()):
            item = day_list.item(i)
            if item:
                widget = day_list.itemWidget(item)
                data = item.data(Qt.UserRole) or {}
                
                # Get current notes from widget if it exists
                current_notes = ""
                if widget:
                    text_edit = self.find_text_edit_in_widget(widget)
                    if text_edit:
                        current_notes = text_edit.toPlainText()
                
                items_data.append({
                    'item': item,
                    'widget': widget,
                    'plan_id': data.get('plan_id', 0),
                    'completed': data.get('completed', 0),
                    'position': data.get('position', i),
                    'current_notes': current_notes,  # Save UI state
                    'expanded': data.get('expanded', False)  # Save expanded state
                })
        
        # Update the changed item's completed status in our data
        for item_data in items_data:
            if item_data['plan_id'] == changed_plan_id:
                item_data['completed'] = new_completed_status
                break
        
        # Sort: incomplete first (0), then completed (1), then by original position
        items_data.sort(key=lambda x: (x['completed'], x['position']))
        
        # Update positions in database and reorder UI
        for new_position, item_data in enumerate(items_data, start=1):
            # Update database position
            self.db("""
                UPDATE weekly_plan 
                SET position = ?, completed = ?
                WHERE plan_id = ?
            """, (new_position, item_data['completed'], item_data['plan_id']))
            
            # Update item data
            if item_data['item']:
                data = item_data['item'].data(Qt.UserRole) or {}
                data['position'] = new_position
                data['completed'] = item_data['completed']
                item_data['item'].setData(Qt.UserRole, data)
        
        # Clear and re-add items in sorted order
        day_list.clear()
        for item_data in items_data:
            if item_data['item']:
                day_list.addItem(item_data['item'])
                if item_data['widget']:
                    day_list.setItemWidget(item_data['item'], item_data['widget'])
                    
                    # Restore notes text if widget has a QTextEdit
                    if item_data['current_notes']:
                        text_edit = self.find_text_edit_in_widget(item_data['widget'])
                        if text_edit:
                            text_edit.setText(item_data['current_notes'])
                    
                    # Restore expanded state
                    if hasattr(item_data['widget'], 'daily_notes_section'):
                        item_data['widget'].daily_notes_section.setVisible(item_data['expanded'])
                        if hasattr(item_data['widget'], 'expand_btn'):
                            item_data['widget'].expand_btn.setText("▲" if item_data['expanded'] else "▼")
        
        print(f"DEBUG: Resorted {day_name}, moved completed items to bottom")

    def find_widget_by_plan_id(self, plan_id):
        """Find widget by plan_id in current UI."""
        for day_name, day_list in self.day_columns.items():
            for i in range(day_list.count()):
                item = day_list.item(i)
                if item and item.data(Qt.UserRole):
                    if item.data(Qt.UserRole).get('plan_id') == plan_id:
                        return day_list.itemWidget(item)
        return None


    def find_day_for_plan_id(self, plan_id):
        """Find which day contains this plan_id."""
        for day_name, day_list in self.day_columns.items():
            for i in range(day_list.count()):
                item = day_list.item(i)
                if item and item.data(Qt.UserRole):
                    if item.data(Qt.UserRole).get('plan_id') == plan_id:
                        return day_name
        return None

    def sort_day_column(self, day_name):
        """Re-sort items in a day column (completed at bottom)."""
        day_list = self.day_columns[day_name]
        
        # Get all items and their data
        items_data = []
        for i in range(day_list.count()):
            item = day_list.item(i)
            if item and item.data(Qt.UserRole):
                items_data.append({
                    'item': item,
                    'data': item.data(Qt.UserRole),
                    'completed': item.data(Qt.UserRole).get('completed', 0),
                    'position': item.data(Qt.UserRole).get('position', i)
                })
        
        # Sort: incomplete first, then completed, then by position
        items_data.sort(key=lambda x: (
            0 if x['completed'] == 0 else 1,  # Incomplete first
            x['position']  # Then by position
        ))
        
        # Clear and re-add in sorted order
        day_list.clear()
        for item_data in items_data:
            day_list.addItem(item_data['item'])
            # Re-apply widget if needed
            widget = self.create_item_widget_from_data(item_data['data'])
            day_list.setItemWidget(item_data['item'], widget)

    def save_all_pending_notes(self):
        """Save all unsaved notes before any operation that reloads UI."""
        for day_name, day_list in self.day_columns.items():
            for i in range(day_list.count()):
                item = day_list.item(i)
                if item:
                    widget = day_list.itemWidget(item)
                    if widget and hasattr(widget, 'daily_notes_section'):
                        # Find the QTextEdit and save its content
                        text_edit = widget.daily_notes_section.findChild(QTextEdit)
                        if text_edit:
                            data = item.data(Qt.UserRole)
                            if data and 'plan_id' in data:
                                current_text = text_edit.toPlainText()
                                # Save immediately
                                self.save_notes_simple(data['plan_id'], current_text, "")

    def save_notes_simple(self, plan_id, user_notes, original_notes):
        """Save notes - simple version."""
        try:
            system_messages = [
                "Planned for this day",
                "Rolled over from", 
                "Carried over from",
                "Daily recurring task",
                "Weekly recurring task", 
                "Past due from",
                "Moved to pending",
                "Added to pending",
                "One-time quick task",
                "Past due task - was due"
            ]
            
            # Check if original was a system message
            original_is_system = False
            system_prefix = ""
            
            if original_notes:
                for msg in system_messages:
                    if original_notes.strip().startswith(msg):
                        original_is_system = True
                        system_prefix = msg
                        break
            
            # Build final notes
            if original_is_system and user_notes.strip():
                # System message + user notes
                final_notes = f"{system_prefix}: {user_notes.strip()}"
            elif original_is_system and not user_notes.strip():
                # System message only
                final_notes = system_prefix
            elif not original_is_system and user_notes.strip():
                # User notes only
                final_notes = user_notes.strip()
            else:
                # Nothing
                final_notes = ""
            
            # Save
            self.db("UPDATE weekly_plan SET notes=? WHERE plan_id=?", (final_notes, plan_id))
            print(f"Saved notes for plan_id {plan_id}")
            
        except Exception as e:
            logging.error(f"Error saving notes: {e}")

    def save_combined_notes(self, plan_id, user_notes, original_notes):
        """Save notes - SIMPLIFIED version."""
        try:
            system_messages = [
                "Planned for this day",
                "Rolled over from", 
                "Carried over from",
                "Daily recurring task",
                "Weekly recurring task", 
                "Past due from",
                "Moved to pending",
                "Added to pending",
                "One-time quick task",
                "Past due task - was due"
            ]
            
            # Check if original was a system message
            original_is_system = False
            system_prefix = ""
            
            if original_notes:
                for msg in system_messages:
                    if original_notes.strip().startswith(msg):
                        original_is_system = True
                        system_prefix = msg
                        break
            
            # Build final notes
            if original_is_system and user_notes.strip():
                # System message + user notes
                final_notes = f"{system_prefix}: {user_notes.strip()}"
            elif original_is_system and not user_notes.strip():
                # System message only
                final_notes = system_prefix
            elif not original_is_system and user_notes.strip():
                # User notes only
                final_notes = user_notes.strip()
            else:
                # Nothing
                final_notes = ""
            
            # Save
            self.db("UPDATE weekly_plan SET notes=? WHERE plan_id=?", (final_notes, plan_id))
            print(f"Saved notes for plan_id {plan_id}")
            
        except Exception as e:
            logging.error(f"Error saving notes: {e}")


    def apply_completion_style(self, widget, completed):
        """Instantly update strike-through + color when checkbox toggled."""
        name_label = widget.findChild(QLabel)  # first QLabel = task name
        if not name_label:
            return

        if completed:
            name_label.setStyleSheet("""
                color: #808080;
                font-size: 11px;
                font-weight: normal;
                text-decoration: line-through;
            """)
        else:
            name_label.setStyleSheet("""
                color: white;
                font-size: 11px;
                font-weight: bold;
            """)


    def create_expandable_item_widget(self, plan_id, item_name, item_type, due_date,
                                notes, completed, is_recurring, reset_time):
        """Create an expandable widget for weekly plan items (with real DB-saving notes)."""

        # ---------------------------------------------------------------
        # Main container
        # ---------------------------------------------------------------
        main_widget = QWidget()
        main_layout = QVBoxLayout(main_widget)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(4)

        # ---------------------------------------------------------------
        # TOP SECTION – always visible
        # ---------------------------------------------------------------
        top_widget = QWidget()
        top_layout = QHBoxLayout(top_widget)
        top_layout.setContentsMargins(0, 0, 0, 0)

        # Completion checkbox
        checkbox = QCheckBox()
        checkbox.setChecked(bool(completed))
        checkbox.toggled.connect(lambda checked, pid=plan_id, w=main_widget:
                                (self.toggle_daily_completion(pid, checked),
                                self.apply_completion_style(w, checked)))
        top_layout.addWidget(checkbox)

        # Task name (truncate)
        display_name = (item_name[:25] + "...") if len(item_name) > 25 else item_name

        name_label = QLabel(display_name)
        name_label.setStyleSheet(f"""
            color: {'#808080' if completed else 'white'};
            font-size: 11px;
            font-weight: {'normal' if completed else 'bold'};
            {'text-decoration: line-through;' if completed else ''}
        """)
        name_label.setWordWrap(True)
        top_layout.addWidget(name_label, 1)

        # Expand-collapse button
        expand_btn = QPushButton("▼")
        expand_btn.setFixedSize(20, 20)
        expand_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                color: #88C0D0;
                font-size: 10px;
            }
            QPushButton:hover {
                background: rgba(136, 192, 208, 0.2);
                border-radius: 3px;
            }
        """)
        expand_btn.clicked.connect(lambda:
            self.toggle_expand_state(main_widget, {
                "plan_id": plan_id,
                "item_name": item_name,
                "item_type": item_type,
                "due_date": due_date,
                "notes": notes,  # Changed from daily_notes to notes
                "is_recurring": is_recurring  # Added this
            })
        )
        top_layout.addWidget(expand_btn)

        main_layout.addWidget(top_widget)

        # ---------------------------------------------------------------
        # BOTTOM SECTION – expandable details
        # ---------------------------------------------------------------
        bottom_widget = QWidget()
        bottom_layout = QVBoxLayout(bottom_widget)
        bottom_layout.setContentsMargins(20, 4, 0, 4)

        # Due date
        if item_type == "task" and due_date:
            due_label = QLabel(f"📅 {due_date}")
            due_label.setStyleSheet("color: #88C0D0; font-size: 9px;")
            bottom_layout.addWidget(due_label)

        # Original notes stored in tasks.notes (static notes)
        if notes and notes.strip():
            trimmed = (notes.strip()[:30] + "...") if len(notes.strip()) > 30 else notes.strip()
            notes_label = QLabel(f"📝 {trimmed}")
            notes_label.setStyleSheet("color: #D8DEE9; font-size: 9px; font-style: italic;")
            notes_label.setWordWrap(True)
            bottom_layout.addWidget(notes_label)

        # ---------------------------------------------------------------
        # DAILY NOTES (the editable text box that MUST save to DB)
        # ---------------------------------------------------------------
        notes_label2 = QLabel("Daily Notes:")
        notes_label2.setStyleSheet("color: #A3BE8C; font-size: 9px; font-weight: bold; margin-top: 4px;")
        bottom_layout.addWidget(notes_label2)

        notes_edit = QTextEdit()
        notes_edit.setMaximumHeight(60)
        notes_edit.setPlaceholderText("Add notes, steps, or comments for today...")
        notes_edit.setStyleSheet("""
            QTextEdit {
                background-color: #3B4252;
                border: 1px solid #4C566A;
                border-radius: 3px;
                color: white;
                font-size: 9px;
                padding: 4px;
            }
        """)

        # Load actual DB-stored notes into the box
        notes_edit.setText(notes if notes else "")  # Changed from daily_notes to notes

        # Debounced auto-save timer
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(
            lambda pid=plan_id, edit=notes_edit: self.db(
                "UPDATE weekly_plan SET notes=? WHERE plan_id=?",
                (edit.toPlainText(), pid)
            )
        )

        # Every keystroke resets the timer (300ms debounce)
        notes_edit.textChanged.connect(lambda: timer.start(300))

        bottom_layout.addWidget(notes_edit)

        # Recurring indicator
        if is_recurring:
            recurring_label = QLabel("🔁 Recurring" + (f" ({reset_time})" if reset_time else ""))
            recurring_label.setStyleSheet("color: #81A1C1; font-size: 9px; margin-top: 4px;")
            bottom_layout.addWidget(recurring_label)

        # Type icon
        type_label = QLabel("🔁" if item_type == "quick_task" else "📋")
        type_label.setStyleSheet("font-size: 10px; margin-top: 4px;")
        bottom_layout.addWidget(type_label)

        # Hide bottom section initially
        bottom_widget.setVisible(False)
        main_layout.addWidget(bottom_widget)

        # Store hide/show references
        main_widget.bottom_section = bottom_widget
        main_widget.expand_btn = expand_btn

        return main_widget

    def toggle_sort_order(self):
        """Toggle between A-Z and Z-A sorting for available tasks"""
        try:
            if not hasattr(self, '_available_tasks_sort_order'):
                self._available_tasks_sort_order = "asc"  # Default to ascending
            
            # Toggle the sort order
            if self._available_tasks_sort_order == "asc":
                self._available_tasks_sort_order = "desc"
                self.sort_btn.setText("Sort: Z-A")
            else:
                self._available_tasks_sort_order = "asc"
                self.sort_btn.setText("Sort: A-Z")
            
            # Save the sort button reference if needed elsewhere
            if not hasattr(self, 'sort_btn'):
                self.sort_btn = self.sender()  # The button that triggered this
            
            # Re-apply the current filter with new sort order
            show_all = self.filter_available_btn.isChecked() if hasattr(self, 'filter_available_btn') else True
            self.load_available_tasks(show_all=show_all)
            
        except Exception as e:
            logging.error(f"Error toggling sort order: {e}")


    def toggle_expand_state(self, widget, plan_id, item=None):
        """Toggle the expanded state of a weekly plan item"""
        try:
            # Toggle visibility
            is_visible = not widget.daily_notes_section.isVisible()
            widget.daily_notes_section.setVisible(is_visible)
            
            # Update button icon
            widget.expand_btn.setText("▲" if is_visible else "▼")
            
            # Find the QListWidgetItem if not provided
            if not item:
                parent_list = None
                for day_list in self.day_columns.values():
                    for i in range(day_list.count()):
                        if day_list.itemWidget(day_list.item(i)) == widget:
                            parent_list = day_list
                            item = day_list.item(i)
                            break
                    if parent_list:
                        break
            
            if item:
                # Update size hint based on expansion state
                if is_visible:
                    item.setSizeHint(QSize(200, 160))  # Expanded height
                else:
                    item.setSizeHint(QSize(200, 80))   # Collapsed height
                
                # Update the data
                item_data = item.data(Qt.UserRole)
                if item_data:
                    item_data["expanded"] = is_visible
                    item.setData(Qt.UserRole, item_data)
                    self.expanded_state[plan_id] = is_visible
            
        except Exception as e:
            logging.error(f"Error toggling expand state: {e}")

    def toggle_pending_bucket(self):
        """Toggle visibility of the pending bucket"""
        try:
            if hasattr(self, 'pending_tasks_list'):
                is_visible = not self.pending_tasks_list.isVisible()
                self.pending_tasks_list.setVisible(is_visible)
                self.pending_toggle_btn.setText("▲" if is_visible else "▼")
        except Exception as e:
            logging.error(f"Error toggling pending bucket: {e}")

    def add_item_to_pending_bucket(self, plan_id, task_id, quick_task_id, item_name, 
                                item_type, notes, completed, due_date, is_recurring):
        """Add an item to the pending bucket list"""
        try:
            if not hasattr(self, 'pending_tasks_list'):
                return
                
            # Create widget for pending item
            pending_widget = QWidget()
            layout = QVBoxLayout(pending_widget)
            layout.setContentsMargins(8, 6, 8, 6)
            
            # Task name with type indicator
            type_icon = "🔁" if is_recurring else "📌"
            name_label = QLabel(f"{type_icon} {item_name}")
            name_label.setStyleSheet(f"""
                color: {'#808080' if completed else '#D8DEE9'};
                font-size: 12px;
                font-weight: {'normal' if completed else 'bold'};
                {'text-decoration: line-through;' if completed else ''}
            """)
            name_label.setWordWrap(True)
            layout.addWidget(name_label)
            
            # Due date if available
            if due_date:
                due_label = QLabel(f"📅 {due_date}")
                due_label.setStyleSheet("color: #88C0D0; font-size: 10px;")
                layout.addWidget(due_label)
            
            # Create list item
            item = QListWidgetItem()
            item.setData(Qt.UserRole, {
                "plan_id": plan_id,
                "type": item_type,
                "id": task_id or quick_task_id,
                "completed": completed,
                "in_pending": True
            })
            
            self.pending_tasks_list.addItem(item)
            self.pending_tasks_list.setItemWidget(item, pending_widget)
            
        except Exception as e:
            logging.error(f"Error adding item to pending bucket: {e}")

    def save_daily_notes(self, plan_id, notes):
        """Save daily notes to database with debounce"""
        try:
            self.db("""
                UPDATE weekly_plan 
                SET daily_notes = ? 
                WHERE plan_id = ?
            """, (notes, plan_id))
            
            print(f"Saved daily notes for plan_id {plan_id}")
            
        except Exception as e:
            logging.error(f"Error saving daily notes: {e}")

    def toggle_daily_completion(self, plan_id, completed):
        """Toggle daily completion status WITHOUT affecting notes."""
        try:
            # First get current notes to preserve them
            current_notes = self.db("SELECT notes FROM weekly_plan WHERE plan_id = ?", (plan_id,))
            notes = current_notes[0][0] if current_notes and current_notes[0] else ""
            
            # Update ONLY the completion status, preserve notes
            self.db("""
                UPDATE weekly_plan 
                SET completed = ?
                WHERE plan_id = ?
            """, (1 if completed else 0, notes, plan_id))

            # UI feedback
            if completed:
                print(f"Task {plan_id} marked complete (notes preserved)")
            
            # Trigger global refresh
            if self.main_window and hasattr(self.main_window, "refresh_everything"):
                self.main_window.refresh_everything()

        except Exception as e:
            logging.error(f"Error toggling daily completion: {e}")


    def show_add_task_dialog(self, day_name):
        """Open a dialog to create a NEW quick task directly in this day"""
        from PySide6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QLineEdit,
                                    QTextEdit, QPushButton, QHBoxLayout, QTimeEdit,
                                    QCheckBox, QFrame)
        from PySide6.QtCore import QTime
        from datetime import datetime

        dialog = QDialog(self)
        
        # Set window title based on day_name - DO THIS RIGHT AFTER CREATING DIALOG
        if day_name == "Pending":
            dialog.setWindowTitle("Add Task to Pending Bucket")
        else:
            dialog.setWindowTitle(f"Add Quick Task to {day_name}")
            
        dialog.resize(450, 350)

        layout = QVBoxLayout(dialog)

        # Task description
        layout.addWidget(QLabel("Task description:"))
        desc_input = QLineEdit()
        desc_input.setPlaceholderText("What do you need to do?")
        layout.addWidget(desc_input)

        # Notes (optional)
        layout.addWidget(QLabel("Notes (optional):"))
        notes_input = QTextEdit()
        notes_input.setMaximumHeight(70)
        notes_input.setPlaceholderText("Additional details...")
        layout.addWidget(notes_input)

        # Alert Time Section
        time_section = QFrame()
        time_section.setFrameStyle(QFrame.StyledPanel)
        time_layout = QVBoxLayout(time_section)
        
        # Enable alert checkbox
        alert_checkbox = QCheckBox("Set pop-up alert for this task")
        alert_checkbox.setChecked(False)
        time_layout.addWidget(alert_checkbox)
        
        # Time selection
        time_row = QHBoxLayout()
        time_row.addWidget(QLabel("Alert time:"))
        time_edit = QTimeEdit()
        time_edit.setTime(QTime(9, 0))  # Default to 9:00 AM
        time_edit.setEnabled(False)  # Initially disabled
        time_row.addWidget(time_edit)
        time_row.addStretch()
        time_layout.addLayout(time_row)
        
        layout.addWidget(time_section)

        # Enable/disable time edit based on checkbox
        alert_checkbox.toggled.connect(time_edit.setEnabled)

        # Recurring option
        recurring_checkbox = QCheckBox("Make this a recurring task (appears every weekday)")
        recurring_checkbox.setChecked(False)
        layout.addWidget(recurring_checkbox)

        # Buttons
        btn_row = QHBoxLayout()
        save_btn = QPushButton("Save Task")
        cancel_btn = QPushButton("Cancel")
        btn_row.addWidget(save_btn)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)

        cancel_btn.clicked.connect(dialog.reject)

        def save_task():
            desc = desc_input.text().strip()
            notes = notes_input.toPlainText().strip()
            has_alert = alert_checkbox.isChecked()
            reset_time = time_edit.time().toString("HH:mm") if has_alert else None
            is_recurring = recurring_checkbox.isChecked()

            if not desc:
                self.show_popup("Please enter a task description.")
                return

            try:
                print(f"=== DEBUG START ===")
                print(f"User ID: {self.user_id}")
                print(f"Description: '{desc}'")
                print(f"Recurring: {is_recurring}")
                print(f"Reset time: {reset_time}")
                
                # 🚨 DEBUG: Test if quick_tasks table exists and has data
                test_query = self.db("SELECT COUNT(*) FROM quick_tasks WHERE user_id = ?", (self.user_id,))
                print(f"DEBUG: Current quick_tasks count: {test_query[0][0]}")
                
                # 🚨 DEBUG: Check the highest current ID
                max_id_query = self.db("SELECT MAX(quick_task_id) FROM quick_tasks WHERE user_id = ?", (self.user_id,))
                current_max_id = max_id_query[0][0] if max_id_query and max_id_query[0][0] else 0
                print(f"DEBUG: Current max quick_task_id: {current_max_id}")
                
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                
                # 1) Insert into quick_tasks table
                print(f"DEBUG: Executing INSERT with timestamp: {timestamp}")
                insert_result = self.db("""
                    INSERT INTO quick_tasks (user_id, description, completed, timestamp, is_recurring, reset_time)
                    VALUES (?, ?, 0, ?, ?, ?)
                """, (self.user_id, desc, timestamp, 1 if is_recurring else 0, reset_time))
                print(f"DEBUG: INSERT result: {insert_result}")
                
                # 2) Get the new quick_task_id - TRY MULTIPLE METHODS
                print("DEBUG: Method 1 - last_insert_rowid()")
                result1 = self.db("SELECT last_insert_rowid()", ())
                print(f"DEBUG: last_insert_rowid() result: {result1}")
                
                quick_task_id = None
                if result1 and len(result1) > 0:
                    quick_task_id = result1[0][0]
                    print(f"DEBUG: Method 1 ID: {quick_task_id}")
                
                # If method 1 fails, try method 2
                if not quick_task_id or quick_task_id == 0:
                    print("DEBUG: Method 2 - MAX(quick_task_id)")
                    result2 = self.db("SELECT MAX(quick_task_id) FROM quick_tasks WHERE user_id = ?", (self.user_id,))
                    print(f"DEBUG: MAX result: {result2}")
                    if result2 and result2[0][0]:
                        quick_task_id = result2[0][0]
                        print(f"DEBUG: Method 2 ID: {quick_task_id}")
                
                # If method 2 fails, try method 3  
                if not quick_task_id or quick_task_id == 0:
                    print("DEBUG: Method 3 - Get all and find latest")
                    result3 = self.db("SELECT quick_task_id FROM quick_tasks WHERE user_id = ? ORDER BY quick_task_id DESC LIMIT 1", (self.user_id,))
                    print(f"DEBUG: Latest ID result: {result3}")
                    if result3 and result3[0][0]:
                        quick_task_id = result3[0][0]
                        print(f"DEBUG: Method 3 ID: {quick_task_id}")
                
                print(f"DEBUG: FINAL quick_task_id: {quick_task_id}")
                
                if not quick_task_id or quick_task_id == 0:
                    raise Exception(f"ALL METHODS FAILED - Could not get valid quick_task_id. Methods returned: {result1}, {result2}, {result3}")
                
                # 3) Add to weekly_plan for the selected day OR Pending bucket
                if day_name == "Pending":
                    # For Pending bucket, we need to ensure it's in the database
                    day_for_db = "Pending"
                else:
                    day_for_db = day_name
                    
                position_result = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1 
                    FROM weekly_plan 
                    WHERE user_id = ? AND day_of_week = ?
                """, (self.user_id, day_for_db))
                position = position_result[0][0] if position_result and position_result[0] else 1
                print(f"DEBUG: Position in {day_for_db}: {position}")
                
                self.db("""
                    INSERT INTO weekly_plan (user_id, quick_task_id, day_of_week, position, notes)
                    VALUES (?, ?, ?, ?, ?)
                """, (self.user_id, quick_task_id, day_for_db, position, notes))
                print("DEBUG: Added to weekly_plan")
                
                # 4) If recurring, add to all other weekdays too (unless it's in Pending bucket)
                if is_recurring and day_name != "Pending":
                    weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
                    for day in weekdays:
                        if day != day_name:
                            position_result = self.db("""
                                SELECT COALESCE(MAX(position), 0) + 1 
                                FROM weekly_plan 
                                WHERE user_id = ? AND day_of_week = ?
                            """, (self.user_id, day))
                            position = position_result[0][0] if position_result and position_result[0] else 1
                            
                            self.db("""
                                INSERT INTO weekly_plan (user_id, quick_task_id, day_of_week, position, notes)
                                VALUES (?, ?, ?, ?, ?)
                            """, (self.user_id, quick_task_id, day, position, "Daily recurring"))
                            print(f"DEBUG: Added to {day} at position {position}")
                
                print("=== DEBUG SUCCESS ===")
                
                # 5) Success
                dialog.accept()
                self.load_weekly_plan()
                if hasattr(self.main_window, "refresh_everything"):
                    self.main_window.refresh_everything()

                self.quick_tasks_tab.load_quick_tasks()
                
                if has_alert:
                    self.show_popup(f"Quick task added to {day_name} with alert set for {reset_time}" + (" (recurring)" if is_recurring else ""))
                else:
                    self.show_popup(f"Quick task added to {day_name}" + (" (recurring)" if is_recurring else ""))

            except Exception as e:
                print(f"=== DEBUG ERROR ===")
                print(f"ERROR: {e}")
                import traceback
                traceback.print_exc()
                logging.error(f"Error adding quick task: {e}")
                self.show_popup(f"Error: {str(e)}")

        save_btn.clicked.connect(save_task)
        dialog.exec()


    def show_day_context_menu(self, position, day_name):
        """Show context menu for day items with delete option"""
        day_list = self.day_columns[day_name]
        item = day_list.itemAt(position)
        
        if item:
            menu = QMenu(self)
            
            complete_action = QAction("Mark Complete", self)
            delete_action = QAction("🗑️ Delete", self)
            
            menu.addAction(complete_action)
            menu.addAction(delete_action)
            
            complete_action.triggered.connect(lambda: self.toggle_task_completion(item, day_name))
            delete_action.triggered.connect(lambda: self.remove_task_from_day(item, day_name))
            
            menu.exec(day_list.mapToGlobal(position))
       

    def clear_all_planned_tasks(self):
        """Clear only manually-added one-time tasks. KEEP recurring quick tasks and weekly recurring tasks."""
        reply = QMessageBox.question(
            self,
            "Clear All",
            "Clear all ONE-TIME planned tasks? (Recurring tasks will be preserved.)",
            QMessageBox.Yes | QMessageBox.No
        )

        if reply != QMessageBox.Yes:
            return

        try:
            # DELETE RULES:
            # 1. Delete WEEKLY_PLAN rows tied to NON-RECURRING quick_tasks
            # 2. Delete WEEKLY_PLAN rows tied to NON-RECURRING regular tasks

            self.db("""
                DELETE FROM weekly_plan
                WHERE user_id = ?
                AND (
                        -- Delete non-recurring quick tasks
                        (quick_task_id IS NOT NULL AND quick_task_id IN (
                            SELECT quick_task_id FROM quick_tasks
                            WHERE user_id = ? AND (is_recurring IS NULL OR is_recurring = 0)
                        ))
                        OR
                        -- Delete non-recurring regular tasks
                        (task_id IS NOT NULL AND task_id IN (
                            SELECT task_id FROM tasks
                            WHERE user_id = ? AND LOWER(frequency) NOT IN ('weekly', 'daily')
                        ))
                    )
            """, (self.user_id, self.user_id, self.user_id))

            self.load_weekly_plan()
            self.main_window.refresh_everything()
            self.show_popup("All one-time planned tasks cleared. Recurring tasks preserved!")

        except Exception as e:
            logging.error(f"Error clearing weekly tasks safely: {e}")


    def toggle_task_completion(self, item, day_name):
        """Toggle task completion status"""
        try:
            data = item.data(Qt.UserRole)
            completed = not data.get("completed", False)
            
            self.db("""
                UPDATE weekly_plan 
                SET completed = ? 
                WHERE plan_id = ?
            """, (completed, data["plan_id"]))
            
            self.load_weekly_plan()
            self.main_window.refresh_everything()
            
        except Exception as e:
            logging.error(f"Error toggling task completion: {e}")

    def remove_task_from_day(self, item, day_name):
        """Remove task from weekly plan with recurrence options."""
        try:
            data = item.data(Qt.UserRole)
            plan_id = data["plan_id"]
            item_type = data["type"]
            item_id = data["id"]

            # Get task info for the dialog
            task_name = ""
            is_recurring = False
            
            if item_type == "task":
                # For main tasks, check if it's recurring
                task_data = self.db("SELECT task_name, frequency FROM tasks WHERE task_id = ?", (item_id,))
                if task_data:
                    task_name = task_data[0][0]
                    is_recurring = task_data[0][1] and task_data[0][1] != "One-time"
            else:  # quick_task
                # For quick tasks, check is_recurring flag
                task_data = self.db("SELECT description, is_recurring FROM quick_tasks WHERE quick_task_id = ?", (item_id,))
                if task_data:
                    task_name = task_data[0][0]
                    is_recurring = bool(task_data[0][1])

            # Show confirmation dialog with recurrence options
            if is_recurring:
                dialog = RecurrenceDeleteDialog(self, task_name, item_type)
                if dialog.exec() == QDialog.Accepted:
                    delete_type = dialog.get_delete_type()
                    
                    if delete_type == "this_instance":
                        # Delete only this instance
                        self.db("DELETE FROM weekly_plan WHERE plan_id = ?", (plan_id,))
                        self.show_popup("Removed this instance only.")
                        
                    elif delete_type == "all_future":
                        # Delete this and all future instances
                        self.db("DELETE FROM weekly_plan WHERE plan_id = ?", (plan_id,))
                        # For quick tasks, turn off recurrence
                        if item_type == "quick_task":
                            self.db("UPDATE quick_tasks SET is_recurring = 0 WHERE quick_task_id = ?", (item_id,))
                            self.show_popup("Removed this instance and turned off recurrence.")
                        else:
                            self.show_popup("Removed this instance.")
                            
                    elif delete_type == "all_instances":
                        # Delete all instances across all days
                        if item_type == "task":
                            self.db("DELETE FROM weekly_plan WHERE task_id = ? AND user_id = ?", 
                                (item_id, self.user_id))
                        else:  # quick_task
                            self.db("DELETE FROM weekly_plan WHERE quick_task_id = ? AND user_id = ?", 
                                (item_id, self.user_id))
                            self.db("DELETE FROM quick_tasks WHERE quick_task_id = ?", (item_id,))
                        self.show_popup("Deleted all instances completely.")
                else:
                    # User cancelled
                    return
            else:
                # Non-recurring task - simple delete
                reply = QMessageBox.question(
                    self, "Confirm Delete",
                    f"Delete '{task_name}'?",
                    QMessageBox.Yes | QMessageBox.No
                )
                if reply == QMessageBox.Yes:
                    self.db("DELETE FROM weekly_plan WHERE plan_id = ?", (plan_id,))
                    # Also delete quick task entry if it's a one-time quick task
                    if item_type == "quick_task":
                        self.db("DELETE FROM quick_tasks WHERE quick_task_id = ?", (item_id,))
                    self.show_popup("Task deleted.")
                else:
                    return

            # Refresh UI
            self.load_weekly_plan()
            self.main_window.refresh_everything()
            if item_type == "quick_task" and self.quick_tasks_tab:
                self.quick_tasks_tab.load_quick_tasks()

        except Exception as e:
            logging.error(f"Error removing task from day: {e}")


    def handle_day_drop_event(self, event, target_day_list):
        """Handle drops into day columns - PRESERVE NOTES."""
        try:
            source = event.source()

            # Identify target day
            target_day_name = None
            for day_name, day_list in self.day_columns.items():
                if day_list == target_day_list:
                    target_day_name = day_name
                    break

            if not target_day_name:
                event.ignore()
                return

            # CASE 1 — DRAGGED FROM AVAILABLE TASKS LIST
            if source == self.available_tasks_list:
                items = source.selectedItems()
                if items:
                    item = items[0]
                    item_data = item.data(Qt.UserRole)

                    if not item_data:
                        event.ignore()
                        return

                    dialog = MultiDaySelectDialog(self)
                    if dialog.exec():
                        chosen_days = dialog.selected_days()
                        if not chosen_days:
                            self.show_popup("No days selected.")
                            event.acceptProposedAction()
                            return

                        for day in chosen_days:
                            if not self.check_existing_in_day(day, item_data):
                                self.add_dragged_task_to_day(day, item_data)

                        self.load_weekly_plan()
                        self.main_window.refresh_everything()
                        self.show_popup(f"Task added to: {', '.join(chosen_days)}")

                    event.acceptProposedAction()
                    return

            # CASE 2 — DRAGGED FROM ANOTHER DAY COLUMN
            elif source in self.day_columns.values():
                items = source.selectedItems()
                if not items:
                    event.ignore()
                    return

                item = items[0]
                item_data = item.data(Qt.UserRole)

                if not item_data or "plan_id" not in item_data:
                    event.ignore()
                    return

                # Find source day name
                source_day_name = None
                for day_name, day_list in self.day_columns.items():
                    if day_list == source:
                        source_day_name = day_name
                        break

                if not source_day_name:
                    event.ignore()
                    return

                plan_id = item_data["plan_id"]
                
                # Get notes before moving
                current_notes = self.db("SELECT notes FROM weekly_plan WHERE plan_id = ?", (plan_id,))
                notes = current_notes[0][0] if current_notes and current_notes[0] else ""

                # CROSS-DAY MOVE or SAME-DAY REORDER (notes preserved in move_task_between_days)
                self.move_task_between_days(
                    plan_id,
                    source_day_name,
                    target_day_name,
                    target_listwidget=target_day_list,
                    event=event
                )

                self.load_weekly_plan()
                self.main_window.refresh_everything()
                self.show_popup(f"Task moved from {source_day_name} to {target_day_name}")

                event.acceptProposedAction()
                return

            event.ignore()

        except Exception as e:
            logging.error(f"Error handling drop event: {e}")
            event.ignore()



    def move_task_between_days(self, plan_id, from_day, to_day, target_listwidget=None, event=None):
        """
        Move or reorder a task - FIXED for same-day reordering.
        """
        try:
            # Get current notes BEFORE any changes
            current_notes = self.db("SELECT notes FROM weekly_plan WHERE plan_id = ?", (plan_id,))
            notes = current_notes[0][0] if current_notes and current_notes[0] else ""
            
            # ---------------------------------------------------------
            # CASE 1 — MOVING TO DIFFERENT DAY
            # ---------------------------------------------------------
            if from_day != to_day:
                new_position = self.db("""
                    SELECT COALESCE(MAX(position), 0) + 1
                    FROM weekly_plan
                    WHERE user_id = ? AND day_of_week = ?
                """, (self.user_id, to_day))[0][0]

                # Update with preserved notes
                self.db("""
                    UPDATE weekly_plan
                    SET day_of_week = ?, position = ?, notes = ?
                    WHERE plan_id = ? AND user_id = ?
                """, (to_day, new_position, notes, plan_id, self.user_id))

                print(f"[MOVE] plan_id {plan_id}: {from_day} ➝ {to_day}")
                return

            # ---------------------------------------------------------
            # CASE 2 — SAME-DAY REORDER (FIXED)
            # ---------------------------------------------------------
            if not target_listwidget:
                print("[ERROR] Same-day reorder missing target list widget")
                return
            
            # Get drop position
            drop_pos = target_listwidget.indexAt(event.pos()).row()
            if drop_pos < 0:
                drop_pos = target_listwidget.count() - 1
            
            print(f"[REORDER] Moving plan_id {plan_id} to position {drop_pos} in {from_day}")
            
            # Get all tasks for this day in current order
            day_tasks = self.db("""
                SELECT plan_id, position, completed, notes
                FROM weekly_plan
                WHERE user_id = ? AND day_of_week = ?
                ORDER BY position ASC
            """, (self.user_id, from_day))
            
            if not day_tasks:
                return
            
            # Create list of plan_ids in current order
            task_list = []
            for task in day_tasks:
                task_id, pos, completed, task_notes = task
                task_list.append({
                    'plan_id': task_id,
                    'position': pos,
                    'completed': completed,
                    'notes': task_notes
                })
            
            # Find and remove the dragged task
            dragged_task = None
            for i, task in enumerate(task_list):
                if task['plan_id'] == plan_id:
                    dragged_task = task_list.pop(i)
                    break
            
            if not dragged_task:
                print(f"[ERROR] Task {plan_id} not found in {from_day}")
                return
            
            # Adjust drop position if needed
            if drop_pos > len(task_list):
                drop_pos = len(task_list)
            
            # Insert at new position
            task_list.insert(drop_pos, dragged_task)
            
            # Update all positions with preserved notes
            for new_pos, task in enumerate(task_list, start=1):
                self.db("""
                    UPDATE weekly_plan
                    SET position = ?, notes = ?
                    WHERE plan_id = ?
                """, (new_pos, task['notes'], task['plan_id']))
            
            print(f"[REORDER] Successfully reordered {from_day}")

        except Exception as e:
            logging.error(f"Error moving task between days: {e}")
            print(f"ERROR details: {e}")
            import traceback
            traceback.print_exc()


    def check_existing_in_day(self, day_name, item_data):
        """Check if this exact task already exists in the specific day"""
        try:
            item_type = item_data["type"]
            item_id = item_data["id"]
            
            if item_type == "task":
                existing = self.db("""
                    SELECT COUNT(*) FROM weekly_plan 
                    WHERE user_id = ? AND day_of_week = ? AND task_id = ?
                """, (self.user_id, day_name, item_id))
            else:  # quick_task
                existing = self.db("""
                    SELECT COUNT(*) FROM weekly_plan 
                    WHERE user_id = ? AND day_of_week = ? AND quick_task_id = ?
                """, (self.user_id, day_name, item_id))
                
            return existing[0][0] > 0
            
        except Exception as e:
            logging.error(f"Error checking existing task: {e}")
            return False

    def add_dragged_task_to_day(self, day_name, item_data):
        """Add dragged task to specific day in database - HANDLES QUICK TASK CREATION"""
        try:
            item_type = item_data["type"]
            item_id = item_data["id"]
            
            # 🚨 FIX: Handle quick_task creation properly
            if item_type == "quick_task" and (item_id == 0 or item_id is None):
                # This is a NEW quick task - create it first
                description = item_data.get("description", "New Quick Task")
                print(f"Creating new quick task: '{description}' for {day_name}")
                
                # Create the quick task first
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.db("""
                    INSERT INTO quick_tasks (user_id, description, completed, timestamp, is_recurring, reset_time)
                    VALUES (?, ?, 0, ?, ?, ?)
                """, (self.user_id, description, timestamp, 0, None))
                
                # Get the new ID
                result = self.db("SELECT last_insert_rowid()", ())
                item_id = result[0][0] if result and result[0] else None
                
                if not item_id or item_id == 0:
                    raise Exception("Failed to create quick task")
                    
                print(f"Created quick_task_id: {item_id}")
            
            # Get next position
            position = self.db("""
                SELECT COALESCE(MAX(position), 0) + 1 
                FROM weekly_plan 
                WHERE user_id = ? AND day_of_week = ?
            """, (self.user_id, day_name))[0][0]
            
            # Insert into database
            if item_type == "task":
                self.db("""
                    INSERT INTO weekly_plan (user_id, task_id, day_of_week, position, notes)
                    VALUES (?, ?, ?, ?, ?)
                """, (self.user_id, item_id, day_name, position, "Planned for this day"))
            else:  # quick_task
                self.db("""
                    INSERT INTO weekly_plan (user_id, quick_task_id, day_of_week, position, notes)
                    VALUES (?, ?, ?, ?, ?)
                """, (self.user_id, item_id, day_name, position, "Planned for this day"))
                
            print(f"Added {item_type} {item_id} to {day_name} at position {position}")
            
            # Refresh UI
            self.load_weekly_plan()
            
        except Exception as e:
            logging.error(f"Error adding dragged task to day: {e}")
            raise e

    def add_item_to_pending_bucket(self, plan_id, task_id, quick_task_id, item_name, item_type, notes, completed, due_date, is_recurring):
        """Add an item to the pending bucket list"""
        try:
            if not hasattr(self, 'pending_tasks_list'):
                return
                
            # Create widget for pending item
            pending_widget = QWidget()
            layout = QVBoxLayout(pending_widget)
            layout.setContentsMargins(8, 6, 8, 6)
            
            # Task name with type indicator
            type_icon = "🔁" if is_recurring else "📌"
            name_label = QLabel(f"{type_icon} {item_name}")
            name_label.setStyleSheet(f"""
                color: {'#808080' if completed else '#D8DEE9'};
                font-size: 12px;
                font-weight: {'normal' if completed else 'bold'};
                {'text-decoration: line-through;' if completed else ''}
            """)
            name_label.setWordWrap(True)
            layout.addWidget(name_label)
            
            # Due date if available
            if due_date:
                due_label = QLabel(f"📅 {due_date}")
                due_label.setStyleSheet("color: #88C0D0; font-size: 10px;")
                layout.addWidget(due_label)
            
            # Create list item
            item = QListWidgetItem()
            item.setData(Qt.UserRole, {
                "plan_id": plan_id,
                "type": item_type,
                "id": task_id or quick_task_id,
                "completed": completed,
                "in_pending": True
            })
            
            self.pending_tasks_list.addItem(item)
            self.pending_tasks_list.setItemWidget(item, pending_widget)
            
        except Exception as e:
            logging.error(f"Error adding item to pending bucket: {e}")

    def move_pending_to_day(self):
        """Move selected pending task to a specific day - PRESERVE NOTES."""
        selected_item = self.pending_tasks_list.currentItem()
        if not selected_item:
            self.show_popup("Select a task from the Pending Bucket first.")
            return
        
        data = selected_item.data(Qt.UserRole)
        if not data:
            return
        
        # Show day selection dialog
        days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        day_dialog = QDialog(self)
        day_dialog.setWindowTitle("Move Task to Day")
        layout = QVBoxLayout(day_dialog)
        
        layout.addWidget(QLabel("Select a day:"))
        
        day_combo = QComboBox()
        day_combo.addItems(days)
        layout.addWidget(day_combo)
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(day_dialog.accept)
        buttons.rejected.connect(day_dialog.reject)
        layout.addWidget(buttons)
        
        if day_dialog.exec():
            selected_day = day_combo.currentText()
            
            # Get current notes before moving
            current_notes = self.db("SELECT notes FROM weekly_plan WHERE plan_id = ?", (data["plan_id"],))
            notes = current_notes[0][0] if current_notes and current_notes[0] else ""
            
            # Update with preserved notes
            self.db("""
                UPDATE weekly_plan 
                SET day_of_week = ?, position = (
                    SELECT COALESCE(MAX(position), 0) + 1 
                    FROM weekly_plan 
                    WHERE user_id = ? AND day_of_week = ?
                ), notes = ?
                WHERE plan_id = ?
            """, (selected_day, self.user_id, selected_day, notes, data["plan_id"]))
            
            # Refresh
            self.load_weekly_plan()
            self.show_popup(f"Task moved to {selected_day} (notes preserved)")

class RecurrenceDeleteDialog(QDialog):
    def __init__(self, parent, task_name, task_type):
        super().__init__(parent)
        self.setWindowTitle("Delete Recurring Task")
        self.setFixedSize(400, 200)
        
        layout = QVBoxLayout(self)
        
        # Message
        message = QLabel(f"'{task_name}' is a recurring {task_type}.")
        layout.addWidget(message)
        
        # Options
        self.option_group = QButtonGroup(self)
        
        self.this_instance_radio = QRadioButton("Delete only this instance")
        self.all_future_radio = QRadioButton("Delete this instance and stop recurrence")
        self.all_instances_radio = QRadioButton("Delete all instances completely")
        
        self.this_instance_radio.setChecked(True)
        
        layout.addWidget(self.this_instance_radio)
        layout.addWidget(self.all_future_radio)
        layout.addWidget(self.all_instances_radio)
        
        self.option_group.addButton(self.this_instance_radio)
        self.option_group.addButton(self.all_future_radio)
        self.option_group.addButton(self.all_instances_radio)
        
        # Buttons
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)
    
    def get_delete_type(self):
        if self.this_instance_radio.isChecked():
            return "this_instance"
        elif self.all_future_radio.isChecked():
            return "all_future"
        else:
            return "all_instances"

class ScratchPadTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.setup_ui()
        
        # Load notes from QSettings
        self.settings = QSettings("tdargenio", "dott_scratchpad")
        self.notes_data = self.settings.value("scratchpad_notes", {})
        if not isinstance(self.notes_data, dict):
            self.notes_data = {}
        
        self.current_page = self.settings.value("current_page", "Main")
        self.load_notes()
        
    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        # Title
        title = QLabel("Scratch Pad")
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #FFFFFF; margin-bottom: 10px;")
        layout.addWidget(title)
        
        # Description
        desc = QLabel("Your free-form notes space. Great for ideas in limbo, quick thoughts, meeting notes, or anything else!")
        desc.setStyleSheet("font-size: 12px; color: #CCCCCC; margin-bottom: 15px;")
        desc.setWordWrap(True)
        layout.addWidget(desc)
        
        # Page controls
        page_controls = QHBoxLayout()
        
        # Page selector
        page_controls.addWidget(QLabel("Page:"))
        self.page_combo = QComboBox()
        self.page_combo.setEditable(True)
        self.page_combo.setInsertPolicy(QComboBox.InsertAtCurrent)
        self.page_combo.setMinimumWidth(150)
        self.page_combo.currentTextChanged.connect(self.change_page)
        page_controls.addWidget(self.page_combo)
        
        # Add page button
        add_page_btn = QPushButton("+ New Page")
        add_page_btn.clicked.connect(self.add_new_page)
        page_controls.addWidget(add_page_btn)
        
        # Delete page button
        delete_page_btn = QPushButton("🗑️ Delete Page")
        delete_page_btn.clicked.connect(self.delete_current_page)
        page_controls.addWidget(delete_page_btn)
        
        page_controls.addStretch()
        
        # Clear button
        clear_btn = QPushButton("Clear Page")
        clear_btn.clicked.connect(self.clear_current_page)
        page_controls.addWidget(clear_btn)
        
        layout.addLayout(page_controls)
        
        # Notes editor
        self.notes_edit = QTextEdit()
        self.notes_edit.setPlaceholderText(
            "Type your notes here...\n\n"
            "• Ideas in limbo\n"
            "• Quick to-do items\n" 
            "• Meeting notes\n"
            "• Random thoughts\n"
            "• Project ideas\n\n"
            "Changes are saved automatically!"
        )
        self.notes_edit.textChanged.connect(self.save_notes)
        
        # Apply theme styling
        theme = self.parent.get_theme_colors() if self.parent else {}
        bg_color = theme.get("card_background", "#2E3440")
        text_color = theme.get("text_color", "#FFFFFF")
        border_color = theme.get("border_color", "#4C566A")
        
        self.notes_edit.setStyleSheet(f"""
            QTextEdit {{
                background-color: {bg_color};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 8px;
                padding: 15px;
                font-size: 14px;
                line-height: 1.4;
            }}
        """)
        
        layout.addWidget(self.notes_edit, 1)  # stretch factor 1
        
        # Bottom status bar
        status_bar = QHBoxLayout()
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("color: #888888; font-size: 11px;")
        status_bar.addWidget(self.status_label)
        status_bar.addStretch()
        
        # Character count
        self.char_count_label = QLabel("0 characters")
        self.char_count_label.setStyleSheet("color: #888888; font-size: 11px;")
        status_bar.addWidget(self.char_count_label)
        
        layout.addLayout(status_bar)
        
        # Update character count when text changes
        self.notes_edit.textChanged.connect(self.update_char_count)
        
    def load_notes(self):
        """Load notes for current page and populate page list"""
        # Update page combo
        self.page_combo.clear()
        pages = list(self.notes_data.keys())
        if not pages:
            pages = ["Main"]
            self.notes_data["Main"] = ""
        
        self.page_combo.addItems(pages)
        
        # Set current page
        if self.current_page in pages:
            self.page_combo.setCurrentText(self.current_page)
        else:
            self.page_combo.setCurrentText(pages[0])
            self.current_page = pages[0]
        
        # Load notes for current page
        current_notes = self.notes_data.get(self.current_page, "")
        self.notes_edit.blockSignals(True)  # Prevent triggering save during load
        self.notes_edit.setPlainText(current_notes)
        self.notes_edit.blockSignals(False)
        
        self.update_char_count()
        self.status_label.setText(f"Loaded page: {self.current_page}")
        
    def change_page(self, page_name):
        """Switch to a different page"""
        if not page_name or page_name == self.current_page:
            return
            
        # Save current page's notes
        self.notes_data[self.current_page] = self.notes_edit.toPlainText()
        
        # Switch to new page
        self.current_page = page_name
        if page_name not in self.notes_data:
            self.notes_data[page_name] = ""
            
        self.notes_edit.blockSignals(True)
        self.notes_edit.setPlainText(self.notes_data[page_name])
        self.notes_edit.blockSignals(False)
        
        self.save_to_settings()
        self.status_label.setText(f"Switched to page: {page_name}")
        
    def add_new_page(self):
        """Add a new page"""
        new_page, ok = QInputDialog.getText(self, "New Page", "Enter page name:")
        if ok and new_page.strip():
            new_page = new_page.strip()
            if new_page not in self.notes_data:
                self.notes_data[new_page] = ""
                self.page_combo.addItem(new_page)
                self.page_combo.setCurrentText(new_page)
                self.status_label.setText(f"Created new page: {new_page}")
            else:
                self.status_label.setText(f"Page '{new_page}' already exists")
                
    def delete_current_page(self):
        """Delete the current page (can't delete the last page)"""
        current_page = self.page_combo.currentText()
        pages = list(self.notes_data.keys())
        
        if len(pages) <= 1:
            self.status_label.setText("Cannot delete the only page")
            return
            
        if current_page == "Main":
            self.status_label.setText("Cannot delete the Main page")
            return
            
        reply = QMessageBox.question(
            self, "Delete Page", 
            f"Are you sure you want to delete the page '{current_page}'?",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            # Save current notes before deleting
            self.notes_data[self.current_page] = self.notes_edit.toPlainText()
            
            # Delete the page
            del self.notes_data[current_page]
            
            # Switch to Main page
            self.current_page = "Main"
            self.load_notes()
            self.status_label.setText(f"Deleted page: {current_page}")
            
    def clear_current_page(self):
        """Clear all notes on current page"""
        reply = QMessageBox.question(
            self, "Clear Page", 
            "Are you sure you want to clear all notes on this page?",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.notes_edit.clear()
            self.status_label.setText("Cleared current page")
            
    def save_notes(self):
        """Save notes for current page"""
        current_text = self.notes_edit.toPlainText()
        self.notes_data[self.current_page] = current_text
        self.save_to_settings()
        self.status_label.setText("Auto-saved notes")
        
    def update_char_count(self):
        """Update character count display"""
        text = self.notes_edit.toPlainText()
        char_count = len(text)
        word_count = len(text.split())
        self.char_count_label.setText(f"{char_count} chars, {word_count} words")
        
    def save_to_settings(self):
        """Save all notes to QSettings"""
        self.settings.setValue("scratchpad_notes", self.notes_data)
        self.settings.setValue("current_page", self.current_page)
        self.settings.sync()



class MainWindow(QMainWindow):
    global_refresh_signal = Signal()
    # --------------------------------------------------
    # MASTER THEME BASE — every theme inherits these keys
    # --------------------------------------------------
    THEME_BASE = {
    # Window
    "window_background": "#1E1E1E",

    # Text - Default to light text for dark backgrounds
    "text_color": "#FFFFFF",

    # Borders
    "border_color": "#4C566A",
    "hover_border_color": "#5E81AC",

    # Accent (NEW — required for many parts of your UI)
    "accent": "#5E81AC",
    "accent_hover": "#81A1C1",

    # Cards / Panels
    "card_background": "#2E3440",

    # Buttons
    "button_background": "#4C566A",
    "button_text_color": "#FFFFFF",  # Default light text
    "button_hover_background": "#5E81AC",
    "button_pressed_background": "#2E3440",

    # Toolbar
    "toolbar_background": "#2E3440",

    # Sidebar
    "sidebar_background": "#1E1E1E",
    "sidebar_text_color": "#FFFFFF",  # Default light text
    "sidebar_hover": "rgba(255,255,255,0.07)",
    "sidebar_checked": "rgba(255,255,255,0.15)",

    # Badge
    "badge_background": "#BF616A",
    "badge_text": "#FFFFFF",

    # Table / Input
    "header_background": "#4C566A",
    "header_text_color": "#FFFFFF",  # Default light text
    "selected_background": "#5E81AC",
    "selected_text_color": "#FFFFFF",  # Default light text
    "alternate_background": "#3B4252",
    "input_background": "#2E3440",
    "hover": "rgba(255,255,255,0.05)",
    "selection": "#5E81AC",

    # Scrollbars
    "scroll_track": "#2E3440",
    "scroll_handle": "#4C566A",
    "scroll_handle_hover": "#5E81AC",

    # Status bar
    "statusbar_background": "#2E3440",
    # Surfaces (NEW - fixes "background behind widgets")
    "panel_background": "#232833",     # the "surface" pages sit on (slightly different from window)
    "menu_background": "#2E3440",      # for menubar/menu popups
    "menu_hover": "rgba(94,129,172,0.25)",

    }


    def __init__(self, user_id):
        super().__init__()

        # -----------------------
        # BASIC WINDOW SETUP
        # -----------------------
        app.setWindowIcon(QIcon("icon/dottdesktop.png"))
        self.settings = QSettings("tdargenio", "dott")
        self.user_id = user_id
        self.points = 0
        self.current_theme = "Ambiance"
        self.setWindowTitle("dott")
        self.setGeometry(100, 100, 1200, 1080)

        # Initialize task tracking
        self.open_task_dialogs = []
        self.dialog_colors = [
            "background-color: lightblue;",
            "background-color: lightcoral;",
            "background-color: lightyellow;",
            "background-color: lightgreen;",
            "background-color: lightpink;",
        ]
        
        # Initialize notifications list
        self.notifications = []

        # File watcher
        self.file_watcher = QFileSystemWatcher()
        self.file_watcher.fileChanged.connect(self.on_file_changed)

        # Global refresh signal
        self.global_refresh_signal.connect(self.refresh_everything)

        # Fusion UI + Font
        self.setStyle(QStyleFactory.create("Fusion"))
        self.custom_font = QFont("Segoe UI", 12)
        self.setFont(self.custom_font)

        # -----------------------
        # CENTRAL UI LAYOUT SETUP (FIRST - before menus/toolbars)
        # -----------------------
        self.central_widget = QWidget()
        self.central_widget.setObjectName("central_widget")  # For CSS targeting
        self.setCentralWidget(self.central_widget)

        self.main_layout = QHBoxLayout()
        self.main_layout.setContentsMargins(0, 0, 0, 0)  # Remove margins
        self.main_layout.setSpacing(0)
        self.central_widget.setLayout(self.main_layout)
        
        # Create a container for the main content area
        self.content_container = QWidget()
        self.content_container.setObjectName("content_container")
        self.content_layout = QVBoxLayout(self.content_container)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(0)

        # -----------------------
        # MENUS + TOOLBARS
        # -----------------------
        self.setup_menu_bar()
        self.setup_toolbar()

        # -----------------------
        # SIDEBAR
        # -----------------------
        self.setup_sidebar()
        
        # Add sidebar to main layout
        self.main_layout.addWidget(self.sidebar)

        # -----------------------
        # MAIN CONTENT STACKED WIDGET
        # -----------------------
        self.stacked_widget = QStackedWidget()
        self.stacked_widget.setObjectName("stacked_widget")
        self.content_layout.addWidget(self.stacked_widget)
        
        # Add content container to main layout
        self.main_layout.addWidget(self.content_container, 1)  # Stretch factor

        # -----------------------
        # TABS / PAGES - MUST BE IN CORRECT ORDER
        # -----------------------
        # Tasks Tab (Index 0)
        self.setup_tasks_tab()
        
        # Quick Tasks Tab (Index 1)
        self.setup_quick_tasks_tab()
        
        # Weekly Plan Tab (Index 2)
        self.setup_weekly_plan_tab()
        
        # Master List Tab (Index 3)
        self.setup_master_list_tab()
        
        # Reminders Tab (Index 4)
        self.setup_reminders_tab()
        
        # Dashboard Tab (Index 5)
        self.setup_dashboard_tab()
        
        # Scratchpad Tab (Index 6)
        self.setup_scratchpad_tab()
        
        # Notifications Tab (Index 7)
        self.setup_notifications_tab()
        
        # Daily Recap Tab (Index 8)
        self.setup_daily_recap()
        
        # Calendar Page (Index 9)
        self.calendar_page = ModernCalendarWidget(self.user_id, parent=self)
        self.stacked_widget.addWidget(self.calendar_page)
        self.calendar_index = self.stacked_widget.count() - 1

        # -----------------------
        # ASSISTANT BUTTON
        # -----------------------
        self.wisp_offset = 0
        self.assistant_button = AssistantButton(parent=self)
        self.assistant_button.show()
        self.assistant_button.update_button_position()

        # -----------------------
        # WEEKLY RESET TIMERS
        # -----------------------
        logging.info("Checking for weekly reset...")
        self.check_and_perform_weekly_reset()
        self.setup_weekly_reset_timer()

        # -----------------------
        # DATA LOAD + INITIALIZATION
        # -----------------------
        # Load tasks first
        self.load_tasks()
        
        # Enable sorting AFTER data is loaded
        if hasattr(self, 'task_table'):
            self.task_table.setSortingEnabled(True)
        
        # Load notifications
        self.load_notifications()
        
        # Update dashboard
        self.update_dashboard()
        
        # Update notification badge
        self.update_notification_badge()
        
        # Update week range label
        self.update_week_range_label()

        # -----------------------
        # TIMERS
        # -----------------------
        # Reminder check timer (every minute)
        self.reminder_timer = QTimer()
        self.reminder_timer.timeout.connect(self.check_all_reminders)
        self.reminder_timer.start(60000)  # 1 minute
        
        # Clock timer for date/time display
        self.clock_timer = QTimer()
        self.clock_timer.timeout.connect(self.update_date_time)
        self.clock_timer.start(1000)  # 1 second
        
        # Midnight reset timer
        now = QDateTime.currentDateTime()
        next_midnight = QDateTime(now.date().addDays(1), QTime(0, 0))
        self.milliseconds_until_midnight = now.msecsTo(next_midnight)
        self.midnight_timer = QTimer()
        self.midnight_timer.setSingleShot(True)
        self.midnight_timer.timeout.connect(self.on_midnight_reset)
        self.midnight_timer.start(self.milliseconds_until_midnight)
        
        # Refresh notifications
        self.update_notifications()

        # -----------------------
        # THEME INITIALIZATION
        # -----------------------
        self.load_theme()  # This applies the theme to everything
        
        # Force initial theme application to all tabs
        self.apply_theme_to_all_tabs()

        # -----------------------
        # INITIAL DATA PROCESSING
        # -----------------------
        if hasattr(self, 'weekly_plan_tab'):
            self.weekly_plan_tab.rollover_incomplete_tasks()
            self.weekly_plan_tab.inject_weekly_recurring_tasks()
        
        self.handle_past_due_tasks()
        
        # Initial date/time display
        self.update_date_time()
        
        # Log initialization complete
        logging.info("MainWindow initialization complete")

    def apply_theme_to_all_tabs(self):
        """Apply current theme to all tab widgets that need it"""
        # Apply to main window components
        self.apply_toolbar_theme()
        self.apply_menu_bar_theme()
        self.apply_sidebar_theme()
        self.apply_table_theme()
        
        self.apply_task_controls_theme()
        self.apply_master_list_theme()
        self.apply_daily_recap_theme()
        
        # Apply to tab-specific widgets
        if hasattr(self, 'weekly_plan_tab'):
            self.weekly_plan_tab.apply_weekly_plan_theme()
        
        if hasattr(self, 'dashboard_tab') and hasattr(self.dashboard_tab, 'refresh_theme'):
            self.dashboard_tab.refresh_theme()
        
        if hasattr(self, 'quick_tasks_tab') and hasattr(self.quick_tasks_tab, 'apply_theme'):
            self.quick_tasks_tab.apply_theme()
        
        if hasattr(self, 'scratchpad_tab') and hasattr(self.scratchpad_tab, 'apply_theme'):
            self.scratchpad_tab.apply_theme()
        
        # Apply to calendar
        if hasattr(self, 'calendar_page'):
            try:
                if hasattr(self.calendar_page, 'refresh_calendar_colors'):
                    self.calendar_page.refresh_calendar_colors()
                if hasattr(self.calendar_page, 'build_calendar'):
                    self.calendar_page.build_calendar()
            except Exception as e:
                logging.error(f"Error applying theme to calendar: {e}")

    def on_midnight_reset(self):
        """Handle midnight reset tasks"""
        logging.info("Midnight reset triggered")
        
        # Rollover incomplete tasks
        if hasattr(self, 'weekly_plan_tab'):
            self.weekly_plan_tab.rollover_incomplete_tasks()
        
        # Handle past due tasks
        self.handle_past_due_tasks()
        
        # Schedule next midnight
        now = QDateTime.currentDateTime()
        next_midnight = QDateTime(now.date().addDays(1), QTime(0, 0))
        self.milliseconds_until_midnight = now.msecsTo(next_midnight)
        self.midnight_timer.start(self.milliseconds_until_midnight)


    
    def resizeEvent(self, event):
        """Override the resize event to reposition the assistant button."""
        super().resizeEvent(event)  # Call the parent class's resize event handler
        if hasattr(self, "assistant_button"):  # Check if the assistant button exists
            self.assistant_button.update_button_position()

    def setup_menu_bar(self):
        menubar = self.menuBar()

        # Themes menu
        theme_menu = menubar.addMenu("Themes")
        self.theme_actions = {
            "Midnight Teal": QAction("Midnight Teal Theme", self),
            "Forest": QAction("Forest Theme", self),
            "Galaxy": QAction("Galaxy Theme", self),
            "Neo Professional": QAction("Neo Professional Theme", self),
            "Rustic Ember": QAction("Rustic Ember Theme", self),
            "Aurora Gradient": QAction("Aurora Gradient Theme", self),
            "Zenith Neutral": QAction("Zenith Neutral", self),
            "Rustic Ember": QAction("Rustic Ember", self),
            "Ambiance": QAction("Ambiance", self),
            "Aurora Borealis": QAction("Aurora Borealis", self),
            "Crimson Royal": QAction("Crimson Royal", self),
            "Soft Slate": QAction("Soft Slate", self),
            "Sunset Dune": QAction("Sunset Dune", self),
            "Midnight Clay": QAction("Midnight Clay", self)
        }
        
        for theme, action in self.theme_actions.items():
            theme_menu.addAction(action)
            # ✅ ADD THIS CRITICAL LINE:
            action.triggered.connect(lambda checked, t=theme: self.set_theme(t))

        # Corner date/time widget
        self.menu_widget = QWidget()
        self.menu_layout = QHBoxLayout(self.menu_widget)
        self.menu_layout.setContentsMargins(0, 0, 10, 0)
        self.menu_layout.addStretch()

        self.date_time_label = QLabel()
        self.menu_layout.addWidget(self.date_time_label)

        menubar.setCornerWidget(self.menu_widget, Qt.TopRightCorner)

        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_date_time)
        self.clock_timer.start(1000)

        self.update_date_time()


    def update_date_time(self):
        # Get the current date and time in the desired format (mm/dd/yy)
        current_date_time = QDateTime.currentDateTime().toString("MM/dd/yy hh:mm:ss")
        
        # Update the label with the current date and time
        self.date_time_label.setText(current_date_time)

    def setup_toolbar(self):
        """Toolbar with larger fonts and buttons for better readability."""
        theme = self.get_theme_colors()

        self.toolbar = QToolBar()
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(24, 24))  # Increased from 22

        # Theme colors
        toolbar_bg    = theme.get("toolbar_background", "#1E1E1E")
        text_color    = theme.get("text_color", "#EEE")
        button_bg     = theme.get("button_background", "#333")
        button_hover  = theme.get("button_hover_background", "#555")
        button_pressed= theme.get("button_pressed_background", "#666")
        border_color  = theme.get("border_color", "#555")
        hover_border  = theme.get("hover_border_color", "#777")
        accent        = theme.get("accent", theme.get("accent_color", "#5E81AC"))

        # Chip backgrounds
        chip_bg       = theme.get("chip_background", theme.get("panel_background", "#262626"))
        chip_border   = theme.get("chip_border", border_color)

        self.toolbar.setStyleSheet(f"""
            QToolBar {{
                background-color: {toolbar_bg};
                border: none;
                padding: 10px 15px;  /* Increased padding */
                spacing: 10px;       /* Increased spacing */
            }}
            QToolBar::separator {{
                background-color: {border_color};
                width: 1px;
                margin: 8px 12px;    /* Increased margin */
            }}
            QPushButton {{
                background-color: {button_bg};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 10px;
                padding: 9px 15px;   /* Increased padding */
                font-size: 18px;     /* Increased from 14px */
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {button_hover};
                border-color: {hover_border};
            }}
            QPushButton:pressed {{
                background-color: {button_pressed};
            }}
            QLabel {{
                color: {text_color};
                background-color: transparent;
                font-size: 18px;     /* Added base font size for labels */
            }}
        """)

        self.addToolBar(Qt.TopToolBarArea, self.toolbar)

        # ============================================================
        # LEFT SECTION — TASK CONTROLS
        # ============================================================
        task_controls = QWidget()
        task_controls.setStyleSheet("background-color: transparent;")
        task_layout = QHBoxLayout(task_controls)
        task_layout.setContentsMargins(0, 0, 0, 0)
        task_layout.setSpacing(10)  # Increased spacing

        add_task_btn = QPushButton("＋ Add Task")
        add_task_btn.clicked.connect(self.add_task)
        add_task_btn.setMinimumHeight(42)  # Added minimum height

        delete_task_btn = QPushButton("🗑 Delete")
        delete_task_btn.clicked.connect(self.delete_task)
        delete_task_btn.setMinimumHeight(42)

        priority_btn = QPushButton("⚡ Priority")
        priority_btn.clicked.connect(self.toggle_priority)
        priority_btn.setMinimumHeight(42)

        task_layout.addWidget(add_task_btn)
        task_layout.addWidget(delete_task_btn)
        task_layout.addWidget(priority_btn)

        self.toolbar.addWidget(task_controls)
        self.toolbar.addSeparator()

        # ============================================================
        # REFRESH BUTTON
        # ============================================================
        refresh_btn = QPushButton("🔄 Refresh")
        refresh_btn.clicked.connect(self.refresh_task_list)
        refresh_btn.setMinimumHeight(42)  # Added minimum height
        self.toolbar.addWidget(refresh_btn)
        self.toolbar.addSeparator()

        # ============================================================
        # CENTER SECTION — WEEK NAVIGATION (LARGER FONTS)
        # ============================================================
        center_container = QWidget()
        center_container.setStyleSheet("background-color: transparent;")
        center_layout = QHBoxLayout(center_container)
        center_layout.setContentsMargins(40, 0, 40, 0)
        center_layout.setSpacing(12)  # Increased spacing
        center_layout.setAlignment(Qt.AlignCenter)

        # Navigation buttons (larger)
        self.prev_week_button = QPushButton("←")
        self.prev_week_button.setFixedSize(48, 44)  # Increased from 44,40
        self.prev_week_button.clicked.connect(self.show_previous_week)
        self.prev_week_button.setCursor(Qt.PointingHandCursor)
        self.prev_week_button.setStyleSheet(f"""
            QPushButton {{
                background-color: {button_bg};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 12px;
                font-size: 18px;    /* Increased from 16px */
                font-weight: 700;
            }}
            QPushButton:hover {{
                background-color: {button_hover};
                border-color: {hover_border};
            }}
            QPushButton:pressed {{
                background-color: {button_pressed};
            }}
        """)

        self.next_week_button = QPushButton("→")
        self.next_week_button.setFixedSize(48, 44)  # Increased from 44,40
        self.next_week_button.clicked.connect(self.show_next_week)
        self.next_week_button.setCursor(Qt.PointingHandCursor)
        self.next_week_button.setStyleSheet(self.prev_week_button.styleSheet())

        # Week range label (bigger font for dates)
        self.week_range_label = QLabel()
        self.week_range_label.setAlignment(Qt.AlignCenter)
        self.week_range_label.setMinimumHeight(48)  # Increased from 44
        self.week_range_label.setMinimumWidth(260)  # Increased from 240
        self.week_range_label.setStyleSheet(f"""
            QLabel {{
                color: {text_color};
                background-color: {chip_bg};
                border: 1px solid {chip_border};
                border-radius: 16px;
                padding: 10px 18px;  /* Increased padding */
                font-size: 20px;     /* Increased from 18px - BIGGER DATE FONT */
                font-weight: 800;
                letter-spacing: 0.5px;
            }}
        """)

        # Week status "pill" (larger)
        self.week_status_label = QLabel()
        self.week_status_label.setAlignment(Qt.AlignCenter)
        self.week_status_label.setMinimumHeight(40)  # Increased from 36
        self.week_status_label.setStyleSheet(f"""
            QLabel {{
                color: {accent};
                background-color: rgba(94,129,172,0.12);
                border: 1px solid rgba(94,129,172,0.35);
                border-radius: 20px;  /* Increased from 18px */
                padding: 8px 14px;    /* Increased padding */
                font-size: 14px;      /* Increased from 13px */
                font-weight: 800;
            }}
        """)

        self.this_week_button = QPushButton("This Week")
        self.this_week_button.setVisible(False)
        self.this_week_button.clicked.connect(self.go_to_current_week)
        self.this_week_button.setCursor(Qt.PointingHandCursor)
        self.this_week_button.setMinimumHeight(40)  # Added minimum height
        self.this_week_button.setStyleSheet(f"""
            QPushButton {{
                background-color: rgba(94,129,172,0.14);
                color: {text_color};
                border: 1px solid rgba(94,129,172,0.35);
                border-radius: 16px;
                padding: 9px 16px;   /* Increased padding */
                font-size: 14px;     /* Increased from 13px */
                font-weight: 800;
            }}
            QPushButton:hover {{
                background-color: rgba(94,129,172,0.22);
                border: 1px solid rgba(94,129,172,0.55);
            }}
            QPushButton:pressed {{
                background-color: rgba(94,129,172,0.28);
            }}
        """)

        center_layout.addWidget(self.prev_week_button)
        center_layout.addWidget(self.week_range_label)
        center_layout.addWidget(self.week_status_label)
        center_layout.addWidget(self.this_week_button)
        center_layout.addWidget(self.next_week_button)

        self.toolbar.addWidget(center_container)

        # Spacer
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        spacer.setStyleSheet("background-color: transparent;")
        self.toolbar.addWidget(spacer)

        # ============================================================
        # INITIALIZE WEEK RANGE LABEL
        # ============================================================
        today = QDate.currentDate()
        self.current_week_start = today.addDays(-((today.dayOfWeek()) % 7))
        self.update_week_range_label()

    def update_week_range_label(self):
        """Theme-safe, color-coded week range + status pill with larger fonts."""
        theme = self.get_theme_colors()

        start = self.current_week_start
        end = start.addDays(6)

        today = QDate.currentDate()
        current_start = today.addDays(-((today.dayOfWeek()) % 7))
        diff = current_start.daysTo(start)

        # Theme colors
        text_color   = theme.get("text_color", "#FFFFFF")
        border_color = theme.get("border_color", "#555")
        accent       = theme.get("accent", theme.get("accent_color", "#5E81AC"))

        # Status + color
        if diff == 0:
            status = "Current Week"
            status_bg = theme.get("success", theme.get("selected_background", accent))
        elif diff > 0:
            status = "Future Week"
            status_bg = theme.get("accent_hover", accent)
        else:
            status = "Past Week"
            status_bg = theme.get("error", "#E57373")

        # Week range label (larger font for dates)
        chip_bg = theme.get("chip_background", theme.get("panel_background", "#262626"))

        self.week_range_label.setText(
            f"{start.toString('MMM dd')} – {end.toString('MMM dd, yyyy')}"
        )
        self.week_range_label.setStyleSheet(f"""
            QLabel {{
                color: {text_color};
                background-color: {chip_bg};
                border: 1px solid {border_color};
                border-radius: 16px;
                padding: 10px 18px;  /* Increased padding */
                font-size: 20px;     /* Increased from 18px - BIGGER DATE FONT */
                font-weight: 800;
            }}
        """)

        # Status pill (larger)
        self.week_status_label.setText(status)
        self.week_status_label.setStyleSheet(f"""
            QLabel {{
                color: {text_color};
                background-color: {status_bg};
                border: 1px solid {border_color};
                border-radius: 20px;  /* Increased from 18px */
                padding: 8px 14px;    /* Increased padding */
                font-size: 14px;      /* Increased from 13px */
                font-weight: 800;
            }}
        """)

        # Show / hide "This Week" button
        if hasattr(self, "this_week_button"):
            self.this_week_button.setVisible(diff != 0)




    def show_previous_week(self):
        """Move to the previous week and update the week range label."""
        self.current_week_start = self.current_week_start.addDays(-7)  # Go back 7 days
        self.update_week_range_label()
        self.load_tasks()

    def show_next_week(self):
        """Move to the next week and update the week range label."""
        self.current_week_start = self.current_week_start.addDays(7)  # Go forward 7 days
        self.update_week_range_label()
        self.load_tasks()

    def go_to_current_week(self):
        """Reset to current week."""
        today = QDate.currentDate()
        self.current_week_start = today.addDays(-((today.dayOfWeek()) % 7))
        self.update_week_range_label()
        self.load_tasks()


    def toggle_priority(self):
        selected_row = self.task_table.currentRow()
        if selected_row >= 0:
            # Retrieve the task ID from the hidden column (column 0)
            task_id_item = self.task_table.item(selected_row, 0)
            if task_id_item is not None:
                task_id = int(task_id_item.text())  # Get the task ID

                try:
                    # Fetch the current priority status
                    result = execute_query("SELECT priority FROM tasks WHERE task_id=?", (task_id,))
                    if result:
                        current_priority = result[0][0]

                        # Toggle the priority status
                        new_priority = 1 if current_priority == 0 else 0

                        # Update the database
                        execute_query("UPDATE tasks SET priority=? WHERE task_id=?", (new_priority, task_id))

                        # Refresh the task list to reflect the change
                        self.load_tasks()
                        self.update_dashboard()

                        # Show a success message
                        show_popup(f"Task marked as {'urgent' if new_priority == 1 else 'not urgent'}.")
                    else:
                        show_popup("Task not found in the database.")
                except sqlite3.Error as e:
                    logging.error(f"Error toggling priority: {e}")
                    show_popup(f"Error toggling priority: {e}")
            else:
                show_popup("No task selected or invalid task ID.")
        else:
            show_popup("Please select a task to mark as urgent.")


    def apply_toolbar_theme(self):
        """Reapply theme to toolbar with !important flags to override global font."""
        theme = self.get_theme_colors()
        
        # Get theme colors
        toolbar_bg    = theme.get("toolbar_background", "#1E1E1E")
        text_color    = theme.get("text_color", "#EEE")
        button_bg     = theme.get("button_background", "#333")
        button_hover  = theme.get("button_hover_background", "#555")
        border_color  = theme.get("border_color", "#555")
        hover_border  = theme.get("hover_border_color", "#777")
        chip_bg       = theme.get("chip_background", theme.get("panel_background", "#262626"))
        chip_border   = theme.get("chip_border", border_color)
        
        # Apply stylesheet with !important
        self.toolbar.setStyleSheet(f"""
            QToolBar {{
                background-color: {toolbar_bg};
                border: none;
                padding: 10px 15px;
                spacing: 10px;
            }}
            QToolBar::separator {{
                background-color: {border_color};
                width: 1px;
                margin: 8px 12px;
            }}
            QPushButton {{
                background-color: {button_bg};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 10px;
                padding: 9px 15px;
                font-size: 18px !important;
                font-weight: 600 !important;
            }}
            QPushButton:hover {{
                background-color: {button_hover};
                border-color: {hover_border};
            }}
            QLabel {{
                color: {text_color};
                background-color: transparent;
                font-size: 18px !important;
            }}
        """)
        
        # Reapply individual widget styles
        if hasattr(self, 'prev_week_button'):
            self.prev_week_button.setStyleSheet(f"""
                QPushButton {{
                    background-color: {button_bg};
                    color: {text_color};
                    border: 1px solid {border_color};
                    border-radius: 12px;
                    font-size: 18px !important;
                    font-weight: 700 !important;
                }}
                QPushButton:hover {{
                    background-color: {button_hover};
                    border-color: {hover_border};
                }}
            """)
            
        if hasattr(self, 'next_week_button'):
            self.next_week_button.setStyleSheet(self.prev_week_button.styleSheet())
        
        if hasattr(self, 'week_range_label'):
            self.week_range_label.setStyleSheet(f"""
                QLabel {{
                    color: {text_color};
                    background-color: {chip_bg};
                    border: 1px solid {chip_border};
                    border-radius: 16px;
                    padding: 10px 18px;
                    font-size: 20px !important;
                    font-weight: 800 !important;
                    letter-spacing: 0.5px;
                }}
            """)
        
        # Call update_week_range_label to refresh it
        self.update_week_range_label()



    def apply_menu_bar_theme(self):
        """Apply theme to menu bar - called from set_theme()"""
        colors = self.get_theme_colors()
        
        # Get the menu bar widget
        menubar = self.menuBar()
        
        # Apply theme to the menu bar itself
        menubar.setStyleSheet(f"""
            QMenuBar {{
                background-color: {colors.get('toolbar_background', colors['card_background'])};
                color: {colors['text_color']};
                border: none;
                border-bottom: 1px solid {colors['border_color']};
                font-weight: 500;
                padding: 4px 0px;
            }}
            
            QMenuBar::item {{
                background-color: transparent;
                color: {colors['text_color']};
                padding: 6px 12px;
                margin: 2px 1px;
                border-radius: 4px;
            }}
            
            QMenuBar::item:selected {{
                background-color: {colors['sidebar_hover']};
            }}
            
            QMenuBar::item:pressed {{
                background-color: {colors['sidebar_checked']};
            }}
        """)
        
        # Apply theme to all QMenu instances (drop-down menus)
        for action in menubar.actions():
            menu = action.menu()
            if menu:
                menu.setStyleSheet(f"""
                    QMenu {{
                        background-color: {colors.get('card_background', colors['sidebar_background'])};
                        color: {colors['text_color']};
                        border: 1px solid {colors['border_color']};
                        border-radius: 6px;
                        padding: 4px;
                    }}
                    
                    QMenu::item {{
                        background-color: transparent;
                        color: {colors['text_color']};
                        padding: 6px 20px 6px 30px;
                        border-radius: 4px;
                        margin: 2px;
                    }}
                    
                    QMenu::item:selected {{
                        background-color: {colors['selected_background']};
                        color: {colors['selected_text_color']};
                    }}
                    
                    QMenu::item:disabled {{
                        color: {colors['border_color']};
                    }}
                    
                    QMenu::separator {{
                        height: 1px;
                        background-color: {colors['border_color']};
                        margin: 4px 8px;
                    }}
                    
                    QMenu::indicator {{
                        width: 13px;
                        height: 13px;
                    }}
                    
                    QMenu::indicator:checked {{
                        background-color: {colors['selected_background']};
                        border: 1px solid {colors['selected_background']};
                        border-radius: 3px;
                    }}
                """)
        
        # Also apply theme to the Themes submenu specifically
        if hasattr(self, 'theme_actions'):
            for theme_name, action in self.theme_actions.items():
                # Set up check marks for active theme
                action.setCheckable(True)
                action.setChecked(theme_name == self.current_theme)
        
        # Update the date/time label in the corner
        if hasattr(self, "date_time_label"):
            self.date_time_label.setStyleSheet(
                f"color: {colors['text_color']}; "
                f"font-weight: 600; "
                f"font-size: 13px; "
                f"padding: 4px 10px; "
                f"background-color: {colors.get('button_background', 'transparent')}; "
                f"border-radius: 6px; "
                f"border: 1px solid {colors['border_color']};"
            )
        
        # Force a repaint to apply the styles
        menubar.repaint()

 


    def apply_sidebar_theme(self):
        """Apply theme to sidebar with Pomodoro timer styling"""
        theme_colors = self.get_theme_colors()
        
        self.sidebar.setStyleSheet(f"""
            /* ===== SIDEBAR CONTAINER ===== */
            QFrame#Sidebar {{
                background-color: {theme_colors['sidebar_background']};
                border: none;
                border-right: 1px solid {theme_colors['border_color']};
            }}
            
            /* ===== NAV CARD ===== */
            QFrame#NavCard {{
                background-color: rgba(255, 255, 255, 0.05);
                border: 1px solid {theme_colors['border_color']};
                border-radius: 10px;
            }}
            
            /* ===== NAV BUTTONS ===== */
            QPushButton#NavButton {{
                background-color: transparent;
                color: {theme_colors['sidebar_text_color']};
                text-align: left;
                padding: 12px 14px;
                font-size: 17px !important;
                font-weight: 500;
                border: none;
                border-radius: 6px;
            }}
            
            QPushButton#NavButton:hover {{
                background-color: {theme_colors['sidebar_hover']};
            }}
            
            QPushButton#NavButton:checked {{
                background-color: {theme_colors['sidebar_checked']};
                font-weight: 600;
            }}
            
            /* ===== NOTIFICATION BADGE ===== */
            QLabel#NotifBadge {{
                background-color: {theme_colors['badge_background']};
                color: {theme_colors.get('badge_text_color', '#FFFFFF')};
                font-size: 11px;
                font-weight: 700;
                border-radius: 12px;
                border: 2px solid {theme_colors['sidebar_background']};
            }}
            
            /* ===== POMODORO TIMER ===== */
            QFrame#PomodoroCard {{
                background-color: rgba(255, 255, 255, 0.05);
                border: 1px solid {theme_colors['border_color']};
                border-radius: 12px;
                margin-top: 10px;
            }}
            
            QLabel#PomodoroHeader {{
                color: {theme_colors['accent']};
                font-size: 15px;
                font-weight: 700;
            }}
            
            QLabel#TimerDisplay {{
                color: {theme_colors['text_color']};
                font-size: 28px;
                font-weight: 800;
                letter-spacing: 2px;
                margin: 5px 0;
            }}
            
            QLabel#ModeLabel {{
                color: {theme_colors['text_color']};
                font-size: 13px;
                font-weight: 500;
                opacity: 0.9;
            }}
            
            QLabel#ProgressLabel {{
                color: {theme_colors['text_color']};
                font-size: 12px;
                opacity: 0.8;
                margin-top: 5px;
            }}
            
            QComboBox#TaskSelection {{
                background-color: rgba(255, 255, 255, 0.08);
                color: {theme_colors['text_color']};
                border: 1px solid {theme_colors['border_color']};
                border-radius: 6px;
                padding: 6px;
                font-size: 13px;
            }}
            
            QComboBox#TaskSelection:hover {{
                border-color: {theme_colors['accent']};
            }}
            
            QPushButton#TimerButton {{
                background-color: {theme_colors['accent']};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 8px 12px;
                font-weight: 600;
                font-size: 13px;
            }}
            
            QPushButton#TimerButton:hover {{
                background-color: {theme_colors.get('accent_hover', '#81A1C1')};
            }}
        """)

    def setup_sidebar(self):
        self.sidebar = QFrame()
        self.sidebar.setFixedWidth(220)
        self.sidebar.setObjectName("Sidebar")

        self.sidebar_layout = QVBoxLayout(self.sidebar)
        self.sidebar_layout.setContentsMargins(12, 12, 12, 12)
        self.sidebar_layout.setSpacing(10)

        # --- NAV CARD ---
        self.nav_card = QFrame()
        self.nav_card.setObjectName("NavCard")

        nav_layout = QVBoxLayout(self.nav_card)
        nav_layout.setContentsMargins(10, 10, 10, 10)
        nav_layout.setSpacing(8)

        # BUTTON FACTORY
        def make_btn(text, icon, idx):
            btn = QPushButton(text)
            btn.setObjectName("NavButton")
            btn.setIcon(QIcon(icon))
            btn.setIconSize(QSize(24, 24))
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(56)
            btn.clicked.connect(lambda: self.on_nav_button_clicked(idx))
            return btn

        # Buttons
        self.tasks_button = make_btn("Tasks", "icons/tasks.png", 0)
        self.weekly_plan_button = make_btn("Weekly Plan", "icons/calendar.png", 1)
        self.master_list_button = make_btn("Master List", "icons/list.png", 2)
        self.dashboard_button = make_btn("Dashboard", "icons/dashboard.png", 3)
        self.scratchpad_button = make_btn("Scratch Pad", "icons/notes.png", 4)

        # Notifications row
        notif_wrapper = QWidget()
        notif_wrapper.setObjectName("NotifRow")
        notif_wrapper.setAttribute(Qt.WA_StyledBackground, True)
        notif_wrapper.setStyleSheet("background: transparent;")

        notif_layout = QHBoxLayout(notif_wrapper)
        notif_layout.setContentsMargins(0, 0, 0, 0)
        notif_layout.setSpacing(8)

        self.notifications_button = make_btn("Notifications", "icons/notifications.png", 5)
        self.notification_badge = QLabel("0")
        self.notification_badge.setObjectName("NotifBadge")
        self.notification_badge.setFixedSize(24, 24)
        self.notification_badge.setAlignment(Qt.AlignCenter)

        notif_layout.addWidget(self.notifications_button, 1)
        notif_layout.addWidget(self.notification_badge, 0, Qt.AlignRight)

        self.daily_recap_button = make_btn("Daily Recap", "icons/recap.png", 6)

        # Add buttons to nav card
        for w in [
            self.tasks_button,
            self.weekly_plan_button,
            self.master_list_button,
            self.dashboard_button,
            self.scratchpad_button,
            notif_wrapper,
            self.daily_recap_button,
        ]:
            nav_layout.addWidget(w)

        self.sidebar_layout.addWidget(self.nav_card)
        self.sidebar_layout.addStretch(1)
        
        # Add Pomodoro Timer section
        self.add_pomodoro_section()
        
        self.apply_sidebar_theme()
        
        # Initialize timer variables
        self.timer_seconds = 25 * 60  # 25 minutes in seconds
        self.timer_active = False
        self.timer_mode = "work"  # "work", "short_break", "long_break"
        self.pomodoro_count = 0
        self.current_task_id = None
        self.timer_start_time = None
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_timer_display)
        
        # Load saved timer state
        self.load_timer_state()

    def add_pomodoro_section(self):
        """Add Pomodoro timer to sidebar"""
        self.pomodoro_card = QFrame()
        self.pomodoro_card.setObjectName("PomodoroCard")
        self.pomodoro_card.setMinimumHeight(160)
        
        pomodoro_layout = QVBoxLayout(self.pomodoro_card)
        pomodoro_layout.setContentsMargins(15, 15, 15, 15)
        pomodoro_layout.setSpacing(10)
        
        # Header
        pomodoro_header = QLabel("🍅 Focus Timer")
        pomodoro_header.setObjectName("PomodoroHeader")
        pomodoro_header.setAlignment(Qt.AlignCenter)
        
        # Timer display
        self.timer_display = QLabel("25:00")
        self.timer_display.setObjectName("TimerDisplay")
        self.timer_display.setAlignment(Qt.AlignCenter)
        
        # Mode display
        self.mode_label = QLabel("Work Session")
        self.mode_label.setObjectName("ModeLabel")
        self.mode_label.setAlignment(Qt.AlignCenter)
        
        # Task selection dropdown - will be populated later
        self.task_selection = QComboBox()
        self.task_selection.setObjectName("TaskSelection")
        self.task_selection.addItem("No task selected", None)
        self.task_selection.setMinimumHeight(32)
        
        # Control buttons
        button_layout = QHBoxLayout()
        button_layout.setSpacing(8)
        
        self.start_pause_btn = QPushButton("▶ Start")
        self.start_pause_btn.setObjectName("TimerButton")
        self.start_pause_btn.setMinimumHeight(36)
        self.start_pause_btn.clicked.connect(self.toggle_timer)
        
        self.reset_btn = QPushButton("↺ Reset")
        self.reset_btn.setObjectName("TimerButton")
        self.reset_btn.setMinimumHeight(36)
        self.reset_btn.clicked.connect(self.reset_timer)
        
        button_layout.addWidget(self.start_pause_btn)
        button_layout.addWidget(self.reset_btn)
        
        # Progress indicator
        self.progress_label = QLabel("Pomodoros today: 0")
        self.progress_label.setObjectName("ProgressLabel")
        self.progress_label.setAlignment(Qt.AlignCenter)
        
        pomodoro_layout.addWidget(pomodoro_header)
        pomodoro_layout.addWidget(self.timer_display)
        pomodoro_layout.addWidget(self.mode_label)
        pomodoro_layout.addWidget(QLabel("Working on:"))
        pomodoro_layout.addWidget(self.task_selection)
        pomodoro_layout.addLayout(button_layout)
        pomodoro_layout.addWidget(self.progress_label)
        
        self.sidebar_layout.addWidget(self.pomodoro_card)
        
        # Don't populate task dropdown here - do it AFTER tasks are loaded

    def refresh_pomodoro_task_dropdown(self):
        """Populate the task selection dropdown with current tasks - call this AFTER tasks are loaded"""
        if not hasattr(self, 'task_selection'):
            return
            
        self.task_selection.clear()
        self.task_selection.addItem("No task selected", None)
        
        # Check if task_table exists
        if hasattr(self, 'task_table'):
            for row in range(self.task_table.rowCount()):
                task_name_item = self.task_table.item(row, 0)
                if task_name_item:
                    task_name = task_name_item.text()
                    self.task_selection.addItem(task_name, row)

    def toggle_timer(self):
        """Start or pause the timer"""
        if not self.timer_active:
            self.start_timer()
        else:
            self.pause_timer()

    def start_timer(self):
        """Start the timer"""
        if self.timer_seconds <= 0:
            self.reset_timer()
        
        self.timer_active = True
        self.timer_start_time = QDateTime.currentDateTime()
        self.start_pause_btn.setText("⏸ Pause")
        
        # Save timer state
        self.save_timer_state()
        
        # Start the timer
        self.timer.start(1000)  # Update every second
        
        # Visual feedback
        current_style = self.pomodoro_card.styleSheet()
        self.pomodoro_card.setStyleSheet(current_style + """
            QFrame#PomodoroCard {
                border: 2px solid #4CAF50;
            }
        """)

    def pause_timer(self):
        """Pause the timer"""
        self.timer_active = False
        self.start_pause_btn.setText("▶ Start")
        self.timer.stop()
        
        # Save timer state
        self.save_timer_state()
        
        # Remove visual feedback
        theme_colors = self.get_theme_colors()
        self.pomodoro_card.setStyleSheet(f"""
            QFrame#PomodoroCard {{
                background-color: rgba(255, 255, 255, 0.05);
                border: 1px solid {theme_colors['border_color']};
                border-radius: 12px;
                margin-top: 10px;
            }}
        """)

    def reset_timer(self):
        """Reset the timer to default based on mode"""
        self.timer.stop()
        self.timer_active = False
        self.start_pause_btn.setText("▶ Start")
        self.timer_start_time = None
        
        # Set time based on mode
        if self.timer_mode == "work":
            self.timer_seconds = 25 * 60
        elif self.timer_mode == "short_break":
            self.timer_seconds = 5 * 60
        elif self.timer_mode == "long_break":
            self.timer_seconds = 15 * 60
        
        self.update_timer_display()
        self.save_timer_state()
        
        # Reset visual feedback
        theme_colors = self.get_theme_colors()
        self.pomodoro_card.setStyleSheet(f"""
            QFrame#PomodoroCard {{
                background-color: rgba(255, 255, 255, 0.05);
                border: 1px solid {theme_colors['border_color']};
                border-radius: 12px;
                margin-top: 10px;
            }}
        """)

    def update_timer_display(self):
        """Update the timer display and handle completion"""
        if not self.timer_active:
            return
        
        # Decrease seconds
        self.timer_seconds -= 1
        
        # Update display
        minutes = self.timer_seconds // 60
        seconds = self.timer_seconds % 60
        self.timer_display.setText(f"{minutes:02d}:{seconds:02d}")
        
        # Save timer state periodically
        if self.timer_seconds % 60 == 0:  # Every minute
            self.save_timer_state()
        
        # Check if timer completed
        if self.timer_seconds <= 0:
            self.timer_completed()

    def timer_completed(self):
        """Handle timer completion"""
        self.timer.stop()
        self.timer_active = False
        self.start_pause_btn.setText("▶ Start")
        
        # Play sound (optional)
        QApplication.beep()
        
        # Show notification
        self.show_timer_notification()
        
        # Update pomodoro count if it was a work session
        if self.timer_mode == "work":
            self.pomodoro_count += 1
            self.progress_label.setText(f"Pomodoros today: {self.pomodoro_count}")
        
        # Switch mode
        self.switch_timer_mode()
        
        # Save state
        self.save_timer_state()
        
        # Ask if user wants to start next session
        self.ask_next_session()

    def switch_timer_mode(self):
        """Switch between work and break modes"""
        if self.timer_mode == "work":
            if self.pomodoro_count % 4 == 0:
                self.timer_mode = "long_break"
                self.mode_label.setText("Long Break")
                self.timer_seconds = 15 * 60
            else:
                self.timer_mode = "short_break"
                self.mode_label.setText("Short Break")
                self.timer_seconds = 5 * 60
        else:
            self.timer_mode = "work"
            self.mode_label.setText("Work Session")
            self.timer_seconds = 25 * 60
        
        self.update_timer_display()

    def show_timer_notification(self):
        """Show notification when timer completes"""
        if self.timer_mode == "work":
            title = "Work Session Complete! 🎉"
            message = f"Great work! Time for a break. Pomodoros completed: {self.pomodoro_count}"
        else:
            title = "Break Over! ⏰"
            message = "Break time is up. Ready to focus again?"
        
        QMessageBox.information(self, title, message)

    def ask_next_session(self):
        """Ask user if they want to start the next session"""
        msg = QMessageBox(self)
        msg.setWindowTitle("Timer Complete")
        
        if self.timer_mode == "work":
            msg.setText("Break time! Would you like to start your break now?")
        else:
            msg.setText("Break's over! Ready to start next work session?")
        
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.Yes)
        
        if msg.exec() == QMessageBox.Yes:
            self.start_timer()

    def save_timer_state(self):
        """Save timer state to local settings (persists between sessions)"""
        settings = QSettings("tdargenio", "dott_pomodoro")
        
        # Save basic timer state
        settings.setValue("timer_active", self.timer_active)
        settings.setValue("timer_seconds", self.timer_seconds)
        settings.setValue("timer_mode", self.timer_mode)
        settings.setValue("pomodoro_count", self.pomodoro_count)
        
        # Save start time if timer is active
        if self.timer_active and self.timer_start_time:
            settings.setValue("timer_start_time", self.timer_start_time.toString())
        
        # Save selected task
        if hasattr(self, 'task_selection'):
            settings.setValue("selected_task_index", self.task_selection.currentIndex())
        
        # Save timestamp of last update
        settings.setValue("last_saved", QDateTime.currentDateTime().toString())

    def load_timer_state(self):
        """Load timer state from local settings"""
        settings = QSettings("tdargenio", "dott_pomodoro")
        
        # Load basic state
        self.timer_seconds = settings.value("timer_seconds", 25 * 60, type=int)
        self.timer_mode = settings.value("timer_mode", "work")
        self.pomodoro_count = settings.value("pomodoro_count", 0, type=int)
        
        # Check if we should restore active timer
        last_saved_str = settings.value("last_saved", "")
        if last_saved_str:
            last_saved = QDateTime.fromString(last_saved_str)
            if last_saved.secsTo(QDateTime.currentDateTime()) < 86400:  # Less than 24 hours
                was_active = settings.value("timer_active", False, type=bool)
                
                if was_active:
                    # Calculate elapsed time since timer was started
                    start_time_str = settings.value("timer_start_time", "")
                    if start_time_str:
                        start_time = QDateTime.fromString(start_time_str)
                        elapsed_seconds = start_time.secsTo(QDateTime.currentDateTime())
                        self.timer_seconds = max(0, self.timer_seconds - elapsed_seconds)
                        
                        # If timer hasn't expired, restart it
                        if self.timer_seconds > 0:
                            self.timer_active = True
                            self.start_pause_btn.setText("⏸ Pause")
                            self.timer.start(1000)
        
        # Restore selected task
        if hasattr(self, 'task_selection'):
            saved_index = settings.value("selected_task_index", 0, type=int)
            if saved_index < self.task_selection.count():
                self.task_selection.setCurrentIndex(saved_index)
        
        # Update UI
        self.update_timer_display()
        self.progress_label.setText(f"Pomodoros today: {self.pomodoro_count}")
        
        # Set mode label
        if self.timer_mode == "work":
            self.mode_label.setText("Work Session")
        elif self.timer_mode == "short_break":
            self.mode_label.setText("Short Break")
        elif self.timer_mode == "long_break":
            self.mode_label.setText("Long Break")

    




    def on_nav_button_clicked(self, index):
        # Updated button list WITHOUT quick_tasks_button and reminders_button
        buttons = [
            self.tasks_button,        # 0 - Tasks (was 0)
            self.weekly_plan_button,  # 1 - Weekly Plan (was 2) - UPDATED INDEX
            self.master_list_button,  # 2 - Master List (was 3) - UPDATED INDEX
            self.dashboard_button,    # 3 - Dashboard (was 5) - UPDATED INDEX
            self.scratchpad_button,   # 4 - Scratch Pad (was 6) - UPDATED INDEX
            self.notifications_button,# 5 - Notifications (was 7) - UPDATED INDEX
            self.daily_recap_button   # 6 - Daily Recap (was 8) - UPDATED INDEX
        ]

        for btn in buttons:
            btn.setChecked(False)

        if index < len(buttons):
            buttons[index].setChecked(True)

        # Set stacked widget index - adjust for removed buttons
        # Since we removed indices 1 (Quick Tasks) and 4 (Reminders)
        # we need to map the new indices to the correct stacked widget pages
        
        # Map new indices to original stacked widget indices:
        # New index 0 (Tasks) -> Stacked index 0
        # New index 1 (Weekly Plan) -> Stacked index 2 (skip 1)
        # New index 2 (Master List) -> Stacked index 3 (skip 1,4)
        # New index 3 (Dashboard) -> Stacked index 5 (skip 1,4)
        # New index 4 (Scratch Pad) -> Stacked index 6 (skip 1,4)
        # New index 5 (Notifications) -> Stacked index 7 (skip 1,4)
        # New index 6 (Daily Recap) -> Stacked index 8 (skip 1,4)
        
        # Create mapping dictionary
        index_mapping = {
            0: 0,  # Tasks
            1: 2,  # Weekly Plan (skip Quick Tasks index 1)
            2: 3,  # Master List (skip Quick Tasks index 1)
            3: 5,  # Dashboard (skip Quick Tasks index 1 and Reminders index 4)
            4: 6,  # Scratch Pad (skip Quick Tasks index 1 and Reminders index 4)
            5: 7,  # Notifications (skip Quick Tasks index 1 and Reminders index 4)
            6: 8   # Daily Recap (skip Quick Tasks index 1 and Reminders index 4)
        }
        
        # Get the correct stacked widget index
        if index in index_mapping:
            stacked_index = index_mapping[index]
            self.stacked_widget.setCurrentIndex(stacked_index)

        # 🚨 AUTO-REFRESH WHEN SWITCHING TO THESE TABS
        # Update indices for refresh functions too
        if stacked_index == 7:  # Notifications tab (original index 7, now mapped from index 5)
            self.load_notifications()
        elif stacked_index == 8:  # Daily Recap tab (original index 8, now mapped from index 6)
            self.load_daily_recap()

    def setup_scratchpad_tab(self):
        """Setup Scratch Pad as a main tab"""
        self.scratchpad_tab = ScratchPadTab(self)
        self.stacked_widget.addWidget(self.scratchpad_tab)


    def setup_tasks_tab(self):
        self.tasks_tab = QWidget()
        self.tasks_layout = QVBoxLayout(self.tasks_tab)
        self.tasks_layout.setContentsMargins(12, 12, 12, 12)
        self.tasks_layout.setSpacing(10)

        # ============================================================
        # 🔍 Search Bar + Show All Tasks Button
        # ============================================================
        search_box = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search tasks by name, POC, or status...")
        self.search_input.textChanged.connect(self.filter_task_table)
        search_box.addWidget(self.search_input)

        # ---- REAL "Show All Tasks" button that opens the calendar ----
        self.show_all_btn = QPushButton("Show All Tasks (Calendar)")
        self.show_all_btn.clicked.connect(self.show_all_tasks)
        self.show_all_btn.setCursor(Qt.PointingHandCursor)
        search_box.addWidget(self.show_all_btn)

        self.tasks_layout.addLayout(search_box)

        # ============================================================
        # 📋 TABLE
        # ============================================================
        self.task_table = QTableWidget()
        self.task_table.setColumnCount(11)
        self.task_table.setHorizontalHeaderLabels([
            "Task ID",
            "Task Name", "Due Date", "Comments", "Tech POC", "PPM POC",
            "Steps", "Status", "Frequency", "Start Work Date", "Completed Date"
        ])

        self.task_table.setColumnHidden(0, True)
        self.task_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.task_table.cellDoubleClicked.connect(self.open_task_details)

        self.apply_table_theme()

        self.task_table.horizontalHeader().setStretchLastSection(True)
        self.task_table.horizontalHeader().setHighlightSections(False)
        self.task_table.verticalHeader().setVisible(False)
        self.task_table.verticalHeader().setDefaultSectionSize(48)

        # 🟢 ENABLE SORTING ONLY ONCE, AFTER TABLE IS FULLY SETUP
        #self.task_table.setSortingEnabled(True)

        self.tasks_layout.addWidget(self.task_table)
        self.stacked_widget.addWidget(self.tasks_tab)

        # Theme this button after creation
        self.apply_task_controls_theme()

    def apply_task_controls_theme(self):
        colors = self.get_theme_colors()

        # Search bar styling
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background: {colors['input_background']};
                color: {colors['text_color']};
                padding: 10px 12px;
                border-radius: 8px;
                border: 1px solid {colors['border_color']};
                font-size: 14px;
            }}
            QLineEdit:focus {{
                border: 1px solid {colors['hover_border_color']};
            }}
        """)

        # Show All Tasks button styling
        self.show_all_btn.setStyleSheet(f"""
            QPushButton {{
                background: {colors['button_background']};
                color: {colors['button_text_color']};
                border-radius: 8px;
                padding: 10px 14px;
                border: 1px solid {colors['border_color']};
                font-size: 14px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background: {colors['button_hover_background']};
                border-color: {colors['hover_border_color']};
            }}
            QPushButton:pressed {{
                background: {colors['button_pressed_background']};
            }}
        """)


    # ============================================================
    # 🔎 SEARCH FILTER FUNCTION
    # ============================================================
    def filter_task_table(self):
        text = self.search_input.text().lower()

        for row in range(self.task_table.rowCount()):
            visible = False
            for col in range(1, self.task_table.columnCount()):
                item = self.task_table.item(row, col)
                if item and text in item.text().lower():
                    visible = True
                    break
            self.task_table.setRowHidden(row, not visible)



    def open_task_details(self, row, column):
        task_id_item = self.task_table.item(row, 0)
        if task_id_item is None:
            return

        task_id = int(task_id_item.text())

        # ✅ STEP 1: Check if dialog is already open
        for dialog in self.open_task_dialogs:
            if getattr(dialog, "task_id", None) == task_id:
                dialog.raise_()
                dialog.activateWindow()
                return

        # ✅ STEP 2: Open new dialog
        task = self.get_task_by_id(task_id)
        if task:
            dialog = TaskDetailsDialog(task_id, task, self, len(self.open_task_dialogs))
            self.open_task_dialogs.append(dialog)

            # ✅ Remove dialog from list when closed
            dialog.destroyed.connect(lambda _: self._remove_task_dialog(task_id))

            dialog.show()


    def _remove_task_dialog(self, task_id):
        """Remove closed dialog from tracking list."""
        self.open_task_dialogs = [
            d for d in self.open_task_dialogs
            if getattr(d, "task_id", None) != task_id
        ]



    def get_task_by_id(self, task_id: int):
        """
        Return a single task row with columns in the SAME order as the tasks table schema.
        This matches the indices used by TaskDetailsDialog.
        """
        try:
            row = execute_query("""
                SELECT
                    task_id,               -- 0
                    user_id,               -- 1
                    series_id,             -- 2
                    task_name,             -- 3
                    task_type,             -- 4
                    frequency,             -- 5
                    tech_poc,              -- 6
                    document_path,         -- 7
                    steps,                 -- 8
                    ppm_poc,               -- 9
                    due_date,              -- 10
                    status,                -- 11
                    comments,              -- 12
                    start_work_date,       -- 13
                    reminder_10_days,      -- 14
                    reminder_5_days,       -- 15
                    reminder_3_days,       -- 16
                    reminder_1_day,        -- 17
                    completed_date,        -- 18
                    is_weekend_holiday,    -- 19
                    priority,              -- 20
                    category,              -- 21
                    tags,                  -- 22
                    recurrence_end_date,   -- 23
                    last_modified,         -- 24
                    created_at,            -- 25
                    folder_link            -- 26
                FROM tasks
                WHERE task_id = ?
                LIMIT 1
            """, (task_id,))
            if row and len(row) > 0:
                return row[0]
            else:
                logging.error(f"No task found with ID {task_id}")
                return None
        except Exception as e:
            logging.error(f"Error fetching task {task_id}: {e}")
            return None


    def setup_quick_tasks_tab(self):
        """Setup standalone Quick Tasks tab"""
        self.quick_tasks_tab = QuickTasksTab(
            self.user_id,
            execute_query,
            show_popup,
            self.get_theme_colors,
            main_window=self,   # <-- MAIN WINDOW REFERENCE
            parent=self          # <-- QWidget parent if needed
        )

        self.stacked_widget.addWidget(self.quick_tasks_tab)

    def setup_master_list_tab(self):
        """Setup Master List tab - Shows unique RECURRING tasks with next instances"""
        self.master_list_tab = QWidget()
        self.master_list_layout = QVBoxLayout(self.master_list_tab)
        
        # Title
        title = QLabel("Master Recurring Task List")
        title.setStyleSheet("font-size: 24px; font-weight: bold; margin-bottom: 10px; color: #FFFFFF;")
        self.master_list_layout.addWidget(title)
        
        # Description
        desc = QLabel("All unique RECURRING tasks showing NEXT instance. Double-click to open details.")
        desc.setStyleSheet("font-size: 12px; color: #CCCCCC; margin-bottom: 10px;")
        self.master_list_layout.addWidget(desc)
        
        # Search bar with theme styling
        search_layout = QHBoxLayout()
        self.master_search = QLineEdit()
        self.master_search.setPlaceholderText("Search recurring tasks by name, frequency, or due date...")
        self.master_search.textChanged.connect(self.filter_master_list)
        search_layout.addWidget(self.master_search)
        
        # Refresh button
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.load_master_list)
        search_layout.addWidget(refresh_btn)
        
        self.master_list_layout.addLayout(search_layout)
        
        # Table for recurring tasks with theme styling
        self.master_table = QTableWidget()
        self.master_table.setColumnCount(6)
        self.master_table.setHorizontalHeaderLabels(["Task Name", "Next Due Date", "Status", "Type", "Priority", "Frequency"])
        self.master_table.setSortingEnabled(True)
        self.master_table.cellDoubleClicked.connect(self.open_master_task_details)
        
        # Apply theme to the table
        self.apply_master_list_theme()
        
        # Table settings
        self.master_table.setAlternatingRowColors(True)
        self.master_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.master_table.setSelectionMode(QTableWidget.SingleSelection)
        self.master_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.master_table.setSortingEnabled(True)
        
        # Set column resize modes
        header = self.master_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)  # Task Name
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)  # Next Due Date
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)  # Status
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)  # Type
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)  # Priority
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)  # Frequency
        
        self.master_list_layout.addWidget(self.master_table)
        
        self.stacked_widget.addWidget(self.master_list_tab)
        self.load_master_list()

    def apply_master_list_theme(self):
        """Apply theme colors to the master list table"""
        theme_colors = self.get_theme_colors()
        
        self.master_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {theme_colors['card_background']};
                color: {theme_colors['text_color']};
                gridline-color: {theme_colors['border_color']};
                font-size: 14px;
                border: 1px solid {theme_colors['border_color']};
                border-radius: 8px;
            }}
            QHeaderView::section {{
                background-color: {theme_colors['header_background']};
                color: {theme_colors['header_text_color']};
                padding: 12px;
                font-size: 14px;
                font-weight: bold;
                border: 1px solid {theme_colors['border_color']};
            }}
            QTableWidget::item {{
                padding: 10px;
                border-bottom: 1px solid {theme_colors['border_color']};
            }}
            QTableWidget::item:selected {{
                background-color: {theme_colors['selected_background']};
                color: {theme_colors['selected_text_color']};
            }}
            QTableWidget {{
                alternate-background-color: {theme_colors['alternate_background']};
            }}
        """)
        
        # Style the search bar
        self.master_search.setStyleSheet(f"""
            QLineEdit {{
                background-color: {theme_colors['input_background']};
                color: {theme_colors['text_color']};
                border: 1px solid {theme_colors['border_color']};
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 14px;
            }}
            QLineEdit:focus {{
                border: 1px solid {theme_colors['hover_border_color']};
            }}
        """)

    def load_master_list(self):
        """Load only recurring tasks showing the next upcoming instance"""
        try:
            # Get unique recurring tasks with their NEXT instance (not completed ones)
            recurring_tasks = execute_query("""
                WITH NextInstances AS (
                    SELECT 
                        series_id,
                        task_name,
                        task_type,
                        frequency,
                        priority,
                        -- Find the next due date that isn't completed and is in the future
                        (SELECT due_date FROM tasks t2 
                        WHERE t2.series_id = t1.series_id 
                        AND t2.status != 'Completed' 
                        AND t2.due_date >= DATE('now')
                        ORDER BY t2.due_date ASC 
                        LIMIT 1) as next_due_date,
                        -- Get the status of that next instance
                        (SELECT status FROM tasks t3 
                        WHERE t3.series_id = t1.series_id 
                        AND t3.status != 'Completed' 
                        AND t3.due_date >= DATE('now')
                        ORDER BY t3.due_date ASC 
                        LIMIT 1) as next_status
                    FROM tasks t1
                    WHERE frequency IS NOT NULL 
                    AND frequency != 'None'
                    AND frequency != ''
                    AND series_id IS NOT NULL
                    GROUP BY series_id, task_name, task_type, frequency, priority
                    HAVING next_due_date IS NOT NULL  -- Only show tasks with future instances
                )
                SELECT 
                    task_name,
                    next_due_date,
                    COALESCE(next_status, 'Pending') as status,
                    task_type,
                    priority,
                    frequency
                FROM NextInstances
                ORDER BY task_name ASC
            """)
            
            # Handle case where query returns None (error)
            if recurring_tasks is None:
                recurring_tasks = []
            
            self.master_table.setRowCount(len(recurring_tasks))
            
            for row, (task_name, due_date, status, task_type, priority, frequency) in enumerate(recurring_tasks):
                # Task Name
                name_item = QTableWidgetItem(task_name or "Unnamed Task")
                self.master_table.setItem(row, 0, name_item)
                
                # Next Due Date
                due_item = QTableWidgetItem(due_date or "No date")
                self.master_table.setItem(row, 1, due_item)
                
                # Status (of next instance)
                status_item = QTableWidgetItem(status or "Pending")
                self.master_table.setItem(row, 2, status_item)
                
                # Type
                type_item = QTableWidgetItem(task_type or "Task")
                self.master_table.setItem(row, 3, type_item)
                
                # Priority
                priority_text = "High" if priority == 1 else "Normal"
                priority_item = QTableWidgetItem(priority_text)
                self.master_table.setItem(row, 4, priority_item)
                
                # Frequency
                freq_item = QTableWidgetItem(frequency or "Once")
                self.master_table.setItem(row, 5, freq_item)
                
                # Color coding for status
                if status == "Completed":
                    for col in range(6):
                        item = self.master_table.item(row, col)
                        if item:
                            item.setForeground(QColor("#808080"))  # Gray for completed
                elif status == "In Progress":
                    for col in range(6):
                        item = self.master_table.item(row, col)
                        if item:
                            item.setForeground(QColor("#FFA500"))  # Orange for in progress
                elif due_date and QDate.fromString(due_date, "yyyy-MM-dd") < QDate.currentDate():
                    for col in range(6):
                        item = self.master_table.item(row, col)
                        if item:
                            item.setForeground(QColor("#FF5555"))  # Red for overdue
            
            # Show message if no recurring tasks found
            if len(recurring_tasks) == 0:
                self.master_table.setRowCount(1)
                message_item = QTableWidgetItem("No recurring tasks found. Tasks with frequency set will appear here.")
                message_item.setForeground(QColor("#888888"))
                self.master_table.setItem(0, 0, message_item)
                self.master_table.setSpan(0, 0, 1, 6)  # Span across all columns
                
        except Exception as e:
            logging.error(f"Error loading master list: {e}")
            self.master_table.setRowCount(1)
            error_item = QTableWidgetItem(f"Error loading tasks: {str(e)}")
            error_item.setForeground(QColor("#FF5555"))
            self.master_table.setItem(0, 0, error_item)
            self.master_table.setSpan(0, 0, 1, 6)

    def filter_master_list(self, text):
        """Filter master list based on search text"""
        text = text.strip().lower()
        for row in range(self.master_table.rowCount()):
            match = False
            for col in range(self.master_table.columnCount()):
                item = self.master_table.item(row, col)
                if item and text in item.text().lower():
                    match = True
                    break
            self.master_table.setRowHidden(row, not match)

    def open_master_task_details(self, row, column):
        """Open details for the next instance of a recurring task"""
        try:
            task_name = self.master_table.item(row, 0).text()
            frequency = self.master_table.item(row, 5).text()
            
            # Find the NEXT instance of this recurring task
            next_instance = execute_query("""
                SELECT task_id, task_name, due_date, status
                FROM tasks 
                WHERE series_id IN (
                    SELECT series_id FROM tasks 
                    WHERE task_name = ? AND frequency = ?
                    LIMIT 1
                )
                AND status != 'Completed'
                AND due_date >= DATE('now')
                ORDER BY due_date ASC
                LIMIT 1
            """, (task_name, frequency))
            
            if next_instance:
                task_id, task_name, due_date, status = next_instance[0]
                # Get full task details
                task_rows = execute_query("SELECT * FROM tasks WHERE task_id=?", (task_id,))
                if task_rows:
                    task = task_rows[0]
                    dialog = TaskDetailsDialog(task_id, task, self, 0)
                    dialog.show()
            else:
                self.show_popup(f"No upcoming instances found for '{task_name}'")
                
        except Exception as e:
            logging.error(f"Error opening master task details: {e}")
            self.show_popup("Error opening task details")

    

    def setup_weekly_plan_tab(self):
        """Setup Weekly Plan tab"""
        self.weekly_plan_tab = WeeklyPlanTab(
            self.user_id,
            execute_query,
            show_popup,
            self.get_theme_colors,
            self.quick_tasks_tab,
            self
        )
        self.stacked_widget.addWidget(self.weekly_plan_tab)

    
    def setup_reminders_tab(self):
        self.reminders_tab = RemindersTab(self)
        self.stacked_widget.addWidget(self.reminders_tab)

    def check_and_perform_weekly_reset(self):
        """Check if weekly reset is overdue and perform it if needed"""
        try:
            logging.info("=== WEEKLY RESET CHECK STARTED ===")
            today = QDate.currentDate()
            
            last_reset_str = self.settings.value("last_weekly_reset", "")
            
            # If never reset before, set initial time
            if not last_reset_str:
                current_time = QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
                self.settings.setValue("last_weekly_reset", current_time)
                logging.info(f"✓ First run - set initial reset time: {current_time}")
                return
            
            # Parse last reset time
            last_reset = QDateTime.fromString(last_reset_str, "yyyy-MM-dd HH:mm:ss")
            
            if not last_reset.isValid():
                logging.error("Invalid last reset time in settings")
                return
            
            # Calculate days since last reset
            days_since_reset = last_reset.daysTo(QDateTime.currentDateTime())
            logging.info(f"Days since last reset: {days_since_reset}")
            
            # If it's been 7 or more days since last reset, perform reset
            if days_since_reset >= 7:
                logging.info(f"✓ Weekly reset overdue ({days_since_reset} days) - performing reset now")
                self.perform_weekly_reset()
            else:
                logging.info(f"✗ Weekly reset not due yet ({days_since_reset} days since last reset)")
                
        except Exception as e:
            logging.error(f"Error checking weekly reset: {e}")

    def setup_weekly_reset_timer(self):
        """Setup timer for weekly reset - run on Sundays at midnight"""
        now = QDateTime.currentDateTime()
        today = now.date()
        
        # If today is Sunday and we haven't reset yet today, reset now
        if today.dayOfWeek() == 7:  # Sunday
            last_reset_str = self.settings.value("last_weekly_reset", "")
            if last_reset_str:
                last_reset = QDateTime.fromString(last_reset_str, "yyyy-MM-dd HH:mm:ss")
                if last_reset.date() != today:
                    # It's Sunday but we haven't reset today - do it now
                    self.perform_weekly_reset()
                    return
        
        # Schedule next Sunday at midnight
        days_until_sunday = 7 - today.dayOfWeek()
        if days_until_sunday == 0:
            days_until_sunday = 7  # Already past Sunday this week, go to next Sunday
        
        next_sunday = today.addDays(days_until_sunday)
        next_reset = QDateTime(next_sunday, QTime(0, 0))
        
        msecs = now.msecsTo(next_reset)
        
        self.weekly_timer = QTimer(self)
        self.weekly_timer.timeout.connect(self.perform_weekly_reset)
        self.weekly_timer.start(msecs)
        
        logging.info(f"Weekly reset scheduled for: {next_reset.toString('yyyy-MM-dd hh:mm:ss')}")
        logging.info(f"Milliseconds until reset: {msecs}")

    def perform_weekly_reset(self):
        """Perform the actual weekly reset logic"""
        try:
            logging.info("🎯 PERFORMING WEEKLY RESET NOW!")
            
            # ============================================
            # ADD YOUR ACTUAL WEEKLY RESET LOGIC HERE
            # ============================================
            
            # Example: Reset weekly points
            # execute_query("UPDATE users SET points = 0 WHERE user_id = ?", (self.user_id,))
            
            # Example: Reset weekly plan completion status
            # execute_query("UPDATE weekly_plan SET completed = 0 WHERE user_id = ?", (self.user_id,))
            
            # Example: Archive old tasks
            # execute_query("INSERT INTO task_history SELECT * FROM tasks WHERE status = 'Completed'")
            
            # Update the last reset time
            current_time = QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
            self.settings.setValue("last_weekly_reset", current_time)
            logging.info(f"✓ Last reset time updated to: {current_time}")
            
            # Refresh UI
            if hasattr(self, 'refresh_everything'):
                self.refresh_everything()
                logging.info("✓ UI refreshed after weekly reset")
            
            logging.info("🎯 WEEKLY RESET COMPLETED SUCCESSFULLY!")
            
        except Exception as e:
            logging.error(f"❌ Error performing weekly reset: {e}")


    def setup_dashboard_tab(self):
        """
        Create the Dashboard tab as its own widget class (DashboardTab)
        and add it to the stacked_widget.
        """
        # inside MainWindow.__init__ or setup_dashboard_tab:
        self.dashboard_tab = DashboardTab(
            self.user_id,
            execute_query,          # or self.execute_query if you wrapped it
            show_popup,             # or self.show_popup
            self.get_theme_colors,  # your theme method
            self
        )
        self.stacked_widget.addWidget(self.dashboard_tab)



    def setup_notifications_tab(self):
        self.notifications_tab = QWidget()
        self.notifications_layout = QVBoxLayout(self.notifications_tab)

        # 🚨 ADD TOP BAR WITH CONTROLS
        controls_layout = QHBoxLayout()
        
        # Refresh button
        refresh_btn = QPushButton("🔄 Refresh")
        refresh_btn.clicked.connect(self.load_notifications)
        controls_layout.addWidget(refresh_btn)
        
        # Mark all as read button
        mark_all_read_btn = QPushButton("📖 Mark All Read")
        mark_all_read_btn.clicked.connect(self.mark_all_notifications_read)
        controls_layout.addWidget(mark_all_read_btn)
        
        controls_layout.addStretch()
        
        # 🚨 DELETE ALL BUTTON
        delete_all_btn = QPushButton("🗑️ Delete All")
        delete_all_btn.setStyleSheet("""
            QPushButton {
                background-color: #BF616A;
                color: white;
                border-radius: 5px;
                padding: 8px 15px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #D08770;
            }
        """)
        delete_all_btn.clicked.connect(self.delete_all_notifications)
        controls_layout.addWidget(delete_all_btn)

        self.notifications_layout.addLayout(controls_layout)

        # Notifications Table
        self.notifications_table = QTableWidget()
        self.notifications_layout.addWidget(self.notifications_table)

        self.stacked_widget.addWidget(self.notifications_tab)
        self.load_notifications()

    def delete_all_notifications(self):
        """Delete all notifications after confirmation"""
        reply = QMessageBox.question(
            self, 
            "Delete All Notifications",
            "Are you sure you want to delete ALL notifications? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            try:
                execute_query("DELETE FROM notifications WHERE user_id=?", (self.user_id,))
                self.load_notifications()  # Refresh the table
                show_popup("All notifications deleted successfully!")
            except Exception as e:
                logging.error(f"Error deleting all notifications: {e}")
                show_popup(f"Error deleting notifications: {e}")

    def mark_all_notifications_read(self):
        """Mark all notifications as read"""
        try:
            execute_query("UPDATE notifications SET is_read=1 WHERE user_id=?", (self.user_id,))
            self.load_notifications()  # Refresh the table
            show_popup("All notifications marked as read!")
        except Exception as e:
            logging.error(f"Error marking all notifications as read: {e}")
            show_popup(f"Error: {e}")

    def setup_daily_recap(self):
        """Set up an enhanced Daily Recap tab with theme support."""
        self.daily_recap_tab = QWidget()
        self.daily_recap_layout = QVBoxLayout(self.daily_recap_tab)
        self.daily_recap_layout.setContentsMargins(20, 20, 20, 20)
        self.daily_recap_layout.setSpacing(20)

        # Title
        title = QLabel("Daily Recap")
        title.setFont(QFont("Segoe UI", 22, QFont.Bold))
        title.setAlignment(Qt.AlignLeft)
        self.daily_recap_layout.addWidget(title)

        # Recap Table
        self.daily_recap_table = QTableWidget()
        self.daily_recap_table.setColumnCount(5)
        self.daily_recap_table.setHorizontalHeaderLabels(
            ["Time", "Category", "Source", "Name", "Details"]
        )
        self.daily_recap_table.horizontalHeader().setStretchLastSection(True)

        # Apply theme immediately
        self.apply_daily_recap_theme()

        self.daily_recap_layout.addWidget(self.daily_recap_table)

        self.stacked_widget.addWidget(self.daily_recap_tab)

    def apply_daily_recap_theme(self):
        """Apply correct theme colors to the Daily Recap tab."""
        theme = self.get_theme_colors()

        # Use actual theme keys from MainWindow themes
        window_bg     = theme.get("window_background", "#1A1A1A")
        card_bg       = theme.get("card_background", "#2B2B2B")
        text_color    = theme.get("text_color", "white")
        alt_bg        = theme.get("alternate_background", "#333333")
        border_color  = theme.get("border_color", "#444444")
        header_bg     = theme.get("header_background", "#3D3D3D")
        header_text   = theme.get("header_text_color", "white")
        selected_bg   = theme.get("selected_background", "#5555AA")
        selected_text = theme.get("selected_text_color", "white")

        self.daily_recap_tab.setStyleSheet(f"""
            QWidget {{
                background-color: {window_bg};
                color: {text_color};
            }}

            QLabel {{
                color: {text_color};
            }}

            QTableWidget {{
                background-color: {card_bg};
                alternate-background-color: {alt_bg};
                color: {text_color};
                gridline-color: {border_color};
                font-size: 14px;
                border: 1px solid {border_color};
            }}

            QHeaderView::section {{
                background-color: {header_bg};
                color: {header_text};
                padding: 8px;
                border: 1px solid {border_color};
                font-size: 14px;
                font-weight: bold;
            }}

            QTableWidget::item:selected {{
                background-color: {selected_bg};
                color: {selected_text};
            }}
        """)



    def load_daily_recap(self):
        """High-end, modern, fully detailed Daily Recap for everything done today."""
        try:
            today = QDate.currentDate().toString("yyyy-MM-dd")
            self.daily_recap_table.setRowCount(0)
            recap_rows = []

            # ---------------------------------------------------------
            # 1. Completed major tasks today
            # ---------------------------------------------------------
            completed_tasks = execute_query("""
                SELECT task_id, task_name, completed_date, status, last_modified, comments
                FROM tasks
                WHERE user_id=? AND completed_date LIKE ?
                ORDER BY completed_date DESC
            """, (self.user_id, f"{today}%"))

            for t in completed_tasks:
                task_id, name, completed_dt, status, last_mod, comments = t
                recap_rows.append((
                    completed_dt,
                    "Completed Task",
                    name,
                    f"Completed at: {completed_dt}<br>"
                    f"Final Status: {status}<br>"
                    f"Comments: {comments or 'None'}"
                ))

            # ---------------------------------------------------------
            # 2. Updated tasks today (old vs new)
            # ---------------------------------------------------------
            updated_tasks = execute_query("""
                SELECT history_id, task_name, status, completed_date, comments
                FROM task_history
                WHERE completed_date LIKE ?
                ORDER BY completed_date DESC
            """, (f"{today}%",))

            for h in updated_tasks:
                hid, name, new_status, completed_dt, comments = h
                recap_rows.append((
                    completed_dt,
                    "Task Updated",
                    name,
                    f"New Status: {new_status}<br>"
                    f"Updated at: {completed_dt}<br>"
                    f"Additional Notes: {comments or 'None'}"
                ))

            # ---------------------------------------------------------
            # 3. Completed Quick Tasks
            # ---------------------------------------------------------
            completed_quick = execute_query("""
                SELECT quick_task_id, description, timestamp
                FROM quick_tasks
                WHERE user_id=? AND completed=1 AND timestamp LIKE ?
                ORDER BY timestamp DESC
            """, (self.user_id, f"{today}%"))

            for q in completed_quick:
                qid, desc, ts = q
                recap_rows.append((
                    ts,
                    "Quick Task Completed",
                    desc,
                    f"Completed at: {ts}"
                ))

            # ---------------------------------------------------------
            # 4. Weekly Plan — Tasks completed today
            # ---------------------------------------------------------
            weekly_completed = execute_query("""
                SELECT wp.plan_id, wp.completed, wp.day_of_week, 
                    COALESCE(t.task_name, qt.description),
                    wp.created_at
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id=? AND wp.completed=1 AND wp.created_at LIKE ?
                ORDER BY wp.created_at DESC
            """, (self.user_id, f"{today}%"))

            for w in weekly_completed:
                pid, _, day, name, ts = w
                recap_rows.append((
                    ts,
                    "Weekly Plan Completed",
                    name,
                    f"Completed for: {day}<br>"
                    f"Timestamp: {ts}"
                ))

            # ---------------------------------------------------------
            # 5. Weekly Plan — Added today
            # ---------------------------------------------------------
            weekly_added = execute_query("""
                SELECT wp.plan_id, wp.day_of_week, wp.created_at,
                    COALESCE(t.task_name, qt.description)
                FROM weekly_plan wp
                LEFT JOIN tasks t ON wp.task_id = t.task_id
                LEFT JOIN quick_tasks qt ON wp.quick_task_id = qt.quick_task_id
                WHERE wp.user_id=? AND wp.created_at LIKE ?
                ORDER BY wp.created_at DESC
            """, (self.user_id, f"{today}%"))

            for w in weekly_added:
                pid, day, ts, name = w
                recap_rows.append((
                    ts,
                    "Added to Weekly Plan",
                    name,
                    f"Added to: {day}<br>"
                    f"Timestamp: {ts}"
                ))

            # ---------------------------------------------------------
            # 6. Notes created/edited today
            # ---------------------------------------------------------
            notes = execute_query("""
                SELECT note_title, note_text, timestamp
                FROM notes
                WHERE user_id=? AND timestamp LIKE ?
                ORDER BY timestamp DESC
            """, (self.user_id, f"{today}%"))

            for n in notes:
                title, text, ts = n
                recap_rows.append((
                    ts,
                    "Note Updated",
                    title,
                    f"{text[:200]}..." if len(text) > 200 else text
                ))

            # ---------------------------------------------------------
            # 7. General Task Modifications (same-day edits)
            # ---------------------------------------------------------
            modified_tasks = execute_query("""
                SELECT task_name, last_modified, status, due_date, comments
                FROM tasks
                WHERE user_id=? AND last_modified LIKE ?
                ORDER BY last_modified DESC
            """, (self.user_id, f"{today}%"))

            for t in modified_tasks:
                name, ts, status, due, comments = t
                recap_rows.append((
                    ts,
                    "Task Modified",
                    name,
                    f"Status: {status}<br>"
                    f"Due: {due}<br>"
                    f"Comments: {comments or 'None'}"
                ))

            # =========================================================
            # BUILD TABLE
            # =========================================================
            # Sort by timestamp descending
            recap_rows.sort(key=lambda r: r[0], reverse=True)

            self.daily_recap_table.setSortingEnabled(False)
            self.daily_recap_table.setRowCount(len(recap_rows))

            for i, row in enumerate(recap_rows):
                ts, typ, name, desc = row

                self.daily_recap_table.setItem(i, 0, DateTableWidgetItem(ts))
                self.daily_recap_table.setItem(i, 1, QTableWidgetItem(typ))
                self.daily_recap_table.setItem(i, 2, QTableWidgetItem(name))

                desc_item = QTableWidgetItem()
                desc_item.setData(Qt.DisplayRole, desc)
                self.daily_recap_table.setItem(i, 3, desc_item)

            self.daily_recap_table.resizeColumnsToContents()
            self.daily_recap_table.setSortingEnabled(True)

        except Exception as e:
            logging.error(f"Daily Recap Error: {e}")
            show_popup(f"Daily Recap Error: {e}")



    def show_notifications_tab(self):
        self.stacked_widget.setCurrentIndex(4)
        self.notifications_button.setStyleSheet("QPushButton::after { display: none; }")
        self.notifications = []
        self.update_notifications_table()

    def update_notification_badge(self):
        try:
            unread_count = execute_query("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (self.user_id,))[0][0]
            self.notification_badge.setText(str(unread_count))
            self.notification_badge.setVisible(unread_count > 0)
        except sqlite3.Error as e:
            logging.error(f"Error updating notification badge: {e}")

    def check_all_reminders(self):
        logging.info("Checking all reminders...")

        self.check_filing_reminders()

    def load_notifications(self):
        try:
            notifications = execute_query("SELECT * FROM notifications WHERE user_id=? ORDER BY date DESC", (self.user_id,))
            self.notifications_table.setRowCount(len(notifications))
            self.notifications_table.setColumnCount(4)
            self.notifications_table.setHorizontalHeaderLabels(["Date", "Message", "Status", "Delete"])

            # Set table properties
            self.notifications_table.setAlternatingRowColors(True)
            self.notifications_table.setSelectionBehavior(QTableWidget.SelectRows)
            self.notifications_table.setSelectionMode(QTableWidget.SingleSelection)
            self.notifications_table.setEditTriggers(QTableWidget.NoEditTriggers)

            # Set column resize modes
            self.notifications_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
            self.notifications_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
            self.notifications_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
            self.notifications_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)

            # Style the table header
            self.notifications_table.horizontalHeader().setStyleSheet("""
                QHeaderView::section {
                    background-color: #4A90E2;
                    color: white;
                    padding: 5px;
                    font-size: 14px;
                    font-weight: bold;
                    border: none;
                }
            """)

            for i, notification in enumerate(notifications):
                notification_id, user_id, date, message, is_read = notification

                # Store notification_id in the row for context menu
                self.notifications_table.setRowHeight(i, 40)  # Better row height for buttons

                # Date
                date_item = QTableWidgetItem(date)
                date_item.setFlags(date_item.flags() & ~Qt.ItemIsEditable)
                date_item.setData(Qt.UserRole, notification_id)  # Store ID
                self.notifications_table.setItem(i, 0, date_item)

                # Message
                message_item = QTableWidgetItem(message)
                message_item.setFlags(message_item.flags() & ~Qt.ItemIsEditable)
                self.notifications_table.setItem(i, 1, message_item)

                # Status
                status_item = QTableWidgetItem("Read" if is_read else "Unread")
                status_item.setFlags(status_item.flags() & ~Qt.ItemIsEditable)
                self.notifications_table.setItem(i, 2, status_item)

                # Bold font for unread notifications
                if not is_read:
                    font = QFont()
                    font.setBold(True)
                    date_item.setFont(font)
                    message_item.setFont(font)
                    status_item.setFont(font)

                # 🚨 INDIVIDUAL DELETE BUTTON - FOR ALL NOTIFICATIONS (not just read ones)
                delete_button = QPushButton("Delete")
                delete_button.setStyleSheet("""
                    QPushButton {
                        background-color: #BF616A;
                        color: white;
                        border-radius: 5px;
                        padding: 5px 10px;
                        font-size: 12px;
                        min-width: 60px;
                    }
                    QPushButton:hover {
                        background-color: #D08770;
                    }
                """)
                # Store notification_id in the button property
                delete_button.setProperty("notification_id", notification_id)
                delete_button.clicked.connect(lambda checked, nid=notification_id: self.delete_notification(nid))
                self.notifications_table.setCellWidget(i, 3, delete_button)

            # Add context menu for marking notifications as read
            self.notifications_table.setContextMenuPolicy(Qt.CustomContextMenu)
            self.notifications_table.customContextMenuRequested.connect(self.show_notifications_context_menu)

            self.update_notification_badge()
            
            # 🚨 FORCE UI REFRESH
            self.notifications_table.viewport().update()
            
        except sqlite3.Error as e:
            logging.error(f"Error loading notifications: {e}")

    def show_notifications_context_menu(self, position):
        """Show a context menu for marking notifications as read."""
        context_menu = QMenu(self.notifications_table)

        # Get the selected row
        selected_row = self.notifications_table.currentRow()
        if selected_row >= 0:
            notification_id = self.notifications_table.item(selected_row, 0).data(Qt.UserRole)  # Store ID in UserRole
            status_item = self.notifications_table.item(selected_row, 2)

            if status_item.text() == "Unread":
                mark_as_read_action = context_menu.addAction("Mark as Read")
                mark_as_read_action.triggered.connect(lambda: self.mark_notification_as_read(notification_id))

        context_menu.exec_(self.notifications_table.viewport().mapToGlobal(position))

    def mark_notification_as_read(self, notification_id):
        """Mark a specific notification as read."""
        try:
            execute_query("UPDATE notifications SET is_read=1 WHERE notification_id=?", (notification_id,))
            self.load_notifications()
            self.update_notification_badge()
        except sqlite3.Error as e:
            logging.error(f"Error marking notification as read: {e}")

    def delete_notification(self, notification_id):
        try:
            execute_query("DELETE FROM notifications WHERE notification_id=?", (notification_id,))
            self.load_notifications()
            show_popup("Notification deleted successfully!")
        except sqlite3.Error as e:
            logging.error(f"Error deleting notification: {e}")

    def mark_notifications_as_read(self):
        try:
            execute_query("UPDATE notifications SET is_read=1 WHERE user_id=?", (self.user_id,))
            self.load_notifications()
            self.update_notification_badge()
        except sqlite3.Error as e:
            logging.error(f"Error marking notifications as read: {e}")

    def add_notification_to_assistant(self, message):
        try:
            execute_query("INSERT INTO notifications (user_id, date, message, is_read) VALUES (?, ?, ?, 0)",
                        (self.user_id, QDate.currentDate().toString("yyyy-MM-dd"), message))
            self.update_notification_badge()
        except sqlite3.Error as e:
            logging.error(f"Error adding notification: {e}")

    def is_weekend_or_holiday(self, date):
        if date.dayOfWeek() == 6 or date.dayOfWeek() == 7:
            return True
        date_str = date.toString("yyyy-MM-dd")
        if date_str in HOLIDAYS:
            return True
        return False

    def check_filing_reminders(self):
        logging.info("check_filing_reminders: Checking filing reminders...")
        try:
            today = QDate.currentDate()
            today_str = today.toString("yyyy-MM-dd")

            tasks = execute_query('''
                SELECT task_id, task_name, 
                    reminder_10_days, reminder_5_days, reminder_3_days, reminder_1_day, 
                    due_date, status, completed_date
                FROM tasks
                WHERE user_id=?
            ''', (self.user_id,))

            notifications_created = False

            for task in tasks:
                (task_id, task_name,
                reminder_10_days, reminder_5_days, reminder_3_days, reminder_1_day,
                due_date_str, status, completed_date) = task

                # ----------------------------------------
                # 🚨 BIG FIX: IGNORE COMPLETED TASKS
                # ----------------------------------------
                if status == "Completed" or (completed_date and len(str(completed_date)) > 0):
                    continue

                # Skip if no due date
                if not due_date_str:
                    continue

                due_date = QDate.fromString(due_date_str, "yyyy-MM-dd")
                if not due_date.isValid():
                    continue

                message = None
                reminder_date = None

                # Determine which reminder to send
                if reminder_10_days == today_str:
                    message = f"Reminder: {task_name} is due in 10 days."
                    reminder_date = reminder_10_days
                elif reminder_5_days == today_str:
                    message = f"Reminder: {task_name} is due in 5 days."
                    reminder_date = reminder_5_days
                elif reminder_3_days == today_str:
                    message = f"Reminder: {task_name} is due in 3 days."
                    reminder_date = reminder_3_days
                elif reminder_1_day == today_str:
                    message = f"Reminder: {task_name} is due tomorrow."
                    reminder_date = reminder_1_day
                elif due_date < today:
                    message = f"Past Due: {task_name} was due on {due_date_str}."
                    reminder_date = due_date_str

                # Nothing to send
                if not reminder_date or not message:
                    continue

                # Prevent duplicates
                sent = execute_query('''
                    SELECT 1 FROM sent_reminders 
                    WHERE task_id=? AND reminder_date=?
                ''', (task_id, reminder_date))

                if not sent:
                    # Record reminder
                    execute_query('''
                        INSERT INTO sent_reminders (task_id, reminder_date)
                        VALUES (?, ?)
                    ''', (task_id, reminder_date))

                    # Create notification
                    execute_query('''
                        INSERT INTO notifications (user_id, date, message, is_read)
                        VALUES (?, ?, ?, 0)
                    ''', (self.user_id, reminder_date, message))

                    notifications_created = True
                    logging.info(f"Notification created: {message}")

            if notifications_created:
                self.load_notifications()
                self.update_notification_badge()

        except sqlite3.Error as e:
            logging.error(f"Error checking task reminders: {e}")


    def on_file_changed(self, path):
        try:
            tasks = execute_query("SELECT * FROM tasks WHERE document_path=?", (path,))
            if tasks:
                show_popup(f"File {path} has been updated.")
                execute_query("UPDATE tasks SET status=? WHERE task_id=?", ("In Progress", tasks[0][0]))
        except sqlite3.Error as e:
            logging.error(f"Error handling file change: {e}")

    def update_notifications(self):
        try:
            today = QDateTime.currentDateTime().toString("yyyy-MM-dd")
            tasks = execute_query('''SELECT task_name, due_date 
                                    FROM tasks 
                                    WHERE user_id=? AND due_date >= ? 
                                    ORDER BY due_date ASC''', (self.user_id, today))

            self.notifications = []
            for task in tasks:
                task_name, due_date = task
                due_date_obj = QDateTime.fromString(due_date, "yyyy-MM-dd").date()
                today_date = QDateTime.currentDateTime().date()
                days_until_due = today_date.daysTo(due_date_obj)
                if days_until_due <= 10:
                    message = f"{task_name} is due in {days_until_due} days."
                    self.notifications.append((task_name, due_date, message))

            if self.notifications:
                self.notifications_button.setStyleSheet("QPushButton::after { display: block; }")
            else:
                self.notifications_button.setStyleSheet("QPushButton::after { display: none; }")

            self.update_notifications_table()
        except sqlite3.Error as e:
            logging.error(f"Error updating notifications: {e}")

    def update_notifications_table(self):
        self.notifications_table.setRowCount(len(self.notifications))
        for i, (task_name, due_date, message) in enumerate(self.notifications):
            self.notifications_table.setItem(i, 0, QTableWidgetItem(task_name))
            self.notifications_table.setItem(i, 1, QTableWidgetItem(due_date))
            self.notifications_table.setItem(i, 2, QTableWidgetItem(message))

    def set_theme(self, theme_name: str):
        """
        Applies a full dynamic theme across the entire app including window background.
        """
        # 1. Store selected theme
        self.current_theme = theme_name
        
        # 2. Save theme preference
        execute_query("""
            INSERT OR REPLACE INTO user_preferences (user_id, preference_name, preference_value)
            VALUES (?, ?, ?)
        """, (self.user_id, "theme", theme_name))
        
        # 3. Fetch theme colors
        colors = self.get_theme_colors()
        
        # -------------------------------------------------------
        # 4. GLOBAL APPLICATION STYLESHEET (Fixes ALL backgrounds)
        # -------------------------------------------------------
        app_qss = f"""
        /* Main window and central widget */
        QMainWindow, QWidget {{
            background-color: {colors['window_background']};
        }}
        
        /* Central widget and all pages */
        QWidget#central_widget, QStackedWidget, QTabWidget::pane {{
            background-color: {colors['window_background']};
        }}
        
        /* Menu bar - FULL styling */
        QMenuBar {{
            background-color: {colors.get('menu_background', colors.get('toolbar_background', colors['window_background']))};
            color: {colors['text_color']};
            border-bottom: 1px solid {colors['border_color']};
            font-size: 14px;
            font-weight: 500;
        }}
        
        QMenuBar::item {{
            background-color: transparent;
            padding: 6px 12px;
            border-radius: 4px;
            margin: 2px;
        }}
        
        QMenuBar::item:selected {{
            background-color: {colors.get('menu_hover', colors['hover'])};
            color: {colors['text_color']};
        }}
        
        QMenuBar::item:pressed {{
            background-color: {colors.get('button_pressed_background', colors['button_hover_background'])};
        }}
        
        /* Dropdown menus */
        QMenu {{
            background-color: {colors.get('menu_background', colors.get('card_background', colors['window_background']))};
            color: {colors['text_color']};
            border: 1px solid {colors['border_color']};
            padding: 4px;
        }}
        
        QMenu::item {{
            padding: 6px 20px 6px 20px;
            border-radius: 3px;
            margin: 1px;
        }}
        
        QMenu::item:selected {{
            background-color: {colors.get('menu_hover', colors['hover'])};
            color: {colors['text_color']};
        }}
        
        QMenu::separator {{
            height: 1px;
            background-color: {colors['border_color']};
            margin: 4px 8px;
        }}
        
        /* Toolbar - ensure it inherits properly */
        QToolBar {{
            background-color: {colors['toolbar_background']};
            border: none;
            border-bottom: 1px solid {colors['border_color']};
            spacing: 8px;
            padding: 4px 8px;
        }}
        
        QToolBar::separator {{
            width: 1px;
            background-color: {colors['border_color']};
            margin: 4px 8px;
        }}
        
        /* Scroll areas and their viewports (Fixes empty backgrounds) */
        QScrollArea, QAbstractScrollArea {{
            background-color: {colors['window_background']};
            border: none;
        }}
        
        QScrollArea > QWidget > QWidget, QAbstractScrollArea > QWidget > QWidget {{
            background-color: {colors['window_background']};
        }}
        
        QTableView::viewport, QTableWidget::viewport, QListView::viewport {{
            background-color: {colors['panel_background']};
        }}
        
        /* All push buttons (global) */
        QPushButton {{
            background-color: {colors['button_background']};
            color: {colors['button_text_color']};
            border: 1px solid {colors['border_color']};
            border-radius: 6px;
            padding: 6px 12px;
            font-size: 14px;
            font-weight: 500;
        }}
        
        QPushButton:hover {{
            background-color: {colors['button_hover_background']};
            border-color: {colors['hover_border_color']};
        }}
        
        QPushButton:pressed {{
            background-color: {colors['button_pressed_background']};
        }}
        
        QPushButton:disabled {{
            background-color: {colors['border_color']};
            color: {colors['text_color']}80;
        }}
        
        /* Status bar */
        QStatusBar {{
            background-color: {colors['statusbar_background']};
            color: {colors['text_color']};
            border-top: 1px solid {colors['border_color']};
            font-size: 12px;
        }}
        """
        
        # Apply to entire application
        QApplication.instance().setStyleSheet(app_qss)
        
        # -------------------------------------------------------
        # 5. Apply widget-specific theme functions
        # -------------------------------------------------------
        self.apply_toolbar_theme()
        self.apply_menu_bar_theme()
        self.apply_sidebar_theme()
        self.apply_table_theme()
        self.apply_daily_recap_theme()
        self.apply_task_controls_theme()
        self.apply_master_list_theme()
        
        # Apply theme to other tabs
        if hasattr(self, "weekly_plan_tab"):
            self.weekly_plan_tab.apply_weekly_plan_theme()
        
        if hasattr(self, "dashboard_tab"):
            self.dashboard_tab.refresh_theme()
        
        # -------------------------------------------------------
        # 6. Refresh the calendar theme
        # -------------------------------------------------------
        if hasattr(self, 'calendar_page') and self.calendar_page is not None:
            try:
                if hasattr(self.calendar_page, 'refresh_calendar_colors'):
                    self.calendar_page.refresh_calendar_colors()
                if hasattr(self.calendar_page, 'build_calendar'):
                    self.calendar_page.build_calendar()
            except Exception as e:
                logging.error(f"Error refreshing calendar theme: {e}")
        
        # -------------------------------------------------------
        # 7. Force repaint
        # -------------------------------------------------------
        self.central_widget.update()
        self.repaint()

    
        
    def midnight_teal_palette(self):
        """Premium 2025-style dark palette with teal accent (theme-safe, readable)."""
        palette = QPalette()

        # Core colors (hex shown for your reference)
        midnight     = QColor("#070B14")  # near-black navy
        deep_navy    = QColor("#0B1224")  # main surfaces
        slate        = QColor("#111C33")  # inputs / panels
        slate_alt    = QColor("#162447")  # alternating rows
        mist_white   = QColor("#F5F7FA")  # main text
        soft_muted   = QColor("#A9B4C7")  # disabled text
        teal         = QColor("#00C7B3")  # accent
        teal_soft    = QColor("#33D4C2")  # accent hover-ish (use in QSS)
        coral_badge  = QColor("#FF6B81")  # notification badge

        # Backgrounds / surfaces
        palette.setColor(QPalette.Window, midnight)
        palette.setColor(QPalette.Base, slate)                 # text entry backgrounds
        palette.setColor(QPalette.AlternateBase, slate_alt)    # alternating rows
        palette.setColor(QPalette.Button, deep_navy)

        # Text
        palette.setColor(QPalette.WindowText, mist_white)
        palette.setColor(QPalette.Text, mist_white)
        palette.setColor(QPalette.ButtonText, mist_white)
        palette.setColor(QPalette.PlaceholderText, QColor("#7E8AA3"))

        # Selection / highlight
        palette.setColor(QPalette.Highlight, teal)
        palette.setColor(QPalette.HighlightedText, QColor("#07111F"))

        # Links
        palette.setColor(QPalette.Link, teal_soft)
        palette.setColor(QPalette.LinkVisited, coral_badge)

        # Tooltips
        palette.setColor(QPalette.ToolTipBase, deep_navy)
        palette.setColor(QPalette.ToolTipText, mist_white)

        # Disabled states
        palette.setColor(QPalette.Disabled, QPalette.WindowText, soft_muted)
        palette.setColor(QPalette.Disabled, QPalette.Text, soft_muted)
        palette.setColor(QPalette.Disabled, QPalette.ButtonText, soft_muted)

        return palette


    def forest_palette(self):
        """Create a sleek, modern evergreen 'Forest' palette."""
        palette = QPalette()

        # Core Forest Colors (match theme dict)
        deep_evergreen   = QColor(5, 15, 10)     # #050F0A (window background)
        pine_black       = QColor(7, 24, 16)     # #071810 (panels/headers)
        card_evergreen   = QColor(15, 42, 29)    # #0F2A1D (cards)
        soft_mint_white  = QColor(234, 247, 239) # #EAF7EF (text)
        mint_accent      = QColor(105, 210, 163) # #69D2A3 (highlight)
        pine_hover       = QColor(29, 91, 66)    # #1D5B42 (button hover)

        # Backgrounds
        palette.setColor(QPalette.Window, deep_evergreen)      # main window
        palette.setColor(QPalette.Base, pine_black)            # input fields background
        palette.setColor(QPalette.AlternateBase, card_evergreen)

        # Text
        palette.setColor(QPalette.WindowText, soft_mint_white)
        palette.setColor(QPalette.Text, soft_mint_white)
        palette.setColor(QPalette.ButtonText, soft_mint_white)
        palette.setColor(QPalette.HighlightedText, pine_black)

        # Buttons
        palette.setColor(QPalette.Button, pine_black)

        # Selection / Highlight
        palette.setColor(QPalette.Highlight, mint_accent)

        # Links
        palette.setColor(QPalette.Link, mint_accent)
        palette.setColor(QPalette.LinkVisited, pine_hover)

        # Tooltips (clean + readable)
        palette.setColor(QPalette.ToolTipBase, soft_mint_white)
        palette.setColor(QPalette.ToolTipText, pine_black)

        # Active/Inactive highlight behavior
        palette.setColor(QPalette.Active, QPalette.Highlight, mint_accent)
        palette.setColor(QPalette.Inactive, QPalette.Highlight, pine_hover)

        return palette

    

    def galaxy_palette(self):
        """Modern cinematic Galaxy palette (dark, minimal, viral)."""
        palette = QPalette()

        # Core Galaxy Colors
        void_black      = QColor(4, 6, 12)        # #04060C
        deep_indigo     = QColor(12, 18, 38)       # #0C1226
        space_panel     = QColor(18, 26, 54)       # #121A36
        starlight_white = QColor(235, 240, 255)    # #EBF0FF
        nebula_cyan     = QColor(96, 200, 255)     # #60C8FF
        ultraviolet     = QColor(98, 84, 205)      # #6254CD

        # Backgrounds
        palette.setColor(QPalette.Window, void_black)
        palette.setColor(QPalette.Base, deep_indigo)
        palette.setColor(QPalette.AlternateBase, space_panel)

        # Text
        palette.setColor(QPalette.WindowText, starlight_white)
        palette.setColor(QPalette.Text, starlight_white)
        palette.setColor(QPalette.ButtonText, starlight_white)
        palette.setColor(QPalette.HighlightedText, void_black)

        # Buttons
        palette.setColor(QPalette.Button, deep_indigo)

        # Selection / Focus
        palette.setColor(QPalette.Highlight, nebula_cyan)

        # Links
        palette.setColor(QPalette.Link, nebula_cyan)
        palette.setColor(QPalette.LinkVisited, ultraviolet)

        # Tooltips
        palette.setColor(QPalette.ToolTipBase, starlight_white)
        palette.setColor(QPalette.ToolTipText, void_black)

        # Active / inactive polish
        palette.setColor(QPalette.Active, QPalette.Highlight, nebula_cyan)
        palette.setColor(QPalette.Inactive, QPalette.Highlight, ultraviolet)

        return palette

    
    
    def neo_professional_palette(self):
        """Create a sleek black-and-white professional palette with a mandala-like gradient."""
        palette = QPalette()

        # Define the colors
        black = QColor(0, 0, 0)  # Pure black
        white = QColor(255, 255, 255)  # Pure white
        gray = QColor(128, 128, 128)  # Neutral gray
        glass_white = QColor(255, 255, 255, 150)  # Semi-transparent white for glass effect

        # Set other palette colors
        palette.setColor(QPalette.WindowText, white)  # White text on the window
        palette.setColor(QPalette.Base, black)  # Black background for input widgets
        palette.setColor(QPalette.Text, white)  # White text for input widgets
        palette.setColor(QPalette.Button, gray)  # Gray button background
        palette.setColor(QPalette.ButtonText, white)  # Black button text
        palette.setColor(QPalette.Highlight, glass_white)  # Glassy white highlight color
        palette.setColor(QPalette.HighlightedText, black)  # Black text for highlighted items

        return palette
    
    def aurora_gradient_palette(self):
        """Create a sleek Aurora Gradient palette with cool and warm tones."""
        palette = QPalette()
        
        # Define the colors
        dark_gray = QColor(17, 24, 39)       # Dark background (#111827)
        muted_blue = QColor(30, 58, 138)     # Muted blue (#1E3A8A)
        soft_purple = QColor(99, 102, 241)   # Soft purple (#6366F1)
        bright_cyan = QColor(14, 165, 233)   # Bright cyan (#0EA5E9)
        light_gray = QColor(243, 244, 246)   # Light gray text (#F3F4F6)
        medium_gray = QColor(156, 163, 175)  # Medium gray for secondary text (#9CA3AF)
        warm_gray = QColor(75, 85, 99)       # Warm gray for borders (#4B5563)
        
        # Set palette colors
        palette.setColor(QPalette.Window, dark_gray)                  # Main window background
        palette.setColor(QPalette.WindowText, light_gray)             # Primary text color
        palette.setColor(QPalette.Base, dark_gray)                    # Input widget background
        palette.setColor(QPalette.Text, light_gray)                   # Input widget text
        palette.setColor(QPalette.Button, warm_gray)                  # Button background
        palette.setColor(QPalette.ButtonText, light_gray)             # Button text
        palette.setColor(QPalette.Highlight, bright_cyan)             # Highlight color
        palette.setColor(QPalette.HighlightedText, dark_gray)         # Highlighted text
        palette.setColor(QPalette.ToolTipBase, soft_purple)           # Tooltip background
        palette.setColor(QPalette.ToolTipText, light_gray)            # Tooltip text
        
        return palette
    
    
    def zenith_neutral_palette(self):
        """Create a sleek and modern Zenith Neutral palette."""
        palette = QPalette()
        
        # Define the colors
        soft_charcoal = QColor(44, 62, 80)       # Soft charcoal (#2C3E50)
        warm_gray = QColor(236, 240, 241)       # Warm gray (#ECF0F1)
        midnight_blue = QColor(52, 73, 94)      # Midnight blue (#34495E)
        teal = QColor(26, 188, 156)             # Teal (#1ABC9C)
        lavender = QColor(189, 195, 199)        # Lavender (#BDC3C7)
        
        # Set palette colors
        palette.setColor(QPalette.Window, soft_charcoal)          # Main window background
        palette.setColor(QPalette.WindowText, warm_gray)          # Primary text color
        palette.setColor(QPalette.Base, midnight_blue)            # Input widget background
        palette.setColor(QPalette.Text, warm_gray)                # Input widget text
        palette.setColor(QPalette.Button, soft_charcoal)          # Button background
        palette.setColor(QPalette.ButtonText, warm_gray)          # Button text
        palette.setColor(QPalette.Highlight, teal)                # Highlight color
        palette.setColor(QPalette.HighlightedText, soft_charcoal) # Highlighted text
        palette.setColor(QPalette.ToolTipBase, lavender)          # Tooltip background
        palette.setColor(QPalette.ToolTipText, soft_charcoal)     # Tooltip text
        
        return palette
    
    def rustic_ember_palette(self):
        """Modern Rustic Ember palette — warm, readable, premium red tones."""
        palette = QPalette()

        # Core Ember Colors
        ember_black     = QColor(22, 14, 14)     # #160E0E (near-black red)
        deep_oxide      = QColor(90, 28, 34)     # #5A1C22 (modern oxide red)
        ember_panel     = QColor(120, 36, 40)    # #782428 (raised surfaces)
        parchment_white = QColor(246, 238, 226)  # #F6EEE2 (warm readable text)
        ember_accent    = QColor(200, 76, 65)    # #C84C41 (past-due / accent)
        ember_hover     = QColor(224, 103, 92)   # #E0675C (hover glow)

        # Backgrounds
        palette.setColor(QPalette.Window, ember_black)
        palette.setColor(QPalette.Base, deep_oxide)
        palette.setColor(QPalette.AlternateBase, ember_panel)

        # Text
        palette.setColor(QPalette.WindowText, parchment_white)
        palette.setColor(QPalette.Text, parchment_white)
        palette.setColor(QPalette.ButtonText, parchment_white)
        palette.setColor(QPalette.HighlightedText, ember_black)

        # Buttons
        palette.setColor(QPalette.Button, deep_oxide)

        # Selection / Highlight
        palette.setColor(QPalette.Highlight, ember_accent)

        # Links
        palette.setColor(QPalette.Link, ember_hover)
        palette.setColor(QPalette.LinkVisited, ember_accent)

        # Tooltips
        palette.setColor(QPalette.ToolTipBase, parchment_white)
        palette.setColor(QPalette.ToolTipText, ember_black)

        # Active / Inactive
        palette.setColor(QPalette.Active, QPalette.Highlight, ember_accent)
        palette.setColor(QPalette.Inactive, QPalette.Highlight, ember_panel)

        return palette


    def ambiance_palette(self):
        """Create a modern neon-violet 'Ambiance' palette."""
        palette = QPalette()

        # Core Ambiance Colors
        deep_violet     = QColor(31, 0, 51)      # #1F0033  (dark royal violet)
        midnight_blue   = QColor(0, 31, 63)      # #001F3F  (deep navy)
        indigo          = QColor(49, 27, 146)    # #311B92
        neon_cyan       = QColor(0, 229, 255)    # #00E5FF
        sky_cyan        = QColor(79, 195, 247)   # #4FC3F7
        soft_cyan_white = QColor(232, 249, 255)  # #E8F9FF
        alt_violet      = QColor(42, 22, 92)     # #2A165C
        pressed_navy    = QColor(13, 71, 161)    # #0D47A1

        # Backgrounds
        palette.setColor(QPalette.Window, deep_violet)       # main window background
        palette.setColor(QPalette.Base, midnight_blue)       # text inputs background
        palette.setColor(QPalette.AlternateBase, alt_violet) # alternating table rows

        # Text
        palette.setColor(QPalette.WindowText, soft_cyan_white)
        palette.setColor(QPalette.Text, soft_cyan_white)
        palette.setColor(QPalette.ButtonText, soft_cyan_white)
        palette.setColor(QPalette.HighlightedText, deep_violet)

        # Buttons
        palette.setColor(QPalette.Button, indigo)

        # Highlights
        palette.setColor(QPalette.Highlight, neon_cyan)

        # Links (folder link, open external links)
        palette.setColor(QPalette.Link, sky_cyan)
        palette.setColor(QPalette.LinkVisited, neon_cyan)

        # Tooltips
        palette.setColor(QPalette.ToolTipBase, sky_cyan)
        palette.setColor(QPalette.ToolTipText, deep_violet)

        # Focus / Active Elements
        palette.setColor(QPalette.Active, QPalette.Button, indigo)
        palette.setColor(QPalette.Active, QPalette.Highlight, neon_cyan)
        palette.setColor(QPalette.Inactive, QPalette.Highlight, sky_cyan)

        return palette

    def aurora_borealis_palette(self):
        """Create a professional yet fun Aurora Borealis inspired palette."""
        palette = QPalette()

        # Core Aurora Colors - Professional base with playful accents
        deep_navy        = QColor(10, 25, 47)       # #0A192F  (professional dark navy)
        slate_blue       = QColor(23, 42, 70)       # #17264A  (elegant slate)
        mist_white       = QColor(248, 250, 252)    # #F8FAFC  (clean crisp white)
        aurora_teal      = QColor(0, 199, 179)      # #00C7B3  (vibrant teal)
        electric_blue    = QColor(0, 150, 255)      # #0096FF  (bright electric blue)
        lavender_mist    = QColor(179, 157, 219)    # #B39DDB  (soft playful lavender)
        coral_pink       = QColor(255, 107, 129)    # #FF6B81  (energetic coral)
        sun_yellow       = QColor(255, 193, 7)      # #FFC107  (warm sunshine)
        success_green    = QColor(76, 175, 80)      # #4CAF50  (positive green)
        
        # Backgrounds - Professional foundation
        palette.setColor(QPalette.Window, deep_navy)           # main window background
        palette.setColor(QPalette.Base, slate_blue)           # text inputs background
        palette.setColor(QPalette.AlternateBase, QColor(30, 55, 90))  # alternating rows

        # Text - Maximum readability
        palette.setColor(QPalette.WindowText, mist_white)
        palette.setColor(QPalette.Text, mist_white)
        palette.setColor(QPalette.ButtonText, mist_white)
        palette.setColor(QPalette.HighlightedText, deep_navy)  # contrasts with highlight

        # Buttons & Interactive Elements
        palette.setColor(QPalette.Button, slate_blue)
        palette.setColor(QPalette.Button, QPalette.Hover, aurora_teal)
        palette.setColor(QPalette.Button, QPalette.Pressed, electric_blue)

        # Highlights & Selections
        palette.setColor(QPalette.Highlight, aurora_teal)
        palette.setColor(QPalette.Highlight, QPalette.Hover, electric_blue)

        # Links
        palette.setColor(QPalette.Link, lavender_mist)
        palette.setColor(QPalette.LinkVisited, coral_pink)

        # Tooltips
        palette.setColor(QPalette.ToolTipBase, electric_blue)
        palette.setColor(QPalette.ToolTipText, mist_white)

        # Disabled States (maintains elegance)
        palette.setColor(QPalette.WindowText, QPalette.Disabled, QColor(150, 165, 185))
        palette.setColor(QPalette.Text, QPalette.Disabled, QColor(150, 165, 185))
        palette.setColor(QPalette.ButtonText, QPalette.Disabled, QColor(150, 165, 185))

        return palette

    def crimson_royal_palette(self):
        """Create a bold, powerful crimson and royal red palette."""
        palette = QPalette()

        # Core Crimson Colors - Bold and powerful
        deep_burgundy    = QColor(28, 12, 23)       # #1C0C17  (rich dark burgundy)
        wine_red         = QColor(59, 22, 44)       # #3B162C  (deep wine)
        crimson_primary  = QColor(220, 53, 69)      # #DC3545  (vibrant crimson)
        ruby_red         = QColor(187, 33, 36)      # #BB2124  (rich ruby)
        gold_accent      = QColor(212, 175, 55)     # #D4AF37  (warm gold accent)
        cream_white      = QColor(255, 248, 240)    # #FFF8F0  (warm cream)
        rose_gold        = QColor(183, 110, 121)    # #B66E79  (soft rose gold)
        electric_pink    = QColor(255, 64, 129)     # #FF4081  (energetic pink)
        
        # Backgrounds - Rich and dramatic
        palette.setColor(QPalette.Window, deep_burgundy)
        palette.setColor(QPalette.Base, wine_red)
        palette.setColor(QPalette.AlternateBase, QColor(70, 25, 52))

        # Text - High contrast on dark backgrounds
        palette.setColor(QPalette.WindowText, cream_white)
        palette.setColor(QPalette.Text, cream_white)
        palette.setColor(QPalette.ButtonText, cream_white)
        palette.setColor(QPalette.HighlightedText, deep_burgundy)

        # Buttons & Interactive Elements
        palette.setColor(QPalette.Button, wine_red)
        palette.setColor(QPalette.Button, QPalette.Hover, crimson_primary)
        palette.setColor(QPalette.Button, QPalette.Pressed, ruby_red)

        # Highlights & Selections
        palette.setColor(QPalette.Highlight, gold_accent)
        palette.setColor(QPalette.Highlight, QPalette.Hover, crimson_primary)

        # Links
        palette.setColor(QPalette.Link, rose_gold)
        palette.setColor(QPalette.LinkVisited, electric_pink)

        # Tooltips
        palette.setColor(QPalette.ToolTipBase, crimson_primary)
        palette.setColor(QPalette.ToolTipText, cream_white)

        return palette

    def soft_slate_palette(self):
        """
        Clean, modern light palette designed for readability
        and Microsoft Store screenshots.
        """
        palette = QPalette()

        # Core surfaces
        window_bg     = QColor("#F6F8FB")  # soft off-white (not pure white)
        panel_bg      = QColor("#FFFFFF")
        input_bg      = QColor("#FFFFFF")
        alt_row_bg    = QColor("#EEF2F7")

        # Text
        primary_text  = QColor("#1F2937")  # dark slate
        muted_text    = QColor("#6B7280")  # secondary text

        # Accent (calm, modern blue-teal)
        accent        = QColor("#3B82F6")  # soft modern blue
        accent_soft   = QColor("#DBEAFE")  # very light blue

        # Borders
        border        = QColor("#D1D5DB")

        # Feedback
        success       = QColor("#16A34A")
        error         = QColor("#DC2626")

        # Window & panels
        palette.setColor(QPalette.Window, window_bg)
        palette.setColor(QPalette.Base, input_bg)
        palette.setColor(QPalette.AlternateBase, alt_row_bg)
        palette.setColor(QPalette.Button, panel_bg)

        # Text
        palette.setColor(QPalette.WindowText, primary_text)
        palette.setColor(QPalette.Text, primary_text)
        palette.setColor(QPalette.ButtonText, primary_text)
        palette.setColor(QPalette.PlaceholderText, muted_text)

        # Selection / highlight
        palette.setColor(QPalette.Highlight, accent)
        palette.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))

        # Links
        palette.setColor(QPalette.Link, accent)
        palette.setColor(QPalette.LinkVisited, QColor("#6366F1"))

        # Tooltips
        palette.setColor(QPalette.ToolTipBase, panel_bg)
        palette.setColor(QPalette.ToolTipText, primary_text)

        # Disabled
        palette.setColor(QPalette.Disabled, QPalette.Text, muted_text)
        palette.setColor(QPalette.Disabled, QPalette.WindowText, muted_text)
        palette.setColor(QPalette.Disabled, QPalette.ButtonText, muted_text)

        return palette


    def sunset_dune_palette(self):
        """A warm, earthy professional palette with dark clay backgrounds + bright sand accents."""
        palette = QPalette()

        # ---- Core Colors ----
        deep_clay      = QColor(46, 37, 33)     # #2E2521  — Dark clay (main background)
        desert_umber   = QColor(64, 51, 45)     # #40332D  — Slightly lighter clay
        dune_sand      = QColor(214, 191, 164)  # #D6BFA4  — Warm muted sand
        ember_orange   = QColor(255, 140, 60)   # #FF8C3C  — Vibrant orange accent
        sunset_gold    = QColor(255, 181, 79)   # #FFB54F  — Soft golden accent
        pale_sand      = QColor(233, 219, 201)  # #E9DBC9  — For selected text
        charcoal_text  = QColor(248, 248, 248)  # #F8F8F8  — White-ish readable text

        # ---- Backgrounds ----
        palette.setColor(QPalette.Window, deep_clay)      # Main background
        palette.setColor(QPalette.Base, desert_umber)     # Fields / list backgrounds
        palette.setColor(QPalette.AlternateBase, QColor(75, 60, 53))  # Rows

        # ---- Text ----
        palette.setColor(QPalette.WindowText, charcoal_text)
        palette.setColor(QPalette.Text, charcoal_text)
        palette.setColor(QPalette.ButtonText, charcoal_text)
        palette.setColor(QPalette.HighlightedText, deep_clay)

        # ---- Buttons ----
        palette.setColor(QPalette.Button, desert_umber)
        palette.setColor(QPalette.Button, QPalette.Hover, sunset_gold)
        palette.setColor(QPalette.Button, QPalette.Pressed, ember_orange)

        # ---- Selection ----
        palette.setColor(QPalette.Highlight, ember_orange)

        # ---- Links ----
        palette.setColor(QPalette.Link, sunset_gold)
        palette.setColor(QPalette.LinkVisited, dune_sand)

        # ---- Tooltips ----
        palette.setColor(QPalette.ToolTipBase, desert_umber)
        palette.setColor(QPalette.ToolTipText, charcoal_text)

        # ---- Disabled ----
        disabled = QColor(145, 130, 120)
        palette.setColor(QPalette.WindowText, QPalette.Disabled, disabled)
        palette.setColor(QPalette.Text, QPalette.Disabled, disabled)
        palette.setColor(QPalette.ButtonText, QPalette.Disabled, disabled)

        return palette

    def midnight_clay_palette(self):
        """A premium dark clay palette optimized for Microsoft Store visuals."""
        palette = QPalette()

        # Core Colors (Elegant + Neutral)
        midnight_charcoal = QColor(24, 24, 32)     # Deep charcoal clay
        graphite_gray     = QColor(38, 38, 50)     # Soft dark gray
        clay_blue         = QColor(56, 68, 88)     # Modern clay-blue panel
        accent_teal       = QColor(0, 188, 170)    # Clean teal accent
        accent_soft_teal  = QColor(77, 182, 172)   # Softer teal for hover
        soft_white        = QColor(245, 247, 250)  # Clean off-white text
        faded_white       = QColor(210, 215, 220)  # Muted text
        border_teal       = QColor(0, 150, 136)    # Thin elegant borders

        # Backgrounds
        palette.setColor(QPalette.Window, midnight_charcoal)
        palette.setColor(QPalette.Base, graphite_gray)
        palette.setColor(QPalette.AlternateBase, clay_blue)

        # Text
        palette.setColor(QPalette.WindowText, soft_white)
        palette.setColor(QPalette.Text, soft_white)
        palette.setColor(QPalette.ButtonText, soft_white)
        palette.setColor(QPalette.HighlightedText, midnight_charcoal)

        # Buttons
        palette.setColor(QPalette.Button, clay_blue)

        # Highlights (this is your teal accent)
        palette.setColor(QPalette.Highlight, accent_teal)

        # Borders / Links
        palette.setColor(QPalette.Link, accent_soft_teal)
        palette.setColor(QPalette.LinkVisited, accent_teal)

        # Tooltips
        palette.setColor(QPalette.ToolTipBase, accent_soft_teal)
        palette.setColor(QPalette.ToolTipText, midnight_charcoal)

        # Focus / Active Elements
        palette.setColor(QPalette.Active, QPalette.Button, clay_blue)
        palette.setColor(QPalette.Active, QPalette.Highlight, accent_teal)
        palette.setColor(QPalette.Inactive, QPalette.Highlight, accent_soft_teal)

        return palette


    def load_theme(self):
        try:
            result = execute_query("SELECT preference_value FROM user_preferences WHERE user_id=? AND preference_name=?", 
                                (self.user_id, "theme"))
            if result:
                theme = result[0][0]
                self.set_theme(theme)
            else:
                self.set_theme("Ambiance")
        except sqlite3.Error as e:
            logging.error(f"Error loading theme preference: {e}")

    def update_navbar_theme(self):
        theme_colors = self.get_theme_colors()

        self.sidebar.setStyleSheet(f"""
            QFrame {{
                background: {theme_colors['card_background']};
                border-right: 1px solid {theme_colors['border_color']};
            }}
            QPushButton {{
                background-color: {theme_colors['button_background']};
                color: {theme_colors['button_text_color']};
                border-radius: 5px;
                padding: 10px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {theme_colors['button_hover_background']};
            }}
            QPushButton:pressed {{
                background-color: {theme_colors['button_pressed_background']};
            }}
            QPushButton:checked {{
                background-color: {theme_colors['button_hover_background']};
            }}
        """)

    def get_week_range(self):
        today = QDate.currentDate()
        start_of_week = today.addDays(-today.dayOfWeek() + 1)
        end_of_week = start_of_week.addDays(6)
        return start_of_week.toString("yyyy-MM-dd"), end_of_week.toString("yyyy-MM-dd")

    def load_tasks(self):
        """
        Weekly loader.
        Applies Python sorting hierarchy:
        Priority → Active/Completed → Past Due → Due Date → Name
        """
        try:
            start_of_week = self.current_week_start
            end_of_week = start_of_week.addDays(6)
            self.update_week_range_label()

            # Get raw data WITHOUT SQL ordering
            tasks = execute_query("""
                SELECT 
                    task_id, task_name, frequency, tech_poc, ppm_poc,
                    start_work_date, due_date, status, comments,
                    completed_date, steps, priority
                FROM tasks
                WHERE user_id = ?
                AND (
                        -- Tasks that belong to this week
                        (start_work_date <= ? AND due_date >= ?)

                        -- PLUS: Past-due tasks ALWAYS show
                        OR (due_date < DATE('now') AND status != 'Completed')
                    )

                -- NO ORDER BY - we'll handle sorting in Python
            """, (
                self.user_id,
                end_of_week.toString("yyyy-MM-dd"),
                start_of_week.toString("yyyy-MM-dd"),
            ))

            # 🚫 Disable sorting before populating
            self.task_table.setSortingEnabled(False)
            self.task_table.setRowCount(0)

            today = QDate.currentDate()

            theme = self.get_theme_colors()
            normal_text = theme.get("text_color", "#FFFFFF")


            # -------------------------------
            # 1. Build custom sort key (same logic as populate_task_table)
            # -------------------------------
            def sort_key(t):
                (
                    task_id, task_name, frequency, tech_poc, ppm_poc,
                    start_work_date, due_date, status, comments,
                    completed_date, steps, priority
                ) = t

                due_qdate = QDate.fromString(due_date, "yyyy-MM-dd")
                status_lower = (status or "").lower()
                is_completed_flag = (status_lower == "completed")
                is_priority = (priority == 1)
                is_past_due = (not is_completed_flag) and due_qdate.isValid() and due_qdate < today

                # Sorting hierarchy:
                # 0 → priority block, 1 → normal
                priority_block = 0 if is_priority else 1
                # 0 → active, 1 → completed (active always above completed)
                complete_block = 0 if not is_completed_flag else 1
                # 0 → past due, 1 → not past due
                past_due_block = 0 if is_past_due else 1

                return (
                    priority_block,
                    complete_block,
                    past_due_block,
                    due_qdate if due_qdate.isValid() else QDate(9999, 12, 31),
                    (task_name or "").lower(),
                )

            # Apply Python sorting
            sorted_tasks = sorted(tasks, key=sort_key)

            # -------------------------------
            # 2. Populate table with sorted data
            # -------------------------------
            for row_idx, task in enumerate(sorted_tasks):
                (task_id, task_name, frequency, tech_poc, ppm_poc,
                start_work_date, due_date, status, comments,
                completed_date, steps, priority) = task

                due_qdate = QDate.fromString(due_date, "yyyy-MM-dd")
                is_completed_flag = (status == "Completed")
                is_past_due = (not is_completed_flag) and due_qdate.isValid() and today > due_qdate

                self.task_table.insertRow(row_idx)

                # ID (hidden)
                id_item = QTableWidgetItem(str(task_id))
                id_item.setFlags(id_item.flags() & ~Qt.ItemIsEditable)
                self.task_table.setItem(row_idx, 0, id_item)

                # NAME
                name_item = QTableWidgetItem(task_name)
                name_item.setFont(QFont("Segoe UI", 18, QFont.Bold))

                if priority == 1:
                    name_item.setForeground(QColor("#FFA500"))  # priority
                elif status == "Completed":
                    name_item.setForeground(QColor("#808080"))  # completed
                elif is_past_due:
                    name_item.setForeground(QColor("#FF0000"))  # past due
                else:
                    name_item.setForeground(QColor("#FFFFFF"))

                self.task_table.setItem(row_idx, 1, name_item)

                # DUE DATE
                due_item = QTableWidgetItem(due_date)
                tomorrow = today.addDays(1)

                if status == "Completed":
                    due_item.setForeground(QColor("#808080"))
                elif due_qdate <= tomorrow:
                    due_item.setForeground(QColor("#FF0000"))  # today/tomorrow
                elif due_qdate.dayOfWeek() in (6, 7):
                    due_item.setToolTip("Due on a weekend")
                    due_item.setForeground(QColor("#FFFF00"))  # weekend
                else:
                    due_item.setForeground(QColor("#FFFFFF"))

                self.task_table.setItem(row_idx, 2, due_item)

                # COMMENTS (clean preview)
                preview = "No comments"
                try:
                    if comments:
                        comments_json = json.loads(comments) if comments else []
                        if comments_json:
                            txt = QTextDocument()
                            txt.setHtml(comments_json[0].get("text", ""))
                            preview = txt.toPlainText()
                            preview = preview[:30] + "..." if len(preview) > 30 else preview
                except:
                    preview = "Invalid comments"

                comments_item = QTableWidgetItem(preview)
                comments_item.setForeground(QColor("#808080" if status == "Completed" else "#FFFFFF"))
                self.task_table.setItem(row_idx, 3, comments_item)

                # POC fields
                self.task_table.setItem(row_idx, 4, QTableWidgetItem(tech_poc))
                self.task_table.setItem(row_idx, 5, QTableWidgetItem(ppm_poc))

                # STEPS preview
                try:
                    steps_json = json.loads(steps) if steps else []
                    if steps_json:
                        formatted_steps = f"{len(steps_json)} steps (e.g., {steps_json[0].get('name','')[:20]}...)"
                    else:
                        formatted_steps = "No steps"
                except:
                    formatted_steps = "Invalid JSON"

                steps_item = QTableWidgetItem(formatted_steps)
                steps_item.setForeground(QColor("#808080" if status == "Completed" else "#FFFFFF"))
                self.task_table.setItem(row_idx, 6, steps_item)

                # STATUS
                status_item = QTableWidgetItem(status)
                if is_completed_flag:
                    status_item.setForeground(QColor("#32CD32"))  # green
                elif status == "In Progress":
                    status_item.setForeground(QColor("#FFD700"))  # yellow
                else:
                    status_item.setForeground(QColor("#FF6347"))  # tomato
                self.task_table.setItem(row_idx, 7, status_item)

                # FREQUENCY
                self.task_table.setItem(row_idx, 8, QTableWidgetItem(frequency))

                # START WORK DATE
                self.task_table.setItem(row_idx, 9, QTableWidgetItem(start_work_date))

                # COMPLETED DATE
                self.task_table.setItem(row_idx, 10, QTableWidgetItem(completed_date or "N/A"))

                # HIDDEN PRIORITY COLUMN
                pri_item = QTableWidgetItem(str(priority))
                pri_item.setFlags(pri_item.flags() & ~Qt.ItemIsEditable)
                self.task_table.setItem(row_idx, 11, pri_item)
                self.task_table.setColumnHidden(11, True)

            # Your existing load_tasks code...
            
            # After tasks are loaded into task_table, populate the pomodoro dropdown
            if hasattr(self, 'refresh_pomodoro_task_dropdown'):
                self.refresh_pomodoro_task_dropdown()

            # Final table setup
            self.add_separator_row()
            self.task_table.resizeColumnsToContents()
            self.apply_table_theme()

            # 🚨 DO NOT re-enable sorting here - let it stay disabled
            # Sorting will be enabled once during table setup

            self.loaded_tasks = sorted_tasks  # Store the sorted tasks

        except Exception as e:
            print(f"Error loading tasks: {e}")

    def extract_plain_text(self, html: str) -> str:
        """Convert stored HTML (from the rich-text editor) into plain text."""
        if not html:
            return ""
        doc = QTextDocument()
        doc.setHtml(html)
        return doc.toPlainText().strip()




    def populate_task_table(self, tasks, is_completed=False):
        """
        Fills the QTableWidget with tasks.

        Handles:
        - Logical hierarchical sorting:
            1) Priority tasks
            2) Active (not completed)
            3) Completed
            4) Past-due above normal
            5) Due date
            6) Name
        - Clean comment preview (strip HTML, show first comment snippet)
        - Colors for priority, past-due, completed, etc.
        """

        today = QDate.currentDate()

        # Turn OFF Qt's auto-sorting so it doesn't fight our custom order
        self.task_table.setSortingEnabled(False)
        self.task_table.setRowCount(0)

        # -------------------------------
        # 1. Build a custom sort key
        # -------------------------------
        def sort_key(t):
            (
                task_id, task_name, frequency, tech_poc, ppm_poc,
                start_work_date, due_date, status, comments,
                completed_date, steps, priority
            ) = t

            due_qdate = QDate.fromString(due_date, "yyyy-MM-dd")
            status_lower = (status or "").lower()
            is_completed_flag = (status_lower == "completed")
            is_priority = (priority == 1)
            is_past_due = (not is_completed_flag) and due_qdate.isValid() and due_qdate < today

            # 0 → priority block, 1 → normal
            priority_block = 0 if is_priority else 1
            # 0 → active, 1 → completed (active always above completed)
            complete_block = 0 if not is_completed_flag else 1
            # 0 → past due, 1 → not past due
            past_due_block = 0 if is_past_due else 1

            return (
                priority_block,
                complete_block,
                past_due_block,
                due_qdate if due_qdate.isValid() else QDate(9999, 12, 31),
                (task_name or "").lower(),
            )

        sorted_tasks = sorted(tasks, key=sort_key)

        # -------------------------------
        # 2. Paint the rows
        # -------------------------------
        for row_idx, t in enumerate(sorted_tasks):
            (
                task_id, task_name, frequency, tech_poc, ppm_poc,
                start_work_date, due_date, status, comments,
                completed_date, steps, priority
            ) = t

            due_qdate = QDate.fromString(due_date, "yyyy-MM-dd")
            is_completed_flag = (status == "Completed")
            is_past_due = (not is_completed_flag) and due_qdate.isValid() and today > due_qdate

            self.task_table.insertRow(row_idx)

            # 0: Task ID (hidden)
            tid_item = QTableWidgetItem(str(task_id))
            tid_item.setFlags(tid_item.flags() & ~Qt.ItemIsEditable)
            self.task_table.setItem(row_idx, 0, tid_item)

            # 1: Task Name
            name_item = QTableWidgetItem(task_name)
            name_item.setFont(QFont("Segoe UI", 18, QFont.Bold))
            if priority == 1:
                name_item.setForeground(QColor("#FFA500"))  # priority
            elif is_completed_flag:
                name_item.setForeground(QColor("#808080"))  # completed
            elif is_past_due:
                name_item.setForeground(QColor("#FF0000"))  # past due
            else:
                name_item.setForeground(QColor("#FFFFFF"))
            self.task_table.setItem(row_idx, 1, name_item)

            # 2: Due Date
            due_item = QTableWidgetItem(due_date)
            if is_completed_flag:
                due_item.setForeground(QColor("#808080"))
            else:
                if due_qdate.isValid() and due_qdate <= today.addDays(1):
                    due_item.setForeground(QColor("#FF0000"))  # today / tomorrow
                elif due_qdate.isValid() and due_qdate.dayOfWeek() in (6, 7):
                    due_item.setToolTip("Due on a weekend")
                    due_item.setForeground(QColor("#FFFF00"))
                else:
                    due_item.setForeground(QColor("#FFFFFF"))
            self.task_table.setItem(row_idx, 2, due_item)

            # 3: Comments preview (JSON + HTML → plain text)
            preview = "No comments"
            try:
                if comments:
                    comments_json = json.loads(comments)
                    if isinstance(comments_json, list) and comments_json:
                        raw_html = comments_json[0].get("text", "")
                        plain = self.extract_plain_text(raw_html)
                        if plain:
                            preview = (plain[:60] + "…") if len(plain) > 60 else plain
            except Exception:
                preview = "Invalid comments"

            comments_item = QTableWidgetItem(preview)
            comments_item.setForeground(QColor("#808080" if is_completed_flag else "#FFFFFF"))
            comments_item.setToolTip("Double-click row to open full details")
            self.task_table.setItem(row_idx, 3, comments_item)

            # 4: Tech POC
            tech_item = QTableWidgetItem(tech_poc)
            tech_item.setForeground(QColor("#808080" if is_completed_flag else "#FFFFFF"))
            self.task_table.setItem(row_idx, 4, tech_item)

            # 5: PPM POC
            ppm_item = QTableWidgetItem(ppm_poc)
            ppm_item.setForeground(QColor("#808080" if is_completed_flag else "#FFFFFF"))
            self.task_table.setItem(row_idx, 5, ppm_item)

            # 6: Steps preview
            try:
                steps_json = json.loads(steps) if steps else []
                if steps_json:
                    formatted_steps = f"{len(steps_json)} steps (e.g., {steps_json[0].get('name','')[:20]}…)"
                else:
                    formatted_steps = "No steps"
            except Exception:
                formatted_steps = "Invalid steps"

            steps_item = QTableWidgetItem(formatted_steps)
            steps_item.setForeground(QColor("#808080" if is_completed_flag else "#FFFFFF"))
            steps_item.setToolTip("Double-click row to open all steps")
            self.task_table.setItem(row_idx, 6, steps_item)

            # 7: Status
            status_item = QTableWidgetItem(status)
            if is_completed_flag:
                status_item.setForeground(QColor("#32CD32"))  # green
            elif status == "In Progress":
                status_item.setForeground(QColor("#FFD700"))  # yellow
            else:
                status_item.setForeground(QColor("#FF6347"))  # tomato
            self.task_table.setItem(row_idx, 7, status_item)

            # 8: Frequency
            freq_item = QTableWidgetItem(frequency)
            freq_item.setForeground(QColor("#808080" if is_completed_flag else "#FFFFFF"))
            self.task_table.setItem(row_idx, 8, freq_item)

            # 9: Start Work Date
            sw_item = QTableWidgetItem(start_work_date)
            sw_item.setForeground(QColor("#808080" if is_completed_flag else "#FFFFFF"))
            self.task_table.setItem(row_idx, 9, sw_item)

            # 10: Completed Date
            cd_item = QTableWidgetItem(completed_date if completed_date else "N/A")
            cd_item.setForeground(QColor("#32CD32"))
            self.task_table.setItem(row_idx, 10, cd_item)

            # 11: Priority (hidden helper)
            pri_item = QTableWidgetItem(str(priority))
            pri_item.setFlags(pri_item.flags() & ~Qt.ItemIsEditable)
            self.task_table.setItem(row_idx, 11, pri_item)
            self.task_table.setColumnHidden(11, True)

        # Optional: keep your separator row / theme
        self.add_separator_row()
        self.task_table.resizeColumnsToContents()
        self.apply_table_theme()

        # Leave sorting OFF so our custom order stays stable
        self.task_table.setSortingEnabled(True)



    def add_separator_row(self):
        """Add a separator row with a button to show all tasks."""
        row = self.task_table.rowCount()
        self.task_table.insertRow(row)

        # Add a button to show all tasks
        show_all_button = QPushButton("Show All Tasks")
        show_all_button.setStyleSheet("""
            QPushButton {
                background-color: #89B4FA;  /* Futuristic blue */
                color: #1E1E2E;             /* Dark text */
                border-radius: 8px;
                padding: 10px 20px;
                font-size: 14px;
                font-weight: bold;
                border: none;
            }
            QPushButton:hover {
                background-color: #74C7EC;  /* Lighter blue on hover */
            }
            QPushButton:pressed {
                background-color: #94E2D5;  /* Even lighter blue on press */
            }
        """)
        show_all_button.clicked.connect(self.show_all_tasks)
        self.task_table.setCellWidget(row, 0, show_all_button)
        self.task_table.setSpan(row, 0, 1, self.task_table.columnCount())  # Span across all columns

    def show_all_tasks(self):
        """Switch to the integrated calendar page instead of a popup."""
        try:
            # 🚨 REMOVE THIS - you're creating a NEW calendar widget
            # cal = ModernCalendarWidget(self.user_id, self)
            # cal.refresh_calendar_colors()
            # cal.show()  # ← THIS CREATES A SEPARATE WINDOW!
            
            # ✅ USE THE EXISTING calendar_page that's already in your stacked widget
            if hasattr(self.calendar_page, "refresh_calendar"):
                self.calendar_page.refresh_calendar()
            
            # ✅ Refresh the calendar colors to apply current theme
            if hasattr(self.calendar_page, "refresh_calendar_colors"):
                self.calendar_page.refresh_calendar_colors()
            
            # ✅ Load tasks and build calendar
            if hasattr(self.calendar_page, "load_tasks"):
                self.calendar_page.load_tasks()
            if hasattr(self.calendar_page, "build_calendar"):
                self.calendar_page.build_calendar()

            # ✅ Switch main UI to calendar view (use existing instance)
            self.stacked_widget.setCurrentIndex(self.calendar_index)

            # ✅ Update sidebar button highlight if needed
            self.tasks_button.setChecked(False)
            self.weekly_plan_button.setChecked(False)
            
            # ✅ Optional: Add a calendar button to your sidebar if you want
            # self.calendar_button.setChecked(True)
            
        except Exception as e:
            logging.error(f"Error switching to calendar view: {e}")
            show_popup(f"Error opening calendar: {e}")

    def apply_table_theme(self):
        """
        User-friendly table theme with:
        - Larger, readable fonts (task names stand out)
        - Clear row separation with visible borders
        - Comfortable spacing for easy reading
        - High contrast for accessibility
        - Maintains original column width behavior
        """
        c = self.get_theme_colors()

        # ✅ Light theme override: force readable dark text
        if getattr(self, "current_theme", "") == "Soft Slate":
            c = dict(c)  # safe copy
            c["text_color"] = "#1F2937"
            c["header_text_color"] = "#1F2937"
            c["selected_text_color"] = "#FFFFFF"


        table_bg    = c.get("card_background", "#1F232A")
        text        = c.get("text_color", "#EAEAEA")
        border      = c.get("border_color", "#3A3F4B")
        header_bg   = c.get("header_background", "#1B1E24")
        header_text = c.get("header_text_color", text)

        selected_bg = c.get("selected_background", c.get("accent", "#5E81AC"))
        selected_tx = c.get("selected_text_color", "#FFFFFF")

        alt_row     = c.get("alternate_background", "#242A33")
        hover_bg    = c.get("row_hover_background", c.get("button_hover_background", alt_row))
        
        # Stronger border for better separation
        row_border = c.get("border_color", "#4A4F5B")

        # Set taller rows for better readability
        self.task_table.verticalHeader().setDefaultSectionSize(56)  # Increased from ~24-32
        self.task_table.verticalHeader().setVisible(False)
        
        # Keep grid visible but subtle for structure
        self.task_table.setShowGrid(True)
        self.task_table.setGridStyle(Qt.SolidLine)
        
        # ========== REMOVED THE COLUMN RESIZE SETTINGS ==========
        # DELETE THIS LINE: self.task_table.horizontalHeader().setStretchLastSection(True)
        # ========== KEEP ORIGINAL COLUMN BEHAVIOR ==========
        
        # Modern row-based interaction
        self.task_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.task_table.setSelectionMode(QTableWidget.SingleSelection)
        self.task_table.setAlternatingRowColors(True)  # Changed back to True

        self.task_table.setStyleSheet(f"""
            /* ===== MAIN TABLE ===== */
            QTableWidget {{
                background-color: {table_bg};
                color: {text};
                border: 3px solid {border};
                border-radius: 12px;
                font-size: 16px;  /* Base font size increased */
                outline: none;
                gridline-color: {row_border};
                padding: 2px;
                alternate-background-color: {alt_row};  /* Use built-in alternating colors */
            }}

            /* ===== TABLE CELLS ===== */
            QTableWidget::item {{
                border: none;
                padding: 14px 16px;  /* Increased padding for comfort */
                border-bottom: 2px solid {row_border};  /* Thicker separation */
                font-size: 16px;
            }}

            /* No border on last row */
            QTableWidget::item:last {{
                border-bottom: none;
            }}

            /* ===== HOVER EFFECT ===== */
            QTableWidget::item:hover {{
                background-color: {hover_bg};
            }}

            /* ===== SELECTION ===== */
            QTableWidget::item:selected {{
                background-color: {selected_bg} !important;
                color: {selected_tx} !important;
                font-weight: 600;  /* Make selected text bolder */
            }}

            /* ===== HEADER ===== */
            QHeaderView::section {{
                background-color: {header_bg};
                color: {header_text};
                padding: 18px 16px;  /* Increased header padding */
                font-size: 15px;  /* Larger header font */
                font-weight: 700;
                border: none;
                border-bottom: 3px solid {border};  /* Thicker header border */
                text-transform: uppercase;
                letter-spacing: 0.5px;
            }}

            /* Rounded header corners */
            QHeaderView::section:first {{
                border-top-left-radius: 10px;
                padding-left: 20px;
            }}

            QHeaderView::section:last {{
                border-top-right-radius: 10px;
                padding-right: 20px;
            }}

            QTableCornerButton::section {{
                background-color: {header_bg};
                border-top-left-radius: 10px;
                border: none;
                border-bottom: 3px solid {border};
                border-right: 1px solid {border};
            }}

            /* ===== SCROLLBAR ===== */
            QScrollBar:vertical {{
                background: transparent;
                width: 14px;  /* Wider scrollbar */
                margin: 8px 3px 8px 0px;
                border-radius: 7px;
            }}

            QScrollBar::handle:vertical {{
                background: {border};
                border-radius: 7px;
                min-height: 40px;  /* Larger handle */
            }}

            QScrollBar::handle:vertical:hover {{
                background: {hover_bg};
            }}

            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}

            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}

            /* Horizontal scrollbar */
            QScrollBar:horizontal {{
                background: transparent;
                height: 14px;
                margin: 0px 0px 3px 0px;
                border-radius: 7px;
            }}

            QScrollBar::handle:horizontal {{
                background: {border};
                border-radius: 7px;
                min-width: 40px;
            }}

            QScrollBar::handle:horizontal:hover {{
                background: {hover_bg};
            }}
        """)

        # Remove the font styling function - do it when populating table instead
        # DELETE: self.apply_column_specific_styling()



    def add_task(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Task / Filing")
        dialog.resize(850, 850)  # Increased for better visibility
        dialog.setWindowFlags(dialog.windowFlags() | Qt.WindowMinimizeButtonHint)
        
        # Get current theme colors
        theme_colors = self.get_theme_colors()
        accent_color = theme_colors.get('accent', '#5E81AC')
        bg_color = theme_colors.get('card_background', '#2E3440')
        text_color = theme_colors.get('text_color', '#EAEAEA')
        border_color = theme_colors.get('border_color', '#3A3F4B')
        button_bg = theme_colors.get('button_background', '#4C566A')
        
        # Clean, professional styling
        dialog.setStyleSheet(f"""
            QDialog {{
                background-color: {bg_color};
                color: {text_color};
                font-family: 'Segoe UI', 'Arial', sans-serif;
            }}
            
            QTabWidget::pane {{
                border: 1px solid {border_color};
                border-radius: 6px;
                background-color: {bg_color};
            }}
            
            QTabBar::tab {{
                background-color: transparent;
                color: {text_color};
                padding: 10px 20px;
                margin-right: 2px;
                border: 1px solid transparent;
                border-bottom: 2px solid transparent;
                font-size: 13px;
                font-weight: 500;
            }}
            
            QTabBar::tab:selected {{
                color: {accent_color};
                border-bottom: 2px solid {accent_color};
                font-weight: 600;
            }}
            
            QTabBar::tab:hover {{
                background-color: rgba(255, 255, 255, 0.05);
            }}
            
            QPushButton {{
                background-color: {button_bg};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 4px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: 500;
            }}
            
            QPushButton:hover {{
                background-color: {theme_colors.get('button_hover_background', '#5E81AC')};
                border-color: {accent_color};
            }}
            
            QPushButton:pressed {{
                background-color: {theme_colors.get('button_pressed_background', '#2E3440')};
            }}
            
            QLineEdit, QTextEdit, QComboBox {{
                background-color: rgba(255, 255, 255, 0.08);
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 4px;
                padding: 8px 10px;
                font-size: 13px;
                selection-background-color: {accent_color};
            }}
            
            QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{
                border-color: {accent_color};
                background-color: rgba(255, 255, 255, 0.12);
            }}
            
            QLabel {{
                color: {text_color};
                font-size: 13px;
                font-weight: 500;
            }}
            
            QGroupBox {{
                color: {accent_color};
                font-weight: 600;
                font-size: 14px;
                border: 1px solid {border_color};
                border-radius: 6px;
                margin-top: 10px;
                padding-top: 10px;
            }}
            
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 8px 0 8px;
            }}
            
            QListWidget {{
                background-color: rgba(255, 255, 255, 0.05);
                border: 1px solid {border_color};
                border-radius: 4px;
                padding: 5px;
                font-size: 13px;
            }}
            
            QListWidget::item {{
                padding: 8px;
                border-bottom: 1px solid rgba(255, 255, 255, 0.1);
            }}
            
            QListWidget::item:selected {{
                background-color: {accent_color};
                color: white;
                border-radius: 3px;
            }}
            
            QCalendarWidget QWidget {{
                alternate-background-color: {bg_color};
                background-color: {bg_color};
                color: {text_color};
            }}
            
            QCalendarWidget QToolButton {{
                background-color: {button_bg};
                color: {text_color};
                border-radius: 4px;
                padding: 5px;
            }}
        """)
        
        main_layout = QVBoxLayout(dialog)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)
        
        # Simple header
        header_title = QLabel("Add New Task / Filing")
        header_title.setStyleSheet(f"""
            font-size: 18px;
            font-weight: 600;
            color: {text_color};
            padding-bottom: 5px;
            border-bottom: 2px solid {accent_color};
        """)
        main_layout.addWidget(header_title)
        
        tabs = QTabWidget()
        
        # ----------------------------------------------------------------------
        # TAB 1 — BASIC INFORMATION
        # ----------------------------------------------------------------------
        basic_tab = QWidget()
        basic_scroll = QScrollArea()
        basic_scroll.setWidgetResizable(True)
        basic_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        basic_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        
        basic_content = QWidget()
        basic_layout = QGridLayout(basic_content)
        basic_layout.setContentsMargins(15, 15, 15, 15)
        basic_layout.setVerticalSpacing(15)
        basic_layout.setHorizontalSpacing(20)
        
        # Row 0: Task Name
        self.task_name_input = QLineEdit()
        self.task_name_input.setPlaceholderText("Enter task or filing name")
        self.task_name_input.setMinimumHeight(35)
        basic_layout.addWidget(QLabel("Task / Filing Name:"), 0, 0, 1, 1, Qt.AlignRight | Qt.AlignVCenter)
        basic_layout.addWidget(self.task_name_input, 0, 1, 1, 3)
        
        # Row 1: Type and Frequency
        self.task_type_input = QComboBox()
        self.task_type_input.addItems(["Task", "Filing"])
        self.task_type_input.setMinimumHeight(35)
        
        self.frequency_input = QComboBox()
        self.frequency_input.addItems(["None", "Weekly", "Bi-Weekly", "Monthly", "Quarterly", "Semi-Annual", "Yearly", "Biannual"])
        self.frequency_input.setMinimumHeight(35)
        
        basic_layout.addWidget(QLabel("Type:"), 1, 0, 1, 1, Qt.AlignRight | Qt.AlignVCenter)
        basic_layout.addWidget(self.task_type_input, 1, 1)
        basic_layout.addWidget(QLabel("Frequency:"), 1, 2, 1, 1, Qt.AlignRight | Qt.AlignVCenter)
        basic_layout.addWidget(self.frequency_input, 1, 3)
        
        # Row 2-3: POC Fields
        self.tech_poc_input = QLineEdit()
        self.tech_poc_input.setPlaceholderText("Contact 1")
        self.tech_poc_input.setMinimumHeight(35)
        
        self.ppm_poc_input = QLineEdit()
        self.ppm_poc_input.setPlaceholderText("Contact 2")
        self.ppm_poc_input.setMinimumHeight(35)
        
        basic_layout.addWidget(QLabel("Contact 1:"), 2, 0, 1, 1, Qt.AlignRight | Qt.AlignVCenter)
        basic_layout.addWidget(self.tech_poc_input, 2, 1)
        basic_layout.addWidget(QLabel("Contact 2:"), 2, 2, 1, 1, Qt.AlignRight | Qt.AlignVCenter)
        basic_layout.addWidget(self.ppm_poc_input, 2, 3)
        
        # Row 4: Start Work Offset
        start_offset_widget = QWidget()
        start_offset_layout = QHBoxLayout(start_offset_widget)
        start_offset_layout.setContentsMargins(0, 0, 0, 0)
        start_offset_layout.setSpacing(10)
        
        self.start_offset_number = QComboBox()
        self.start_offset_number.addItems([str(i) for i in range(0, 91)])
        self.start_offset_number.setMinimumHeight(35)
        
        self.start_offset_unit = QComboBox()
        self.start_offset_unit.addItems(["Days", "Weeks", "Months"])
        self.start_offset_unit.setMinimumHeight(35)
        
        offset_label = QLabel("Begin Work")
        offset_label.setStyleSheet("font-style: italic; opacity: 0.8;")
        
        start_offset_layout.addWidget(offset_label)
        start_offset_layout.addWidget(self.start_offset_number)
        start_offset_layout.addWidget(QLabel("before due date"))
        start_offset_layout.addWidget(self.start_offset_unit)
        start_offset_layout.addStretch()
        
        basic_layout.addWidget(QLabel("Start Before Due:"), 3, 0, 1, 1, Qt.AlignRight | Qt.AlignTop)
        basic_layout.addWidget(start_offset_widget, 3, 1, 1, 3)
        
        # Row 5-6: Due Date (larger)
        self.due_date_input = QCalendarWidget()
        self.due_date_input.setGridVisible(True)
        self.due_date_input.setMinimumHeight(220)
        
        basic_layout.addWidget(QLabel("Due Date:"), 4, 0, 1, 1, Qt.AlignRight | Qt.AlignTop)
        basic_layout.addWidget(self.due_date_input, 4, 1, 2, 3)  # Span 2 rows
        
        # Row 7: Status
        self.status_input = QComboBox()
        self.status_input.addItems(["Pending", "In Progress", "Completed"])
        self.status_input.setMinimumHeight(35)
        
        basic_layout.addWidget(QLabel("Status:"), 6, 0, 1, 1, Qt.AlignRight | Qt.AlignVCenter)
        basic_layout.addWidget(self.status_input, 6, 1, 1, 3)
        
        # Row 8: Comments
        self.comments_input = QTextEdit()
        self.comments_input.setPlaceholderText("Additional comments or notes...")
        self.comments_input.setMaximumHeight(80)
        
        basic_layout.addWidget(QLabel("Comments:"), 7, 0, 1, 1, Qt.AlignRight | Qt.AlignTop)
        basic_layout.addWidget(self.comments_input, 7, 1, 1, 3)
        
        # Row 9: Folder Link
        self.folder_link_input = QLineEdit()
        self.folder_link_input.setPlaceholderText("Paste folder link here...")
        self.folder_link_input.setMinimumHeight(35)
        
        basic_layout.addWidget(QLabel("Folder Link:"), 8, 0, 1, 1, Qt.AlignRight | Qt.AlignVCenter)
        basic_layout.addWidget(self.folder_link_input, 8, 1, 1, 3)
        
        # Add stretch at bottom
        basic_layout.setRowStretch(9, 1)
        
        basic_scroll.setWidget(basic_content)
        basic_tab_layout = QVBoxLayout(basic_tab)
        basic_tab_layout.addWidget(basic_scroll)
        tabs.addTab(basic_tab, "Basic Information")
        
        # ----------------------------------------------------------------------
        # TAB 2 — STEPS
        # ----------------------------------------------------------------------
        steps_tab = QWidget()
        steps_layout = QVBoxLayout(steps_tab)
        steps_layout.setContentsMargins(20, 20, 20, 20)
        steps_layout.setSpacing(15)
        
        # Standard Steps section
        standard_label = QLabel("Standard Steps")
        standard_label.setStyleSheet(f"font-weight: 600; color: {accent_color}; margin-bottom: 5px;")
        steps_layout.addWidget(standard_label)
        
        standard_widget = QWidget()
        standard_h_layout = QHBoxLayout(standard_widget)
        standard_h_layout.setContentsMargins(0, 0, 0, 0)
        
        self.standard_steps_combo = QComboBox()
        self.standard_steps_combo.addItems([
            "Step 1: Gather Documents",
            "Step 2: Review Documents", 
            "Step 3: Submit Filing",
            "Step 4: Follow Up",
            "Step 5: Client Meeting",
            "Step 6: Documentation",
            "Step 7: Review & Approve",
            "Step 8: Archive"
        ])
        
        add_std_btn = QPushButton("Add Step")
        add_std_btn.clicked.connect(self.add_standard_step)
        
        standard_h_layout.addWidget(self.standard_steps_combo, 1)
        standard_h_layout.addWidget(add_std_btn)
        steps_layout.addWidget(standard_widget)
        
        # Custom Steps section
        custom_label = QLabel("Custom Steps")
        custom_label.setStyleSheet(f"font-weight: 600; color: {accent_color}; margin-top: 15px; margin-bottom: 5px;")
        steps_layout.addWidget(custom_label)
        
        custom_widget = QWidget()
        custom_h_layout = QHBoxLayout(custom_widget)
        custom_h_layout.setContentsMargins(0, 0, 0, 0)
        
        self.custom_step_input = QLineEdit()
        self.custom_step_input.setPlaceholderText("Type custom step description...")
        
        add_custom_btn = QPushButton("Add Custom")
        add_custom_btn.clicked.connect(self.add_custom_step)
        
        custom_h_layout.addWidget(self.custom_step_input, 1)
        custom_h_layout.addWidget(add_custom_btn)
        steps_layout.addWidget(custom_widget)
        
        # Steps list
        steps_list_label = QLabel("Current Steps")
        steps_list_label.setStyleSheet(f"font-weight: 600; color: {accent_color}; margin-top: 20px; margin-bottom: 5px;")
        steps_layout.addWidget(steps_list_label)
        
        self.steps_list = QListWidget()
        self.steps_list.setAlternatingRowColors(True)
        steps_layout.addWidget(self.steps_list, 1)  # Give it stretch
        
        # Step actions
        steps_actions = QWidget()
        steps_actions_layout = QHBoxLayout(steps_actions)
        steps_actions_layout.setContentsMargins(0, 0, 0, 0)
        
        remove_btn = QPushButton("Remove Selected")
        remove_btn.clicked.connect(self.remove_selected_step)
        
        clear_btn = QPushButton("Clear All")
        clear_btn.clicked.connect(lambda: self.steps_list.clear())
        
        steps_actions_layout.addWidget(remove_btn)
        steps_actions_layout.addWidget(clear_btn)
        steps_actions_layout.addStretch()
        
        steps_layout.addWidget(steps_actions)
        tabs.addTab(steps_tab, "Steps")
        
        # ----------------------------------------------------------------------
        # TAB 3 — DOCUMENT UPLOAD
        # ----------------------------------------------------------------------
        doc_tab = QWidget()
        doc_layout = QVBoxLayout(doc_tab)
        doc_layout.setContentsMargins(40, 40, 40, 40)
        doc_layout.setSpacing(20)
        
        doc_instructions = QLabel("Upload related documents for this task/filing")
        doc_instructions.setAlignment(Qt.AlignCenter)
        doc_instructions.setStyleSheet("font-size: 14px; font-weight: 500;")
        doc_layout.addWidget(doc_instructions)
        
        self.document_input = QPushButton("Upload Document")
        self.document_input.setMinimumHeight(45)
        self.document_input.setMinimumWidth(200)
        self.document_input.clicked.connect(self.upload_document)
        
        upload_container = QWidget()
        upload_layout = QHBoxLayout(upload_container)
        upload_layout.addStretch()
        upload_layout.addWidget(self.document_input)
        upload_layout.addStretch()
        
        doc_layout.addWidget(upload_container)
        
        # Placeholder for file list
        file_info = QLabel("No documents uploaded yet")
        file_info.setAlignment(Qt.AlignCenter)
        file_info.setStyleSheet("font-style: italic; opacity: 0.6; padding: 20px;")
        doc_layout.addWidget(file_info)
        
        doc_layout.addStretch()
        tabs.addTab(doc_tab, "Documents")
        
        main_layout.addWidget(tabs, 1)  # Give tabs stretch
        
        # ----------------------------------------------------------------------
        # SAVE BUTTONS
        # ----------------------------------------------------------------------
        button_container = QWidget()
        button_layout = QHBoxLayout(button_container)
        button_layout.setContentsMargins(0, 10, 0, 0)
        button_layout.setSpacing(15)
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setMinimumHeight(40)
        cancel_btn.setMinimumWidth(100)
        cancel_btn.clicked.connect(dialog.reject)
        
        save_btn = QPushButton("Save Task")
        save_btn.setMinimumHeight(40)
        save_btn.setMinimumWidth(120)
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {accent_color};
                color: white;
                font-weight: 600;
                padding: 10px 25px;
            }}
            QPushButton:hover {{
                background-color: {theme_colors.get('accent_hover', '#81A1C1')};
            }}
        """)
        save_btn.clicked.connect(lambda: self.save_task(dialog))
        
        button_layout.addStretch()
        button_layout.addWidget(cancel_btn)
        button_layout.addWidget(save_btn)
        
        main_layout.addWidget(button_container)
        
        # Set focus to task name
        self.task_name_input.setFocus()
        
        dialog.exec()

    def save_task(self, dialog):
        import uuid
        try:
            # ------------------------------------------------------------------
            # ✅ Pull fields EXACTLY from your Add Task dialog
            # ------------------------------------------------------------------

            task_name = self.task_name_input.text().strip()
            task_type = self.task_type_input.currentText()
            frequency = self.frequency_input.currentText()
            tech_poc = self.tech_poc_input.text().strip()
            ppm_poc = self.ppm_poc_input.text().strip()

            # ✅ Due date comes from calendar widget
            due_qdate = self.due_date_input.selectedDate()
            due_date = due_qdate.toString("yyyy-MM-dd")

            # ✅ Start Work Date = due date minus offset
            offset_amount = int(self.start_offset_number.currentText())
            offset_unit   = self.start_offset_unit.currentText()

            start_q = QDate(due_qdate)

            if offset_unit == "Days":
                start_q = start_q.addDays(-offset_amount)
            elif offset_unit == "Weeks":
                start_q = start_q.addDays(-(offset_amount * 7))
            elif offset_unit == "Months":
                start_q = start_q.addMonths(-offset_amount)

            start_work_date = start_q.toString("yyyy-MM-dd")

            # Status
            status = self.status_input.currentText()

            # Initial comment — saved in JSON list
            comment_text = self.comments_input.toPlainText().strip()
            if comment_text:
                comments_json = json.dumps([{
                    "text": comment_text,
                    "timestamp": QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
                }])
            else:
                comments_json = "[]"

            # Folder Link
            folder_link = (self.folder_link_input.text().strip() or None)

            # Steps JSON
        
            steps = [{"name": self.steps_list.item(i).text(), "completed": False}
                    for i in range(self.steps_list.count())]
            steps_json = json.dumps(steps)

            # Reminders
            reminder_10 = due_qdate.addDays(-10).toString("yyyy-MM-dd")
            reminder_5  = due_qdate.addDays(-5).toString("yyyy-MM-dd")
            reminder_3  = due_qdate.addDays(-3).toString("yyyy-MM-dd")
            reminder_1  = due_qdate.addDays(-1).toString("yyyy-MM-dd")

            # Generate series_id — recurrences share same ID
            series_id = str(uuid.uuid4()) if frequency != "None" else str(uuid.uuid4())

            # Document path (uploaded in tab 3)
            document_path = getattr(self, "document_path", "")

            # ------------------------------------------------------------------
            # ✅ INSERT FIRST INSTANCE
            # ------------------------------------------------------------------

            execute_query("""
                INSERT INTO tasks
                (user_id, series_id, task_name, task_type, frequency, tech_poc,
                document_path, steps, ppm_poc, due_date, status,
                comments, start_work_date, reminder_10_days, reminder_5_days,
                reminder_3_days, reminder_1_day, completed_date,
                is_weekend_holiday, priority, category, tags,
                recurrence_end_date, last_modified, created_at, folder_link)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                self.user_id, series_id, task_name, task_type, frequency, tech_poc,
                document_path, steps_json, ppm_poc, due_date, status,
                comments_json, start_work_date, reminder_10, reminder_5, reminder_3, reminder_1,
                None,  # completed_date
                None,  # weekend/holiday flag
                0,     # priority
                None, None, None,
                QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss"),
                QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss"),
                folder_link
            ))

            # ------------------------------------------------------------------
            # ✅ PREPOPULATE FUTURE INSTANCES IF RECURRING
            # ------------------------------------------------------------------
            if frequency in (
                "Weekly", "Bi-Weekly", "Monthly", "Quarterly",
                "Semi-Annual", "Biannual", "Yearly"
            ):
                self.prepopulate_future_instances(
                    user_id=self.user_id,
                    series_id=series_id,
                    task_name=task_name,
                    task_type=task_type,
                    frequency=frequency,
                    tech_poc=tech_poc,
                    ppm_poc=ppm_poc,
                    steps_json=steps_json,
                    start_date=start_work_date,
                    first_due_date=due_date,
                    comments_json=comments_json,
                    folder_link=folder_link,
                    document_path=document_path
                )

            # ------------------------------------------------------------------
            # ✅ FINALIZE
            # ------------------------------------------------------------------
            dialog.close()
            self.load_tasks()
            self.refresh_everything()
            self.update_dashboard()
            show_popup("Task saved successfully!")

        except Exception as e:
            logging.error(f"ERROR IN save_task: {e}")
            show_popup(f"Error saving task: {e}")


    ###############################################
    # PREPOPULATE FUTURE INSTANCES OF RECURRING TASK
    ###############################################
    def prepopulate_future_instances(
        self,
        user_id,
        series_id,
        task_name,
        task_type,
        frequency,
        tech_poc,
        ppm_poc,
        steps_json,
        start_date,
        first_due_date,
        comments_json,
        folder_link,
        document_path,
    ):
        """
        Bulk-inserts future instances with SAME series_id so comments can sync across.
        """
        try:
            start = QDate.fromString(start_date, "yyyy-MM-dd")
            due   = QDate.fromString(first_due_date, "yyyy-MM-dd")
            end_limit = start.addYears(50)

            rows = []
            while True:
                # advance
                if frequency == "Weekly":
                    start = start.addDays(7);   due = due.addDays(7)
                elif frequency == "Bi-Weekly":
                    start = start.addDays(14);  due = due.addDays(14)
                elif frequency == "Monthly":
                    start = start.addMonths(1); due = due.addMonths(1)
                elif frequency == "Quarterly":
                    start = start.addMonths(3); due = due.addMonths(3)
                elif frequency == "Semi-Annual":
                    start = start.addMonths(6); due = due.addMonths(6)
                elif frequency == "Biannual":
                    start = start.addYears(2);  due = due.addYears(2)
                elif frequency == "Yearly":
                    start = start.addYears(1);  due = due.addYears(1)
                else:
                    break

                if start > end_limit:
                    break

                r10 = due.addDays(-10).toString("yyyy-MM-dd")
                r5  = due.addDays(-5).toString("yyyy-MM-dd")
                r3  = due.addDays(-3).toString("yyyy-MM-dd")
                r1  = due.addDays(-1).toString("yyyy-MM-dd")

                rows.append((
                    user_id, series_id, task_name, task_type, frequency, tech_poc, document_path, steps_json, ppm_poc,
                    due.toString("yyyy-MM-dd"), "Pending", comments_json, start.toString("yyyy-MM-dd"),
                    r10, r5, r3, r1, None, None, 0, None, None, None,
                    QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss"),
                    QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss"),
                    folder_link
                ))

            if rows:
                execute_many("""
                    INSERT INTO tasks
                    (user_id, series_id, task_name, task_type, frequency, tech_poc, document_path, steps, ppm_poc,
                    due_date, status, comments, start_work_date,
                    reminder_10_days, reminder_5_days, reminder_3_days, reminder_1_day,
                    completed_date, is_weekend_holiday, priority, category, tags, recurrence_end_date,
                    last_modified, created_at, folder_link)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, rows)

        except Exception as e:
            logging.error(f"Error prepopulating recurring tasks: {e}")

    


    def upsert_series_comments(self, series_id: str, comments_json: str):
        """
        Writes the SAME comments JSON to ALL tasks in this series.
        """
        try:
            execute_query("""
                UPDATE tasks
                SET comments = ?, last_modified = DATETIME('now')
                WHERE series_id = ?
            """, (comments_json, series_id))
        except Exception as e:
            logging.error(f"upsert_series_comments failed: {e}")



    def update_dashboard(self):
        """Tell the DashboardTab to refresh all its data."""
        try:
            if hasattr(self, "dashboard_tab") and self.dashboard_tab is not None:
                self.dashboard_tab.load_active_tasks()
                self.dashboard_tab.load_quick_tasks()
                self.dashboard_tab.load_completed_tasks()
                self.dashboard_tab.load_urgent_tasks()
            else:
                logging.warning("update_dashboard called before dashboard_tab was created.")
        except Exception as e:
            logging.error(f"Error updating dashboard: {e}")


    def get_theme_colors(self):
        """Return a complete theme dictionary with ALL required keys safely merged."""

        THEMES = {           
            # ------------------------------------------------------------------
            # Oceanic Teal – rich teal + warm gold, energetic but still serious
            # ------------------------------------------------------------------
            "Midnight Teal": {
                # Core surfaces
                "window_background": "#070B14",
                "panel_background":  "#0B1224",
                "card_background":   "#111C33",

                # Text
                "text_color":        "#F5F7FA",
                "button_text_color": "#F5F7FA",
                "header_text_color": "#F5F7FA",
                "selected_text_color":"#07111F",

                # Borders / structure
                "border_color":      "#0A1326",     # slightly darker than panels
                "hover_border_color":"#33D4C2",

                # Buttons
                "button_background":        "#0A1326",
                "button_hover_background":  "rgba(0,199,179,0.20)",
                "button_pressed_background":"rgba(0,199,179,0.30)",

                # Table + headers
                "header_background":   "#070B14",
                "alternate_background":"#162447",

                # Toolbar
                "toolbar_background": "#0A1326",

                # Sidebar
                "sidebar_background": "#050815",
                "sidebar_text_color": "#F5F7FA",
                "sidebar_hover":      "rgba(0,199,179,0.18)",
                "sidebar_checked":    "rgba(0,199,179,0.32)",

                # Accent
                "accent":       "#00C7B3",
                "accent_hover": "#33D4C2",

                # Badge
                "badge_background": "#FF6B81",
                "badge_text":       "#FFFFFF",

                # Scrollbars (if you use them)
                "scroll_track":        "#0A1326",
                "scroll_handle":       "#00C7B3",
                "scroll_handle_hover": "#33D4C2",

                # Optional (if your code checks these sometimes)
                "input_background": "#111C33",
                "selected_background": "#00C7B3",
                "error": "#E86D7A",
                "success": "#42D392",
            },


            # ------------------------------------------------------------------
            # Dark – Nord-ish calm dark theme
            # ------------------------------------------------------------------
            "Dark": {
                "card_background": "#2E3440",  # Dark blue-gray
                "text_color": "#E5E9F0",  # Slightly off-white
                "border_color": "#3B4252",  # Darker border
                "header_background": "#3B4252",  # Slightly darker
                "header_text_color": "#E5E9F0",
                "selected_background": "#5E81AC",  # Blue accent
                "selected_text_color": "#2E3440",
                "alternate_background": "#363D4B",  # 7% lighter than card
                "button_background": "#3B4252",
                "button_text_color": "#E5E9F0",
                "button_hover_background": "#5E81AC",
                "button_pressed_background": "#2E3440",
                "hover_border_color": "#5E81AC",
                "toolbar_background": "#3B4252",
                "sidebar_background": "#242933",  # Darkest
                "sidebar_text_color": "#E5E9F0",
                "sidebar_hover": "rgba(94,129,172,0.20)",
                "sidebar_checked": "rgba(94,129,172,0.35)",
                "badge_background": "#5E81AC",
                "window_background": "#242933",
                "panel_background": "#3B4252",
                "accent": "#5E81AC",
                "accent_hover": "#81A1C1",
                "scroll_track": "#3B4252",
                "scroll_handle": "#5E81AC",
                "scroll_handle_hover": "#81A1C1",
            },

            # ------------------------------------------------------------------
            # Forest – warm, earthy, focused
            # ------------------------------------------------------------------
            # ------------------------------------------------------------------
            # Forest – sleek, deep evergreen, modern + premium
            # ------------------------------------------------------------------
            "Forest": {
                "card_background": "#0F2A1D",   # Deep evergreen (cards)
                "text_color": "#EAF7EF",        # Soft mint-white (text)
                "border_color": "#0B2017",      # Dark pine (borders)
                "hover_border_color": "#69D2A3",# Fresh mint accent (hover outline)

                "button_background": "#0B2017",
                "button_text_color": "#EAF7EF",
                "button_hover_background": "#1D5B42",    # Lush pine hover
                "button_pressed_background": "#071810",  # Near-black green

                "header_background": "#071810",
                "header_text_color": "#EAF7EF",

                "selected_background": "#69D2A3",  # Modern mint selection
                "selected_text_color": "#071810",

                "alternate_background": "#123523", # Slightly lighter evergreen (striping)

                "toolbar_background": "#071810",

                "sidebar_background": "#050F0A",   # Deepest green-black
                "sidebar_text_color": "#EAF7EF",
                "sidebar_hover": "rgba(105,210,163,0.18)",
                "sidebar_checked": "rgba(105,210,163,0.30)",

                "badge_background": "#69D2A3",

                "window_background": "#050F0A",
                "panel_background": "#071810",

                "accent": "#69D2A3",
                "accent_hover": "#86E4BC",

                "scroll_track": "#071810",
                "scroll_handle": "#1D5B42",
                "scroll_handle_hover": "#2E7A59",
            },


            # ------------------------------------------------------------------
            # Galaxy – deep blues + purples
            # ------------------------------------------------------------------
            # ------------------------------------------------------------------
            # Galaxy – cinematic, minimal, modern
            # ------------------------------------------------------------------
            "Galaxy": {
                "card_background": "#121A36",      # Deep space card
                "text_color": "#EBF0FF",           # Starlight white
                "border_color": "#0C1226",         # Indigo border
                "hover_border_color": "#60C8FF",   # Cyan edge glow

                "button_background": "#0C1226",
                "button_text_color": "#EBF0FF",
                "button_hover_background": "#18245A",
                "button_pressed_background": "#070B1C",

                "header_background": "#070B1C",
                "header_text_color": "#EBF0FF",

                "selected_background": "#60C8FF",  # Clean cyan selection
                "selected_text_color": "#04060C",

                "alternate_background": "#18245A",

                "toolbar_background": "#070B1C",

                "sidebar_background": "#04060C",
                "sidebar_text_color": "#EBF0FF",
                "sidebar_hover": "rgba(96,200,255,0.18)",
                "sidebar_checked": "rgba(96,200,255,0.32)",

                "badge_background": "#6254CD",     # Subtle ultraviolet

                "window_background": "#04060C",
                "panel_background": "#0C1226",

                "accent": "#60C8FF",
                "accent_hover": "#8BD9FF",

                "scroll_track": "#0C1226",
                "scroll_handle": "#18245A",
                "scroll_handle_hover": "#60C8FF",
            },

            # ------------------------------------------------------------------
            # Rustic Ember – modern warmth, premium red, readable
            # ------------------------------------------------------------------
            "Rustic Ember": {
                "card_background": "#782428",      # Raised ember surface
                "text_color": "#F6EEE2",           # Warm parchment
                "border_color": "#4A1418",         # Dark oxide border
                "hover_border_color": "#C84C41",   # Ember glow edge

                "button_background": "#5A1C22",
                "button_text_color": "#F6EEE2",
                "button_hover_background": "#782428",
                "button_pressed_background": "#3A0E11",

                "header_background": "#3A0E11",
                "header_text_color": "#F6EEE2",

                "selected_background": "#C84C41",  # Accent ember red
                "selected_text_color": "#160E0E",

                "alternate_background": "#6A2026",

                "toolbar_background": "#3A0E11",

                "sidebar_background": "#160E0E",
                "sidebar_text_color": "#F6EEE2",
                "sidebar_hover": "rgba(200,76,65,0.18)",
                "sidebar_checked": "rgba(200,76,65,0.32)",

                "badge_background": "#C84C41",

                "window_background": "#160E0E",
                "panel_background": "#5A1C22",

                "accent": "#C84C41",
                "accent_hover": "#E0675C",

                "scroll_track": "#3A0E11",
                "scroll_handle": "#782428",
                "scroll_handle_hover": "#C84C41",

                # OPTIONAL semantic colors (highly recommended)
                "danger_text": "#C84C41",          # Past due / overdue
                "warning_text": "#E0675C",
                "success_text": "#8FB996",         # Muted sage (balances red)
            },



            # ------------------------------------------------------------------
            # Aurora Gradient – classy blue/purple gradient
            # ------------------------------------------------------------------
            "Aurora Gradient": {
                "card_background": "#1E3A8A",  # Deep blue (from gradient end)
                "text_color": "#F3F4F6",
                "border_color": "#172554",  # Darker blue
                "hover_border_color": "#6366F1",
                "button_background": "#172554",
                "button_text_color": "#F3F4F6",
                "button_hover_background": "#6366F1",
                "button_pressed_background": "#0F172A",  # Darkest
                "header_background": "#0F172A",  # Dark blue
                "header_text_color": "#F3F4F6",
                "selected_background": "#0EA5E9",  # Cyan accent
                "selected_text_color": "#0F172A",
                "alternate_background": "#2563EB",  # 20% lighter blue
                "toolbar_background": "#111827",
                "sidebar_background": "#0D1629",
                "sidebar_text_color": "#E5E7EB",
                "sidebar_hover": "rgba(99,102,241,0.25)",
                "sidebar_checked": "rgba(99,102,241,0.40)",
                "badge_background": "#0EA5E9",
                "badge_text": "#FFFFFF",
                "accent": "#6366F1",
                "accent_hover": "#818CF8",
                "scroll_track": "#172554",
                "scroll_handle": "#6366F1",
                "scroll_handle_hover": "#818CF8",
                "input_background": "#1F2937",
                "hover": "rgba(255,255,255,0.07)",
                "selection": "#6366F1",
                "statusbar_background": "#111827",
                "window_background": "#0F172A",
                "panel_background": "#172554",
            },

            # ------------------------------------------------------------------
            # Neo Professional – black/grey, super minimal
            # ------------------------------------------------------------------
            "Neo Professional": {
                # Surfaces (more depth)
                "window_background": "#0B0B0C",
                "panel_background":  "#111113",
                "card_background":   "#171719",

                # Text (softer than pure white)
                "text_color":        "#EDEDED",
                "header_text_color": "#F2F2F2",
                "button_text_color": "#EDEDED",
                "selected_text_color":"#0B0B0C",

                # Borders / structure
                "border_color":      "#242428",
                "hover_border_color":"#3A3A42",   # subtle, not bright

                # Buttons (lift on hover)
                "button_background":        "#1C1C20",
                "button_hover_background":  "#232328",
                "button_pressed_background":"#101012",

                # Table + headers
                "header_background":   "#0F0F12",
                "alternate_background":"#1B1B1F",

                # Toolbar / sidebar
                "toolbar_background": "#0F0F12",
                "sidebar_background": "#09090A",
                "sidebar_text_color": "#EDEDED",
                "sidebar_hover":      "rgba(237,237,237,0.06)",
                "sidebar_checked":    "rgba(237,237,237,0.10)",

                # Accent (still monochrome, but crisp)
                "accent":       "#CFCFD6",
                "accent_hover": "#E3E3EA",

                # Badge (slightly dimmer than accent so it doesn't look like selection)
                "badge_background": "#CFCFD6",
                "badge_text_color": "#0B0B0C",

                # Inputs
                "input_background": "#0F0F12",

                # Scrollbars (calm)
                "scroll_track":        "#0F0F12",
                "scroll_handle":       "#2A2A30",
                "scroll_handle_hover": "#3A3A42",

                # Optional keys your code might use
                "hover": "rgba(237,237,237,0.06)",
                "selection": "#CFCFD6",
                "statusbar_background": "#0F0F12",
            },

            # ------------------------------------------------------------------
            # Ambiance – your original violet/indigo favorite
            # ------------------------------------------------------------------
            "Ambiance": {
                "card_background": "#001F3F",  # Deep blue
                "text_color": "#E8F9FF",
                "border_color": "#00152C",  # Darker blue
                "hover_border_color": "#00E5FF",
                "button_background": "#00152C",
                "button_text_color": "#E8F9FF",
                "button_hover_background": "#00BCD4",
                "button_pressed_background": "#000A1A",  # Darkest blue
                "header_background": "#000A1A",
                "header_text_color": "#E8F9FF",
                "selected_background": "#00BCD4",  # Cyan accent
                "selected_text_color": "#000A1A",
                "alternate_background": "#003366",  # 20% lighter blue
                "toolbar_background": "#1F0033",
                "sidebar_background": "#00050F",  # Very dark blue
                "sidebar_text_color": "#E8F9FF",
                "sidebar_hover": "rgba(0,229,255,0.20)",
                "sidebar_checked": "rgba(0,229,255,0.35)",
                "badge_background": "#00E5FF",
                "window_background": "#00050F",
                "panel_background": "#00152C",
                "accent": "#00BCD4",
                "accent_hover": "#33D5E6",
                "scroll_track": "#00152C",
                "scroll_handle": "#00BCD4",
                "scroll_handle_hover": "#33D5E6",
            },

            # ------------------------------------------------------------------
            # Aurora Borealis – teal and purple
            # ------------------------------------------------------------------
            "Aurora Borealis": {
                "card_background": "#17264A",  # Dark blue
                "text_color": "#F8FAFC",
                "border_color": "#0F1F38",  # Darker blue
                "hover_border_color": "#00C7B3",
                "button_background": "#0F1F38",
                "button_text_color": "#F8FAFC",
                "button_hover_background": "#00C7B3",
                "button_pressed_background": "#0A192F",  # Darkest
                "header_background": "#0A192F",
                "header_text_color": "#F8FAFC",
                "selected_background": "#00C7B3",  # Teal accent
                "selected_text_color": "#0A192F",
                "alternate_background": "#1E375A",  # 15% lighter blue
                "toolbar_background": "#0F1F38",
                "sidebar_background": "#050F1E",  # Very dark blue
                "sidebar_text_color": "#F8FAFC",
                "sidebar_hover": "rgba(0,199,179,0.20)",
                "sidebar_checked": "rgba(0,199,179,0.35)",
                "badge_background": "#FF6B81",  # Coral for contrast
                "badge_text_color": "#FFFFFF",
                "window_background": "#050F1E",
                "panel_background": "#0F1F38",
                "accent": "#00C7B3",
                "accent_hover": "#33D4C2",
                "scroll_track": "#0F1F38",
                "scroll_handle": "#00C7B3",
                "scroll_handle_hover": "#33D4C2",
            },

            # ------------------------------------------------------------------
            # Sunset Dune – warm desert tones
            # ------------------------------------------------------------------
            "Sunset Dune": {
                # Surfaces (more depth / separation)
                "window_background": "#120D0B",     # deep espresso
                "panel_background":  "#1B1411",     # dark clay
                "card_background":   "#2A201B",     # raised dune (less muddy than 40332D)

                # Text
                "text_color":        "#F4EFE8",     # warm off-white (less harsh than pure white)
                "header_text_color": "#F7F2EB",
                "button_text_color": "#F4EFE8",
                "selected_text_color":"#120D0B",

                # Borders / structure
                "border_color":      "#3A2C24",     # warm stone
                "hover_border_color":"#E38B3A",     # amber (less neon than FF8C3C)

                # Buttons (tighter / premium)
                "button_background":        "#241A16",
                "button_hover_background":  "#3A2A20",  # subtle lift (instead of bright orange)
                "button_pressed_background":"#160F0C",

                # Table + headers
                "header_background":   "#160F0C",
                "alternate_background":"#2F241E",

                # Toolbar / sidebar
                "toolbar_background": "#1A130F",
                "sidebar_background": "#0F0B09",
                "sidebar_text_color": "#F4EFE8",
                "sidebar_hover":      "rgba(227,139,58,0.14)",  # softer glow
                "sidebar_checked":    "rgba(227,139,58,0.26)",

                # Accent (use for highlights, chips, links)
                "accent":       "#E38B3A",
                "accent_hover": "#F0A15B",

                # Badge (slightly deeper so it doesn't look like selection)
                "badge_background": "#D9772C",
                "badge_text_color": "#FFFFFF",

                # Scrollbars (less loud, still on-brand)
                "scroll_track":        "#1A130F",
                "scroll_handle":       "#B86A2B",
                "scroll_handle_hover": "#E38B3A",
            },


            # ------------------------------------------------------------------
            # Crimson Royal – deep reds and gold
            # ------------------------------------------------------------------
            "Crimson Royal": {
                "card_background": "#3B162C",  # Deep burgundy
                "text_color": "#FFF8F0",
                "border_color": "#2A101F",  # Darker burgundy
                "hover_border_color": "#D4AF37",
                "button_background": "#2A101F",
                "button_text_color": "#FFF8F0",
                "button_hover_background": "#DC3545",
                "button_pressed_background": "#1C0C17",  # Darkest
                "header_background": "#1C0C17",
                "header_text_color": "#FFF8F0",
                "selected_background": "#D4AF37",  # Gold accent
                "selected_text_color": "#1C0C17",
                "alternate_background": "#461A34",  # 15% lighter burgundy
                "toolbar_background": "#2A101F",
                "sidebar_background": "#0F060B",  # Very dark burgundy
                "sidebar_text_color": "#FFF8F0",
                "sidebar_hover": "rgba(212,175,55,0.20)",
                "sidebar_checked": "rgba(212,175,55,0.35)",
                "badge_background": "#DC3545",  # Crimson red
                "badge_text_color": "#FFF8F0",
                "window_background": "#0F060B",
                "panel_background": "#2A101F",
                "accent": "#D4AF37",
                "accent_hover": "#DDC064",
                "scroll_track": "#2A101F",
                "scroll_handle": "#D4AF37",
                "scroll_handle_hover": "#DDC064",
            },

            "Soft Slate": {
                # Core surfaces
                "window_background": "#F6F8FB",
                "panel_background":  "#FFFFFF",
                "card_background":   "#FFFFFF",

                # Text
                "text_color":        "#1F2937",
                "button_text_color": "#1F2937",
                "header_text_color": "#1F2937",
                "selected_text_color":"#FFFFFF",

                # Borders
                "border_color":      "#D1D5DB",
                "hover_border_color":"#3B82F6",

                # Buttons
                "button_background":        "#FFFFFF",
                "button_hover_background":  "#EEF2F7",
                "button_pressed_background":"#E5E7EB",

                # Table + headers
                "header_background":   "#F6F8FB",
                "alternate_background":"#EEF2F7",

                # Toolbar
                "toolbar_background": "#FFFFFF",

                # Sidebar
                "sidebar_background": "#F1F5F9",
                "sidebar_text_color": "#1F2937",
                "sidebar_hover":      "#E0E7FF",
                "sidebar_checked":    "#DBEAFE",

                # Accent
                "accent":       "#3B82F6",
                "accent_hover": "#2563EB",

                # Badge
                "badge_background": "#EF4444",
                "badge_text":       "#FFFFFF",

                # Inputs
                "input_background": "#FFFFFF",

                # Scrollbars
                "scroll_track":        "#E5E7EB",
                "scroll_handle":       "#CBD5E1",
                "scroll_handle_hover": "#94A3B8",

                # Status
                "selected_background": "#3B82F6",
                "success": "#16A34A",
                "error": "#DC2626",
            },


            # ------------------------------------------------------------------
            # MidnightClay – teal on dark
            # ------------------------------------------------------------------
            "MidnightClay": {
                "card_background": "#262632",  # Dark gray
                "text_color": "#F5F7FA",
                "border_color": "#181820",  # Darker gray
                "hover_border_color": "#4DB6AC",
                "button_background": "#181820",
                "button_text_color": "#F5F7FA",
                "button_hover_background": "#4DB6AC",
                "button_pressed_background": "#121218",  # Darkest
                "header_background": "#121218",
                "header_text_color": "#F5F7FA",
                "selected_background": "#00BCA9",  # Bright teal
                "selected_text_color": "#121218",
                "alternate_background": "#2E2E3A",  # 10% lighter gray
                "toolbar_background": "#181820",
                "sidebar_background": "#0F0F14",  # Very dark gray
                "sidebar_text_color": "#F5F7FA",
                "sidebar_hover": "rgba(0,188,170,0.25)",
                "sidebar_checked": "rgba(0,188,170,0.35)",
                "badge_background": "#00BCA9",
                "badge_text_color": "#FFFFFF",
                "window_background": "#0F0F14",
                "panel_background": "#181820",
                "accent": "#00BCA9",
                "accent_hover": "#33C9B8",
                "scroll_track": "#181820",
                "scroll_handle": "#00BCA9",
                "scroll_handle_hover": "#33C9B8",
            },

            # ------------------------------------------------------------------
            # Zenith Neutral – blue-gray professional
            # ------------------------------------------------------------------
            "Zenith Neutral": {
                "card_background": "#34495E",  # Blue-gray
                "text_color": "#ECF0F1",
                "border_color": "#2C3E50",  # Darker blue-gray
                "hover_border_color": "#1ABC9C",
                "button_background": "#2C3E50",
                "button_text_color": "#ECF0F1",
                "button_hover_background": "#1ABC9C",
                "button_pressed_background": "#1B2A38",  # Darkest
                "header_background": "#1B2A38",
                "header_text_color": "#ECF0F1",
                "selected_background": "#1ABC9C",  # Teal accent
                "selected_text_color": "#1B2A38",
                "alternate_background": "#3D566E",  # 10% lighter blue-gray
                "toolbar_background": "#2C3E50",
                "sidebar_background": "#14202C",  # Very dark blue-gray
                "sidebar_text_color": "#ECF0F1",
                "sidebar_hover": "rgba(26,188,156,0.25)",
                "sidebar_checked": "rgba(26,188,156,0.40)",
                "badge_background": "#1ABC9C",
                "badge_text": "#FFFFFF",
                "accent": "#1ABC9C",
                "accent_hover": "#48E0C3",
                "scroll_track": "#2C3E50",
                "scroll_handle": "#1ABC9C",
                "scroll_handle_hover": "#48E0C3",
                "input_background": "#2C3E50",
                "hover": "rgba(255,255,255,0.05)",
                "selection": "#1ABC9C",
                "statusbar_background": "#2C3E50",
                "window_background": "#14202C",
                "panel_background": "#2C3E50",
            }
        }

        # Pick theme or fallback to Dark as default
        theme_specific = THEMES.get(self.current_theme, THEMES["Dark"])

        # Merge active theme with the master template (fills any missing keys)
        merged = {**MainWindow.THEME_BASE, **theme_specific}

        return merged

    def show_task_details(self, task):
        details_dialog = QDialog(self)
        details_dialog.setWindowTitle("Task Details")
        details_dialog.setFixedSize(400, 300)

        layout = QVBoxLayout(details_dialog)

        title_label = QLabel(f"<b>Title:</b> {task[3]}")
        due_date_label = QLabel(f"<b>Due Date:</b> {task[9]}")
        status_label = QLabel(f"<b>Status:</b> {task[10]}")
        comments_label = QLabel(f"<b>Comments:</b> {task[11] if task[11] else 'No comments available.'}")

        layout.addWidget(title_label)
        layout.addWidget(due_date_label)
        layout.addWidget(status_label)
        layout.addWidget(comments_label)

        close_button = QPushButton("Close")
        close_button.clicked.connect(details_dialog.close)
        layout.addWidget(close_button)

        details_dialog.exec_()

    def update_steps(self, task_id, steps_list_widget):
        steps = []
        total_steps = steps_list_widget.count()
        completed_steps = 0

        for index in range(total_steps):
            item = steps_list_widget.item(index)
            step_data = item.data(Qt.UserRole)
            step_data["completed"] = item.checkState() == Qt.Checked

            if step_data["completed"]:
                step_data["completed_date"] = QDateTime.currentDateTime().toString("yyyy-MM-dd HH:mm:ss")
                item.setText(f"{step_data['name']} (Completed on {step_data['completed_date']})")
                completed_steps += 1
            else:
                step_data.pop("completed_date", None)
                item.setText(step_data["name"])

            steps.append(step_data)

        steps_json = json.dumps(steps)
        progress = int((completed_steps / total_steps) * 100) if total_steps > 0 else 0

        try:
            execute_query("UPDATE tasks SET steps=?, progress=? WHERE task_id=?", (steps_json, progress, task_id))
            logging.info(f"Steps and progress updated for task {task_id}.")
        except sqlite3.Error as e:
            logging.error(f"Error updating steps and progress for task {task_id}: {e}")

        self.load_tasks()
        self.update_dashboard()

    def create_reminder_widget(self, reminder):
        reminder_widget = QGroupBox()
        reminder_widget.setStyleSheet("""
            QGroupBox {
                background-color: #2E3440;
                color: white;
                border: 2px solid #4C566A;
                border-radius: 10px;
                padding: 10px;
                margin: 5px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 3px;
            }
        """)
        reminder_layout = QVBoxLayout()
        reminder_widget.setLayout(reminder_layout)

        reminder_date_label = QLabel(f"Reminder Date: {reminder[2]}")
        reminder_date_label.setStyleSheet("font-size: 14px; color: white;")
        reminder_layout.addWidget(reminder_date_label)

        message_label = QLabel(f"Message: {reminder[3]}")
        message_label.setStyleSheet("font-size: 14px; color: white;")
        reminder_layout.addWidget(message_label)

        return reminder_widget


    def upload_document(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Upload Document", "", "PDF or Word Files (*.pdf *.docx)")
        if file_path:
            task_name = self.task_name_input.text().strip()
            if task_name:
                file_extension = os.path.splitext(file_path)[1]
                unique_filename = f"{task_name.replace(' ', '_')}{file_extension}"
                save_path = os.path.join("documents", unique_filename)
                os.makedirs("documents", exist_ok=True)
                shutil.copy(file_path, save_path)
                self.document_path = save_path
            else:
                show_popup("Please enter a task name before uploading a document.")

    def add_standard_step(self):
        step = self.standard_steps_combo.currentText()
        if step:
            self.steps_list.addItem(step)

    def add_custom_step(self):
        step = self.custom_step_input.text().strip()
        if step:
            self.steps_list.addItem(step)
            self.custom_step_input.clear()

    def remove_selected_step(self):
        selected_item = self.steps_list.currentItem()
        if selected_item:
            self.steps_list.takeItem(self.steps_list.row(selected_item))

    
    def calculate_reminder_date(self, due_date_str, offset_days):
        """
        Calculate a reminder date based on the due date and an offset.
        
        Args:
            due_date_str (str): The due date in "yyyy-MM-dd" format.
            offset_days (int): The number of days to offset from the due date (e.g., -10 for 10 days before).
        
        Returns:
            str: The reminder date in "yyyy-MM-dd" format.
        """
        due_date = QDate.fromString(due_date_str, "yyyy-MM-dd")
        reminder_date = due_date.addDays(offset_days)
        return reminder_date.toString("yyyy-MM-dd")
    
                
    def handle_past_due_tasks(self):
        """
        New simplified past-due handler:
        - No recalculation
        - No updating future instances
        - No resetting steps or statuses
        - Only flags tasks as 'Past Due' and notifies the user
        """
        logging.info("handle_past_due_tasks called")

        try:
            today = QDate.currentDate().toString("yyyy-MM-dd")

            # Find all tasks that are overdue and not completed
            past_due_tasks = execute_query("""
                SELECT task_id, task_name, due_date, status
                FROM tasks
                WHERE due_date < ?
                AND status IN ('Pending', 'In Progress')
            """, (today,))

            for task_id, task_name, due_date, status in past_due_tasks:

                # Update the task status to "Past Due"
                execute_query("""
                    UPDATE tasks
                    SET status = 'Past Due'
                    WHERE task_id = ?
                """, (task_id,))

                # Build notification message
                notification_message = (
                    f"Task '{task_name}' is PAST DUE (Due: {due_date}).\n"
                    f"Please complete it as soon as possible."
                )

                # Add to notifications list
                self.notifications.append((task_name, due_date, notification_message))

                # Update notifications UI
                self.update_notifications_table()

                # Show a popup-style notification
                show_notification(notification_message)

                logging.info(f"Past due flagged: {task_name} (ID: {task_id})")

        except Exception as e:
            logging.error(f"Error in handle_past_due_tasks: {e}")


    # Helper function to calculate reminder dates
    def calculate_reminder_date(self, due_date_str, days_before):
        due_date = QDate.fromString(due_date_str, "yyyy-MM-dd")
        reminder_date = due_date.addDays(days_before)
        return reminder_date.toString("yyyy-MM-dd")

    def refresh_task_list(self):
        """
        Refresh the weekly task list so it looks exactly like a clean app open:
        priority → active → completed, with all coloring and previews.
        """
        try:
            # Disable sorting so our SQL order is not overridden
            self.task_table.setSortingEnabled(False)

            # Reload the SQL-sorted data
            self.load_tasks()

            # Clear any user-selected sorting column
            header = self.task_table.horizontalHeader()
            header.setSortIndicator(-1, Qt.AscendingOrder)
            header.setSortIndicatorShown(False)

            # Re-enable sorting for user interaction
            self.task_table.setSortingEnabled(True)

            # Update dashboard
            if hasattr(self, "dashboard_tab"):
                self.dashboard_tab.update_dashboard()

        except Exception as e:
            print(f"Error refreshing task list: {e}")


    def refresh_everything(self):
        """Globally refresh all UI layers after any task or quick task changes."""
        try:
            # 🚨 Apply the same fix to the global refresh
            self.task_table.setSortingEnabled(False)
            
            # MAIN WEEKLY TASK TABLE
            self.load_tasks()
            self.handle_past_due_tasks()

            # 🚨 RE-ENABLE sorting
            self.task_table.setSortingEnabled(True)

            # QUICK TASKS TAB
            if hasattr(self, "quick_tasks_tab"):
                try:
                    self.quick_tasks_tab.load_quick_tasks()
                except Exception as e:
                    logging.error(f"Quick Tasks refresh error: {e}")

            # WEEKLY PLAN TAB
            if hasattr(self, "weekly_plan_tab"):
                try:
                    self.weekly_plan_tab.load_weekly_plan()
                    self.weekly_plan_tab.load_available_tasks()
                    self.weekly_plan_tab.rollover_incomplete_tasks()
                    self.weekly_plan_tab.inject_weekly_recurring_tasks()
                except Exception as e:
                    logging.error(f"Weekly Plan refresh error: {e}")

            # CALENDAR REFRESH — SUPPORT BOTH NAMES
            cal = None
            if hasattr(self, "calendar_page"):
                cal = self.calendar_page
            elif hasattr(self, "calendar_widget"):
                cal = self.calendar_widget

            if cal:
                try:
                    cal.load_tasks()
                    cal.build_calendar()
                except Exception as e:
                    logging.error(f"Calendar refresh error: {e}")



            # DASHBOARD
            if hasattr(self, "dashboard_tab"):
                try:
                    self.dashboard_tab.update_dashboard()
                except Exception as e:
                    logging.error(f"Dashboard refresh error: {e}")

        except Exception as e:
            logging.error(f"Global refresh error: {e}")
            
    def set_task_reminders(self, task_id, due_date):
        try:
            due_date_obj = datetime.strptime(due_date, "%Y-%m-%d")
            reminder_10_days = (due_date_obj - timedelta(days=10)).strftime("%Y-%m-%d")
            reminder_5_days = (due_date_obj - timedelta(days=5)).strftime("%Y-%m-%d")
            reminder_3_days = (due_date_obj - timedelta(days=3)).strftime("%Y-%m-%d")
            reminder_1_day = (due_date_obj - timedelta(days=1)).strftime("%Y-%m-%d")

            execute_query('''UPDATE tasks 
                            SET reminder_10_days=?, reminder_5_days=?, reminder_3_days=?, reminder_1_day=?
                            WHERE task_id=?''',
                        (reminder_10_days, reminder_5_days, reminder_3_days, reminder_1_day, task_id))
            logging.info(f"Reminders set for task ID {task_id}.")
        except sqlite3.Error as e:
            logging.error(f"Error setting task reminders: {e}")

    def send_completion_email(self, task_name, completed_date):
        try:
            result = execute_query("SELECT username FROM users WHERE user_id=?", (self.user_id,))
            if not result:
                logging.error("No user found with the given user_id.")
                return

            email = result[0][0]

            if not email:
                logging.error("No email (username) found for the user.")
                return

            sender_email = "i"
            sender_password = "your_app_password"
            subject = f"Task Completed: {task_name}"
            body = f"""
                Your task "{task_name}" has been marked as completed on {completed_date}.

                Thank you for using the Dynamic Filing Tracker!
            """

            msg = MIMEMultipart()
            msg['From'] = sender_email
            msg['To'] = email
            msg['Subject'] = subject
            msg.attach(MIMEText(body, 'plain'))

            with smtplib.SMTP("smtp.gmail.com", 587) as server:
                server.starttls()
                server.login(sender_email, sender_password)
                server.sendmail(sender_email, email, msg.as_string())
                logging.info(f"Completion email sent to {email}")
        except Exception as e:
            logging.error(f"Error sending completion email: {e}")

    def delete_task(self):
        selected_row = self.task_table.currentRow()
        if selected_row < 0:
            QMessageBox.warning(self, "Error", "Please select a task to delete.")
            return

        # Retrieve task_id
        task_id_item = self.task_table.item(selected_row, 0)
        if not task_id_item:
            QMessageBox.warning(self, "Error", "Invalid task ID.")
            return

        task_id = int(task_id_item.text())

        # Fetch the full task row
        task = self.get_task_by_id(task_id)
        if not task:
            QMessageBox.warning(self, "Error", "Task not found in database.")
            return

        series_id = task[2]  # ✅ correct index for series_id
        frequency = task[5]  # ✅ task_type = 4, frequency = 5 in your DB

        # -----------------------------------------------------------
        # ✅ If NON-recurring → skip popup, delete only this instance
        # -----------------------------------------------------------
        if frequency == "None" or not series_id:
            self._delete_single_instance(task_id)
            return

        # -----------------------------------------------------------
        # ✅ RECURRING → Ask user what they want
        # -----------------------------------------------------------
        msg = QMessageBox(self)
        msg.setWindowTitle("Delete Task")
        msg.setText("This is part of a recurring series.\nWhat would you like to delete?")
        msg.setIcon(QMessageBox.Question)

        delete_one_btn = msg.addButton("Delete ONLY this instance", QMessageBox.AcceptRole)
        delete_all_btn = msg.addButton("Delete ALL instances in series", QMessageBox.DestructiveRole)
        cancel_btn     = msg.addButton("Cancel", QMessageBox.RejectRole)

        msg.exec()

        if msg.clickedButton() == delete_one_btn:
            self._delete_single_instance(task_id)
            return

        elif msg.clickedButton() == delete_all_btn:
            self._delete_entire_series(series_id)
            return

        else:
            return  # cancel

    def _delete_single_instance(self, task_id):
        try:
            execute_query("DELETE FROM tasks WHERE task_id=?", (task_id,))
            self.load_tasks()
            self.update_dashboard()
            QMessageBox.information(self, "Success", "Task instance deleted.")
        except sqlite3.Error as e:
            logging.error(f"Error deleting task: {e}")
            QMessageBox.warning(self, "Error", f"Error deleting task: {e}")

    def _delete_entire_series(self, series_id):
        try:
            execute_query("DELETE FROM tasks WHERE series_id=?", (series_id,))
            self.load_tasks()
            self.update_dashboard()
            QMessageBox.information(self, "Success", "All recurring instances deleted.")
        except sqlite3.Error as e:
            logging.error(f"Error deleting series: {e}")
            QMessageBox.warning(self, "Error", f"Error deleting series: {e}")



    def skip_task(self, task_id):
        try:
            execute_query("UPDATE tasks SET last_occurrence=? WHERE task_id=?", 
                        (QDateTime.currentDateTime().toString("yyyy-MM-dd"), task_id))
            self.load_tasks()
            show_popup("Task skipped successfully!")
        except sqlite3.Error as e:
            logging.error(f"Error skipping task: {e}")

    def create_note_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Note")
        layout = QFormLayout()

        self.task_id_combo = QComboBox()
        self.task_id_combo.addItems(self.get_task_names())
        layout.addRow("Task/Filing:", self.task_id_combo)

        self.note_input = QTextEdit()
        layout.addRow("Note:", self.note_input)

        save_button = QPushButton("Save")
        save_button.clicked.connect(lambda: self.save_note(dialog))
        layout.addRow(save_button)

        dialog.setLayout(layout)
        return dialog

    def get_task_names(self):
        try:
            tasks = execute_query("SELECT task_name FROM tasks WHERE user_id=?", (self.user_id,))
            return [task[0] for task in tasks]
        except sqlite3.Error as e:
            logging.error(f"Error fetching task names: {e}")
            return []


    def update_weekly_tasks(self):
        today = QDate.currentDate()
        if today.dayOfWeek() == 7:
            self.todo_tab.load_todo_tasks()


class LoginWidget(QWidget):
    def __init__(self, on_login_success):
        super().__init__()
        self.on_login_success = on_login_success  # Callback for successful login
        self.settings = QSettings("YourCompany", "DataAnalystAssistant")  # For Remember Me
        self.init_ui()
        self.load_remember_me()

    def init_ui(self):
        # Main layout
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(20)
        self.layout.setContentsMargins(40, 40, 40, 40)

        # Set a bold black-and-white background
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor(255, 255, 255))  # White background
        self.setPalette(palette)

        # Title Label
        title_label = QLabel("Analysist")
        title_label.setFont(QFont("Montserrat", 30, QFont.Bold))  # Larger and bolder font
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("""
            color: black;
            margin-bottom: 30px;
            font-weight: bold;
            letter-spacing: 2px;  /* Adds spacing between letters for a modern look */
        """)
        self.layout.addWidget(title_label)

        # Email Input
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Enter your email (e.g., tdargenio@geico.com)")
        self.username_input.setStyleSheet("""
            QLineEdit {
                background-color: white;
                color: black;
                border: 2px solid black;
                border-radius: 10px;
                padding: 12px;
                font-size: 14px;
            }
            QLineEdit:focus {
                border: 2px solid #555555;
                background-color: #f0f0f0;
            }
        """)
        self.layout.addWidget(QLabel("Email:"))
        self.layout.addWidget(self.username_input)

        # Password Input
        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Enter your password")
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setStyleSheet("""
            QLineEdit {
                background-color: white;
                color: black;
                border: 2px solid black;
                border-radius: 10px;
                padding: 12px;
                font-size: 14px;
            }
            QLineEdit:focus {
                border: 2px solid #555555;
                background-color: #f0f0f0;
            }
        """)
        self.layout.addWidget(QLabel("Password:"))
        self.layout.addWidget(self.password_input)

        # Password Visibility Toggle
        self.show_password_checkbox = QCheckBox("Show Password")
        self.show_password_checkbox.setStyleSheet("color: black; font-size: 12px;")
        self.show_password_checkbox.toggled.connect(self.toggle_password_visibility)
        self.layout.addWidget(self.show_password_checkbox)

        # Remember Me Checkbox
        self.remember_me_checkbox = QCheckBox("Remember Me")
        self.remember_me_checkbox.setStyleSheet("color: black; font-size: 12px;")
        self.remember_me_checkbox.toggled.connect(self.save_remember_me)
        self.layout.addWidget(self.remember_me_checkbox)

        # Login Button
        self.login_button = QPushButton("Login")
        self.login_button.setStyleSheet("""
            QPushButton {
                background-color: black;
                color: white;
                border-radius: 10px;
                padding: 12px;
                font-size: 16px;
                font-weight: bold;
                border: none;
            }
            QPushButton:hover {
                background-color: #333333;
            }
            QPushButton:pressed {
                background-color: #555555;
            }
        """)
        self.login_button.clicked.connect(self.login)
        self.layout.addWidget(self.login_button)

        # Signup Button
        self.signup_button = QPushButton("Sign Up")
        self.signup_button.setStyleSheet("""
            QPushButton {
                background-color: white;
                color: black;
                border: 2px solid black;
                border-radius: 10px;
                padding: 12px;
                font-size: 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #f0f0f0;
            }
            QPushButton:pressed {
                background-color: #e0e0e0;
            }
        """)
        self.signup_button.clicked.connect(self.signup)
        self.layout.addWidget(self.signup_button)

        # Forgot Password Link
        self.forgot_password_label = QLabel("<a href='#' style='color: black; text-decoration: none;'>Forgot Password?</a>")
        self.forgot_password_label.setAlignment(Qt.AlignCenter)
        self.forgot_password_label.setOpenExternalLinks(False)
        self.forgot_password_label.linkActivated.connect(self.forgot_password)
        self.layout.addWidget(self.forgot_password_label)

        # Enable Enter key to login
        self.username_input.returnPressed.connect(self.login)
        self.password_input.returnPressed.connect(self.login)

    def toggle_password_visibility(self):
        """Toggle password visibility."""
        if self.show_password_checkbox.isChecked():
            self.password_input.setEchoMode(QLineEdit.Normal)
        else:
            self.password_input.setEchoMode(QLineEdit.Password)

    def save_remember_me(self):
        """Save the Remember Me state."""
        self.settings.setValue("remember_me", self.remember_me_checkbox.isChecked())

    def load_remember_me(self):
        """Load the Remember Me state."""
        remember_me = self.settings.value("remember_me", False, type=bool)
        self.remember_me_checkbox.setChecked(remember_me)

    def login(self):
        """Handle login logic."""
        username = self.username_input.text()
        password = self.password_input.text()
        try:
            conn = sqlite3.connect('dynamic_todo10.db')
            c = conn.cursor()
            c.execute("SELECT * FROM users WHERE username=?", (username,))
            user = c.fetchone()
            if user and self.check_password(password, user[2]):
                self.on_login_success(user[0])  # Pass the user_id to the callback
            else:
                QMessageBox.warning(self, "Login Failed", "Invalid email or password.")
        except sqlite3.Error as e:
            logging.error(f"Error during login: {e}")
            QMessageBox.critical(self, "Error", "An error occurred during login.")
        finally:
            conn.close()

    def signup(self):
        """Handle signup logic."""
        username = self.username_input.text()
        password = self.password_input.text()

        # Validate email format
        if not re.match(r"[^@]+@[^@]+\.[^@]+", username):
            QMessageBox.warning(self, "Invalid Email", "Please enter a valid email address.")
            return

        if not username or not password:
            QMessageBox.warning(self, "Missing Fields", "Email and password are required.")
            return

        try:
            conn = sqlite3.connect('dynamic_todo10.db')
            c = conn.cursor()

            # Check if the username (email) already exists
            c.execute("SELECT username FROM users WHERE username=?", (username,))
            if c.fetchone():
                QMessageBox.warning(self, "Email Exists", "Email already exists. Please use a different email.")
                return

            # Insert the new user with username as email
            c.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)",
                      (username, self.hash_password(password)))
            user_id = c.lastrowid  # Get the ID of the newly created user

            # Check if the user should be an admin (e.g., based on a specific email pattern)
            if username.endswith("@admin.com"):  # Example: All users with "@admin.com" are admins
                c.execute("INSERT INTO admins (user_id, is_admin) VALUES (?, ?)",
                          (user_id, True))

            conn.commit()
            QMessageBox.information(self, "Signup Successful", "Signup successful! Please login.")
        except sqlite3.Error as e:
            logging.error(f"Error during signup: {e}")
            QMessageBox.critical(self, "Error", f"An error occurred: {e}")
        finally:
            conn.close()

    def forgot_password(self):
        """Handle forgot password logic."""
        QMessageBox.information(self, "Forgot Password", "Forgot password functionality will be implemented here.")

    def hash_password(self, password):
        """Hash a password using bcrypt."""
        return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

    def check_password(self, password, hashed):
        """Check if a password matches the hashed password."""
        return bcrypt.checkpw(password.encode('utf-8'), hashed)

class LoginWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Login")
        self.setGeometry(100, 100, 400, 400)

        # Create the LoginWidget
        self.login_widget = LoginWidget(self.on_login_success)
        self.setCentralWidget(self.login_widget)

    def on_login_success(self, user_id):
        """Callback for successful login."""
        self.main_window = MainWindow(user_id)  # Open MainWindow
        self.main_window.show()
        self.close()

# Main Execution
if __name__ == '__main__':

    create_tables()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Bypass the login window and directly open the main GUI
    user_id = 1  # Simulate a logged-in user with ID 1
    main_window = MainWindow(user_id)  # Assuming MainWindow accepts user_id as a parameter
    main_window.show()
    sys.exit(app.exec())