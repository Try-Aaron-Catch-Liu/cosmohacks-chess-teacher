from __future__ import annotations

import io
import sys
import chess
import chess.pgn
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)
from board_widget import BoardWidget
from move_tree import MoveTree
from panels import CapturedPiecesBar, SidePanelStack, TeacherDockContent

class _DockTitleCursorFilter(QObject):
    """Shows an open-hand cursor when hovering the QDockWidget title strip and closed-hand while dragging."""

    def __init__(self, dock: QDockWidget) -> None:
        super().__init__(dock)
        self._dock = dock
        self._dragging = False
        self._title_cursor_applied = False

    def _title_bar_rect_global(self):
        tb = self._dock.titleBarWidget()
        if tb is not None and tb.isVisible():
            top_left = tb.mapToGlobal(tb.rect().topLeft())
            return top_left, tb.size()

        # Native QDockWidget title bar sits at the top of the dock widget
        content = self._dock.widget()
        dock_top_left = self._dock.mapToGlobal(self._dock.rect().topLeft())
        width = self._dock.width()
        if content is not None and content.isVisible():
            content_top = content.mapToGlobal(content.rect().topLeft()).y()
            height = max(18, content_top - dock_top_left.y())
        else:
            height = max(
                24,
                self._dock.style().pixelMetric(
                    self._dock.style().PixelMetric.PM_TitleBarHeight,
                    None,
                    self._dock,
                ),
            )
        from PySide6.QtCore import QRect, QSize
        return dock_top_left, QSize(width, height)

    def _cursor_in_title_bar(self, global_pos) -> bool:
        from PySide6.QtCore import QRect
        top_left, size = self._title_bar_rect_global()
        rect = QRect(top_left, size)
        return rect.contains(global_pos)

    def _apply_cursor(self, shape: Qt.CursorShape | None) -> None:
        target = self._dock.titleBarWidget() or self._dock
        if shape is None:
            if self._title_cursor_applied:
                target.unsetCursor()
                self._title_cursor_applied = False
        else:
            target.setCursor(shape)
            self._title_cursor_applied = True

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        et = event.type()
        if et in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
            global_pos = (
                event.globalPosition().toPoint()
                if hasattr(event, "globalPosition")
                else self._dock.mapFromGlobal(self._dock.cursor().pos()) and self._dock.cursor().pos()
            )
            if self._dragging:
                self._apply_cursor(Qt.CursorShape.ClosedHandCursor)
            elif self._cursor_in_title_bar(global_pos):
                self._apply_cursor(Qt.CursorShape.OpenHandCursor)
            else:
                self._apply_cursor(None)
        elif et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            if self._cursor_in_title_bar(event.globalPosition().toPoint()):
                self._dragging = True
                self._apply_cursor(Qt.CursorShape.ClosedHandCursor)
        elif et == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                self._dragging = False
                if self._cursor_in_title_bar(event.globalPosition().toPoint()):
                    self._apply_cursor(Qt.CursorShape.OpenHandCursor)
                else:
                    self._apply_cursor(None)
        elif et in (QEvent.Type.Leave, QEvent.Type.HoverLeave) and not self._dragging:
            if obj is self._dock:
                self._apply_cursor(None)
        return False

class _ButtonPressCursorFilter(QObject):
    """Shows a pointing hand on hover/press for enabled QPushButtons (and closed hand while dragging palette pieces)."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if not isinstance(obj, QPushButton):
            return False

        et = event.type()
        if et in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
            if obj.isEnabled():
                obj.setCursor(Qt.CursorShape.PointingHandCursor)
        elif et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            if obj.isEnabled():
                # Palette buttons support drag-out; regular buttons stay pointing hand while pressed
                if obj.property("_palette_draggable"):
                    obj.setCursor(Qt.CursorShape.ClosedHandCursor)
                else:
                    obj.setCursor(Qt.CursorShape.PointingHandCursor)
        elif et == QEvent.Type.MouseButtonRelease:
            if obj.isEnabled():
                obj.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                obj.unsetCursor()
        elif et in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
            obj.unsetCursor()
        return False

class ChessTeacherWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("CosmoHacks Chess Teacher")
        self.resize(1240, 760)

        self.tree = MoveTree(chess.STARTING_FEN)
        self.board = self.tree.board_at(0)
        self.mode = "menu"
        self.allow_illegal_setup = False

        central = QWidget()
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        board_col = QWidget(central)
        board_layout = QVBoxLayout(board_col)
        board_layout.setContentsMargins(0, 0, 0, 0)
        board_layout.setSpacing(0)

        self.top_captured = CapturedPiecesBar(board_col)
        self.board_widget = BoardWidget(board_col)
        self.bottom_captured = CapturedPiecesBar(board_col)
        board_layout.addWidget(self.top_captured)
        board_layout.addWidget(self.board_widget, stretch=1)
        board_layout.addWidget(self.bottom_captured)

        self.side_panels = SidePanelStack(central)
        root_layout.addWidget(board_col, stretch=1)
        root_layout.addWidget(self.side_panels)
        self.setCentralWidget(central)

        self.teacher_dock = QDockWidget("Chess Teacher", self)
        self.teacher_dock.setObjectName("TeacherDock")
        self.teacher_dock.setAllowedAreas(
            Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.LeftDockWidgetArea
        )
        self.teacher_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        self.teacher_content = TeacherDockContent(self.teacher_dock)
        self.teacher_dock.setWidget(self.teacher_content)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.teacher_dock)

        self._dock_cursor_filter = _DockTitleCursorFilter(self.teacher_dock)
        self._enable_dock_mouse_tracking()

        self._button_cursor_filter = _ButtonPressCursorFilter(self)
        QApplication.instance().installEventFilter(self._button_cursor_filter)

        self.status = QStatusBar(self)
        self.setStatusBar(self.status)

        self._wire_signals()
        self._wire_shortcuts()
        self._enter_menu()

    def _enable_dock_mouse_tracking(self) -> None:
        widgets = [self.teacher_dock, *self.teacher_dock.findChildren(QWidget)]
        for w in widgets:
            w.setMouseTracking(True)
            w.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            w.installEventFilter(self._dock_cursor_filter)

    def _wire_signals(self) -> None:
        self.board_widget.move_committed.connect(self._on_board_move)
        self.board_widget.setup_changed.connect(self._on_setup_changed)
        self.board_widget.status_message.connect(self._set_status)
        self.board_widget.piece_dropped.connect(self._on_setup_piece_dropped)

        m = self.side_panels.menu
        m.new_analysis_requested.connect(self._enter_analysis)
        m.setup_requested.connect(self._enter_setup)
        m.load_raw_requested.connect(self._load_fen_or_pgn)

        s = self.side_panels.setup
        s.back_to_menu.connect(self._enter_menu)
        s.brush_changed.connect(self.board_widget.set_setup_brush)
        s.turn_toggled.connect(self._toggle_setup_turn)
        s.clear_requested.connect(self._clear_setup)
        s.default_requested.connect(self._default_setup)
        s.apply_requested.connect(self._apply_setup)
        s.allow_illegal_toggled.connect(self._toggle_allow_illegal)

        a = self.side_panels.analysis
        a.back_to_menu.connect(self._enter_menu)
        a.manual_move_submitted.connect(self._on_manual_move)
        a.node_selected.connect(self._select_node)

        self.teacher_content.prompt_submitted.connect(self._on_teacher_prompt)

    def _wire_shortcuts(self) -> None:
        QShortcut(QKeySequence("F"), self, activated=self._flip_board)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=lambda: self._step_ply(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=lambda: self._step_ply(1))

    def _flip_board(self) -> None:
        self.board_widget.flip()
        self._sync_captured_bars()

    def _sync_captured_bars(self) -> None:
        by_white, by_black = self.board_widget.captured_pieces(self.tree.start_fen)
        values = {
            chess.PAWN: 1,
            chess.KNIGHT: 3,
            chess.BISHOP: 3,
            chess.ROOK: 5,
            chess.QUEEN: 9,
        }
        white_pts = sum(values.get(p.piece_type, 0) for p in by_white)
        black_pts = sum(values.get(p.piece_type, 0) for p in by_black)
        white_adv = max(0, white_pts - black_pts)
        black_adv = max(0, black_pts - white_pts)

        if self.board_widget.flipped:
            self.top_captured.set_pieces(by_white, white_adv)
            self.bottom_captured.set_pieces(by_black, black_adv)
        else:
            self.top_captured.set_pieces(by_black, black_adv)
            self.bottom_captured.set_pieces(by_white, white_adv)

    def _set_status(self, note: str) -> None:
        ply = self.tree.ply_of(self.tree.current)
        outcome = ""
        if self.mode != "setup":
            res = self.board.outcome(claim_draw=True)
            if res is not None:
                if res.termination == chess.Termination.CHECKMATE:
                    winner = "White" if res.winner == chess.WHITE else "Black"
                    outcome = f"CHECKMATE — {winner} wins | "
                else:
                    outcome = f"DRAW ({res.termination.name.replace('_', ' ').title()}) | "
            elif self.board.is_check():
                outcome = "CHECK | "
        self.status.showMessage(f"[{self.mode.upper()} | Ply {ply}] {outcome}{note}")

    def _enter_menu(self) -> None:
        self.mode = "menu"
        self.tree.reset(chess.STARTING_FEN)
        self.board = self.tree.board_at(0)
        self.board_widget.set_setup_mode(False)
        self.board_widget.set_board(self.board)
        self._sync_captured_bars()
        self.side_panels.setCurrentIndex(0)
        self._set_status("Menu ready")

    def _enter_setup(self) -> None:
        self.mode = "setup"
        self.board = chess.Board()
        self.board_widget.set_setup_mode(True)
        self.board_widget.set_board(self.board)
        self._sync_captured_bars()
        self.side_panels.setCurrentIndex(1)
        self._on_setup_changed()

    def _enter_analysis(self) -> None:
        self.mode = "analysis"
        self.tree.reset(chess.STARTING_FEN)
        self.board = self.tree.board_at(0)
        self.board_widget.set_setup_mode(False)
        self.board_widget.set_board(self.board)
        self._sync_captured_bars()
        self.side_panels.analysis.sync(self.board, self.tree)
        self.side_panels.setCurrentIndex(2)
        self._set_status("Analysis started")

    def _toggle_allow_illegal(self, allowed: bool) -> None:
        self.allow_illegal_setup = allowed
        self._on_setup_changed()

    def _validate_setup(self) -> str | None:
        w_kings = len(self.board.pieces(chess.KING, chess.WHITE))
        b_kings = len(self.board.pieces(chess.KING, chess.BLACK))
        if w_kings != 1:
            return f"White must have exactly 1 king (found {w_kings})."
        if b_kings != 1:
            return f"Black must have exactly 1 king (found {b_kings})."
        
        opp_king = self.board.king(not self.board.turn)
        if opp_king is not None and self.board.is_attacked_by(self.board.turn, opp_king):
            return "Opponent king cannot be in check on your turn."
            
        if not self.allow_illegal_setup and not self.board.is_valid():
            return "Invalid board configuration."
            
        return None

    def _on_setup_piece_dropped(
        self, sq: chess.Square, piece: chess.Piece | None, erase: bool
    ) -> None:
        if self.mode != "setup":
            return
        if erase:
            self.board.remove_piece_at(sq)
        elif piece is not None:
            self.board.set_piece_at(sq, piece)
        self._on_setup_changed()

    def _on_setup_changed(self) -> None:
        err = self._validate_setup()
        self.side_panels.setup.sync_state(self.board.turn, err)
        self._sync_captured_bars()
        self.board_widget.update()
        self._set_status(err or "Setup valid")

    def _toggle_setup_turn(self) -> None:
        self.board.turn = not self.board.turn
        self._on_setup_changed()

    def _clear_setup(self) -> None:
        self.board.clear_board()
        self._on_setup_changed()

    def _default_setup(self) -> None:
        self.board = chess.Board()
        self.board_widget.set_board(self.board)
        self._on_setup_changed()

    def _apply_setup(self) -> None:
        err = self._validate_setup()
        if err:
            self._set_status(err)
            return
        self.tree.reset(self.board.fen())
        self.board = self.tree.board_at(0)
        self.mode = "analysis"
        self.board_widget.set_setup_mode(False)
        self.board_widget.set_board(self.board)
        self._sync_captured_bars()
        self.side_panels.analysis.sync(self.board, self.tree)
        self.side_panels.setCurrentIndex(2)
        self._set_status("Custom position loaded")

    def _load_fen_or_pgn(self, raw: str) -> None:
        text = raw.strip()
        if not text:
            self._set_status("Paste a FEN or PGN first")
            return
        if "[" not in text and "1." not in text:
            try:
                loaded = chess.Board(text)
                self.tree.reset(loaded.fen())
                self.board = self.tree.board_at(0)
                self.mode = "analysis"
                self.board_widget.set_setup_mode(False)
                self.board_widget.set_board(self.board)
                self._sync_captured_bars()
                self.side_panels.analysis.sync(self.board, self.tree)
                self.side_panels.setCurrentIndex(2)
                self._set_status("Loaded FEN")
                return
            except ValueError:
                pass

        game = chess.pgn.read_game(io.StringIO(text))
        if game is not None and (game.headers.get("Event") != "?" or any(game.mainline_moves())):
            self.tree.load_pgn_game(game)
            self.board = self.tree.board_at(0)
            self.mode = "analysis"
            self.board_widget.set_setup_mode(False)
            self.board_widget.set_board(self.board)
            self._sync_captured_bars()
            self.side_panels.analysis.sync(self.board, self.tree)
            self.side_panels.setCurrentIndex(2)
            self._set_status("Loaded PGN with branches")
            return

        self._set_status("Could not parse FEN or PGN")

    def _on_board_move(self, mv: chess.Move) -> None:
        ok, info = self.tree.add_move(mv)
        if not ok:
            self._set_status(info)
            return
        self.board = self.tree.board_at(self.tree.current)
        self.mode = "analysis"
        self.board_widget.set_setup_mode(False)
        self.board_widget.set_board(self.board)
        self._sync_captured_bars()
        self.side_panels.analysis.sync(self.board, self.tree)
        self.side_panels.setCurrentIndex(2)
        self._set_status(f"Played {info}")

    def _on_manual_move(self, raw: str) -> None:
        mv: chess.Move | None = None
        try:
            mv = self.board.parse_san(raw)
        except ValueError:
            try:
                cand = chess.Move.from_uci(raw.lower())
                if cand in self.board.legal_moves:
                    mv = cand
            except ValueError:
                mv = None
        if mv is None:
            self._set_status(f"Illegal or unknown move: {raw}")
            return
        self._on_board_move(mv)

    def _select_node(self, node_id: int) -> None:
        self.tree.current = node_id
        self.board = self.tree.board_at(node_id)
        self.board_widget.set_board(self.board)
        self._sync_captured_bars()
        self.side_panels.analysis.sync(self.board, self.tree)
        self._set_status(f"Jumped to ply {self.tree.ply_of(node_id)}")

    def _step_ply(self, delta: int) -> None:
        if self.mode != "analysis":
            return
        self.tree.step_mainline(delta)
        self.board = self.tree.board_at(self.tree.current)
        self.board_widget.set_board(self.board)
        self._sync_captured_bars()
        self.side_panels.analysis.sync(self.board, self.tree)
        self._set_status(f"Ply {self.tree.ply_of(self.tree.current)}")

    def _on_teacher_prompt(self, prompt: str) -> None:
        _ = prompt
        self.teacher_content.append_message(
            "Coach",
            f"FEN: {self.board.fen()} (Stockfish bridge next)",
        )


def main() -> None:
    app = QApplication(sys.argv)
    win = ChessTeacherWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()