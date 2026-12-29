from __future__ import annotations

import chess
import chess.pgn


class MoveTree:
    """Tracks exact half-moves (plies) and inline variations."""

    def __init__(self, start_fen: str = chess.STARTING_FEN) -> None:
        self.reset(start_fen)

    def reset(self, start_fen: str) -> None:
        self.start_fen = start_fen
        self.nodes: list[dict] = [{"parent": None, "move": None, "san": "", "children": []}]
        self.current: int = 0

    def ply_of(self, node_id: int) -> int:
        ply, cur = 0, node_id
        while self.nodes[cur]["parent"] is not None:
            ply += 1
            cur = self.nodes[cur]["parent"]
        return ply

    def board_at(self, node_id: int) -> chess.Board:
        path: list[chess.Move] = []
        cur = node_id
        while self.nodes[cur]["parent"] is not None:
            path.append(self.nodes[cur]["move"])
            cur = self.nodes[cur]["parent"]
        board = chess.Board(self.start_fen)
        for mv in reversed(path):
            board.push(mv)
        return board

    def add_move(self, move: chess.Move) -> tuple[bool, str]:
        board = self.board_at(self.current)
        if move not in board.legal_moves:
            return False, f"Illegal move: {move.uci()}"
        san = board.san(move)
        for cid in self.nodes[self.current]["children"]:
            if self.nodes[cid]["move"] == move:
                self.current = cid
                return True, san
        nid = len(self.nodes)
        self.nodes.append({"parent": self.current, "move": move, "san": san, "children": []})
        self.nodes[self.current]["children"].append(nid)
        self.current = nid
        return True, san

    def step_mainline(self, delta: int) -> None:
        for _ in range(abs(delta)):
            if delta > 0:
                children = self.nodes[self.current]["children"]
                if not children:
                    break
                self.current = children[0]
            else:
                parent = self.nodes[self.current]["parent"]
                if parent is None:
                    break
                self.current = parent

    def load_pgn_game(self, game: chess.pgn.Game) -> None:
        self.reset(game.headers.get("FEN", chess.STARTING_FEN))

        def _walk(node: chess.pgn.GameNode, tid: int) -> None:
            board = self.board_at(tid)
            for var in node.variations:
                if var.move in board.legal_moves:
                    san = board.san(var.move)
                    cid = len(self.nodes)
                    self.nodes.append({"parent": tid, "move": var.move, "san": san, "children": []})
                    self.nodes[tid]["children"].append(cid)
                    _walk(var, cid)

        _walk(game, 0)
        self.current = 0

    def build_tokens(self) -> list[tuple[int, str, str, int, bool]]:
        """
        Returns (node_id, move_num_prefix, san_text, depth, is_white).
        Keeping move_num_prefix separate lets the UI highlight ONLY White's move.
        """
        cache: dict[int, chess.Board] = {}

        def _board(nid: int) -> chess.Board:
            if nid not in cache:
                cache[nid] = self.board_at(nid)
            return cache[nid]

        tokens: list[tuple[int, str, str, int, bool]] = []

        def _walk_line(pid: int, depth: int, force_num: bool) -> None:
            children = self.nodes[pid]["children"]
            if not children:
                return
            mid = children[0]
            pb = _board(pid)
            is_w = pb.turn == chess.WHITE
            san = self.nodes[mid]["san"]
            prefix = (
                f"{pb.fullmove_number}. "
                if is_w
                else (f"{pb.fullmove_number}... " if (force_num or depth > 0) else "")
            )
            tokens.append((mid, prefix, san, depth, is_w))

            for aid in children[1:]:
                ab = _board(aid)
                aw = ab.turn == chess.WHITE
                apfx = f"{ab.fullmove_number}. " if aw else f"{ab.fullmove_number}... "
                tokens.append((aid, f"({apfx}", self.nodes[aid]["san"], depth + 1, aw))
                _walk_line(aid, depth + 1, force_num=False)
                if tokens[-1][0] == aid:
                    nid, p, s, d, w = tokens[-1]
                    tokens[-1] = (nid, p, s + ")", d, w)
                else:
                    tokens.append((aid, "", ")", depth + 1, aw))

            _walk_line(mid, depth, force_num=bool(children[1:]))

        _walk_line(0, 0, force_num=False)
        return tokens