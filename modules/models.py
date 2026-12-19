"""
models.py
---------
Data classes for the ticket booking system.

Defines:
    * PriorityTier - VIP / High Attendance / General
    * User         - registered fan
    * Match        - a fixture the user can book seats for
    * Zone         - a coloured rectangular block of seats inside the
                     stadium (one zone per priority tier)
    * BookingRequest - heap-friendly entry placed in the priority queue
"""

from dataclasses import dataclass, field
from enum import IntEnum
from typing import List, Optional


class PriorityTier(IntEnum):
    """Lower integer = higher priority because the queue is a min-heap."""
    VIP = 1
    HIGH_ATTENDANCE = 2
    GENERAL = 3

    @property
    def label(self) -> str:
        return {
            PriorityTier.VIP: "VIP Members",
            PriorityTier.HIGH_ATTENDANCE: "High Attendance (70%+)",
            PriorityTier.GENERAL: "General / Away Fans",
        }[self]

    @property
    def short_label(self) -> str:
        return {
            PriorityTier.VIP: "VIP",
            PriorityTier.HIGH_ATTENDANCE: "HIGH",
            PriorityTier.GENERAL: "GEN",
        }[self]


@dataclass
class User:
    """A registered fan."""
    user_id: str
    name: str
    is_vip: bool = False
    attendance: float = 0.0
    tickets: List[str] = field(default_factory=list)

    @property
    def tier(self) -> PriorityTier:
        if self.is_vip:
            return PriorityTier.VIP
        if self.attendance >= 70.0:
            return PriorityTier.HIGH_ATTENDANCE
        return PriorityTier.GENERAL

    def can_book_more(self, max_tickets: int = 2) -> bool:
        return len(self.tickets) < max_tickets


@dataclass
class Match:
    """A fixture the user can buy tickets for."""
    match_id: str
    home: str
    away: str
    competition: str
    date_str: str       # human-readable date (e.g. "May 15, 2026")
    kickoff: str        # human-readable kickoff (e.g. "21:00 GMT+3")
    venue: str
    base_price: int     # base ticket price in SAR

    @property
    def title(self) -> str:
        return f"{self.home} vs {self.away}"


@dataclass
class Zone:
    """
    A rectangular block of seats inside the stadium.

    Zones map 1-to-1 to priority tiers in this design - VIP zone is
    only sellable while the VIP window is open, etc.
    """
    zone_id: str
    name: str
    tier: PriorityTier
    color: str          # canvas fill colour for empty seats in this zone
    rows: int           # number of seat rows in this zone
    cols: int           # number of seat columns in this zone
    price_multiplier: float = 1.0

    def seat_count(self) -> int:
        return self.rows * self.cols


@dataclass(order=True)
class BookingRequest:
    """A pending booking request, ordered (tier, timestamp) for the heap."""
    sort_key: tuple = field(init=False, repr=False)
    tier: int
    timestamp: float
    user_id: str
    match_id: str
    seat_codes: List[str]   # the explicit seats the user clicked on

    def __post_init__(self):
        self.sort_key = (self.tier, self.timestamp)
