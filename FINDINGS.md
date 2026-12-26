# Findings so far (M6)

Everything here is true **in this model, with the guesses in [ASSUMPTIONS.md](ASSUMPTIONS.md)**.
Goods trains and faults are synthetic. Passenger trains come from the 2016 timetable.
Unless stated: 140 goods trains a day each way, passenger-first rule, 30 random days,
4 minutes between trains, 5 minutes between arrivals at the last station. ± is a 95% interval.

## 1. Where do trains lose time?

Towards DDU, trains wait for each other 99 hours a day in total. The two worst stretches are the
first (Sasaram-Kumahu, 13.5 h) and the last (Ganj Khawaja-DDU, 13.3 h).

![Waits along the corridor](experiments/results/choke_points.png)

**A long queue is not proof of a choke point.** Letting trains run 1 minute closer together:

| Stretch | Minutes saved per train |
|---|---|
| Last, into DDU | **2.5 ± 0.2** |
| First, out of Sasaram | **-1.4 ± 0.9** (slightly worse) |
| Any other | 0.1 or less |

An extra platform at DDU saves 0.1 minutes. The best extra loop (Kumahu) saves 0.7 ± 0.5, but it
is the best of 13 tried, so treat it as a hint.

## 2. How much delay do other trains cause?

- Faults directly cost trains towards DDU 28 hours a day.
- Waiting for other trains costs 99 hours with faults and 79 without. So those 28 hours of faults
  set off about **20 more hours** of waiting: the knock-on delay.
- Most waiting happens even on a day without faults. It comes from fast and slow trains sharing
  one line. Some of it is planned in the timetable.

## 3. H1: is the DDU approach the main choke point?

**Not settled. It is if trains need a longer gap at DDU than on the open line.**

![H1](experiments/results/h1.png)

Minutes saved per train by 1 minute less between trains:

| Gap at DDU | Passenger first: DDU | Best elsewhere | First come, first served: DDU | Best elsewhere |
|---|---|---|---|---|
| 4 min (same as open line) | 0.5 | 0.0 | 0.3 | 0.4 |
| 5 min (my guess) | 2.5 | 0.1 | 1.5 | 0.3 |
| 6 min | 4.8 | 0.2 | 2.9 | 0.2 |
| 7 min | 11.1 | 0.4 | 7.8 | 0.1 |

Two reasons for caution:

- **It is not special to DDU.** In the other direction the last stretch, into Sasaram, also wins
  (2.5 ± 0.2), because the model gives it the same 5-minute gap.
- **The timetable's padding is elsewhere.** The extra minutes towards DDU are spread between
  Bhabua Road and Ganj Khawaja. In the model, passenger trains wait mostly after Ganj Khawaja.
  The model does not explain the padding, so H1's second half ("padded to hide the queue") has
  no support here. It is not disproved either.

## Limits

- The real gap between arrivals at DDU is unknown, and it decides the answer to H1.
- One line per direction. OpenStreetMap shows a third line, which could change the result.
- DDU is modelled only for trains from Sasaram. Trains from other lines also use its platforms.
- Averages count every train equally and count early arrival as a gain.
- "Where a wait started" follows the train to blame, step by step, and picks the longest overlap
  when there are several. It is a guide; the easing test is the evidence.

To reproduce: `python experiments/choke_points.py`, then again with `--fcfs`.
