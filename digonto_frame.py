"""The Digonto window: one look for every Digonto program (decided 2026-12-05).

- our own glass title bar: app icon + name on the left, three round buttons on the right
  (minimise, maximise: soft white; close: rose). On hover each shows its symbol.
- "smart transparency": the frame (title bar, tool bars, side panels) is dusk glass at the level set in
  Digonto Settings (~/.config/digonto/settings.json "glass_opacity", 94-100 %, default 94); the work area stays solid.
  Without blur behind the window (Windows, macOS, GNOME without blur) at least 97 %.
- menus: macOS and Digonto OS show them in the top bar of the screen; Ubuntu, Debian, Windows ... get them inside
  our title bar.
- light on resources: no timers, the settings file is only re-read when it changes (file watcher).

Use:  frame = digonto_frame.Frame(window, "Digonto SSH", icon)   (in the window's __init__, before show())
      digonto_frame.apply_theme(app)                              (once, after QApplication)
"""
import json
import math
import os
import shutil
import subprocess
import sys

from PySide6.QtCore import QEvent, QFileSystemWatcher, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QHBoxLayout, QLabel, QMenuBar, QPushButton, QSizePolicy,
                               QStyledItemDelegate, QWidget)

# ------------------------------------------------------------------------------------------------ colours --
NIGHT = "#1D1548"
GLASS_RGB = (40, 22, 64)          # the one glass colour of Digonto OS (windows, menus, dock, top bar)
SOLID = "#15102F"                 # solid work areas (lists, pages)
FIELD = "#100B26"                 # text fields
LINE = "#3B2F6B"
TEXT = "#F3EAF7"
MUTED = "#C9B6DA"
SOFT = "#9F8BB5"
AMBER = "#FFB347"
AMBER_LIGHT = "#FFD08A"
CORAL = "#FF7A59"
ROSE = "#E8577E"
PINK = "#FF6F8E"
SUN = "#FFB05A"
INK = "#2A1241"                   # dark text on the sunset (main action) buttons

MAC = sys.platform == "darwin"
WIN = sys.platform == "win32"


# ------------------------------------------------------------------------------------- glass level (94-100) --
def settings_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "digonto", "settings.json")


_glass = {"mtime": None, "value": 94}


def glass_percent():
    """the window transparency chosen in Digonto Settings: 94-100 %, default 94 (never below 94)"""
    p = settings_path()
    try:
        m = os.path.getmtime(p)
    except OSError:
        _glass.update(mtime=None, value=94)
        return 94
    if m != _glass["mtime"]:
        val = 94
        try:
            with open(p, encoding="utf-8") as f:
                val = int(json.load(f).get("glass_opacity", 94))
        except (OSError, ValueError, TypeError, AttributeError):
            val = 94
        _glass.update(mtime=m, value=max(94, min(100, val)))
    return _glass["value"]


def _is_gnome():
    return "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def _is_kde():
    return "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


_blur = {"gnome": None}


def blur_behind(win):
    """True when the desktop blurs what is behind our window (KDE on X11, GNOME with 'Blur my Shell')"""
    if MAC or WIN:
        return False
    if _is_gnome():
        if _blur["gnome"] is None:
            try:
                ext = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
                                     capture_output=True, text=True, timeout=2).stdout
                on = subprocess.run(["gsettings", "get", "org.gnome.shell.extensions.blur-my-shell.applications", "blur"],
                                    capture_output=True, text=True, timeout=2).stdout.strip()
                _blur["gnome"] = "blur-my-shell" in ext and on == "true"
            except (OSError, subprocess.SubprocessError):
                _blur["gnome"] = False
        return _blur["gnome"]
    if _is_kde() and QGuiApplication.platformName() == "xcb" and shutil.which("xprop"):
        try:
            subprocess.Popen(["xprop", "-id", str(int(win.winId())), "-f", "_KDE_NET_WM_BLUR_BEHIND_REGION", "32c",
                              "-set", "_KDE_NET_WM_BLUR_BEHIND_REGION", "0"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            return False
    return False


def reduce_motion():
    """animations off: GNOME 'Reduce animation' / 'enable-animations false', or DIGONTO_REDUCE_MOTION=1"""
    if os.environ.get("DIGONTO_REDUCE_MOTION") == "1":
        return True
    if _is_gnome() and shutil.which("gsettings"):
        try:
            out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
                                 capture_output=True, text=True, timeout=2).stdout.strip()
            return out == "false"
        except (OSError, subprocess.SubprocessError):
            return False
    return False


# ------------------------------------------------------------------------------------------- where menus go --
def _os_id():
    for p in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    if line.startswith("ID="):
                        return line.split("=", 1)[1].strip().strip('"').lower()
        except OSError:
            pass
    return ""


def menu_place(menus_elsewhere=False):
    """where the program's menus go:
    'native'  macOS menu bar - and Linux desktops with a global menu (Qt exports the menus there by itself);
    'topbar'  Digonto OS, for programs whose every command is also in the window (gear menu): the top bar's
              standard menus are enough there;
    'frame'   inside our title bar (Ubuntu, Debian, Windows, and Digonto OS while its top bar cannot show a
              program's own menus)"""
    forced = os.environ.get("DIGONTO_MENUS", "")
    if forced in ("native", "topbar", "frame"):
        return forced
    if MAC:
        return "native"
    if menus_elsewhere and sys.platform.startswith("linux") and _os_id() == "digonto" and _is_gnome():
        return "topbar"
    return "frame"


# ------------------------------------------------------------------------------------------------- icons --
def gear_pixmap(size=18, color=TEXT, width=2.0):
    """the plain Digonto gear (8 teeth, round hole) as an outline"""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2 * size / 24, 2 * size / 24)
    path = QPainterPath()
    teeth, r_out, r_in = 8, 10.0, 7.6
    pts = []
    for i in range(teeth):
        a0 = (i / teeth) * 2 * math.pi
        w = math.pi / teeth
        for ang, rad in ((a0 - w * 0.45, r_in), (a0 - w * 0.28, r_out), (a0 + w * 0.28, r_out), (a0 + w * 0.45, r_in)):
            pts.append((12 + rad * math.cos(ang), 12 + rad * math.sin(ang)))
    path.moveTo(*pts[0])
    for q in pts[1:]:
        path.lineTo(*q)
    path.closeSubpath()
    p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.drawEllipse(QRectF(8.8, 8.8, 6.4, 6.4))
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def gear_icon(size=18):
    ic = QIcon()
    ic.addPixmap(gear_pixmap(size, TEXT), QIcon.Normal, QIcon.Off)
    ic.addPixmap(gear_pixmap(size, AMBER), QIcon.Active, QIcon.Off)
    return ic


def stroke_icon(d, size=18, color=TEXT, width=2.0):
    """a 24x24 SVG path (stroke) as an icon - same family as the prototype"""
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"><path d="{d}"/></svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    r.render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


GLYPH = {
    "plus": "M12 5v14M5 12h14",
    "folder": "M3 7h6l2 2h10v10H3z",
    "terminal": "M5 8l4 4-4 4M12 17h7",
    "server": "M4 5h16v6H4zM4 13h16v6H4zM8 8h.01M8 16h.01",
    "lock": "M5 11h14v10H5zM8 11V8a4 4 0 0 1 8 0v3",
    "user": "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6",
    "signout": "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
    "search": "M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0M20 20l-4-4",
    "pen": "M14 4l6 6-11 11H3v-6z",
    "trash": "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13",
    "connect": "M5 12h14M13 6l6 6-6 6",
    "key": "M15 7a4 4 0 1 1-3.5 6L5 19.5V22H2v-3l6.5-6.5A4 4 0 0 1 15 7z",
}


# ----------------------------------------------------------------------------------------------- the theme --
def dark_palette():
    p = QPalette()
    for role, col in ((QPalette.Window, NIGHT), (QPalette.WindowText, TEXT), (QPalette.Base, FIELD),
                      (QPalette.AlternateBase, "#1A1438"), (QPalette.Text, TEXT), (QPalette.Button, "#241A4A"),
                      (QPalette.ButtonText, TEXT), (QPalette.Highlight, "#C2395C"), (QPalette.HighlightedText, "#FFFFFF"),
                      (QPalette.ToolTipBase, "#241A4A"), (QPalette.ToolTipText, TEXT), (QPalette.Link, AMBER),
                      (QPalette.LinkVisited, AMBER_LIGHT), (QPalette.PlaceholderText, "#8F7AA8"),
                      (QPalette.BrightText, "#FFFFFF"), (QPalette.Light, "#4A3A7A"), (QPalette.Midlight, "#3B2F6B"),
                      (QPalette.Mid, "#2E2456"), (QPalette.Dark, "#120C2C"), (QPalette.Shadow, "#000000")):
        p.setColor(role, QColor(col))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor("#7E6F98"))
    return p


THEME_QSS = f"""
QWidget {{ color: {TEXT}; }}
QMainWindow {{ background: transparent; }}
QDialog, QMessageBox, QInputDialog, QFileDialog {{ background: {NIGHT}; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: #241A4A; color: {TEXT}; border: 1px solid rgba(255,255,255,0.18); padding: 5px 8px; border-radius: 6px; }}
QMenuBar {{ background: transparent; color: {TEXT}; spacing: 2px; }}
QMenuBar::item {{ background: transparent; padding: 5px 10px; border-radius: 6px; }}
QMenuBar::item:selected, QMenuBar::item:pressed {{ background: rgba(255,255,255,0.10); }}
QMenu {{ background: #241A4A; color: {TEXT}; border: 1px solid rgba(255,255,255,0.14); border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 6px; background: transparent; }}
QMenu::item:selected {{ background: rgba(255,179,71,0.18); color: {AMBER_LIGHT}; }}
QMenu::item:disabled {{ color: #7E6F98; }}
QMenu::separator {{ height: 1px; background: rgba(255,255,255,0.10); margin: 5px 8px; }}
QPushButton {{ background: transparent; color: {TEXT}; border: 1px solid rgba(255,255,255,0.18); border-radius: 8px;
               padding: 6px 14px; min-height: 18px; }}
QPushButton:hover {{ background: rgba(255,255,255,0.08); }}
QPushButton:pressed {{ background: rgba(255,255,255,0.14); }}
QPushButton:disabled {{ color: #7E6F98; border-color: rgba(255,255,255,0.08); }}
QPushButton:checked, QPushButton[amber="true"] {{ background: rgba(255,179,71,0.16); border-color: {AMBER}; color: {AMBER_LIGHT}; }}
QPushButton[primary="true"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {PINK}, stop:1 {SUN});
               color: {INK}; border: 1px solid {PINK}; font-weight: 700; padding: 8px 20px; }}
QPushButton[primary="true"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #FF86A1, stop:1 #FFC273); }}
QPushButton[primary="true"]:disabled {{ background: #5A3A66; border-color: #5A3A66; color: #B9A6C9; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 4px; color: {TEXT}; }}
QToolButton:hover {{ background: rgba(255,255,255,0.08); }}
QToolButton:checked {{ background: rgba(255,179,71,0.16); border-color: {AMBER}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QKeySequenceEdit, QDateEdit, QTimeEdit {{
               background: {FIELD}; color: {TEXT}; border: 1px solid {LINE}; border-radius: 8px; padding: 6px 8px;
               selection-background-color: #C2395C; selection-color: white; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {AMBER}; }}
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled {{ color: #7E6F98; border-color: #2A2250; }}
QComboBox {{ background: {FIELD}; color: {TEXT}; border: 1px solid {LINE}; border-radius: 8px; padding: 6px 10px; }}
QComboBox:focus {{ border: 1px solid {AMBER}; }}
QComboBox::drop-down {{ border: 0; width: 24px; }}
QComboBox QAbstractItemView {{ background: #241A4A; color: {TEXT}; border: 1px solid rgba(255,255,255,0.14);
               selection-background-color: rgba(255,179,71,0.18); selection-color: {AMBER_LIGHT}; outline: 0; }}
QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 0 8px; }}
QCheckBox, QRadioButton {{ background: transparent; spacing: 8px; }}
QGroupBox {{ background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.10); border-radius: 10px;
               margin-top: 16px; padding: 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; color: {AMBER_LIGHT}; }}
QTabWidget::pane {{ border: 0; background: transparent; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 6px 12px; margin-right: 4px;
               border: 1px solid rgba(255,255,255,0.20); border-bottom: 0;
               border-top-left-radius: 8px; border-top-right-radius: 8px; }}
QTabBar::tab:selected {{ background: {SOLID}; color: {TEXT}; border-color: rgba(255,255,255,0.26); }}
QTabBar::tab:hover:!selected {{ background: rgba(255,255,255,0.05); }}
QTabBar::tab:bottom {{ border: 1px solid rgba(255,255,255,0.20); border-top: 0; border-radius: 0;
               border-bottom-left-radius: 8px; border-bottom-right-radius: 8px; }}
QPushButton#dgNewTab, QToolButton#dgNewTab {{ padding: 0; background: transparent; min-width: 34px; max-width: 34px;
               min-height: 32px; max-height: 32px; border: 1px solid rgba(255,255,255,0.20); border-bottom: 0;
               border-top-left-radius: 8px; border-top-right-radius: 8px; border-bottom-left-radius: 0; border-bottom-right-radius: 0; }}
QPushButton#dgNewTab:hover, QToolButton#dgNewTab:hover {{ background: rgba(255,255,255,0.05); }}
QPushButton#dgNewTabBottom {{ padding: 0; background: transparent; min-width: 34px; max-width: 34px;
               min-height: 30px; max-height: 30px; border: 1px solid rgba(255,255,255,0.20); border-top: 0;
               border-bottom-left-radius: 8px; border-bottom-right-radius: 8px; border-top-left-radius: 0; border-top-right-radius: 0; }}
QPushButton#dgNewTabBottom:hover {{ background: rgba(255,255,255,0.05); }}
QTreeView, QTreeWidget, QListView, QListWidget, QTableView, QTableWidget {{
               background: {SOLID}; color: {TEXT}; alternate-background-color: #1A1438; border: 1px solid rgba(255,255,255,0.10);
               border-radius: 8px; gridline-color: rgba(255,255,255,0.08); outline: 0; }}
QTreeView::item, QListView::item {{ padding: 4px 2px; }}
QTreeView::item:selected, QListView::item:selected, QTableView::item:selected {{ background: rgba(255,179,71,0.18); color: {AMBER_LIGHT}; }}
QTreeView::item:hover, QListView::item:hover {{ background: rgba(255,255,255,0.05); }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {NIGHT}; color: {MUTED}; border: 0; border-right: 1px solid rgba(255,255,255,0.08);
               border-bottom: 1px solid rgba(255,255,255,0.08); padding: 6px 8px; font-weight: 600; }}
QProgressBar {{ border: 1px solid {LINE}; border-radius: 6px; text-align: center; background: {FIELD}; color: {TEXT}; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {PINK}, stop:1 {SUN}); border-radius: 5px; }}
QSlider::groove:horizontal {{ height: 4px; background: rgba(255,255,255,0.15); border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {AMBER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,0.20); min-height: 30px; border-radius: 4px; margin: 2px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(255,255,255,0.32); }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: rgba(255,255,255,0.20); min-width: 30px; border-radius: 4px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: rgba(255,255,255,0.08); }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QStatusBar {{ background: transparent; color: {MUTED}; }}
QWidget#dgTitle {{ background: transparent; border-bottom: 1px solid rgba(255,255,255,0.10); }}
QLabel#dgTitleName {{ font-weight: 600; font-size: 14px; }}
QLabel#dgTitleSub {{ color: #BBA6CF; font-size: 12px; }}
QLabel#dgSection {{ color: #BBA6CF; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
QLabel#dgMuted {{ color: {MUTED}; }}
QWidget#dgSolid {{ background: {SOLID}; }}
"""


class _ComboFix(QObject):
    """styled drop-down lists need a styled delegate to paint their selected row properly"""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Polish and isinstance(obj, QComboBox) and not obj.property("_fx"):
            obj.setProperty("_fx", True)
            obj.setItemDelegate(QStyledItemDelegate(obj))
        return False


def _close_qss():
    """a small round x on every tab: soft, rose on hover"""
    import tempfile
    d = os.path.join(tempfile.gettempdir(), "digonto-ui-dark")
    try:
        os.makedirs(d, exist_ok=True)
        out = {}
        for name, bg, fg in (("close", None, "#A897C0"), ("close_hover", "#E8577E", "#FFFFFF")):
            pm = QPixmap(32, 32)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            if bg:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(bg))
                p.drawEllipse(1, 1, 30, 30)
            p.setPen(QPen(QColor(fg), 3.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(11, 11, 21, 21)
            p.drawLine(21, 11, 11, 21)
            p.end()
            path = os.path.join(d, name + ".png")
            pm.save(path)
            out[name] = path.replace("\\", "/")
        return ("QTabBar::close-button { image:url(%s); subcontrol-position:right; margin:2px; width:14px; height:14px; }"
                "QTabBar::close-button:hover { image:url(%s); }" % (out["close"], out["close_hover"]))
    except Exception:  # noqa: BLE001
        return ""


def _indicator_qss():
    """visible tick boxes and round radio buttons on the dark look (a drawn tick, amber when on)"""
    import tempfile
    d = os.path.join(tempfile.gettempdir(), "digonto-ui-dark")
    try:
        os.makedirs(d, exist_ok=True)
        pm = QPixmap(36, 36)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(INK), 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(9, 18.5), QPointF(15.5, 25), QPointF(27, 11)])
        p.end()
        tick = os.path.join(d, "tick.png")
        pm.save(tick)
        tick = tick.replace("\\", "/")
    except Exception:  # noqa: BLE001
        return ""
    return (f"QCheckBox::indicator, QGroupBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; "
            f"border: 1px solid #6E5C9E; background: {FIELD}; }}"
            f"QCheckBox::indicator:hover {{ border-color: {AMBER}; }}"
            f"QCheckBox::indicator:checked, QGroupBox::indicator:checked {{ background: {AMBER}; border-color: {AMBER}; image: url({tick}); }}"
            f"QCheckBox::indicator:disabled {{ border-color: #3B2F6B; }}"
            f"QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 8px; border: 1px solid #6E5C9E; background: {FIELD}; }}"
            f"QRadioButton::indicator:checked {{ border: 5px solid {AMBER}; background: {INK}; }}"
            "QSpinBox, QDoubleSpinBox { padding-right: 6px; }"
            "QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button "
            "{ width: 0; border: 0; }")


def apply_theme(app):
    """the dark Digonto look for the whole program"""
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    app.setStyleSheet(THEME_QSS + _close_qss() + _indicator_qss())
    if not hasattr(app, "_dg_combofix"):
        app._dg_combofix = _ComboFix(app)
        app.installEventFilter(app._dg_combofix)


def primary(button):
    """the main action of a page: the sunset gradient"""
    button.setProperty("primary", True)
    button.style().unpolish(button)
    button.style().polish(button)
    return button


def amber(button):
    """a featured / active button: amber tint"""
    button.setProperty("amber", True)
    button.style().unpolish(button)
    button.style().polish(button)
    return button


def section(text):
    lab = QLabel(text.upper())
    lab.setObjectName("dgSection")
    return lab


def tool_button(icon, tip, text=""):
    b = QPushButton(text)
    if icon is not None:
        b.setIcon(icon)
        b.setIconSize(QSize(16, 16))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    if not text:
        b.setFixedSize(34, 32)
        b.setStyleSheet("padding: 0;")
    else:
        b.setFixedHeight(32)
    return b


def new_tab_button(callback=None, tip="New tab", bottom=False):
    """the + right after the last tab: a small tab of its own (the same in every Digonto program);
    bottom=True for tabs that hang below their page (Sheets)"""
    b = QPushButton()
    b.setObjectName("dgNewTabBottom" if bottom else "dgNewTab")
    b.setIcon(stroke_icon("M12 4.5v15M4.5 12h15", 20, "#B8A8CF", 2.0))
    b.setIconSize(QSize(20, 20))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    if callback is not None:
        b.clicked.connect(callback)
    return b


class CornerClose(QAbstractButton):
    """the x of a tab, in the tab's top-right corner: the same distance from the top and from the right edge"""

    SIZE = 17                     # the x itself
    GAP = 6                       # from the tab's top edge and right edge (to the drawn x)

    def __init__(self, callback=None, tip="Close tab"):
        super().__init__()
        self.setFixedSize(26, 30)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_Hover, True)
        if callback is not None:
            self.clicked.connect(callback)

    def _box(self):
        """where the x goes, in this button's coordinates"""
        from PySide6.QtWidgets import QTabBar
        bar = self.parentWidget()
        x0 = self.width() - self.SIZE - 2
        y0 = 2
        if isinstance(bar, QTabBar):
            for i in range(bar.count()):
                if bar.tabButton(i, QTabBar.RightSide) is self:
                    r = bar.tabRect(i)
                    top = r.top() + int(bar.property("dg_tab_top") or 8)        # the visible tab starts below its margin
                    right = r.right() - int(bar.property("dg_tab_right") or 4)
                    k = self.SIZE * 0.3                       # half the drawn x
                    gx = right - self.GAP - k - self.SIZE / 2 - 1  # the x itself: GAP from the right edge ...
                    gy = top + self.GAP + k - self.SIZE / 2 - 1    # ... and the same GAP from the top edge
                    x0, y0 = gx - self.x(), gy - self.y()
                    break
        return QRectF(x0, y0, self.SIZE, self.SIZE)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        b = self._box()
        hover = self.underMouse()
        if hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(ROSE))
            p.drawEllipse(b)
        c = QColor("#FFFFFF") if hover else QColor("#B8A8CF")
        p.setPen(QPen(c, 1.8, Qt.SolidLine, Qt.RoundCap))
        k = self.SIZE * 0.3
        cx, cy = b.center().x(), b.center().y()
        p.drawLine(QPointF(cx - k, cy - k), QPointF(cx + k, cy + k))
        p.drawLine(QPointF(cx + k, cy - k), QPointF(cx - k, cy + k))

    def hitButton(self, pos):
        return self._box().adjusted(-3, -3, 3, 3).contains(QPointF(pos))

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class _Snug(QObject):
    def eventFilter(self, bar, ev):
        if ev.type() in (QEvent.LayoutRequest, QEvent.Polish, QEvent.Show):
            w = bar.sizeHint().width()
            if bar.maximumWidth() != w:
                bar.setMaximumWidth(w)
        return False


def snug_tabs(bar):
    """the tab bar is exactly as wide as its tabs, so the + sits right after the last one"""
    f = _Snug(bar)
    bar.installEventFilter(f)
    bar._dg_snug = f
    bar.setMaximumWidth(bar.sizeHint().width())
    return bar


def gear_button(tip="Settings"):
    b = tool_button(gear_icon(18), tip)
    b.setIconSize(QSize(18, 18))
    return b


# ---------------------------------------------------------------------------------------- window buttons --
class Dot(QAbstractButton):
    """one round window button; its symbol shows on hover"""

    def __init__(self, kind, tip):
        super().__init__()
        self.kind = kind
        self.setFixedSize(QSize(22, 22))
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_Hover, True)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hover = self.underMouse()
        c = QColor(ROSE) if self.kind == "close" else QColor(255, 255, 255, 110 if hover else 64)
        if self.kind == "close" and hover:
            c = QColor("#F06E96")
        cx, cy, r = self.width() / 2, self.height() / 2, 7
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(cx, cy), r, r)
        if hover:
            p.setPen(QPen(QColor(NIGHT), 1.5, Qt.SolidLine, Qt.RoundCap))
            if self.kind == "min":
                p.drawLine(QPointF(cx - 3.2, cy), QPointF(cx + 3.2, cy))
            elif self.kind == "max":
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(cx - 3, cy - 3, 6, 6))
            else:
                p.drawLine(QPointF(cx - 2.8, cy - 2.8), QPointF(cx + 2.8, cy + 2.8))
                p.drawLine(QPointF(cx + 2.8, cy - 2.8), QPointF(cx - 2.8, cy + 2.8))

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class TitleBar(QWidget):
    """icon · name · subtitle · (menus) ........ – □ ×   ; drag = move, double-click = maximise"""

    def __init__(self, win, name, icon):
        super().__init__()
        self.win = win
        self.setObjectName("dgTitle")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(44)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 0, 10, 0)
        h.setSpacing(8)
        self.icon = QLabel()
        if icon is not None and not icon.isNull():
            self.icon.setPixmap(icon.pixmap(QSize(20, 20)))
        h.addWidget(self.icon)
        self.name = QLabel(name)
        self.name.setObjectName("dgTitleName")
        h.addWidget(self.name)
        self.sub = QLabel("")
        self.sub.setObjectName("dgTitleSub")
        h.addWidget(self.sub)
        self.menu_slot = QHBoxLayout()
        self.menu_slot.setContentsMargins(10, 0, 0, 0)
        h.addLayout(self.menu_slot)
        h.addStretch(1)
        self.extra = QHBoxLayout()
        self.extra.setSpacing(6)
        h.addLayout(self.extra)
        dots = QHBoxLayout()
        dots.setSpacing(2)
        self.d_min = Dot("min", "Minimise")
        self.d_max = Dot("max", "Maximise")
        self.d_close = Dot("close", "Close")
        self.d_min.clicked.connect(win.showMinimized)
        self.d_max.clicked.connect(self.toggle_max)
        self.d_close.clicked.connect(win.close)
        for d in (self.d_min, self.d_max, self.d_close):
            dots.addWidget(d)
        h.addSpacing(6)
        h.addLayout(dots)

    def toggle_max(self):
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle() is not None:
            self.win.windowHandle().startSystemMove()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.toggle_max()


class _MenuMirror(QObject):
    """keeps our title-bar menu bar in step with the window's own (hidden) menu bar"""

    def __init__(self, src, dst):
        super().__init__(dst)
        self.src, self.dst = src, dst
        for a in src.actions():
            dst.addAction(a)
        src.installEventFilter(self)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.ActionAdded:
            before = ev.before()
            self.dst.insertAction(before, ev.action()) if before in self.dst.actions() else self.dst.addAction(ev.action())
        elif t == QEvent.ActionRemoved:
            self.dst.removeAction(ev.action())
        return False


class Frame(QObject):
    """turns a QMainWindow / QWidget into the Digonto glass window with our title bar.
    The window's central part keeps its own layout; put `frame.titlebar` at the top yourself, or let the frame do it
    for a QMainWindow (default)."""

    RADIUS = 12
    EDGE = 6
    changed = Signal()

    def __init__(self, win, name, icon=None, place_titlebar=True, menus_elsewhere=False):
        super().__init__(win)
        self.win = win
        self.blur = False
        win.setWindowFlags(win.windowFlags() | Qt.FramelessWindowHint | Qt.Window)
        win.setAttribute(Qt.WA_TranslucentBackground, True)
        win.setMouseTracking(True)
        self.titlebar = TitleBar(win, name, icon if icon is not None else win.windowIcon())
        self._mb = None
        self._place = menu_place(menus_elsewhere)
        if place_titlebar and hasattr(win, "setMenuWidget"):
            self._wrap_mainwindow()
        win.installEventFilter(self)
        self._margins()
        # the transparency level follows Digonto Settings at once (no polling)
        self.watch = QFileSystemWatcher(self)
        d = os.path.dirname(settings_path())
        if os.path.isdir(d):
            self.watch.addPath(d)
            if os.path.isfile(settings_path()):
                self.watch.addPath(settings_path())
        self.watch.directoryChanged.connect(self._settings_changed)
        self.watch.fileChanged.connect(self._settings_changed)

    # ---- the title bar above the central widget, menus where this system wants them
    def _wrap_mainwindow(self):
        from PySide6.QtWidgets import QVBoxLayout
        win = self.win
        old = win.takeCentralWidget()
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.titlebar)
        self._body = v
        if old is not None:
            v.addWidget(old, 1)
        was = getattr(win, "_dg_framing", False)
        win._dg_framing = True
        win.setCentralWidget(box)
        win._dg_framing = was
        # setCentralWidget later (some programs do) keeps the title bar: see patch_ui / set_central
        self._box = box

    def set_body(self, w):
        """replace what is under the title bar"""
        while self._body.count() > 1:
            it = self._body.takeAt(1)
            if it.widget():
                it.widget().setParent(None)
        self._body.addWidget(w, 1)

    def menubar_setup(self):
        """call after the menus exist (or the frame does it when the window is first shown)"""
        win = self.win
        if not hasattr(win, "menuBar") or self._mb is not None:
            return
        src = win.menuWidget()
        if not isinstance(src, QMenuBar) or not src.actions():
            return
        if self._place == "native":
            src.setNativeMenuBar(True)
            self._mb = src
            return
        if self._place == "frame" and sys.platform.startswith("linux") and not os.environ.get("DIGONTO_MENUS"):
            src.setNativeMenuBar(True)              # a desktop with a global menu (D-Bus app menu) takes them
            if src.isNativeMenuBar():
                self._mb = src
                return
        src.setNativeMenuBar(False)
        src.hide()
        src.setMaximumHeight(0)
        if self._place == "frame":
            mb = QMenuBar()
            mb.setNativeMenuBar(False)
            mb.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            mb.setFixedHeight(30)
            self.titlebar.menu_slot.addWidget(mb, 0, Qt.AlignVCenter)
            self._mirror = _MenuMirror(src, mb)
            self._mb = mb
        else:
            self._mb = src           # Digonto OS: the top bar shows the menus

    def set_subtitle(self, text):
        self.titlebar.sub.setText(text)

    def alpha(self):
        pct = glass_percent()
        if not self.blur:
            pct = max(pct, 97)
        return pct

    def _settings_changed(self, *_):
        if os.path.isfile(settings_path()) and settings_path() not in self.watch.files():
            self.watch.addPath(settings_path())
        self.win.update()
        self.changed.emit()

    def _margins(self):
        m = 0 if (self.win.isMaximized() or self.win.isFullScreen()) else self.EDGE
        self.win.setContentsMargins(m, m, m, m)

    # ---- events of the window: paint the glass, resize from the edges
    def eventFilter(self, obj, ev):
        if obj is not self.win:
            return False
        t = ev.type()
        if t == QEvent.Paint:
            self._paint()
            return False
        if t == QEvent.WindowStateChange:
            self._margins()
            self.win.update()
        elif t == QEvent.Show:
            self.menubar_setup()
            QTimer.singleShot(0, self._check_blur)
        elif t == QEvent.MouseMove:
            self._cursor(ev.position().toPoint())
        elif t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
            e = self._edges(ev.position().toPoint())
            if e and self.win.windowHandle() is not None:
                self.win.windowHandle().startSystemResize(e)
                return True
        elif t == QEvent.Leave:
            self.win.unsetCursor()
        return False

    def _check_blur(self):
        b = blur_behind(self.win)
        if b != self.blur:
            self.blur = b
            self.win.update()

    def _paint(self):
        w = self.win
        p = QPainter(w)
        p.setRenderHint(QPainter.Antialiasing)
        m = w.contentsMargins().left()
        r = QRectF(w.rect()).adjusted(m + 0.5, m + 0.5, -m - 0.5, -m - 0.5)
        rad = 0 if (w.isMaximized() or w.isFullScreen()) else self.RADIUS
        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)
        a = round(self.alpha() * 255 / 100)
        p.fillPath(path, QColor(GLASS_RGB[0], GLASS_RGB[1], GLASS_RGB[2], a))
        p.setPen(QPen(QColor(255, 255, 255, 36), 1))
        p.drawPath(path)
        if m:            # a soft shadow ring in the resize margin (frameless windows get none from the desktop)
            for i in range(1, m + 1):
                sh = QPainterPath()
                sh.addRoundedRect(r.adjusted(-i, -i, i, i), rad + i, rad + i)
                p.setPen(QPen(QColor(0, 0, 0, max(0, 34 - i * 6)), 1))
                p.drawPath(sh)
        p.end()

    def _edges(self, pos):
        w = self.win
        e = Qt.Edges()
        if w.isMaximized() or w.isFullScreen():
            return e
        g = self.EDGE + 2
        if pos.x() <= g:
            e |= Qt.LeftEdge
        if pos.x() >= w.width() - g:
            e |= Qt.RightEdge
        if pos.y() <= g:
            e |= Qt.TopEdge
        if pos.y() >= w.height() - g:
            e |= Qt.BottomEdge
        return e

    def _cursor(self, pos):
        e = self._edges(pos)
        w = self.win
        if e in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            w.setCursor(Qt.SizeFDiagCursor)
        elif e in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            w.setCursor(Qt.SizeBDiagCursor)
        elif e & (Qt.LeftEdge | Qt.RightEdge):
            w.setCursor(Qt.SizeHorCursor)
        elif e & (Qt.TopEdge | Qt.BottomEdge):
            w.setCursor(Qt.SizeVerCursor)
        else:
            w.unsetCursor()


class GlassPanel(QWidget):
    """a see-through area of the window (it shows the window's glass); use for side panels and tool bars"""

    def __init__(self, parent=None, border="right"):
        super().__init__(parent)
        self.border = border
        self.setAttribute(Qt.WA_StyledBackground, False)

    def paintEvent(self, _):
        if not self.border:
            return
        p = QPainter(self)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        r = self.rect()
        if self.border == "right":
            p.drawLine(r.right(), 0, r.right(), r.bottom())
        elif self.border == "left":
            p.drawLine(0, 0, 0, r.bottom())
        elif self.border == "bottom":
            p.drawLine(0, r.bottom(), r.right(), r.bottom())
        elif self.border == "top":
            p.drawLine(0, 0, r.right(), 0)


class Solid(QWidget):
    """a solid work area (100 %, never see-through)"""

    def __init__(self, parent=None, color=SOLID):
        super().__init__(parent)
        self.color = QColor(color)

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), self.color)


# ================================================================================================================
# The older light look of the Digonto programs -> the dark Dusk look, without rewriting every program:
# colours in the programs' own style sheets are translated when they are set (light backgrounds -> dusk,
# dark text -> light text, light lines -> soft white lines). digonto_ui.py calls patch_ui() at its end.
# ================================================================================================================
import re as _re

_BG_MAP = {      # light backgrounds -> dark
    "#FFFFFF": SOLID, "#FFF": SOLID, "WHITE": SOLID,
    "#F6F2FA": NIGHT, "#F7F4FB": NIGHT, "#FAF7FC": "#1A1438", "#F7F2FB": "#221A47", "#F1EAF8": "#221A47",
    "#EDE6F4": "#241A4A", "#EBE3F3": "#241A4A", "#E3D7EF": "#2E2456", "#E2D8EE": "#2E2456", "#E9E3F0": "#2E2456",
    "#F1ECF6": "#1A1438", "#F2EDF7": "#1A1438", "#F3EEF8": FIELD, "#F1ECF7": "#1A1438", "#E7E2EB": "#241A4A",
    "#FBDCE5": "rgba(255,179,71,0.18)", "#FCE4EA": "rgba(255,179,71,0.18)", "#FCEFF3": "rgba(255,179,71,0.10)",
    "#F3C2CF": "rgba(232,87,126,0.45)", "#FFFFE8": "#241A4A", "#FFFFF0": "#241A4A", "#FFF4E5": "#3A2A1F",
    "#DDD3E9": "rgba(255,255,255,0.10)", "#D0C4E1": "rgba(255,255,255,0.14)", "#E8E8E8": "#241A4A",
    "#ECEFEE": "#1A1438", "#E3E8E5": "#241A4A", "#E2B3C2": "#5A3A66", "#CDBFDD": "rgba(255,255,255,0.20)",
    "#B49CCB": "rgba(255,255,255,0.32)",
}
_FG_MAP = {      # dark text -> light text
    "#1B1040": TEXT, "#3B2A63": TEXT, "#2A1640": TEXT, "#222222": TEXT, "#000000": TEXT, "#000": TEXT, "BLACK": TEXT,
    "#5B5278": MUTED, "#65596E": MUTED, "#6E6475": MUTED, "#6B5F86": MUTED, "#6B5C86": MUTED, "#666666": MUTED,
    "#666": MUTED, "#555": MUTED, "#808080": SOFT, "#888": SOFT, "#8A7FA6": SOFT, "#A79CB8": "#8F7AA8",
    "#A99FC0": "#7E6F98", "#8C7FA0": SOFT, "#55645C": MUTED, "#5B6B63": MUTED,
    "#5A2A86": AMBER_LIGHT, "#4A1F6E": AMBER_LIGHT, "#8A2150": AMBER_LIGHT, "#C2395C": "#FF8FA3",
    "#B00020": "#FF8FA3", "#D93025": "#FF8FA3", "#7C4A03": AMBER_LIGHT,
}
_LINE_MAP = {    # light lines -> soft lines
    "#D0C4E1": "rgba(255,255,255,0.18)", "#DDD3E9": "rgba(255,255,255,0.12)", "#E4DCEE": "rgba(255,255,255,0.12)",
    "#E7E1F0": "rgba(255,255,255,0.12)", "#EAE3F2": "rgba(255,255,255,0.10)", "#D9D0E6": "rgba(255,255,255,0.16)",
    "#E5DDEF": "rgba(255,255,255,0.08)", "#F1ECF6": "rgba(255,255,255,0.06)", "#F3D9B1": "rgba(255,179,71,0.4)",
    "#CEC8D3": "rgba(255,255,255,0.16)", "#EDE6F4": "rgba(255,255,255,0.10)", "#E2D8EE": "rgba(255,255,255,0.12)",
}
_HEX = _re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b|\bwhite\b|\bblack\b", _re.I)
_DECL = _re.compile(r"([A-Za-z\-]+)\s*:\s*([^;{}]+)")


def _map_value(prop, value):
    p = prop.lower()
    if "gradient" in value.lower() and ("#FF6F8E" in value.upper() or "#FF86A1" in value.upper() or "#FF5F82" in value.upper()):
        return value                                   # the sunset buttons stay as they are
    if "selection-background" in p:
        table = _BG_MAP
    elif "background" in p or p in ("alternate-background-color", "gridline-color"):
        table = _LINE_MAP if p == "gridline-color" else _BG_MAP
    elif p.startswith("border") or p == "outline":
        table = _LINE_MAP
    elif p in ("color", "selection-color"):
        table = _FG_MAP
    else:
        return value

    def sub(m):
        key = m.group(0).upper()
        if key in table:
            return table[key]
        return _guess(key, table) or m.group(0)
    return _HEX.sub(sub, value)


def _rgb(hexs):
    h = hexs.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return None


def _guess(key, table):
    """a light colour not in the lists: greyish light backgrounds/lines -> dark, greyish dark text -> light.
    Strong colours (the sunset, warnings) stay as they are."""
    if not key.startswith("#"):
        return None
    c = _rgb(key)
    if c is None:
        return None
    mx, mn = max(c), min(c)
    sat = (mx - mn) / mx if mx else 0
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    if table is _BG_MAP:
        if lum > 0.92 and sat < 0.12:
            return SOLID
        if lum > 0.78 and sat < 0.25:
            return "#241A4A"
    elif table is _LINE_MAP:
        if lum > 0.7 and sat < 0.3:
            return "rgba(255,255,255,0.12)"
    elif table is _FG_MAP:
        if lum < 0.18 and sat < 0.6:
            return TEXT
        if lum < 0.55 and sat < 0.35:
            return MUTED
    return None


def dark_css(css):
    """translate the colours of an old light Digonto style sheet to the dark look"""
    if not css or "/*dg-keep*/" in css:          # a document page (white paper) keeps its colours
        return css

    def decl(m):
        return f"{m.group(1)}:{_map_value(m.group(1), m.group(2))}"
    out = _DECL.sub(decl, css)
    # the main window itself shows the glass (painted by the frame)
    return _re.sub(r"((?:QMainWindow|QMenuBar)\s*\{[^}]*?background(?:-color)?\s*:\s*)[^;}]+", r"\1transparent", out)


def dark_html(html):
    """inline style='color:#1B1040' etc. in rich text labels"""
    if not html or "<" not in html:
        return html
    return _re.sub(r"(style\s*=\s*['\"])([^'\"]*)", lambda m: m.group(1) + dark_css(m.group(2)), html)


_LIGHT_SET = {"#2A1241", "#1B1040", "#5A2A86", "#3B2A63", "#6B5F86", "#4A1F6E"}


def install_dark_styles():
    """from now on every style sheet a program sets is translated to the dark look"""
    from PySide6.QtWidgets import QApplication as _QA, QLabel as _QL, QWidget as _QW
    if getattr(_QW, "_dg_dark", False):
        return
    orig_w = _QW.setStyleSheet
    orig_a = _QA.setStyleSheet
    orig_l = _QL.setText

    def w_set(self, css):
        orig_w(self, dark_css(css))

    def a_set(self, css):
        orig_a(self, THEME_QSS + _close_qss() + _indicator_qss() + dark_css(css or ""))

    def l_set(self, text):
        orig_l(self, dark_html(text) if isinstance(text, str) and "style" in text else text)
    _QW.setStyleSheet = w_set
    _QA.setStyleSheet = a_set
    _QL.setText = l_set
    _QW._dg_dark = True


def patch_ui(ns):
    """digonto_ui.py (any of its versions) -> the new look. ns = the globals() of digonto_ui"""
    from PySide6.QtWidgets import QApplication as _QA, QVBoxLayout as _V, QWidget as _W
    ns["light_palette"] = dark_palette
    ns["THEME_QSS"] = THEME_QSS
    ns["GREEN"] = "#FF8FA3"
    old_setup = ns.get("setup_app")

    def apply_dark(app):
        app.setStyle("Fusion")
        app.setPalette(dark_palette())
        install_dark_styles()
        app.setStyleSheet("")
        # a Python filter on the whole program recurses inside the web engine (Browser): not with QtWebEngine
        if not hasattr(app, "_dg_combofix") and "PySide6.QtWebEngineCore" not in sys.modules:
            app._dg_combofix = _ComboFix(app)
            app._combofix = app._dg_combofix                 # digonto_browser.no_app_filters() finds it here
            app.installEventFilter(app._dg_combofix)
    ns["apply_theme"] = apply_dark

    if old_setup is not None and not getattr(old_setup, "_dg", False):
        import inspect
        try:
            takes_theme = "theme" in inspect.signature(old_setup).parameters
        except (TypeError, ValueError):
            takes_theme = False

        def setup_app(app, name, slug, icon, *a, **k):
            k.pop("theme", None)
            if takes_theme:
                k["theme"] = False
            r = old_setup(app, name, slug, icon, *a[1:] if (a and takes_theme) else a, **k)
            apply_dark(app)
            return r
        setup_app._dg = True
        ns["setup_app"] = setup_app

    # the old dusk header -> our glass title bar (made by wrap_with_header)
    def make_header(title, subtitle, icon, on_about, right_widget=None, slim=True):
        h = _W()
        h._dg = dict(title=title, icon=icon, on_about=on_about, right=right_widget)
        h.setFixedHeight(0)
        keep = ns.get("_keep_help")
        if keep is not None:
            keep(h, title, on_about)
        return h
    ns["make_header"] = make_header
    ns["_header_toggle"] = lambda *a, **k: None

    def wrap_with_header(window, header, body):
        info = getattr(header, "_dg", None) or {}
        central = _W()
        cl = _V(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(header)
        sc = ns["scrolled"](body) if "scrolled" in ns else body
        cl.addWidget(sc, 1)
        window.setCentralWidget(central)            # frames the window (see set_central below)
        fr = getattr(window, "_dg_frame", None)
        if fr is None:
            name = info.get("title") or window.windowTitle() or _QA.applicationDisplayName()
            window._dg_framing = True
            fr = Frame(window, name, info.get("icon"))
            window._dg_framing = False
            if info.get("right") is not None:
                fr.titlebar.extra.addWidget(info["right"])
            window._dg_frame = fr
        return fr
    ns["wrap_with_header"] = wrap_with_header

    # programs that put the header into their own layout: the window gets our frame when the header arrives in it
    from PySide6.QtWidgets import QMainWindow as _MW
    if not getattr(_MW, "_dg_patched", False):
        orig_central = _MW.setCentralWidget

        def set_central(self, w):
            fr0 = getattr(self, "_dg_frame", None)
            if fr0 is not None and not getattr(self, "_dg_framing", False) and w is not None \
                    and getattr(fr0, "_box", None) is not None and w is not fr0._box:
                fr0.set_body(w)                      # a new page under our title bar (the title bar stays)
                return
            orig_central(self, w)
            if getattr(self, "_dg_framing", False) or fr0 is not None or w is None:
                return
            if not self.isWindow():
                return
            hdr = None
            for c in [w] + w.findChildren(_W):
                if getattr(c, "_dg", None) is not None and isinstance(c._dg, dict) and "title" in c._dg:
                    hdr = c
                    break
            if hdr is None:
                return
            self._dg_framing = True
            try:
                fr = Frame(self, hdr._dg.get("title") or self.windowTitle(), hdr._dg.get("icon"))
                if hdr._dg.get("right") is not None:
                    fr.titlebar.extra.addWidget(hdr._dg["right"])
                self._dg_frame = fr
            finally:
                self._dg_framing = False
        _MW.setCentralWidget = set_central
        _MW._dg_patched = True

    # line icons: dark ink -> light (on the dark look)
    old_icon = ns.get("line_icon")
    if old_icon is not None and not getattr(old_icon, "_dg", False):
        def line_icon(kind, size=22, color=TEXT, *a, **k):
            c = color.upper() if isinstance(color, str) else color
            if kind == "settings":
                return QIcon(gear_pixmap(size, TEXT))
            if isinstance(c, str) and c in _LIGHT_SET:
                color = TEXT
            return old_icon(kind, size, color, *a, **k)
        line_icon._dg = True
        ns["line_icon"] = line_icon
    for k in ("INK", "ICON_INK"):
        if k in ns:
            ns[k] = TEXT
    ns["SOFT"] = MUTED
    ns["LINE"] = "#3B2F6B"
    ns["SHELL_QSS"] = f"""
QFrame#dgRail {{ background: transparent; border-right: 1px solid rgba(255,255,255,0.10); }}
QFrame#dgRail QToolButton {{ border: 1px solid transparent; border-radius: 10px; padding: 6px; background: transparent; }}
QFrame#dgRail QToolButton:hover {{ background: rgba(255,255,255,0.08); }}
QFrame#dgRail QToolButton:checked {{ background: rgba(255,179,71,0.16); border-color: {AMBER}; }}
QWidget#dgStart {{ background: {SOLID}; }}
QWidget#dgStart QLabel {{ background: transparent; }}
QWidget#dgStart[dropping="true"] {{ background: #221A47; border: 2px dashed {AMBER}; border-radius: 16px; }}
QLabel#dgSec {{ color: #BBA6CF; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
QPushButton#dgRecent {{ border: none; background: transparent; color: {TEXT}; font-size: 13px; padding: 3px 8px; font-weight: 500; }}
QPushButton#dgRecent:hover {{ color: {AMBER_LIGHT}; text-decoration: underline; }}
QPushButton#dgPrimary {{ border: none; border-radius: 10px; padding: 9px 18px; color: {INK}; font-weight: 700;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {PINK}, stop:1 {SUN}); }}
QPushButton#dgPrimary:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #FF86A1, stop:1 #FFC273); }}
QPushButton#dgPrimary:disabled {{ background: #5A3A66; color: #B9A6C9; }}
QPushButton#dgPlain {{ background: transparent; border: 1px solid rgba(255,255,255,0.18); border-radius: 10px; padding: 9px 18px;
                       color: {TEXT}; font-weight: 600; }}
QPushButton#dgPlain:hover {{ background: rgba(255,255,255,0.08); }}
"""
    ns["_HELP_CSS"] = (f"<style>h3{{color:{AMBER_LIGHT}; margin:14px 0 4px 0; font-size:14px;}} p{{margin:4px 0;}} li{{margin:3px 0;}} "
                       f"td{{padding:3px 10px 3px 0; vertical-align:top;}} td.k{{font-weight:600; color:{AMBER_LIGHT}; "
                       "white-space:nowrap; padding-right:18px;}</style>")
