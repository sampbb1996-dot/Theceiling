import time
import math
import sqlite3
from dataclasses import dataclass
from typing import Optional

DB = "engine_state.db"

TICK_SECONDS = 5          # event loop cadence (not a timeframe)
DECAY = 0.01              # slow drift back to neutral
STEP = 0.08               # bounded update per observation
FREEZE_MARGIN = 0.55      # when correction evidence dominates
MAX_ALLOC_PER_SURFACE = 0.25  # horizontal cap (fraction of total capital)

# -------------------- core state --------------------

@dataclass
class SurfaceState:
    name: str
    score: float = 0.0
    last_update: float = 0.0
    frozen: bool = False
    allocated: float = 0.0


# -------------------- persistence --------------------

def init_db():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS surfaces (
            name TEXT PRIMARY KEY,
            score REAL,
            last_update REAL,
            frozen INTEGER,
            allocated REAL
        )
    """)
    con.commit()
    con.close()


def load_surface(name: str) -> SurfaceState:
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("SELECT score, last_update, frozen, allocated FROM surfaces WHERE name=?", (name,))
    row = cur.fetchone()
    con.close()

    if row:
        return SurfaceState(name, row[0], row[1], bool(row[2]), row[3])
    else:
        return SurfaceState(name)


def save_surface(s: SurfaceState):
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("""
        INSERT INTO surfaces (name, score, last_update, frozen, allocated)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET
            score=excluded.score,
            last_update=excluded.last_update,
            frozen=excluded.frozen,
            allocated=excluded.allocated
    """, (s.name, s.score, s.last_update, int(s.frozen), s.allocated))
    con.commit()
    con.close()


# -------------------- abstract signal adapters --------------------
# These return *evidence*, not trades.
# Positive = uncorrected error
# Negative = correction pressure

def market_mispricing_signal() -> Optional[float]:
    """
    Placeholder adapter.
    Replace with real price/reference divergence logic.
    """
    return None  # None = no new evidence


def long_cycle_digital_signal() -> Optional[float]:
    """
    Placeholder adapter.
    Think: abandoned assets, neglected demand, slow repricing.
    """
    return None


# -------------------- governor logic --------------------

def update_score(score: float, evidence: float) -> float:
    score *= (1 - DECAY)
    score += max(-STEP, min(STEP, evidence))
    return max(-1.0, min(1.0, score))


def approaching_ceiling(score: float) -> bool:
    """
    Error ceiling definition:
    Correction evidence dominates remaining error.
    """
    return abs(score) < FREEZE_MARGIN


# -------------------- capital router --------------------

def route_capital(surface: SurfaceState, total_capital: float):
    if surface.frozen:
        surface.allocated = 0.0
        return

    target = total_capital * MAX_ALLOC_PER_SURFACE
    surface.allocated = min(surface.allocated, target)


# -------------------- engine loop --------------------

def tick(surface: SurfaceState, evidence: Optional[float], total_capital: float):
    now = time.time()

    if surface.frozen:
        return surface

    if evidence is not None:
        surface.score = update_score(surface.score, evidence)
        surface.last_update = now

        if approaching_ceiling(surface.score):
            surface.frozen = True
            surface.allocated = 0.0
            print(f"[FREEZE] {surface.name} hit error ceiling")

    route_capital(surface, total_capital)
    save_surface(surface)
    return surface


def main():
    init_db()

    total_capital = 1.0  # normalized; real money plugs in later

    market = load_surface("market_mispricing")
    digital = load_surface("long_cycle_digital")

    print("Error Ceiling Engine started")

    while True:
        market = tick(market, market_mispricing_signal(), total_capital)
        digital = tick(digital, long_cycle_digital_signal(), total_capital)

        time.sleep(TICK_SECONDS)


if __name__ == "__main__":
    main()
