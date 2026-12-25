"""Digonto panel dock - Adobe-style panels in the Digonto look (shared by Images, Vector and Audio).

    dock = DockArea("Digonto", "Images")                    # QSettings org / app (layout is remembered)
    dock.add("layers", "Layers", widget, icon=PATH, stretch=True, shortcut="F7")
    dock.add("colour", "Colour", widget, icon=PATH, where="icon")
    dock.finish()                                           # restore the saved layout
    dock.fill_window_menu(menu)                             # Window menu: every panel with a tick + reset

Right side of the window:   [ icon strip | panel column ]
- a panel: header with grip, title, collapse, more (...) and close; drag the header to move it
  up / down, or onto the icon strip to keep it as an icon
- the icon strip: panels kept as icons; a click opens the panel beside it (closes again on a click outside);
  drag an icon back into the column, or up / down in the strip
- closed panels come back from Window menu; the layout (place, order, collapsed, width) is saved
"""
try:
    from digonto_i18n import tr as _t
except ImportError:  # pragma: no cover
    def _t(s):
        return s

import json

from PySide6.QtCore import QEvent, QPoint, QRect, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QScrollArea, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

try:
    import digonto_frame as _f
    TEXT, MUTED, SOFT, AMBER, AMBER_LIGHT = _f.TEXT, _f.MUTED, _f.SOFT, _f.AMBER, _f.AMBER_LIGHT
    _stroke = _f.stroke_icon
except Exception:                                   # works without the frame too
    TEXT, MUTED, SOFT, AMBER, AMBER_LIGHT = "#F3EAF7", "#C9B6DA", "#9F8BB5", "#FFB347", "#FFD08A"
    _stroke = None

def _rgba(c, a):
    q = QColor(c)
    return f"rgba({q.red()},{q.green()},{q.blue()},{a})"


ACC_SOFT, ACC_LINE = _rgba(AMBER, 0.14), _rgba(AMBER, 0.60)     # follows the app's accent colour (theme)

HEAD_H = 30
STRIP_W = 42
COL_W = 276
LINE = "rgba(255,255,255,0.09)"
PANEL_BG = "rgba(255,255,255,0.035)"
HEAD_BG = "rgba(255,255,255,0.055)"

P_GRIP = "M9 6h.01M9 12h.01M9 18h.01M15 6h.01M15 12h.01M15 18h.01"
P_DOWN = "M6 9l6 6 6-6"
P_RIGHT = "M9 6l6 6-6 6"
P_MORE = "M5 12h.01M12 12h.01M19 12h.01"
P_CLOSE = "M7 7l10 10M17 7L7 17"
P_DOCK = "M4 5h16v14H4zM14 5v14"
P_PANEL = "M4 5h16v14H4zM4 10h16"


def icon(path, size=16, color=MUTED, width=1.9):
    if _stroke is not None:
        return _stroke(path, size, color, width)
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"><path d="{path}"/></svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    r.render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def _hbtn(path, tip):
    """a small header button (16 px line icon, soft square on hover)"""
    b = QToolButton()
    b.setIcon(icon(path, 14, SOFT, 2.0))
    b.setIconSize(QSize(14, 14))
    b.setFixedSize(22, 22)
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.setFocusPolicy(Qt.NoFocus)
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet("/*dg-keep*/QToolButton{border:none; border-radius:5px; background:transparent; padding:0;}"
                    "QToolButton:hover{background:rgba(255,255,255,0.10);}"
                    "QToolButton:pressed{background:rgba(255,255,255,0.16);}")
    return b


class _Ghost(QLabel):
    """the picture of a panel that follows the mouse while it is dragged"""

    def __init__(self, pm):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setPixmap(pm)
        self.setWindowOpacity(0.82)
        self.resize(pm.size() / max(1.0, pm.devicePixelRatio()))


class _Drag:
    """shared drag logic for panel headers and strip icons"""

    def __init__(self, dock, panel, source_widget):
        self.dock, self.panel, self.src = dock, panel, source_widget
        self.press = None
        self.active = False
        self.ghost = None

    def press_at(self, g):
        self.press = g
        self.active = False

    def move_to(self, g):
        if self.press is None:
            return
        if not self.active and (g - self.press).manhattanLength() > 6:
            self.active = True
            pm = self.src.grab()
            if pm.height() > 120:
                pm = pm.copy(0, 0, pm.width(), 120)
            self.ghost = _Ghost(pm)
            self.ghost.show()
            QApplication.setOverrideCursor(Qt.ClosedHandCursor)
        if self.active:
            self.ghost.move(g + QPoint(-20, -12))
            self.dock._show_drop(g, self.panel)

    def release_at(self, g):
        was = self.active
        if self.active:
            QApplication.restoreOverrideCursor()
            self.ghost.hide()
            self.ghost.deleteLater()
            self.ghost = None
            self.dock._drop(g, self.panel)
        self.press = None
        self.active = False
        return was


class Panel(QFrame):
    """one panel in the column: header + body"""

    def __init__(self, dock, key, title, body, icon_path, stretch):
        super().__init__()
        self.dock, self.key, self.title, self.body = dock, key, title, body
        self.icon_path, self.stretch = icon_path or P_PANEL, stretch
        self.collapsed = False
        self.where = "col"                     # col | icon | closed
        self.setObjectName("dgPanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"/*dg-keep*/QFrame#dgPanel{{background:{PANEL_BG}; border:1px solid {LINE}; border-radius:9px;}}")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.head = QWidget()
        self.head.setObjectName("dgPanelHead")
        self.head.setAttribute(Qt.WA_StyledBackground, True)
        self.head.setFixedHeight(HEAD_H)
        self.head.setCursor(Qt.OpenHandCursor)
        self._head_style(False)
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(6, 0, 5, 0)
        hl.setSpacing(2)
        grip = QLabel()
        grip.setPixmap(icon(P_GRIP, 14, "#6F5E8E", 2.6).pixmap(14, 14))
        grip.setAttribute(Qt.WA_TransparentForMouseEvents)
        hl.addWidget(grip)
        hl.addSpacing(2)
        self.lbl = QLabel(title.upper())
        f = self.lbl.font()
        f.setPixelSize(11)
        f.setWeight(QFont.DemiBold)
        f.setLetterSpacing(QFont.PercentageSpacing, 112)
        self.lbl.setFont(f)
        self.lbl.setStyleSheet(f"/*dg-keep*/color:{MUTED}; background:transparent;")
        self.lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
        hl.addWidget(self.lbl, 1)
        self.b_fold = _hbtn(P_DOWN, "Collapse")
        self.b_fold.clicked.connect(lambda: self.set_collapsed(not self.collapsed))
        self.b_more = _hbtn(P_MORE, "Panel options")
        self.b_more.clicked.connect(self._more)
        self.b_close = _hbtn(P_CLOSE, "Close panel (open it again from the Window menu)")
        self.b_close.clicked.connect(lambda: self.dock.set_where(self, "closed"))
        for b in (self.b_fold, self.b_more, self.b_close):
            hl.addWidget(b)
        v.addWidget(self.head)
        self.wrap = QWidget()                  # holds the body inside the column
        self.wrap.setObjectName("dgPanelBody")
        wl = QVBoxLayout(self.wrap)
        wl.setContentsMargins(10, 8, 10, 10)
        wl.setSpacing(0)
        self.wrap_lay = wl
        v.addWidget(self.wrap, 1 if stretch else 0)
        self.drag = _Drag(dock, self, self)
        self.head.installEventFilter(self)
        self.take_body()

    def _head_style(self, hot):
        bg = ACC_SOFT if hot else HEAD_BG
        if getattr(self, "collapsed", False):          # only the header: round all corners, no line under it
            shape = "border:none; border-radius:9px;"
        else:
            shape = (f"border:none; border-bottom:1px solid {LINE};"
                     "border-top-left-radius:9px; border-top-right-radius:9px;")
        self.head.setStyleSheet(f"/*dg-keep*/QWidget#dgPanelHead{{background:{bg}; {shape}}}")

    def take_body(self):
        """put the body back into this panel (after a flyout had it)"""
        if self.body.parent() is not self.wrap:
            self.wrap_lay.addWidget(self.body, 1)
        self.body.show()

    def set_collapsed(self, on, save=True):
        self.collapsed = on
        self.wrap.setVisible(not on)
        self.b_fold.setIcon(icon(P_RIGHT if on else P_DOWN, 14, SOFT, 2.0))
        self.b_fold.setToolTip(_t("Expand") if on else "Collapse")
        self._head_style(False)
        self.dock._relayout()
        if save:
            self.dock.save()

    def _more(self):
        m = self.dock.panel_menu(self)
        m.exec(self.b_more.mapToGlobal(QPoint(0, self.b_more.height() + 2)))

    def eventFilter(self, o, e):
        if o is self.head:
            t = e.type()
            if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
                self.drag.press_at(e.globalPosition().toPoint())
                return True
            if t == QEvent.MouseMove:
                self.drag.move_to(e.globalPosition().toPoint())
                return True
            if t == QEvent.MouseButtonRelease:
                self.drag.release_at(e.globalPosition().toPoint())
                return True
            if t == QEvent.MouseButtonDblClick:
                self.set_collapsed(not self.collapsed)
                return True
            if t == QEvent.ContextMenu:
                self.dock.panel_menu(self).exec(e.globalPos())
                return True
        return False


class StripButton(QToolButton):
    """a panel kept as an icon on the strip"""

    def __init__(self, dock, panel):
        super().__init__()
        self.dock, self.panel = dock, panel
        self.setIcon(icon(panel.icon_path, 18, MUTED, 1.8))
        self.setIconSize(QSize(18, 18))
        self.setFixedSize(32, 32)
        self.setCheckable(True)
        self.setToolTip(panel.title)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("/*dg-keep*/QToolButton{border:none; border-radius:8px; background:transparent;}"
                           "QToolButton:hover{background:rgba(255,255,255,0.09);}"
                           f"QToolButton:checked{{background:{ACC_SOFT}; border:1px solid {ACC_LINE};}}")
        self.drag = _Drag(dock, panel, self)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag.press_at(e.globalPosition().toPoint())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        self.drag.move_to(e.globalPosition().toPoint())
        if not self.drag.active:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.drag.release_at(e.globalPosition().toPoint()):
            self.setDown(False)
            return
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        self.dock.panel_menu(self.panel).exec(e.globalPos())


class Flyout(QFrame):
    """a panel from the strip, opened beside it; a click outside closes it"""
    closed = Signal()

    def __init__(self, dock):
        super().__init__(dock.window() if dock.window() is not dock else None, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.dock = dock
        self.panel = None
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("dgFlyout")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)          # room for the shadow
        v.setSpacing(0)
        self.card = QFrame()
        self.card.setObjectName("dgFlyCard")
        self.card.setAttribute(Qt.WA_StyledBackground, True)
        self.card.setStyleSheet(f"/*dg-keep*/QFrame#dgFlyCard{{background:#211843; border:1px solid rgba(255,255,255,0.16); border-radius:11px;}}")
        v.addWidget(self.card)
        cv = QVBoxLayout(self.card)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        head = QWidget()
        head.setObjectName("dgFlyHead")
        head.setAttribute(Qt.WA_StyledBackground, True)
        head.setFixedHeight(HEAD_H + 2)
        head.setStyleSheet(f"/*dg-keep*/QWidget#dgFlyHead{{background:rgba(255,255,255,0.05); border-bottom:1px solid {LINE};"
                           "border-top-left-radius:11px; border-top-right-radius:11px;}")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(12, 0, 6, 0)
        hl.setSpacing(2)
        self.lbl = QLabel()
        f = self.lbl.font()
        f.setPixelSize(11)
        f.setWeight(QFont.DemiBold)
        f.setLetterSpacing(QFont.PercentageSpacing, 112)
        self.lbl.setFont(f)
        self.lbl.setStyleSheet(f"/*dg-keep*/color:{AMBER_LIGHT}; background:transparent;")
        hl.addWidget(self.lbl, 1)
        b_dock = _hbtn(P_DOCK, "Put this panel back into the panel column")
        b_dock.clicked.connect(lambda: self.dock.set_where(self.panel, "col"))
        b_close = _hbtn(P_CLOSE, "Hide")
        b_close.clicked.connect(self.hide)
        hl.addWidget(b_dock)
        hl.addWidget(b_close)
        cv.addWidget(head)
        self.body_box = QWidget()
        self.body_lay = QVBoxLayout(self.body_box)
        self.body_lay.setContentsMargins(12, 10, 12, 12)
        cv.addWidget(self.body_box, 1)

    def paintEvent(self, e):                     # soft shadow around the card
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.card.geometry()
        for i in range(8, 0, -1):
            c = QColor(0, 0, 0, int(26 * (1 - i / 9)))
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r.adjusted(-i, -i + 2, i, i + 2), 11 + i, 11 + i)
        p.end()

    def show_panel(self, panel, btn):
        if self.panel is not None and self.panel is not panel:
            self.panel.take_body()
        self.panel = panel
        self.lbl.setText(panel.title.upper())
        self.body_lay.addWidget(panel.body, 1)
        panel.body.show()
        w = self.dock.col_width + 16
        scr = (btn.screen() or QApplication.primaryScreen()).availableGeometry()
        h = min(max(panel.body.sizeHint().height() + HEAD_H + 40, 160), int(scr.height() * 0.8))
        if panel.stretch:
            h = max(h, int(scr.height() * 0.55))
        top = btn.mapToGlobal(QPoint(0, 0))
        x = top.x() - w - 2
        y = min(max(scr.top(), top.y() - 8), scr.bottom() - h)
        self.setGeometry(x, y, w, h)
        self.show()
        self.raise_()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.closed.emit()


class _Strip(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("dgStrip")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(STRIP_W)
        self.setStyleSheet(f"/*dg-keep*/QFrame#dgStrip{{background:rgba(0,0,0,0.12); border-left:1px solid {LINE};}}")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(5, 10, 5, 10)
        self.lay.setSpacing(6)
        self.lay.addStretch(1)


class _Grip(QWidget):
    """the left edge of the column: drag it to make the column wider / narrower"""

    def __init__(self, dock):
        super().__init__()
        self.dock = dock
        self.setFixedWidth(5)
        self.setCursor(Qt.SplitHCursor)
        self._x = None

    def mousePressEvent(self, e):
        self._x = (e.globalPosition().x(), self.dock.col_width)

    def mouseMoveEvent(self, e):
        if self._x:
            self.dock.set_col_width(int(self._x[1] - (e.globalPosition().x() - self._x[0])))

    def mouseReleaseEvent(self, e):
        self._x = None
        self.dock.save()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(QPen(QColor(255, 255, 255, 23), 1))
        p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.end()


class DockArea(QWidget):
    """icon strip + panel column; put it where the old right column was"""
    changed = Signal()

    def __init__(self, org, app, parent=None):
        super().__init__(parent)
        self.org, self.app = org, app
        self.panels = {}                         # key -> Panel (insertion order = default order)
        self.defaults = {}
        self.col_width = COL_W
        self.footer = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.strip = _Strip()
        h.addWidget(self.strip)
        self.grip = _Grip(self)
        h.addWidget(self.grip)
        self.col = QWidget()
        self.col.setObjectName("dgDockCol")
        cv = QVBoxLayout(self.col)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("/*dg-keep*/QScrollArea{background:transparent; border:none;}"
                                  "QScrollBar:vertical{background:transparent; width:7px; margin:4px 1px 4px 0;}"
                                  "QScrollBar::handle:vertical{background:rgba(255,255,255,0.16); border-radius:3px; min-height:30px;}"
                                  "QScrollBar::handle:vertical:hover{background:rgba(255,255,255,0.28);}"
                                  "QScrollBar::add-line, QScrollBar::sub-line{height:0;} QScrollBar::add-page, QScrollBar::sub-page{background:none;}")
        self.inner = QWidget()
        self.inner.setObjectName("dgDockInner")
        self.inner.setStyleSheet("/*dg-keep*/QWidget#dgDockInner{background:transparent;}")
        self.lay = QVBoxLayout(self.inner)
        self.lay.setContentsMargins(10, 10, 10, 10)
        self.lay.setSpacing(8)
        self.tail = QWidget()                    # empty space below the panels
        self.tail.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.lay.addWidget(self.tail, 1)
        self.scroll.setWidget(self.inner)
        cv.addWidget(self.scroll, 1)
        self.empty = QLabel(_t("All panels are on the icon bar or closed.\nWindow menu → Reset panels"))
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"/*dg-keep*/color:{SOFT}; background:transparent; padding:20px;")
        cv.addWidget(self.empty)
        h.addWidget(self.col)
        self.marker = QFrame(self)               # where a dragged panel will land
        self.marker.setStyleSheet(f"/*dg-keep*/background:{AMBER}; border-radius:1px;")
        self.marker.hide()
        self.flyout = None
        self.strip_buttons = {}
        self.window_actions = {}
        self.set_col_width(COL_W, save=False)

    # ------------------------------------------------------------------ building
    def add(self, key, title, widget, icon=None, stretch=False, where="col", collapsed=False, shortcut=None):
        p = Panel(self, key, title, widget, icon, stretch)
        p.shortcut = shortcut
        self.panels[key] = p
        self.defaults[key] = (where, collapsed)
        self.lay.insertWidget(self.lay.count() - 1, p, 1 if stretch else 0)
        b = StripButton(self, p)
        b.clicked.connect(lambda _=False, pp=p: self.toggle_flyout(pp))
        self.strip_buttons[key] = b
        self.strip.lay.insertWidget(self.strip.lay.count() - 1, b, 0, Qt.AlignHCenter)
        b.hide()
        return p

    def set_footer(self, widget):
        """a row of buttons that stays at the bottom of the column (e.g. Add / Filters)"""
        self.footer = widget
        self.col.layout().addWidget(widget)

    def finish(self):
        self.restore()
        self._relayout()

    # ------------------------------------------------------------------ state
    def set_where(self, panel, where, index=None, save=True):
        if self.flyout is not None and self.flyout.isVisible() and self.flyout.panel is panel:
            self.flyout.hide()
        panel.where = where
        if where == "col":
            panel.take_body()
            if index is not None:
                self.lay.removeWidget(panel)
                self.lay.insertWidget(min(index, self.lay.count() - 1), panel, 1 if panel.stretch else 0)
        if where == "icon" and index is not None:
            b = self.strip_buttons[panel.key]
            self.strip.lay.removeWidget(b)
            self.strip.lay.insertWidget(min(index, self.strip.lay.count() - 1), b, 0, Qt.AlignHCenter)
        self._relayout()
        a = self.window_actions.get(panel.key)
        if a is not None:
            a.blockSignals(True)
            a.setChecked(where != "closed")
            a.blockSignals(False)
        if save:
            self.save()
        self.changed.emit()

    def show_panel(self, key):
        """bring a panel to the front (Window menu / shortcut)"""
        p = self.panels[key]
        if p.where == "closed":
            self.set_where(p, self.defaults[key][0] if self.defaults[key][0] != "closed" else "col")
        if p.where == "icon":
            self.toggle_flyout(p, force=True)
        else:
            p.set_collapsed(False)
            QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(p, 0, 0))

    def _relayout(self):
        any_col = False
        any_stretch = False
        for p in self.panels.values():
            p.setVisible(p.where == "col")
            self.strip_buttons[p.key].setVisible(p.where == "icon")
            if p.where == "col":
                any_col = True
                if p.stretch and not p.collapsed:
                    any_stretch = True
                self.lay.setStretchFactor(p, 1 if (p.stretch and not p.collapsed) else 0)
        self.lay.setStretchFactor(self.tail, 0 if any_stretch else 1)
        self.tail.setVisible(not any_stretch)
        self.strip.setVisible(any(p.where == "icon" for p in self.panels.values()))
        self.set_col_width(self.col_width, save=False)
        self.scroll.setVisible(any_col)
        self.empty.setVisible(not any_col)

    def set_col_width(self, w, save=True):
        need = self.inner.minimumSizeHint().width() + 8      # never narrower than what the panels need
        self.col_width = max(220, need, min(460, w))
        self.col.setFixedWidth(self.col_width)
        if save:
            self.save()

    def save(self):
        order = [self.lay.itemAt(i).widget() for i in range(self.lay.count())]
        strip = [self.strip.lay.itemAt(i).widget() for i in range(self.strip.lay.count())]
        st = {"order": [p.key for p in order if isinstance(p, Panel)],
              "strip": [b.panel.key for b in strip if isinstance(b, StripButton)],
              "where": {k: p.where for k, p in self.panels.items()},
              "collapsed": [k for k, p in self.panels.items() if p.collapsed],
              "width": self.col_width}
        QSettings(self.org, self.app).setValue("dock_layout", json.dumps(st))

    def restore(self):
        raw = QSettings(self.org, self.app).value("dock_layout")
        try:
            st = json.loads(raw) if raw else None
        except Exception:
            st = None
        if not st:
            self.reset(save=False)
            return
        for i, k in enumerate(k for k in st.get("order", []) if k in self.panels):
            self.lay.removeWidget(self.panels[k])
            self.lay.insertWidget(i, self.panels[k], 1 if self.panels[k].stretch else 0)
        for i, k in enumerate(k for k in st.get("strip", []) if k in self.panels):
            b = self.strip_buttons[k]
            self.strip.lay.removeWidget(b)
            self.strip.lay.insertWidget(i, b, 0, Qt.AlignHCenter)
        for k, p in self.panels.items():
            p.where = st.get("where", {}).get(k, self.defaults[k][0])        # new panels: their default place
            p.set_collapsed(k in st.get("collapsed", []), save=False)
        self.set_col_width(int(st.get("width", COL_W)), save=False)
        self._relayout()

    def reset(self, save=True):
        keys = list(self.panels)
        for i, k in enumerate(keys):
            p = self.panels[k]
            self.lay.removeWidget(p)
            self.lay.insertWidget(i, p, 1 if p.stretch else 0)
            b = self.strip_buttons[k]
            self.strip.lay.removeWidget(b)
            self.strip.lay.insertWidget(i, b, 0, Qt.AlignHCenter)
            p.where = self.defaults[k][0]
            if p.where == "col":
                p.take_body()
            p.set_collapsed(self.defaults[k][1], save=False)
        self.set_col_width(COL_W, save=False)
        self._relayout()
        for k, a in self.window_actions.items():
            a.blockSignals(True)
            a.setChecked(self.panels[k].where != "closed")
            a.blockSignals(False)
        if save:
            self.save()
        self.changed.emit()

    # ------------------------------------------------------------------ flyout
    def toggle_flyout(self, panel, force=False):
        btn = self.strip_buttons[panel.key]
        if self.flyout is None:
            self.flyout = Flyout(self)
            self.flyout.closed.connect(self._fly_closed)
        if self.flyout.isVisible() and self.flyout.panel is panel and not force:
            self.flyout.hide()
            return
        for b in self.strip_buttons.values():
            b.setChecked(b is btn)
        self.flyout.show_panel(panel, btn)

    def _fly_closed(self):
        for b in self.strip_buttons.values():
            b.setChecked(False)
        # a click on the same icon must not open it again right away
        p = self.flyout.panel
        if p is not None:
            b = self.strip_buttons[p.key]
            b.setEnabled(False)
            QTimer.singleShot(250, lambda: b.setEnabled(True))

    # ------------------------------------------------------------------ menus
    def panel_menu(self, panel):
        m = QMenu(self)
        if panel.where == "col":
            m.addAction(_t("Expand") if panel.collapsed else "Collapse", lambda: panel.set_collapsed(not panel.collapsed))
            m.addAction(_t("Collapse to icon"), lambda: self.set_where(panel, "icon"))
        else:
            m.addAction(_t("Open"), lambda: self.toggle_flyout(panel, force=True))
            m.addAction(_t("Put back into the column"), lambda: self.set_where(panel, "col"))
        m.addSeparator()
        m.addAction(_t("Close panel"), lambda: self.set_where(panel, "closed"))
        m.addSeparator()
        m.addAction(_t("Collapse all panels"), lambda: self.collapse_all(True))
        m.addAction(_t("Expand all panels"), lambda: self.collapse_all(False))
        m.addAction(_t("Reset panels"), self.reset)
        return m

    def collapse_all(self, on):
        for p in self.panels.values():
            if p.where == "col":
                p.set_collapsed(on, save=False)
        self.save()

    def fill_window_menu(self, menu):
        """Window menu: a tick for every panel (open / close), plus layout commands"""
        for k, p in self.panels.items():
            a = QAction(p.title, menu, checkable=True)
            a.setChecked(p.where != "closed")
            if p.shortcut:
                a.setShortcut(p.shortcut)

            def toggled(on, kk=k):
                pp = self.panels[kk]
                if on:
                    self.show_panel(kk)
                else:
                    self.set_where(pp, "closed")
            a.toggled.connect(toggled)
            self.window_actions[k] = a
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(QAction(_t("Collapse all panels"), menu, triggered=lambda: self.collapse_all(True)))
        menu.addAction(QAction(_t("Expand all panels"), menu, triggered=lambda: self.collapse_all(False)))
        menu.addAction(QAction(_t("All panels to icons"), menu, triggered=self.all_to_icons))
        menu.addAction(QAction(_t("Reset panels"), menu, triggered=self.reset))

    def all_to_icons(self):
        for p in self.panels.values():
            if p.where == "col":
                self.set_where(p, "icon", save=False)
        self.save()

    # ------------------------------------------------------------------ dragging
    def _target(self, g):
        """(where, index) for a drop at global point g, or None"""
        lp = self.mapFromGlobal(g)
        strip_r = self.strip.geometry()
        if not self.strip.isVisible():                 # empty strip: its place still takes a drop
            strip_r = QRect(self.grip.x() - STRIP_W, 0, STRIP_W, self.height())
        if strip_r.adjusted(-8, 0, 4, 0).contains(lp) and strip_r.contains(QPoint(strip_r.center().x(), lp.y())):
            ip = self.strip.mapFromGlobal(g)
            idx = 0
            for i in range(self.strip.lay.count()):
                w = self.strip.lay.itemAt(i).widget()
                if isinstance(w, StripButton) and w.isVisible() and ip.y() > w.geometry().center().y():
                    idx = i + 1
            return "icon", idx
        col_r = self.col.geometry()
        if col_r.adjusted(-8, 0, 8, 0).contains(lp):
            ip = self.inner.mapFromGlobal(g)
            idx = 0
            for i in range(self.lay.count()):
                w = self.lay.itemAt(i).widget()
                if isinstance(w, Panel) and w.isVisible() and ip.y() > w.geometry().center().y():
                    idx = i + 1
            return "col", idx
        return None

    def _show_drop(self, g, panel):
        t = self._target(g)
        if t is None:
            self.marker.hide()
            return
        where, idx = t
        if where == "col":
            ws = [self.lay.itemAt(i).widget() for i in range(self.lay.count())]
            vis = [w for w in ws[idx:] if isinstance(w, Panel) and w.isVisible()]
            if vis:
                y = vis[0].mapTo(self, QPoint(0, 0)).y() - 5
            else:
                prev = [w for w in ws[:idx] if isinstance(w, Panel) and w.isVisible()]
                y = (prev[-1].mapTo(self, QPoint(0, prev[-1].height())).y() + 3) if prev else self.col.y() + 6
            self.marker.setGeometry(self.col.x() + 10, y, self.col_width - 20, 3)
        else:
            if not self.strip.isVisible():
                self.strip.setVisible(True)
            ws = [self.strip.lay.itemAt(i).widget() for i in range(self.strip.lay.count())]
            vis = [w for w in ws[idx:] if isinstance(w, StripButton) and w.isVisible()]
            if vis:
                y = vis[0].mapTo(self, QPoint(0, 0)).y() - 4
            else:
                prev = [w for w in ws[:idx] if isinstance(w, StripButton) and w.isVisible()]
                y = (prev[-1].mapTo(self, QPoint(0, prev[-1].height())).y() + 2) if prev else self.strip.y() + 8
            self.marker.setGeometry(self.strip.x() + 6, y, STRIP_W - 12, 3)
        self.marker.show()
        self.marker.raise_()

    def _drop(self, g, panel):
        self.marker.hide()
        t = self._target(g)
        if t is None:
            self._relayout()
            return
        where, idx = t
        self.set_where(panel, where, index=idx)
