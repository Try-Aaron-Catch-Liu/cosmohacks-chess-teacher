from __future__ import annotations

import chess
from PySide6.QtCore import QByteArray, QMimeData, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from board_widget import PIECE_GLYPHS
from move_tree import MoveTree

PALETTE_ITEMS: list[tuple[chess.Piece | None, str]] = [
    *(
        (chess.Piece(pt, chess.WHITE), PIECE_GLYPHS[chess.Piece(pt, chess.WHITE).symbol()])
        for pt in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING)
    ),
    *(
        (chess.Piece(pt, chess.BLACK), PIECE_GLYPHS[chess.Piece(pt, chess.BLACK).symbol()])
        for pt in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING)
    ),
    (None, "✕"),
]


def _split_icon_and_san(san: str, is_white: bool) -> tuple[str, str]:
    clean = san.lstrip("(")
    trailing = ""
    while clean.endswith(")"):
        clean = clean[:-1]
        trailing += ")"

    if clean and clean[0] in ("N", "B", "R", "Q", "K"):
        sym = clean[0].upper() if is_white else clean[0].lower()
        return PIECE_GLYPHS.get(sym, ""), clean[1:] + trailing
    return "", san


class CapturedPiecesBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(28)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(6)

        self.label = QLabel("")
        self.label.setFont(QFont("Segoe UI Symbol", 14))
        layout.addWidget(self.label)

        self.advantage_label = QLabel("")
        self.advantage_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.advantage_label.setStyleSheet("color: #6b7280;")
        self.advantage_label.hide()
        layout.addWidget(self.advantage_label)

        layout.addStretch(1)

    def set_pieces(self, pieces: list[chess.Piece], advantage: int = 0) -> None:
        if not pieces:
            self.label.setText("")
        else:
            order = {
                chess.QUEEN: 0,
                chess.ROOK: 1,
                chess.BISHOP: 2,
                chess.KNIGHT: 3,
                chess.PAWN: 4,
            }
            ordered = sorted(pieces, key=lambda p: (order.get(p.piece_type, 9), p.color))
            self.label.setText(" ".join(PIECE_GLYPHS[p.symbol()] for p in ordered))

        if advantage > 0:
            self.advantage_label.setText(f"+{advantage}")
            self.advantage_label.show()
        else:
            self.advantage_label.setText("")
            self.advantage_label.hide()


class _DraggablePaletteButton(QPushButton):
    def __init__(self, glyph: str, piece: chess.Piece | None, parent: QWidget | None = None) -> None:
        super().__init__(glyph, parent)
        self.piece = piece
        self._press_pos: QPoint | None = None
        self.setProperty("_palette_draggable", True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (
            self._press_pos is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
            and (event.position().toPoint() - self._press_pos).manhattanLength() >= 8
        ):
            drag = QDrag(self)
            mime = QMimeData()
            payload = "erase" if self.piece is None else self.piece.symbol()
            mime.setData("application/x-chess-setup", QByteArray(payload.encode("utf-8")))
            drag.setMimeData(mime)
            size = 68
            pm = QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pm)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(QFont("Segoe UI Symbol", int(size * 0.74)))
            painter.setPen(QColor(18, 18, 18))
            glyph = "✕" if self.piece is None else PIECE_GLYPHS[self.piece.symbol()]
            painter.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
            painter.end()
            drag.setPixmap(pm)
            drag.setHotSpot(QPoint(size // 2, size // 2))
            self._press_pos = None
            drag.exec(Qt.DropAction.CopyAction)
            return
        super().mouseMoveEvent(event)


class MenuPanel(QWidget):
    new_analysis_requested = Signal()
    setup_requested = Signal()
    load_raw_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        title = QLabel("Start Position")
        title.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
        layout.addWidget(title)

        hint = QLabel("Drag a piece on the board, or pick an option:")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        btn_new = QPushButton("1. New Analysis\nStandard starting position")
        btn_new.setMinimumHeight(54)
        btn_new.clicked.connect(self.new_analysis_requested.emit)
        layout.addWidget(btn_new)

        btn_setup = QPushButton("2. Set Up Position\nPlace or drag pieces first")
        btn_setup.setMinimumHeight(54)
        btn_setup.clicked.connect(self.setup_requested.emit)
        layout.addWidget(btn_setup)

        layout.addWidget(QLabel("3. Load FEN / PGN"))
        self.loader_edit = QPlainTextEdit()
        self.loader_edit.setPlaceholderText("Paste FEN or PGN (Ctrl+V)...")
        self.loader_edit.setFont(QFont("Consolas", 10))
        layout.addWidget(self.loader_edit, stretch=1)

        btn_load = QPushButton("Load & Analyze")
        btn_load.setMinimumHeight(38)
        btn_load.clicked.connect(self._emit_load)
        layout.addWidget(btn_load)

    def _emit_load(self) -> None:
        self.load_raw_requested.emit(self.loader_edit.toPlainText())


class SetupPanel(QWidget):
    back_to_menu = Signal()
    brush_changed = Signal(object, bool)  # (chess.Piece | None, erase)
    turn_toggled = Signal()
    clear_requested = Signal()
    default_requested = Signal()
    apply_requested = Signal()
    allow_illegal_toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        top = QHBoxLayout()
        btn_back = QPushButton("← Menu")
        btn_back.clicked.connect(self.back_to_menu.emit)
        lbl = QLabel("Set Up Position")
        lbl.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        top.addWidget(btn_back)
        top.addWidget(lbl, stretch=1)
        layout.addLayout(top)

        sub = QLabel("Click or drag pieces onto the board; right-click clears.")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        grid_wrap = QWidget()
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        self._palette_buttons: list[tuple[_DraggablePaletteButton, chess.Piece | None]] = []
        for idx, (piece, glyph) in enumerate(PALETTE_ITEMS):
            r, c = divmod(idx, 4)
            btn = _DraggablePaletteButton(glyph, piece)
            btn.setCheckable(True)
            btn.setMinimumSize(46, 46)
            btn.setFont(QFont("Segoe UI Symbol", 20))
            btn.clicked.connect(lambda _=False, p=piece: self._select_piece(p))
            grid.addWidget(btn, r, c)
            self._palette_buttons.append((btn, piece))
        layout.addWidget(grid_wrap)

        self.btn_turn = QPushButton("Turn: White to move")
        self.btn_turn.clicked.connect(self.turn_toggled.emit)
        layout.addWidget(self.btn_turn)

        row = QHBoxLayout()
        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(self.clear_requested.emit)
        btn_default = QPushButton("Default")
        btn_default.clicked.connect(self.default_requested.emit)
        row.addWidget(btn_clear)
        row.addWidget(btn_default)
        layout.addLayout(row)

        self.chk_allow_illegal = QCheckBox("Allow non-standard positions")
        self.chk_allow_illegal.setStyleSheet("color: #6b7280; padding-top: 4px;")

        self.chk_allow_illegal.setCursor(Qt.CursorShape.PointingHandCursor)

        self.chk_allow_illegal.toggled.connect(self.allow_illegal_toggled.emit)
        layout.addWidget(self.chk_allow_illegal)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #f28b82;")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        layout.addStretch(1)

        self.btn_apply = QPushButton("Start Analysis")
        self.btn_apply.setMinimumHeight(40)
        self.btn_apply.clicked.connect(self.apply_requested.emit)
        layout.addWidget(self.btn_apply)

        self._select_piece(chess.Piece(chess.PAWN, chess.WHITE), emit=False)

    def _select_piece(self, piece: chess.Piece | None, emit: bool = True) -> None:
        erase = piece is None
        for btn, p in self._palette_buttons:
            btn.setChecked((erase and p is None) or (not erase and p == piece))
        if emit:
            self.brush_changed.emit(piece, erase)

    def sync_state(self, turn: chess.Color, error: str | None) -> None:
        self.btn_turn.setText("Turn: White to move" if turn == chess.WHITE else "Turn: Black to move")
        if error:
            self.error_label.setText(error)
            self.error_label.show()
            self.btn_apply.setEnabled(False)
        else:
            self.error_label.hide()
            self.btn_apply.setEnabled(True)


class MoveTreeWidget(QWidget):
    """Aligned move list with fixed columns and Chess.com-style piece icons."""

    node_selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 6, 0, 6)

        self._container = QWidget()
        self._grid = QGridLayout(self._container)
        self._grid.setContentsMargins(0, 4, 4, 4)
        self._grid.setHorizontalSpacing(6)
        self._grid.setVerticalSpacing(2)
        self._grid.setColumnMinimumWidth(0, 28)
        self._grid.setColumnMinimumWidth(1, 68)
        self._grid.setColumnMinimumWidth(2, 68)
        self._grid.setColumnStretch(3, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._container.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        scroll.setWidget(self._container)
        outer.addWidget(scroll)

    def _make_move_cell(
        self, nid: int, prefix: str, san: str, depth: int, is_white: bool, is_current: bool
    ) -> QWidget:
        cell = QWidget()
        cell.setFixedHeight(24)
        hl = QHBoxLayout(cell)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(3)
        hl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        if prefix.startswith("("):
            p_lbl = QLabel(prefix)
            p_lbl.setFont(QFont("Consolas", 10))
            p_lbl.setStyleSheet("color: #6b7280;")
            hl.addWidget(p_lbl)

        cell.setStyleSheet("background: transparent; border: none;")

        icon, display_san = _split_icon_and_san(san, is_white)

        btn = QPushButton(display_san)
        btn.setFont(QFont("Consolas", 10, QFont.Weight.Bold if is_current else QFont.Weight.Normal))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFlat(True)

        # Draw the chess piece icon onto a separate QPixmap to save space and enable precise styling
        if icon:
            size = 15
            pm = QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setFont(QFont("Segoe UI Symbol", 13))
            
            # Chess.com pieces turn white on blue backgrounds 
            if is_current:
                p.setPen(QColor(255, 255, 255))
            else:
                p.setPen(QColor(18, 18, 18))
                
            p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, icon)
            p.end()
            
            btn.setIcon(QIcon(pm))
            btn.setIconSize(QSize(size, size))

        if is_current:
            btn.setStyleSheet(
                "QPushButton { background-color: #4a72a2; color: #ffffff; border: none; border-radius: 4px; padding: 2px 5px; text-align: left; }"
            )
        else:
            color = "#1f242b" if depth == 0 else "#4a5568"
            btn.setStyleSheet(
                f"QPushButton {{ background-color: transparent; color: {color}; border: none; padding: 2px 4px; text-align: left; }}"
                f"QPushButton:hover {{ background-color: #e2e8f0; border-radius: 4px; }}"
            )
            
        btn.clicked.connect(lambda _=False, target=nid: self.node_selected.emit(target))
        hl.addWidget(btn)
        return cell
    
    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def _board_for_node(self, tree: MoveTree, node_id: int, cache: dict[int, chess.Board]) -> chess.Board:
        if node_id not in cache:
            cache[node_id] = tree.board_at(node_id)
        return cache[node_id]

    def _make_move_row(
        self,
        tree: MoveTree,
        node_id: int,
        prefix: str,
        depth: int,
        is_white: bool,
        prefix_width: int = 38,
    ) -> QWidget:
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(4)
        hl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        if prefix:
            lbl = QLabel(prefix)
            lbl.setFixedWidth(prefix_width)
            lbl.setFont(QFont("Consolas", 9 if depth > 0 else 10))
            lbl.setStyleSheet("color: #6b7280; background: transparent; border: none;")
            hl.addWidget(lbl)

        cell = self._make_move_cell(
            node_id, "", tree.nodes[node_id]["san"], depth, is_white, node_id == tree.current
        )
        cell.setMinimumWidth(64)
        hl.addWidget(cell)
        return row

    def _make_branch_frame(self, depth: int) -> tuple[QFrame, QVBoxLayout]:
        box = QFrame()
        box.setObjectName("branchBox")
        if depth > 0:
            box.setStyleSheet(
                "QFrame#branchBox { background: transparent; border: none; "
                "margin-left: 12px; padding-left: 4px; }"
            )
        else:
            box.setStyleSheet("QFrame#branchBox { background: transparent; border: none; }")
        vbox = QVBoxLayout(box)
        vbox.setContentsMargins(0, 2, 2, 2)
        vbox.setSpacing(2)
        return box, vbox

    def _append_line_into(
        self,
        tree: MoveTree,
        vbox: QVBoxLayout,
        start_node_id: int,
        depth: int,
        cache: dict[int, chess.Board],
        force_black_num: bool = False,
    ) -> None:
        curr_id = start_node_id
        need_black_num = force_black_num

        while curr_id is not None:
            parent_id = tree.nodes[curr_id]["parent"]
            p_board = self._board_for_node(tree, parent_id, cache)
            is_white = p_board.turn == chess.WHITE
            san = tree.nodes[curr_id]["san"]

            if is_white:
                row_w = QWidget()
                row_hl = QHBoxLayout(row_w)
                row_hl.setContentsMargins(0, 0, 0, 0)
                row_hl.setSpacing(4)
                row_hl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

                num_lbl = QLabel(f"{p_board.fullmove_number}.")
                num_lbl.setFixedWidth(28 if depth == 0 else 34)
                num_lbl.setFont(QFont("Consolas", 9 if depth > 0 else 10))
                num_lbl.setStyleSheet("color: #6b7280; background: transparent; border: none;")
                row_hl.addWidget(num_lbl)

                w_cell = self._make_move_cell(curr_id, "", san, depth, True, curr_id == tree.current)
                w_cell.setMinimumWidth(68)
                row_hl.addWidget(w_cell)

                curr_children = tree.nodes[curr_id]["children"]
                black_id = curr_children[0] if curr_children else None
                if black_id is not None:
                    b_cell = self._make_move_cell(
                        black_id, "", tree.nodes[black_id]["san"], depth, False, black_id == tree.current
                    )
                    b_cell.setMinimumWidth(68)
                    row_hl.addWidget(b_cell)

                vbox.addWidget(row_w)

                # Process alternative branches from White's move
                for alt_id in curr_children[1:]:
                    alt_box, alt_vbox = self._make_branch_frame(depth + 1)
                    self._append_line_into(tree, alt_vbox, alt_id, depth + 1, cache, force_black_num=True)
                    vbox.addWidget(alt_box)

                # Jump to the next mainline move after the Black reply is addressed
                if black_id is not None:
                    black_children = tree.nodes[black_id]["children"]
                    # Process alternative branches from Black's move
                    for alt_id in black_children[1:]:
                        alt_box, alt_vbox = self._make_branch_frame(depth + 1)
                        self._append_line_into(tree, alt_vbox, alt_id, depth + 1, cache, force_black_num=False)
                        vbox.addWidget(alt_box)

                    curr_id = black_children[0] if black_children else None
                else:
                    curr_id = None
                    
                need_black_num = False
            else:
                # Black's branch half-move logic — updated to use "..." formatting
                prefix = f"{p_board.fullmove_number}..." if (need_black_num or depth > 0) else ""
                vbox.addWidget(
                    self._make_move_row(
                        tree,
                        curr_id,
                        prefix,
                        depth,
                        False,
                        prefix_width=40 if prefix else 28,
                    )
                )

                curr_children = tree.nodes[curr_id]["children"]
                for alt_id in curr_children[1:]:
                    alt_box, alt_vbox = self._make_branch_frame(depth + 1)
                    self._append_line_into(tree, alt_vbox, alt_id, depth + 1, cache, force_black_num=False)
                    vbox.addWidget(alt_box)

                curr_id = curr_children[0] if curr_children else None
                need_black_num = False

    def rebuild(self, tree: MoveTree) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not tree.nodes[0]["children"]:
            empty = QLabel("No moves yet.")
            empty.setStyleSheet("color: #6b7280;")
            self._grid.addWidget(empty, 0, 0, 1, 3)
            return

        cache: dict[int, chess.Board] = {}
        children = tree.nodes[0]["children"]
        
        box = QFrame()
        box.setStyleSheet("QFrame { background: transparent; border: none; }")
        vbox = QVBoxLayout(box)
        vbox.setContentsMargins(0, 2, 2, 2)
        vbox.setSpacing(2)
        
        # Build the initial mainline starting from the first move
        is_w = self._board_for_node(tree, 0, cache).turn == chess.WHITE
        self._append_line_into(tree, vbox, children[0], 0, cache, force_black_num=not is_w)
        
        # Build any what-if variations right off the first move (Root node sidelines)
        for alt_id in children[1:]:
            alt_box, alt_vbox = self._make_branch_frame(1)
            p_board = self._board_for_node(tree, 0, cache)
            self._append_line_into(tree, alt_vbox, alt_id, 1, cache, force_black_num=p_board.turn == chess.BLACK)
            vbox.addWidget(alt_box)
            
        self._grid.addWidget(box, 0, 0, 1, 4)
        self._grid.setRowStretch(1, 1)


class AnalysisPanel(QWidget):
    back_to_menu = Signal()
    manual_move_submitted = Signal(str)
    node_selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        top = QHBoxLayout()
        btn_back = QPushButton("← Menu")
        btn_back.clicked.connect(self.back_to_menu.emit)
        self.turn_label = QLabel("White to move")
        self.turn_label.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        top.addWidget(btn_back)
        top.addWidget(self.turn_label, stretch=1)
        layout.addLayout(top)

        self.manual_input = QLineEdit()
        self.manual_input.setPlaceholderText("Move (Nf3, e2e4) + Enter")
        self.manual_input.setFont(QFont("Consolas", 10))
        self.manual_input.returnPressed.connect(self._submit_manual)
        layout.addWidget(self.manual_input)

        self.tree_widget = MoveTreeWidget()
        self.tree_widget.node_selected.connect(self.node_selected.emit)
        layout.addWidget(self.tree_widget, stretch=1)

    def _submit_manual(self) -> None:
        text = self.manual_input.text().strip()
        if text:
            self.manual_move_submitted.emit(text)
            self.manual_input.clear()

    def sync(self, board: chess.Board, tree: MoveTree) -> None:
        side = "White to move" if board.turn == chess.WHITE else "Black to move"
        self.turn_label.setText(side)
        self.tree_widget.rebuild(tree)


class SidePanelStack(QStackedWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(290)
        self.setMaximumWidth(400)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

        self.menu = MenuPanel(self)
        self.setup = SetupPanel(self)
        self.analysis = AnalysisPanel(self)

        self.addWidget(self.menu)
        self.addWidget(self.setup)
        self.addWidget(self.analysis)


class TeacherDockContent(QWidget):
    prompt_submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QLabel("Chess Teacher")
        header.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        layout.addWidget(header)

        sub = QLabel("Drag title bar outside main window to float; drag back to dock.")
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #9aa0a6;")
        layout.addWidget(sub)

        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setPlainText("Coach: Ready. Ask about plans, tactics, or engine trees.")
        layout.addWidget(self.history, stretch=1)

        row = QHBoxLayout()
        self.draft = QLineEdit()
        self.draft.setPlaceholderText("Ask Coach...")
        self.draft.returnPressed.connect(self._send)
        btn_send = QPushButton("Send")
        btn_send.clicked.connect(self._send)
        row.addWidget(self.draft, stretch=1)
        row.addWidget(btn_send)
        layout.addLayout(row)

    def _send(self) -> None:
        text = self.draft.text().strip()
        if not text:
            return
        self.append_message("You", text)
        self.draft.clear()
        self.prompt_submitted.emit(text)

    def append_message(self, speaker: str, text: str) -> None:
        self.history.appendPlainText(f"{speaker}: {text}")