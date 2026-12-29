from __future__ import annotations

import chess
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

PIECE_GLYPHS: dict[str, str] = {
    "P": "♙", "N": "♘", "B": "♗", "R": "♖", "Q": "♕", "K": "♔",
    "p": "♟", "n": "♞", "b": "♝", "r": "♜", "q": "♛", "k": "♚",
}


class PromotionDialog(QDialog):
    def __init__(self, color: chess.Color, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Promote Pawn")
        self.setModal(True)
        self.chosen_piece: chess.PieceType | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Choose promotion piece:"))
        row = QHBoxLayout()
        for pt in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT):
            sym = chess.Piece(pt, color).symbol()
            btn = QPushButton(PIECE_GLYPHS[sym])
            btn.setFixedSize(56, 56)
            btn.setFont(QFont("Segoe UI Symbol", 28))
            btn.clicked.connect(lambda _=False, p=pt: self._pick(p))
            row.addWidget(btn)
        layout.addLayout(row)

    def _pick(self, pt: chess.PieceType) -> None:
        self.chosen_piece = pt
        self.accept()


class BoardWidget(QWidget):
    """Resizable 2D chess board supporting drag/drop, click-click, and setup mode."""

    move_committed = Signal(object)  # emits chess.Move
    setup_changed = Signal()
    status_message = Signal(str)
    piece_dropped = Signal(object, object, bool)  # (chess.Square, chess.Piece | None, erase)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(360, 360)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)

        self.board = chess.Board()
        self.flipped = False
        self.setup_mode = False
        self.setup_piece: chess.Piece | None = chess.Piece(chess.PAWN, chess.WHITE)
        self.setup_erase = False

        self.selected_sq: chess.Square | None = None
        self.legal_targets: set[chess.Square] = set()
        self.dragging_sq: chess.Square | None = None
        self.drag_pos = QPoint()
        self.drop_hover_sq: chess.Square | None = None
        self.off_board_drag = False
        self.pending_promo: tuple[chess.Square, chess.Square, chess.Color] | None = None
        self._promo_rects: list[tuple[QRect, chess.PieceType | None]] = []

        self.illegal_sq: chess.Square | None = None
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._clear_flash)

    def set_board(self, board: chess.Board) -> None:
        self.board = board
        self.selected_sq = None
        self.legal_targets.clear()
        self.dragging_sq = None
        self.drop_hover_sq = None
        self.pending_promo = None
        self._promo_rects = []
        self.update()

    def set_setup_mode(self, enabled: bool) -> None:
        self.setup_mode = enabled
        self.selected_sq = None
        self.legal_targets.clear()
        self.dragging_sq = None
        self.drop_hover_sq = None
        self.pending_promo = None
        self._promo_rects = []
        self.update()

    def set_setup_brush(self, piece: chess.Piece | None, erase: bool = False) -> None:
        self.setup_piece = piece
        self.setup_erase = erase

    def flip(self) -> None:
        self.flipped = not self.flipped
        self.update()

    def captured_pieces(
        self, start_fen: str = chess.STARTING_FEN
    ) -> tuple[list[chess.Piece], list[chess.Piece]]:
        """Returns (captured_by_white, captured_by_black)."""
        start = chess.Board(start_fen)
        by_white: list[chess.Piece] = []
        by_black: list[chess.Piece] = []
        for pt in chess.PIECE_TYPES:
            w_diff = len(start.pieces(pt, chess.WHITE)) - len(self.board.pieces(pt, chess.WHITE))
            b_diff = len(start.pieces(pt, chess.BLACK)) - len(self.board.pieces(pt, chess.BLACK))
            if b_diff > 0:
                by_white.extend([chess.Piece(pt, chess.BLACK)] * b_diff)
            if w_diff > 0:
                by_black.extend([chess.Piece(pt, chess.WHITE)] * w_diff)
        return by_white[:16], by_black[:16]

    def _board_rect(self) -> QRect:
        side = min(self.width(), self.height())
        sq = max(40, side // 8)
        board_px = sq * 8
        ox = (self.width() - board_px) // 2
        oy = (self.height() - board_px) // 2
        return QRect(ox, oy, board_px, board_px)

    def _square_rect(self, sq: chess.Square, br: QRect) -> QRect:
        sq_size = br.width() // 8
        f, r = chess.square_file(sq), chess.square_rank(sq)
        col = 7 - f if self.flipped else f
        row = r if self.flipped else 7 - r
        return QRect(br.x() + col * sq_size, br.y() + row * sq_size, sq_size, sq_size)

    def _square_at(self, pos: QPoint) -> chess.Square | None:
        br = self._board_rect()
        if not br.contains(pos):
            return None
        sq_size = br.width() // 8
        col = (pos.x() - br.x()) // sq_size
        row = (pos.y() - br.y()) // sq_size
        if not (0 <= col < 8 and 0 <= row < 8):
            return None
        f = 7 - col if self.flipped else col
        r = row if self.flipped else 7 - row
        return chess.square(f, r)

    def _clamp_to_board(self, pos: QPoint, br: QRect) -> QPoint:
        x = max(br.left(), min(pos.x(), br.right()))
        y = max(br.top(), min(pos.y(), br.bottom()))
        return QPoint(x, y)

    def _flash_illegal(self, sq: chess.Square | None, msg: str) -> None:
        self.illegal_sq = sq
        self.status_message.emit(msg)
        self._flash_timer.start(450)
        self.update()

    def _clear_flash(self) -> None:
        self.illegal_sq = None
        self.update()

    def _compute_promo_rects(self) -> list[tuple[QRect, chess.PieceType | None]]:
        if self.pending_promo is None:
            return []
        _frm, to, _turn = self.pending_promo
        br = self._board_rect()
        sq_size = br.width() // 8
        f, r = chess.square_file(to), chess.square_rank(to)
        col = 7 - f if self.flipped else f
        row = r if self.flipped else 7 - r

        pieces = [chess.QUEEN, chess.KNIGHT, chess.ROOK, chess.BISHOP]
        direction = 1 if row <= 3 else -1
        rects: list[tuple[QRect, chess.PieceType | None]] = []
        for i, pt in enumerate(pieces):
            rr = row + i * direction
            if 0 <= rr < 8:
                rects.append((QRect(br.x() + col * sq_size, br.y() + rr * sq_size, sq_size, sq_size), pt))

        cancel_row = row + len(pieces) * direction
        if 0 <= cancel_row < 8:
            rects.append((QRect(br.x() + col * sq_size, br.y() + cancel_row * sq_size, sq_size, sq_size), None))
        return rects

    def _try_emit_move(self, frm: chess.Square, to: chess.Square) -> None:
        piece = self.board.piece_at(frm)
        if (
            piece is not None
            and piece.piece_type == chess.PAWN
            and chess.square_rank(to) in (0, 7)
            and chess.Move(frm, to, promotion=chess.QUEEN) in self.board.legal_moves
        ):
            self.selected_sq = None
            self.legal_targets.clear()
            self.dragging_sq = None
            self.pending_promo = (frm, to, self.board.turn)
            self._promo_rects = self._compute_promo_rects()
            self.update()
            return

        mv = chess.Move(frm, to)
        if mv not in self.board.legal_moves:
            self._flash_illegal(to, f"Illegal move: {chess.square_name(frm)}→{chess.square_name(to)}")
            return

        self.selected_sq = None
        self.legal_targets.clear()
        self.move_committed.emit(mv)

    def dragEnterEvent(self, event) -> None:
        if self.setup_mode and event.mimeData().hasFormat("application/x-chess-setup"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if not self.setup_mode or not event.mimeData().hasFormat("application/x-chess-setup"):
            event.ignore()
            return
        pos = event.position().toPoint()
        self.drop_hover_sq = self._square_at(pos)
        self.off_board_drag = self.drop_hover_sq is None
        event.acceptProposedAction()
        self.update()

    def dragLeaveEvent(self, _event) -> None:
        self.drop_hover_sq = None
        self.off_board_drag = False
        self.update()

    def dropEvent(self, event) -> None:
        sq = self._square_at(event.position().toPoint())
        raw = bytes(event.mimeData().data("application/x-chess-setup")).decode("utf-8", errors="ignore")
        self.drop_hover_sq = None
        self.update()
        if sq is None or not self.setup_mode:
            event.ignore()
            return
        if raw == "erase":
            self.piece_dropped.emit(sq, None, True)
        else:
            piece = chess.Piece.from_symbol(raw) if len(raw) == 1 else None
            self.piece_dropped.emit(sq, piece, False)
        event.acceptProposedAction()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint()
        if self.pending_promo is not None:
            if event.button() == Qt.MouseButton.RightButton:
                self.pending_promo = None
                self._promo_rects = []
                self.update()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                for rect, pt in self._promo_rects:
                    if rect.contains(pos):
                        frm, to, _turn = self.pending_promo
                        self.pending_promo = None
                        self._promo_rects = []
                        self.update()
                        if pt is not None:
                            mv = chess.Move(frm, to, promotion=pt)
                            if mv in self.board.legal_moves:
                                self.move_committed.emit(mv)
                        return
                self.pending_promo = None
                self._promo_rects = []
                self.update()
            return

        sq = self._square_at(pos)
        if sq is None:
            return

        if self.setup_mode:
            if event.button() == Qt.MouseButton.RightButton:
                self.board.remove_piece_at(sq)
                self.selected_sq = None
                self.setup_changed.emit()
                self.update()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                if self.selected_sq is not None and self.selected_sq != sq:
                    moving = self.board.remove_piece_at(self.selected_sq)
                    if moving is not None:
                        self.board.set_piece_at(sq, moving)
                    self.selected_sq = None
                    self.setup_changed.emit()
                elif self.board.piece_at(sq) is not None:
                    self.selected_sq = sq
                    self.dragging_sq = sq
                    self.drag_pos = pos
                elif self.setup_erase:
                    self.board.remove_piece_at(sq)
                    self.setup_changed.emit()
                elif self.setup_piece is not None:
                    self.board.set_piece_at(sq, self.setup_piece)
                    self.setup_changed.emit()
                self.update()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        if self.selected_sq is not None and sq in self.legal_targets:
            self._try_emit_move(self.selected_sq, sq)
            return

        piece = self.board.piece_at(sq)
        if piece and piece.color == self.board.turn:
            self.selected_sq = sq
            self.dragging_sq = sq
            self.drag_pos = pos
            self.legal_targets = {m.to_square for m in self.board.legal_moves if m.from_square == sq}
        else:
            if piece is not None:
                self._flash_illegal(sq, "Not that color's turn")
            self.selected_sq = None
            self.legal_targets.clear()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint()
        if self.dragging_sq is not None:
            self.drag_pos = pos
            self.off_board_drag = self._square_at(pos) is None
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
            return

        sq = self._square_at(pos)
        if sq is not None:
            p = self.board.piece_at(sq)
            if p and (self.setup_mode or p.color == self.board.turn):
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                return
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self.dragging_sq is None:
            return
        frm = self.dragging_sq
        self.dragging_sq = None
        drop = self._square_at(event.position().toPoint())
        self.setCursor(Qt.CursorShape.ArrowCursor)

        if self.setup_mode:
            was_off_board = self.off_board_drag
            self.off_board_drag = False
            if drop is None or was_off_board:
                if self.board.piece_at(frm) is not None:
                    self.board.remove_piece_at(frm)
                    if self.selected_sq == frm:
                        self.selected_sq = None
                    self.setup_changed.emit()
                self.update()
                return
            if drop == frm:
                self.update()
                return
            moving = self.board.remove_piece_at(frm)
            if moving is not None:
                self.board.set_piece_at(drop, moving)
                self.selected_sq = None
                self.setup_changed.emit()
            self.update()
            return

        if drop is None or drop == frm:
            self.update()
            return

        if drop in self.legal_targets:
            self.update()
            self._try_emit_move(frm, drop)
        else:
            self._flash_illegal(drop, f"Illegal move: {chess.square_name(frm)}→{chess.square_name(drop)}")
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(26, 28, 32))

        br = self._board_rect()
        sq_size = br.width() // 8
        last_move = self.board.peek() if (not self.setup_mode and self.board.move_stack) else None
        king_sq = self.board.king(self.board.turn) if self.board.is_check() else None

        light = QColor(238, 238, 210)
        dark = QColor(118, 150, 86)
        select_c = QColor(246, 246, 105)
        last_c = QColor(186, 202, 68)
        check_c = QColor(220, 75, 75)
        illegal_c = QColor(215, 55, 55)

        piece_font = QFont("Segoe UI Symbol", int(sq_size * 0.68))
        coord_font = QFont("Segoe UI", max(9, sq_size // 7), QFont.Weight.Bold)

        for sq in chess.SQUARES:
            r = self._square_rect(sq, br)
            f, rk = chess.square_file(sq), chess.square_rank(sq)
            is_light = (f + rk) % 2 == 1
            col = light if is_light else dark
            if last_move and sq in (last_move.from_square, last_move.to_square):
                col = last_c
            if sq == self.selected_sq:
                col = select_c
            if king_sq is not None and sq == king_sq:
                col = check_c
            if self.illegal_sq == sq:
                col = illegal_c
            painter.fillRect(r, col)

            if self.setup_mode and self.drop_hover_sq == sq:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QColor(74, 114, 162))
                painter.drawRect(r.adjusted(1, 1, -1, -1))

            if not self.setup_mode and sq in self.legal_targets:
                dot = sq_size // 3
                painter.setBrush(QColor(50, 50, 50, 160))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(
                    QRectF(r.center().x() - dot / 2, r.center().y() - dot / 2, dot, dot)
                )

            p = self.board.piece_at(sq)
            if p and sq != self.dragging_sq:
                painter.setFont(piece_font)
                painter.setPen(QColor(18, 18, 18))
                painter.drawText(r, Qt.AlignmentFlag.AlignCenter, PIECE_GLYPHS[p.symbol()])

            painter.setFont(coord_font)
            painter.setPen(QColor(95, 120, 68) if is_light else QColor(232, 232, 204))
            col_i = 7 - f if self.flipped else f
            row_i = rk if self.flipped else 7 - rk
            if row_i == 7:
                painter.drawText(
                    r.adjusted(0, 0, -4, -2),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                    chess.FILE_NAMES[f],
                )
            if col_i == 0:
                painter.drawText(
                    r.adjusted(4, 2, 0, 0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                    chess.RANK_NAMES[rk],
                )

        if self.dragging_sq is not None:
            p = self.board.piece_at(self.dragging_sq)
            if p:
                clamped = self._clamp_to_board(self.drag_pos, br)
                painter.setFont(piece_font)
                painter.setPen(QColor(18, 18, 18))
                drag_r = QRect(
                    clamped.x() - sq_size // 2,
                    clamped.y() - sq_size // 2,
                    sq_size,
                    sq_size,
                )
                painter.drawText(drag_r, Qt.AlignmentFlag.AlignCenter, PIECE_GLYPHS[p.symbol()])

        if self.pending_promo is not None:
            _frm, _to, turn = self.pending_promo
            painter.fillRect(br, QColor(0, 0, 0, 90))
            promo_font = QFont("Segoe UI Symbol", int(sq_size * 0.65))
            for rect, pt in self._promo_rects:
                painter.fillRect(rect, QColor(248, 250, 252))
                painter.setPen(QColor(148, 163, 184))
                painter.drawRect(rect)
                painter.setFont(promo_font)
                painter.setPen(QColor(18, 18, 18))
                glyph = "✕" if pt is None else PIECE_GLYPHS[chess.Piece(pt, turn).symbol()]
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, glyph)

        if self.setup_mode:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(226, 232, 240, 170))
            painter.drawRect(br.adjusted(0, 0, -1, -1))