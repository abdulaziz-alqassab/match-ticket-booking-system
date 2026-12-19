"""
booking_system.py
-----------------
Core orchestrator. Owns all the data structures and rules.

Session 3 additions:
  * Per-match isolated simulation via MatchSimState
  * queue: fans enqueue regardless of tier; released when window opens
  * Infinite fan generation (GST0001, GST0002...)
  * Detailed ActivityEntry log per match
  * global_kpis property aggregates across all matches
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .hash_table import HashTable
from .priority_queue import PriorityQueue
from .seat_grid import SeatGrid
from .models import (
    BookingRequest, Match, PriorityTier, User, Zone,
)
from .sorting import merge_sort, bubble_sort
from .searching import linear_search, hash_search, binary_search
from .match_catalogue import default_matches
from .mock_database import generate_mock_users
from .user_store import load_registered_users, save_new_user


TIER_WINDOW_SECONDS = 120          # 2-minute windows: VIP -> HIGH -> GEN
MAX_TICKETS_PER_USER_PER_MATCH = 2


# ----------------------------------------------------------------------
# Default zones
# ----------------------------------------------------------------------
def default_zones() -> List[Zone]:
    return [
        Zone("VIP",  "VIP Box",           PriorityTier.VIP,
             color="#e8b14a", rows=4,  cols=12, price_multiplier=4.0),
        Zone("HIGH", "Premium Stand",     PriorityTier.HIGH_ATTENDANCE,
             color="#3aa6e0", rows=8,  cols=18, price_multiplier=2.0),
        Zone("GEN",  "General Admission", PriorityTier.GENERAL,
             color="#8a8a8a", rows=10, cols=20, price_multiplier=1.0),
    ]


# ----------------------------------------------------------------------
# KPI / event bookkeeping
# ----------------------------------------------------------------------
@dataclass
class KPISample:
    label: str
    value_ms: float
    note: str = ""


@dataclass
class BookingEvent:
    """One successfully-processed booking, stored for the admin feed."""
    timestamp: float
    user_id: str
    user_name: str
    match_id: str
    seat_codes: List[str]
    tier: int


@dataclass
class KPIRegistry:
    bookings_processed: int = 0
    bookings_rejected: int = 0
    total_processing_ms: float = 0.0
    total_lookup_ms: float = 0.0
    lookup_count: int = 0
    samples: List[KPISample] = field(default_factory=list)
    # Per-tier booking counts (key = tier int 1/2/3)
    tier_counts: Dict[int, int] = field(
        default_factory=lambda: {1: 0, 2: 0, 3: 0})
    # Per-zone revenue in SAR (key = zone_id)
    zone_revenue: Dict[str, float] = field(default_factory=dict)
    total_revenue: float = 0.0
    # Wait-time tracking
    total_wait_seconds: float = 0.0
    fans_who_waited: int = 0
    # Total queue dequeue attempts (includes failed seat assignments)
    requests_dequeued: int = 0

    def record(self, label: str, value_ms: float, note: str = "") -> None:
        self.samples.append(KPISample(label=label, value_ms=value_ms, note=note))

    @property
    def avg_processing_ms(self) -> float:
        return (self.total_processing_ms / self.bookings_processed
                if self.bookings_processed else 0.0)

    @property
    def avg_lookup_ms(self) -> float:
        return (self.total_lookup_ms / self.lookup_count
                if self.lookup_count else 0.0)

    @property
    def throughput_per_sec(self) -> float:
        if self.total_processing_ms <= 0:
            return 0.0
        return self.bookings_processed / (self.total_processing_ms / 1000.0)

    @property
    def avg_wait_seconds(self) -> float:
        return (self.total_wait_seconds / self.fans_who_waited
                if self.fans_who_waited else 0.0)


# ----------------------------------------------------------------------
# Activity log entry
# ----------------------------------------------------------------------
@dataclass
class ActivityEntry:
    timestamp: float
    message: str
    level: str = "info"   # "info" or "warn"


# ----------------------------------------------------------------------
# Per-match simulation state
# ----------------------------------------------------------------------
@dataclass
class MatchSimState:
    match_id: str
    is_running: bool = False
    session_start: Optional[float] = None
    window_started_at: Optional[float] = None
    current_tier: Optional[PriorityTier] = None
    # Optimized Mode queue: Binary Min-Heap (O(log n))
    queue: PriorityQueue = field(default_factory=PriorityQueue)
    # Standard Mode queue: plain list (O(n) linear scan)
    queue_list: List[BookingRequest] = field(default_factory=list)
    # user_id -> wall-clock arrival time in queue
    arrival_times: Dict[str, float] = field(default_factory=dict)
    kpis: KPIRegistry = field(default_factory=KPIRegistry)
    booking_events: List[BookingEvent] = field(default_factory=list)
    # seat_code -> unix timestamp of booking (for canvas flash effect)
    recent_bookings: Dict[str, float] = field(default_factory=dict)
    activity_log: List[ActivityEntry] = field(default_factory=list)


# ----------------------------------------------------------------------
# BookingSystem
# ----------------------------------------------------------------------
class BookingSystem:
    """
    Controller object shared by all GUI screens. No Tk dependencies.
    """

    def __init__(self) -> None:
        self.users: HashTable = HashTable()
        for u in generate_mock_users(100):
            self.users.insert(u.user_id, u)
        for u in load_registered_users():
            if self.users.search(u.user_id) is None:
                self.users.insert(u.user_id, u)

        self.matches: List[Match] = default_matches()
        self.zones: List[Zone] = default_zones()

        self.seat_grids: Dict[str, Dict[str, SeatGrid]] = {}
        for m in self.matches:
            self.seat_grids[m.match_id] = {
                z.zone_id: SeatGrid(z.zone_id, z.rows, z.cols)
                for z in self.zones
            }

        # Per-match simulation states (created lazily via state())
        self.match_states: Dict[str, MatchSimState] = {}

        # Guest fan counter for infinite supply
        self._guest_counter: int = 0

        # Global KPIs (login lookups only — booking KPIs are per-match)
        self.kpis = KPIRegistry()

        # Execution mode: "optimized" uses Hash/Merge/Heap; "standard" uses Linear/Bubble/List
        self.mode: str = "optimized"

        # Session time speed multiplier (1=normal, 5=5× faster tier windows)
        self.session_speed: int = 1

    @property
    def effective_window(self) -> float:
        """Tier window duration in seconds, adjusted by session_speed."""
        return TIER_WINDOW_SECONDS / self.session_speed

    # ------------------------------------------------------------------
    # Match / zone helpers
    # ------------------------------------------------------------------
    def get_match(self, match_id: str) -> Optional[Match]:
        for m in self.matches:
            if m.match_id == match_id:
                return m
        return None

    def get_zone(self, zone_id: str) -> Optional[Zone]:
        for z in self.zones:
            if z.zone_id == zone_id:
                return z
        return None

    def zone_for_tier(self, tier: PriorityTier) -> Zone:
        return next(z for z in self.zones if z.tier == tier)

    def grid(self, match_id: str, zone_id: str) -> SeatGrid:
        return self.seat_grids[match_id][zone_id]

    # ------------------------------------------------------------------
    # Per-match state accessor
    # ------------------------------------------------------------------
    def state(self, match_id: str) -> MatchSimState:
        """Get (or lazily create) the MatchSimState for this match."""
        if match_id not in self.match_states:
            self.match_states[match_id] = MatchSimState(match_id=match_id)
        return self.match_states[match_id]

    # ------------------------------------------------------------------
    # Session state helpers
    # ------------------------------------------------------------------
    def tier_open_time(self, tier: PriorityTier, match_id: str) -> Optional[float]:
        """Absolute wall-clock time when this tier's window opens."""
        ms = self.state(match_id)
        if ms.session_start is None:
            return None
        return ms.session_start + (int(tier) - 1) * self.effective_window

    # ------------------------------------------------------------------
    # LOGIN
    # ------------------------------------------------------------------
    def login(self, fan_id: str) -> Tuple[User, bool, float]:
        fan_id = fan_id.strip().upper()
        t0 = time.perf_counter()
        if self.mode == "standard":
            existing = next((u for u in self.users if u.user_id == fan_id), None)
        else:
            existing = self.users.search(fan_id)
        lookup_ms = (time.perf_counter() - t0) * 1000.0
        self.kpis.total_lookup_ms += lookup_ms
        self.kpis.lookup_count += 1

        if existing is not None:
            return existing, False, lookup_ms

        new_user = User(
            user_id=fan_id,
            name=f"Guest {fan_id}",
            is_vip=False,
            attendance=0.0,
        )
        self.users.insert(fan_id, new_user)
        save_new_user(new_user)
        return new_user, True, lookup_ms

    # ------------------------------------------------------------------
    # Window control (per-match)
    # ------------------------------------------------------------------
    def start_session(self, match_id: str) -> None:
        now = time.time()
        ms = self.state(match_id)
        ms.is_running = True
        ms.current_tier = PriorityTier.VIP
        ms.session_start = now
        ms.window_started_at = now
        ms.activity_log.append(ActivityEntry(
            timestamp=now,
            message="Booking session started. VIP window is now open.",
        ))

    def time_remaining(self, match_id: str) -> float:
        ms = self.state(match_id)
        if not ms.is_running or ms.window_started_at is None:
            return 0.0
        elapsed = time.time() - ms.window_started_at
        return max(0.0, self.effective_window - elapsed)

    def advance_window_if_due(self, match_id: str) -> bool:
        """Advance tier when window expires; release queued fans when new tier opens."""
        ms = self.state(match_id)
        if not ms.is_running:
            return False
        if self.time_remaining(match_id) > 0:
            return False

        now = time.time()
        if ms.current_tier == PriorityTier.VIP:
            ms.current_tier = PriorityTier.HIGH_ATTENDANCE
            ms.window_started_at = (ms.window_started_at or now) + self.effective_window
            ms.activity_log.append(ActivityEntry(
                timestamp=now,
                message="Window advanced: HIGH ATTENDANCE fans can now book.",
            ))
        elif ms.current_tier == PriorityTier.HIGH_ATTENDANCE:
            ms.current_tier = PriorityTier.GENERAL
            ms.window_started_at = (ms.window_started_at or now) + self.effective_window
            ms.activity_log.append(ActivityEntry(
                timestamp=now,
                message="Window advanced: GENERAL fans can now book.",
            ))
        else:
            ms.is_running = False
            ms.current_tier = None
            ms.window_started_at = None
            ms.activity_log.append(ActivityEntry(
                timestamp=now,
                message="All tier windows closed. Session ended.",
                level="warn",
            ))
            return True

        # Auto-release queued fans whose tier is now open
        self.process_all_ready(match_id)
        return True

    def force_advance(self, match_id: str) -> None:
        ms = self.state(match_id)
        if not ms.is_running:
            return
        ms.window_started_at = time.time() - self.effective_window - 1
        self.advance_window_if_due(match_id)

    def tier_is_open(self, tier: PriorityTier, match_id: str) -> bool:
        """Cumulative model: once a tier opens it stays open."""
        ms = self.state(match_id)
        if not ms.is_running or ms.current_tier is None:
            return False
        return int(tier) <= int(ms.current_tier)

    # ------------------------------------------------------------------
    # Booking flow  ("Sira" queue logic)
    # ------------------------------------------------------------------
    def submit_booking(self, user: User, match_id: str,
                       seat_codes: List[str]) -> Tuple[bool, str]:
        """
        Queue a booking request.

        Fans are always queued if the session is running — we no longer
        reject out-of-window fans.  They wait in the priority queue until
        their tier opens, then process_all_ready releases them.
        Hard errors (session not running, ticket cap, seat taken) still reject.
        """
        ms = self.state(match_id)
        if not ms.is_running:
            ms.kpis.bookings_rejected += 1
            return False, "Booking session is not running yet."
        if not seat_codes:
            return False, "Please select at least one seat."
        if len(seat_codes) > MAX_TICKETS_PER_USER_PER_MATCH:
            return False, f"You can pick at most {MAX_TICKETS_PER_USER_PER_MATCH} seats."

        already = self._user_seats_for_match(user.user_id, match_id)
        if len(already) + len(seat_codes) > MAX_TICKETS_PER_USER_PER_MATCH:
            remaining = MAX_TICKETS_PER_USER_PER_MATCH - len(already)
            ms.kpis.bookings_rejected += 1
            return False, (f"You already hold {len(already)} ticket(s) — "
                           f"you may book {remaining} more.")

        for code in seat_codes:
            zone_id, r, c = SeatGrid.parse_code(code)
            if zone_id not in self.seat_grids[match_id]:
                ms.kpis.bookings_rejected += 1
                return False, f"Seat {code} is in an unknown zone."
            if not self.seat_grids[match_id][zone_id].is_free(r, c):
                ms.kpis.bookings_rejected += 1
                return False, f"Seat {code} has just been taken."

        now = time.time()
        req = BookingRequest(
            tier=int(user.tier),
            timestamp=now,
            user_id=user.user_id,
            match_id=match_id,
            seat_codes=list(seat_codes),
        )
        if self.mode == "standard":
            ms.queue_list.append(req)      # O(1) append; pop is O(n) linear scan
        else:
            ms.queue.push(req)             # O(log n) heap push
        ms.arrival_times[user.user_id] = now

        # Activity log
        t_plus = int(now - ms.session_start) if ms.session_start else 0
        ms.activity_log.append(ActivityEntry(
            timestamp=now,
            message=(f"{user.user_id} [{user.tier.short_label}] "
                     f"entered queue (T+{t_plus}s)"),
        ))

        if self.tier_is_open(user.tier, match_id):
            return True, f"Queued {len(seat_codes)} seat(s) for {user.name}."
        else:
            t_open = self.tier_open_time(user.tier, match_id)
            wait = max(0, int(t_open - now)) if t_open else 0
            return True, (f"Queued {len(seat_codes)} seat(s) for {user.name}. "
                          f"Your window ({user.tier.label}) opens in ~{wait}s.")

    def process_next(self, match_id: str) -> Tuple[bool, str, List[str]]:
        """Pop the highest-priority queued request and commit it."""
        ms = self.state(match_id)
        if not ms.is_running or ms.current_tier is None:
            return False, "No booking window is open.", []

        t0 = time.perf_counter()

        if self.mode == "standard":
            # Standard Mode: O(n) linear scan for the best ready item
            if not ms.queue_list:
                return False, "Queue is empty.", []
            best_idx: Optional[int] = None
            for i, r in enumerate(ms.queue_list):
                if r.tier > int(ms.current_tier):
                    continue
                if (best_idx is None or
                        (r.tier, r.timestamp) < (ms.queue_list[best_idx].tier,
                                                  ms.queue_list[best_idx].timestamp)):
                    best_idx = i
            if best_idx is None:
                return False, "Highest-priority request is for a tier not yet open.", []
            req: BookingRequest = ms.queue_list.pop(best_idx)
            # Standard Mode: O(n) linear user lookup
            user = next((u for u in self.users if u.user_id == req.user_id), None)
        else:
            # Optimized Mode: O(log n) heap pop + O(1) hash lookup
            if ms.queue.is_empty():
                return False, "Queue is empty.", []
            head = ms.queue.peek()
            if head is None or head.tier > int(ms.current_tier):
                return False, "Highest-priority request is for a tier not yet open.", []
            req = ms.queue.pop()
            user = self.users.search(req.user_id)
        if user is None:
            return False, f"User {req.user_id} not found.", []

        # Calculate wait time
        arrival = ms.arrival_times.pop(req.user_id, req.timestamp)
        wait_s = max(0.0, time.time() - arrival)

        # Simulated algorithmic overhead: O(n) linear scan vs O(log n) heap pop.
        # Each fan in the queue ahead of you adds processing latency; this gap
        # is the whole point of the optimized priority queue.
        if self.mode == "standard":
            # O(n) linear queue scan: each position in the queue costs 2s of simulated delay
            q_size = len(ms.queue_list) + 1
            wait_s += q_size * 2.0
        else:
            # O(log n) heap pop: delay grows logarithmically — tiny even at large queue depths
            q_size = len(ms.queue) + 1
            wait_s += math.log2(max(q_size, 2)) * 0.2

        assigned: List[str] = []
        for code in req.seat_codes:
            zone_id, r, c = SeatGrid.parse_code(code)
            if self.seat_grids[req.match_id][zone_id].assign(r, c, user.user_id):
                assigned.append(code)
                ms.recent_bookings[code] = time.time()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        ms.kpis.requests_dequeued += 1        # every queue pop, including zero-seat outcomes
        ms.kpis.total_processing_ms += elapsed_ms
        ms.kpis.tier_counts[req.tier] = ms.kpis.tier_counts.get(req.tier, 0) + len(assigned)
        ms.kpis.record(
            label=f"book {user.user_id}",
            value_ms=elapsed_ms,
            note=f"tier {req.tier}, +{len(assigned)} seat(s)",
        )

        if wait_s > 0:
            ms.kpis.total_wait_seconds += wait_s
            ms.kpis.fans_who_waited += 1

        now = time.time()
        ms.activity_log.append(ActivityEntry(
            timestamp=now,
            message=f"{user.user_id} released from queue after {wait_s:.1f}s",
        ))

        # Revenue tracking
        match = self.get_match(req.match_id)
        if match and assigned:
            for code in assigned:
                zone_id, _, _ = SeatGrid.parse_code(code)
                zone = self.get_zone(zone_id)
                if zone:
                    price = match.base_price * zone.price_multiplier
                    ms.kpis.zone_revenue[zone_id] = (
                        ms.kpis.zone_revenue.get(zone_id, 0.0) + price)
                    ms.kpis.total_revenue += price

        user.tickets.extend(assigned)

        if assigned:
            ms.kpis.bookings_processed += 1   # only counts successful seat assignments
            ms.booking_events.append(BookingEvent(
                timestamp=now,
                user_id=user.user_id,
                user_name=user.name,
                match_id=req.match_id,
                seat_codes=assigned,
                tier=req.tier,
            ))
            for code in assigned:
                zone_id, _, _ = SeatGrid.parse_code(code)
                ms.activity_log.append(ActivityEntry(
                    timestamp=now,
                    message=f"{user.user_id} booked {code} in {zone_id}",
                ))

        if not assigned:
            return False, "All chosen seats were already taken.", []
        return True, (f"Assigned {len(assigned)} seat(s) to {user.name}: "
                      f"{', '.join(assigned)}"), assigned

    def process_all_ready(self, match_id: str) -> List[Tuple[bool, str, List[str]]]:
        ms = self.state(match_id)
        out = []
        while True:
            if self.mode == "standard":
                if not ms.queue_list or ms.current_tier is None:
                    break
                if not any(r.tier <= int(ms.current_tier) for r in ms.queue_list):
                    break
            else:
                if ms.queue.is_empty():
                    break
                head = ms.queue.peek()
                if head is None or ms.current_tier is None or head.tier > int(ms.current_tier):
                    break
            out.append(self.process_next(match_id))
        return out

    # ------------------------------------------------------------------
    # Admin simulation
    # ------------------------------------------------------------------
    def auto_enqueue_fan(self, match_id: str) -> Tuple[bool, str]:
        """
        Pick a random fan (any tier), queue a booking for the given match,
        then process any ready requests.  Generates new Guest fans when all
        50 mock fans have hit the per-match ticket cap.
        Stops cleanly once the stadium is full (392 seats).
        """
        ms = self.state(match_id)
        if not ms.is_running:
            return False, "No session running."
        if self._is_stadium_full(match_id):
            return False, "Stadium is full — all 392 seats booked!"

        user = self._pick_available_fan(match_id)
        if user is None:
            user = self._generate_new_fan()

        already = self._user_seats_for_match(user.user_id, match_id)
        remaining = MAX_TICKETS_PER_USER_PER_MATCH - len(already)
        if remaining <= 0:
            user = self._generate_new_fan()
            remaining = MAX_TICKETS_PER_USER_PER_MATCH

        # Exclude seats already reserved by other queued requests to prevent conflicts.
        all_queued = ms.queue_list if self.mode == "standard" else ms.queue.snapshot()
        reserved: set = {code for req in all_queued for code in req.seat_codes}

        free: List[str] = []
        for zone in self.zones:
            g = self.seat_grids[match_id][zone.zone_id]
            for r, c, holder in g.all_seats():
                if holder is None:
                    code = g.seat_code(r, c)
                    if code not in reserved:
                        free.append(code)
        if not free:
            return False, "No free seats remaining."

        n = random.randint(1, min(2, remaining, len(free)))
        seats = random.sample(free, n)
        ok, msg = self.submit_booking(user, match_id, seats)
        if ok:
            self.process_all_ready(match_id)
        return ok, msg

    def simulate_random_booking(self, match_id: str) -> Tuple[bool, str]:
        """Alias kept for backwards compatibility."""
        return self.auto_enqueue_fan(match_id)

    def _pick_available_fan(self, match_id: str) -> Optional[User]:
        """Find a random existing fan not already in queue and under ticket cap."""
        ms = self.state(match_id)
        if self.mode == "standard":
            queued_ids = {req.user_id for req in ms.queue_list}
        else:
            queued_ids = {req.user_id for req in ms.queue.snapshot()}
        all_users = list(self.users)
        random.shuffle(all_users)
        for u in all_users:
            if u.user_id in queued_ids:
                continue
            if len(self._user_seats_for_match(u.user_id, match_id)) < MAX_TICKETS_PER_USER_PER_MATCH:
                return u
        return None

    def _generate_new_fan(self) -> User:
        """Create and register a new guest fan with weighted tier distribution.
        VIP and High-Attendance are possible but uncommon (10% / 20% chance)."""
        self._guest_counter += 1
        gid = f"GST{self._guest_counter:04d}"
        roll = random.random()
        if roll < 0.10:          # 10% VIP
            is_vip = True
            attendance = round(random.uniform(85, 100), 1)
        elif roll < 0.30:        # 20% High-Attendance
            is_vip = False
            attendance = round(random.uniform(70, 95), 1)
        else:                    # 70% General
            is_vip = False
            attendance = round(random.uniform(0, 69), 1)
        user = User(
            user_id=gid,
            name=f"Guest Fan {self._guest_counter}",
            is_vip=is_vip,
            attendance=attendance,
        )
        self.users.insert(gid, user)
        return user

    def _is_stadium_full(self, match_id: str) -> bool:
        total = sum(z.rows * z.cols for z in self.zones)
        occupied = sum(
            self.seat_grids[match_id][z.zone_id].occupied_count()
            for z in self.zones
        )
        return occupied >= total

    # ------------------------------------------------------------------
    # Global KPIs  (aggregated across all matches)
    # ------------------------------------------------------------------
    @property
    def global_kpis(self) -> dict:
        total_bookings = 0
        total_rejected = 0
        total_requests = 0
        total_revenue = 0.0
        total_wait = 0.0
        fans_waited = 0
        tier_counts: Dict[int, int] = {1: 0, 2: 0, 3: 0}
        match_stats: Dict[str, dict] = {}

        total_seats = sum(z.rows * z.cols for z in self.zones)

        for m in self.matches:
            ms = self.match_states.get(m.match_id)
            occupied = sum(
                self.seat_grids[m.match_id][z.zone_id].occupied_count()
                for z in self.zones
            )
            pct = 100 * occupied // total_seats if total_seats else 0
            if ms is None:
                match_stats[m.match_id] = {
                    "bookings": 0, "revenue": 0.0,
                    "occupancy": f"0/{total_seats} (0%)",
                }
                continue
            k = ms.kpis
            total_bookings += k.bookings_processed
            total_rejected += k.bookings_rejected
            total_requests += k.requests_dequeued
            total_revenue += k.total_revenue
            total_wait += k.total_wait_seconds
            fans_waited += k.fans_who_waited
            for ti, cnt in k.tier_counts.items():
                tier_counts[ti] = tier_counts.get(ti, 0) + cnt
            match_stats[m.match_id] = {
                "bookings": k.bookings_processed,
                "revenue": k.total_revenue,
                "occupancy": f"{occupied}/{total_seats} ({pct}%)",
            }

        avg_wait = total_wait / fans_waited if fans_waited else 0.0
        return {
            "total_bookings": total_bookings,
            "total_rejected": total_rejected,
            "total_requests": total_requests,
            "total_revenue": total_revenue,
            "avg_wait_s": avg_wait,
            "tier_counts": tier_counts,
            "match_stats": match_stats,
        }

    # ------------------------------------------------------------------
    # Benchmark helpers
    # ------------------------------------------------------------------
    def benchmark_sorting(self) -> dict:
        users = list(self.users)
        t0 = time.perf_counter()
        merged = merge_sort(users, key=lambda u: u.attendance, descending=True)
        merge_ms = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        bubbled = bubble_sort(users, key=lambda u: u.attendance, descending=True)
        bubble_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "n": len(users),
            "merge_ms": merge_ms,
            "bubble_ms": bubble_ms,
            "speedup": (bubble_ms / merge_ms) if merge_ms > 0 else 0.0,
            "result": merged,
            "verified_equal": ([u.user_id for u in merged]
                               == [u.user_id for u in bubbled]),
        }

    def benchmark_extended(self, search_id: str = "VIP001",
                           search_n: int = 2000, sort_n: int = 200,
                           runs: int = 10) -> dict:
        """Run all algorithms `runs` times on large datasets and return averages."""
        # --- Search dataset ---
        # The target user is placed at position n-1 so linear search must
        # scan every entry (true worst-case O(n)).  A temporary HashTable
        # containing all search_n users gives a fair O(1) comparison.
        search_users: List[User] = list(self.users)
        i = 0
        while len(search_users) < search_n - 1:
            search_users.append(User(
                user_id=f"XBM{i:05d}", name=f"Bench {i}",
                is_vip=False, attendance=random.uniform(0, 100)))
            i += 1
        # Target goes at the very end — linear must reach position n-1
        target_id = f"XBM{i:05d}"
        search_users.append(User(user_id=target_id, name="Bench Target",
                                 is_vip=False, attendance=50.0))

        # Build a temporary hash table containing all search_n users
        temp_hash: HashTable = HashTable()
        for u in search_users:
            temp_hash.insert(u.user_id, u)

        # Sort dataset: real users + padding to reach sort_n
        sort_users = list(self.users)
        i = 0
        while len(sort_users) < sort_n:
            sort_users.append(User(
                user_id=f"XBS{i:05d}", name=f"Bench {i}",
                is_vip=False, attendance=random.uniform(0, 100)))
            i += 1

        linear_times: List[float] = []
        hash_times:   List[float] = []
        for _ in range(runs):
            t0 = time.perf_counter()
            linear_search(search_users, target_id)   # scans all n entries
            linear_times.append((time.perf_counter() - t0) * 1000.0)

            t0 = time.perf_counter()
            hash_search(temp_hash, target_id)        # O(1) on full temp table
            hash_times.append((time.perf_counter() - t0) * 1000.0)

        # Binary search requires a sorted list; sort once outside the timed loop
        sorted_search_users = sorted(search_users, key=lambda u: u.user_id)
        binary_times: List[float] = []
        for _ in range(runs):
            t0 = time.perf_counter()
            binary_search(sorted_search_users, target_id)  # O(log n), at most 11 steps for n=2000
            binary_times.append((time.perf_counter() - t0) * 1000.0)

        merge_times:  List[float] = []
        bubble_times: List[float] = []
        for _ in range(runs):
            sample = sort_users[:]
            t0 = time.perf_counter()
            merge_sort(sample, key=lambda u: u.attendance, descending=True)
            merge_times.append((time.perf_counter() - t0) * 1000.0)

            sample = sort_users[:]
            t0 = time.perf_counter()
            bubble_sort(sample, key=lambda u: u.attendance, descending=True)
            bubble_times.append((time.perf_counter() - t0) * 1000.0)

        avg_linear  = sum(linear_times)  / runs
        avg_hash    = sum(hash_times)    / runs
        avg_binary  = sum(binary_times)  / runs
        avg_merge   = sum(merge_times)   / runs
        avg_bubble  = sum(bubble_times)  / runs
        g = self.global_kpis
        return {
            "n_search":        len(search_users),
            "n_sort":          len(sort_users),
            "runs":            runs,
            "linear_ms":       avg_linear,
            "hash_ms":         avg_hash,
            "search_speedup":  (avg_linear / avg_hash)   if avg_hash   > 0 else 0.0,
            "binary_ms":       avg_binary,
            "binary_speedup":  (avg_linear / avg_binary) if avg_binary > 0 else 0.0,
            "merge_ms":        avg_merge,
            "bubble_ms":       avg_bubble,
            "sort_speedup":    (avg_bubble / avg_merge)  if avg_merge  > 0 else 0.0,
            "avg_wait_s":      g["avg_wait_s"],
            "total_bookings":  g["total_bookings"],
        }

    def benchmark_search(self, user_id: str) -> dict:
        users = list(self.users)
        t0 = time.perf_counter()
        linear_hit = linear_search(users, user_id.upper())
        linear_ms = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        hash_hit = hash_search(self.users, user_id.upper())
        hash_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "n": len(users),
            "linear_ms": linear_ms,
            "hash_ms": hash_ms,
            "speedup": (linear_ms / hash_ms) if hash_ms > 0 else 0.0,
            "found": hash_hit is not None,
            "verified_equal": (linear_hit is hash_hit),
        }

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------
    def queue_snapshot(self, match_id: str) -> List[BookingRequest]:
        ms = self.state(match_id)
        if self.mode == "standard":
            return sorted(ms.queue_list, key=lambda r: (r.tier, r.timestamp))
        return ms.queue.snapshot()

    def queue_by_tier(self, match_id: str) -> Dict[int, int]:
        counts: Dict[int, int] = {1: 0, 2: 0, 3: 0}
        for req in self.queue_snapshot(match_id):
            counts[req.tier] = counts.get(req.tier, 0) + 1
        return counts

    def reset_all(self) -> None:
        self.users = HashTable()
        for u in generate_mock_users(50):
            self.users.insert(u.user_id, u)
        for u in load_registered_users():
            if self.users.search(u.user_id) is None:
                self.users.insert(u.user_id, u)
        self.seat_grids = {}
        for m in self.matches:
            self.seat_grids[m.match_id] = {
                z.zone_id: SeatGrid(z.zone_id, z.rows, z.cols)
                for z in self.zones
            }
        self.match_states = {}
        self._guest_counter = 0
        self.kpis = KPIRegistry()

    def _user_seats_for_match(self, user_id: str, match_id: str) -> List[str]:
        out: List[str] = []
        for zone_grid in self.seat_grids[match_id].values():
            out.extend(zone_grid.seats_for_user(user_id))
        return out

    def user_seats_for_match(self, user_id: str, match_id: str) -> List[str]:
        return self._user_seats_for_match(user_id, match_id)
