# Match Ticket Booking System

A desktop app for booking football match tickets with **priority-based ticket windows**, built from scratch on custom **data structures and algorithms** in Python and Tkinter.

> Team project · EE367 · King Abdulaziz University

## Features
- **Match selection:** two fixtures (FC Barcelona vs Bayern Munich, Al-Ahli vs Al-Nassr)
- **Fan login:** instant lookup by Fan ID with a custom hash table; new IDs are registered automatically
- **Interactive stadium seat map** with three zones: VIP Box (x4 price), Premium Stand (x2) and General Admission (x1), with a limit of 2 seats per fan per match
- **Tiered booking windows:** VIP fans book first, then high-attendance fans, then general fans, processed through a min-heap priority queue
- **Admin dashboard:** start, skip or restart sessions, watch the seat map update live, and run an automatic booking simulation
- **Performance mode:** switch between standard algorithms (bubble sort, linear search) and optimized ones (merge sort, hash and binary search) and benchmark them

## Data structures and algorithms
| Component | Implementation | Complexity |
|---|---|---|
| Fan storage | Hash table with separate chaining | O(1) average lookup |
| Booking queue | Binary min-heap priority queue | O(log n) insert/remove |
| Seats | 2D array per zone | O(1) access |
| Sort fans by attendance | Merge sort vs bubble sort | O(n log n) vs O(n²) |
| Find a fan | Hash vs binary vs linear search | O(1) vs O(log n) vs O(n) |

## Results
The built-in benchmarks compare the optimized and baseline algorithms:

![Linear vs binary search](results/KPI_Linear_vs_Binary_Search.png)
![Merge vs bubble sort](results/KPI_Merge_vs_Bubble_Sort.png)

## Run it
Requires Python 3.8+ and Tkinter (included with Python on Windows and macOS; on Linux: `sudo apt install python3-tk`). No other packages are needed.
```bash
python main.py
```
Sample Fan IDs: `VIP001`, `HA005`, `GP010`. Any new ID is registered as a general fan.

## Project structure
```
main.py                  # GUI: match selection, login, booking and admin screens
modules/
  booking_system.py      # core booking logic
  hash_table.py          # custom hash table
  priority_queue.py      # binary min-heap
  seat_grid.py           # seat map
  sorting.py             # merge sort and bubble sort
  searching.py           # hash, binary and linear search
  models.py              # User, Match, Zone, BookingRequest
  match_catalogue.py     # match fixtures
  mock_database.py       # generates 100 sample fans
  user_store.py          # saves newly registered fans
```

## Author
**Abdulaziz AlQassab** (with EE367 Team 7) · [LinkedIn](https://www.linkedin.com/in/abdulaziz-alqassab-16963a32b)
