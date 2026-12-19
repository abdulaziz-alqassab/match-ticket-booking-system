"""Modules package for the EE367 Match Ticket Booking project (v2)."""

from .models import (
    User, Match, Zone, BookingRequest, PriorityTier,
)
from .hash_table import HashTable
from .priority_queue import PriorityQueue
from .seat_grid import SeatGrid
from .mock_database import generate_mock_users
from .match_catalogue import default_matches
from .booking_system import (
    BookingSystem, KPIRegistry, KPISample, BookingEvent,
    MatchSimState, ActivityEntry,
    TIER_WINDOW_SECONDS, MAX_TICKETS_PER_USER_PER_MATCH,
    default_zones,
)
from .sorting import merge_sort, bubble_sort, sort_users_by_attendance
from .searching import linear_search, hash_search, binary_search

__all__ = [
    "User", "Match", "Zone", "BookingRequest", "PriorityTier",
    "HashTable", "PriorityQueue", "SeatGrid",
    "generate_mock_users", "default_matches", "default_zones",
    "BookingSystem", "KPIRegistry", "KPISample", "BookingEvent",
    "MatchSimState", "ActivityEntry",
    "TIER_WINDOW_SECONDS", "MAX_TICKETS_PER_USER_PER_MATCH",
    "merge_sort", "bubble_sort", "sort_users_by_attendance",
    "linear_search", "hash_search", "binary_search",
]
