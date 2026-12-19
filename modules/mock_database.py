"""
mock_database.py
----------------
Generates a deterministic mock database of 100 fans on startup so the
hash-table lookup performance can be exercised right away.

Distribution (the brief asks for 'varied attendance percentages and
season-ticket statuses'):
    * 35 VIP season-ticket holders                        (Tier 1)
    * 40 high-attendance fans (>= 70%)                    (Tier 2)
    * 25 general-admission fans (< 70%)                   (Tier 3)
"""

import random
from typing import List

from .models import User


# Realistic-ish first names paired with realistic-ish surnames.
_FIRST = [
    "Aisha", "Omar", "Yusuf", "Layla", "Nora", "Tariq", "Hadi", "Mariam",
    "Khalid", "Sara", "Fahd", "Rana", "Ahmad", "Reem", "Saud", "Lina",
    "Bandar", "Hala", "Faisal", "Dana", "Nasser", "Maya", "Salman", "Joud",
    "Diego", "Hannah", "Lucas", "Sofia", "Marco", "Anna", "Carlos", "Emma",
    "Hiroshi", "Yuki", "Andre", "Mei", "Rashid", "Nadia", "Talal", "Zaid",
    "Hazem", "Amal", "Rayan", "Lujain", "Mohannad", "Abeer", "Sami", "Ghada",
    "Waleed", "Rahaf", "Bader", "Noura", "Sultan", "Mona", "Abdulaziz", "Dina",
    "Turki", "Ruba", "Mishal", "Wafa", "Nawaf", "Hind", "Hamad", "Leen",
    "Mansour", "Asma", "Khaled", "Basma", "Ibrahim", "Arwa", "Yousef", "Rasha",
]
_LAST = [
    "Al-Harbi", "Al-Otaibi", "Al-Qahtani", "Al-Saud", "Bin Talal", "Hassan",
    "Khan", "Mansour", "Zayd", "Pereira", "Becker", "Silva", "Nakamura",
    "Yamamoto", "Costa", "Ferrari", "Bin Salman", "Al-Ghamdi", "Al-Shehri",
    "Al-Dossari",
]


def generate_mock_users(count: int = 100, seed: int = 42) -> List[User]:
    """
    Build `count` deterministic mock users.

    The PRNG is seeded so the same dataset shows up every launch -
    handy when grading the project.
    """
    rng = random.Random(seed)

    # Decide the tier mix.
    n_vip      = max(1, round(count * 0.35))   # 35% VIP
    n_high     = max(1, round(count * 0.40))   # 40% high attendance
    n_general  = count - n_vip - n_high        # remainder = general

    users: List[User] = []
    used_ids = set()

    def fresh_id(prefix: str) -> str:
        """Generate a unique 6-char id like 'VIP004'."""
        i = 1
        while True:
            uid = f"{prefix}{i:03d}"
            if uid not in used_ids:
                used_ids.add(uid)
                return uid
            i += 1

    def fresh_name() -> str:
        return f"{rng.choice(_FIRST)} {rng.choice(_LAST)}"

    # VIP fans - very high attendance (85-100), is_vip = True.
    for _ in range(n_vip):
        users.append(User(
            user_id=fresh_id("VIP"),
            name=fresh_name(),
            is_vip=True,
            attendance=round(rng.uniform(85, 100), 1),
        ))

    # High-attendance fans - 70-95% attendance, is_vip = False.
    for _ in range(n_high):
        users.append(User(
            user_id=fresh_id("HA"),
            name=fresh_name(),
            is_vip=False,
            attendance=round(rng.uniform(70, 95), 1),
        ))

    # General fans - 0-69% attendance, is_vip = False.
    for _ in range(n_general):
        users.append(User(
            user_id=fresh_id("GP"),
            name=fresh_name(),
            is_vip=False,
            attendance=round(rng.uniform(0, 69), 1),
        ))

    rng.shuffle(users)   # mix the IDs so insertion order is random
    return users
