import os
from pathlib import Path
import chess.engine


def resolve_stockfish_path() -> Path:
    env_path = os.environ.get("STOCKFISH_PATH")
    if not env_path:
        raise FileNotFoundError(
            "STOCKFISH_PATH is not set. Set it to your Stockfish executable."
        )

    candidate = Path(env_path)
    if not candidate.is_file():
        raise FileNotFoundError(f"Stockfish binary not found at: {candidate}")

    return candidate


def open_stockfish_engine() -> chess.engine.SimpleEngine:
    engine_path = resolve_stockfish_path()
    return chess.engine.SimpleEngine.popen_uci(str(engine_path))