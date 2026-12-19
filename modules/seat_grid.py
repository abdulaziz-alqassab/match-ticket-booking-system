"""
seat_grid.py
------------
A 2-D ARRAY representation of the seats inside a single zone.

The user's brief specifically asked for a 2-D array of seats so they
can manually click their row/column. This class wraps the raw list-of-
lists with a thin API and exposes O(1) seat access by (row, col).

Each cell stores either:
    None        -> seat is empty
    user_id str -> seat is held by that user
"""

from typing import List, Optional, Tuple


class SeatGrid:
    """Row-major 2-D array of seats, with O(1) access."""

    def __init__(self, zone_id: str, rows: int, cols: int) -> None:
        self.zone_id = zone_id
        self.rows = rows
        self.cols = cols
        # 2-D list of strings (user IDs) or None.
        self._cells: List[List[Optional[str]]] = [
            [None for _ in range(cols)] for _ in range(rows)
        ]

    # ------------------------------------------------------------------
    # Coordinate / code helpers
    # ------------------------------------------------------------------
    def seat_code(self, row: int, col: int) -> str:
        """Encode a (row, col) pair as 'ZONE-R03-C12'."""
        return f"{self.zone_id}-R{row:02d}-C{col:02d}"

    @staticmethod
    def parse_code(code: str) -> Tuple[str, int, int]:
        """Parse a seat code back to (zone_id, row, col)."""
        zone, rpart, cpart = code.split("-")
        return zone, int(rpart[1:]), int(cpart[1:])

    # ------------------------------------------------------------------
    # Read / write
    # ------------------------------------------------------------------
    def is_free(self, row: int, col: int) -> bool:
        """O(1) availability check."""
        return self._cells[row][col] is None

    def get(self, row: int, col: int) -> Optional[str]:
        return self._cells[row][col]

    def assign(self, row: int, col: int, user_id: str) -> bool:
        """
        Place a user on a seat. Returns False if the seat is already
        taken (we never overwrite an existing booking).
        """
        if self._cells[row][col] is not None:
            return False
        self._cells[row][col] = user_id
        return True

    def release(self, row: int, col: int) -> None:
        self._cells[row][col] = None

    # ------------------------------------------------------------------
    # Aggregate helpers
    # ------------------------------------------------------------------
    def free_count(self) -> int:
        return sum(1 for row in self._cells for c in row if c is None)

    def occupied_count(self) -> int:
        return self.rows * self.cols - self.free_count()

    def all_seats(self):
        """Iterate over (row, col, holder_or_none) for every seat."""
        for r in range(self.rows):
            for c in range(self.cols):
                yield r, c, self._cells[r][c]

    def seats_for_user(self, user_id: str) -> List[str]:
        """Return all seat codes currently held by a given user."""
        out = []
        for r, c, holder in self.all_seats():
            if holder == user_id:
                out.append(self.seat_code(r, c))
        return out
