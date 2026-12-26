# Rail Corridor Simulator: Sasaram to DDU

## Goal

Build a simulator of one overloaded Indian Railways corridor. Use it to answer, with numbers:

1. Where do trains lose time?
2. How much delay is caused by other trains rather than by the original fault?
3. Which dispatching rule loses the least time overall, and who pays for it?

The question behind the project: **when a train is late, which train should wait?**

This is a research prototype. It never connects to live railway systems.
Do not add machine learning, an LLM or a chatbot. Simple rules come first, then an optimiser.

## How to work with me (read this first)

I must be able to run and explain everything here without Claude.

- **Setup:** do not install dependencies, create environments or start containers yourself the first time. Explain each step and why it is needed, give me the command, and wait while I run it. Once I have done a step once, you may do it yourself.
- **Core logic is mine to write.** These are marked `[ARYAMAN]` below. For each one, explain the idea from first principles, give me a function signature and failing tests, then stop. When my code is wrong, point to the exact bug. Do not paste the full answer unless I ask.
- **You write the rest:** data loading, tests, plots, viewer, experiment runner.
- Do one milestone at a time. Stop at each checkpoint, show me the result and wait.
- Never invent railway data. Anything not from a source goes in `ASSUMPTIONS.md` with a value, a reason and a plausible range.
- **I commit, not you.** At each commit point, explain what is in it and give me the commands. Never commit or push yourself.
- Tell me whenever a library is added, and why.
- Keep answers short.

## The corridor

Sasaram Jn (SSM) to Pt. Deen Dayal Upadhyaya Jn (DDU, formerly Mughalsarai, MGS). About 100 km on the Grand Chord, part of the Delhi-Howrah route.

Why this one:

| Fact | Value | Source |
|---|---|---|
| Line capacity utilisation | 168% | [1], Apr-Nov 2025 |
| Trains | 358 (I read this as per day, both directions; confirm) | [1] |
| Passenger punctuality | 37% | [1] |
| Maximum speed | 130 km/h | [2] |
| Running lines | 2 (Wikipedia only; confirm) | [3] |

Utilisation above 100% is possible because Indian Railways' "capacity" is a planning value, not a physical limit.

Stations in order, towards DDU:

`SSM KMGE SSG KVD KTQ PSE MTGE BBU DGO DCX KMS SYJ CDMR GAQ MGS`

Definitions: **W** = towards DDU, **E** = towards Sasaram.

## Data

### Use now: DataMeet railways (CC0)

https://github.com/datameet/railways, commit `e0c538a1e41ae5eace454d2818902e1065608e16`

- `schedules.json`: 417,080 rows, one per train per station, **including stations passed without stopping**
- `stations.json`: names and coordinates
- `trains.json`: train type and route

Already checked for this corridor: 109 trains cover the full section. 108 have usable times, 54 in each direction.

Known problems. Handle each one explicitly:

- The data is from **2016**. Codes are old: use `MGS`, not `DDU`.
- There is **no days-of-running field**. Running all 109 trains on one day overstates passenger traffic.
- Train `54292` has no times here. Drop it and log it.
- `FOCM` appears inside some trains with null times. It is not in the station list. Drop those rows, keep the trains.
- `MTGE` coordinates are almost identical to `BBU`, but the timetable puts them about 4 minutes apart. Do not trust the MTGE position.
- Missing times are the string `"None"`, not null.
- Times are whole minutes and can cross midnight.
- Sort each train's rows by `id`.

### Not available

- **Freight timings.** None are public. Goods trains must be generated.
- **Actual delays.** A paper [4] describes 1.28 million records from September 2024, passenger trains only. It says the data will be released on acceptance and I found no download link. I may email the authors. Do not build anything that depends on it.
- **Cause of each real delay.** Not public. The simulator can only explain delays inside the model.

Do not scrape NTES, IRCTC or runningstatus.in, and never work around a CAPTCHA or block. If we need real delays, I will collect a small sample by hand or request the data.

### Still to find

Loop lines per station, platforms at DDU and SSM, signalling type and distances between stations. Try OpenStreetMap first and record how complete it is. If a value can't be found, make it an assumption.

## What the timetable already hints at

Median scheduled time over the same track (2016 data):

| Direction | Minutes |
|---|---|
| W, towards DDU | 97.5 |
| E, away from DDU | 74.5 |

Most of the extra time is between Bhabua Road (BBU) and DDU. From BBU to GAQ, the segment medians add up to about 47 min W against 33 min E.

**Hypothesis H1:** the DDU approach is the main choke point, and the timetable is padded to hide the queue. Padding could have other causes, so test this instead of assuming it.

Use audit findings [5] as rough checks. They cover the wider route in earlier years, not this section:

- Each overtaking costs about 15 minutes of running time and capacity.
- On Ghaziabad-DDU, lack of a free path was 34% of total delay.
- 76% of out-of-path cases there were knock-on effects of earlier delays.
- Freight averaged 23.9 km/h on Delhi-Howrah.

## Model

Discrete-event simulation: jump from event to event instead of ticking every second.

- **Track:** each direction is its own line, made of segments between stations.
- **Station:** a main line plus N loops. A train can only be overtaken while standing in a loop.
- **Train:** type, length, maximum speed per segment, planned times, priority, entry time.
- **Segment rule, configurable:**
  - `absolute`: one train per segment per direction
  - `automatic`: several trains, separated by a minimum headway
- **DDU:** limited platforms plus a minimum gap between arrivals. Trains queue outside when it is full.
- **Free running time:** use a low percentile of scheduled segment time per train type. The median already contains padding.
- **Time lost** to starting, stopping and entering a loop: explicit parameters.

Sanity check to do on paper first: 358 trains a day is 179 per direction, or one every 8 minutes. If a 50 km/h goods train needs about 10 minutes to clear an 8 km segment, `absolute` cannot carry that load. So either signalling is closer spaced, there are more lines, or 358 means something else. Resolve this before trusting any result.

### Freight

Generate goods trains with a fixed random seed. Sweep these instead of picking one value: trains per day, speed (40-75 km/h free running), length, and share of the day they run. State clearly in every result that freight is synthetic.

The Eastern Dedicated Freight Corridor has taken some traffic since 2016, so do not assume all freight uses this line.

### Disturbances

Late entry to the corridor, longer stops, slow running and a temporary segment block. Every policy must face **exactly the same** disturbances (same seeds).

## Dispatching policies

1. `fcfs`: first come, first served
2. `passenger_first`: passenger always beats freight. This is the baseline to beat
3. `speed_grouping`: send trains of similar speed together
4. `night_freight`: freight gets priority in a night window, passengers by day
5. `least_total_delay`: at each decision, estimate the delay of both choices and pick the smaller weighted total

My original idea was 4. Long-distance passenger trains also run at night: this timetable has many entries between 00:00 and 08:00. So test different windows, including midday, when few passenger trains enter.

Only after these work: an optimiser (e.g. OR-Tools CP-SAT) that replans the next 1-2 hours.

## Metrics

- Passenger delay at exit: mean, median, 90th percentile, share within 15 minutes
- Freight transit time and average speed
- Trains completed per day
- **Knock-on delay:** time spent waiting for another train
- Waiting time by station, segment, hour and reason
- Worst-off train, so a policy can't win by sacrificing one group

Log every wait: `train, place, start, end, reason, blocked_by`. Reasons: `segment_busy`, `headway`, `loop_full`, `held_for_overtake`, `platform_full`, `own_fault`.

### Finding choke points

Waiting time shows where queues form, not what causes them. A queue at GAQ may be caused by DDU. So do both:

1. Rank places by waiting time and follow `blocked_by` back to the first cause.
2. Relax one constraint at a time (one more platform, one more loop, shorter headway) and rerun. **The real choke point is the one whose removal cuts the most delay.**

### Statistics

- Discard a warm-up period.
- Use at least 30 seeds per setup. Report the mean with a 95% confidence interval.
- Compare policies as paired differences on the same seeds.
- Vary each major assumption. If the winner changes, say so.

## Milestones

**M0. Setup.** Python 3.11+, pandas, matplotlib, pytest. No database, no Docker. Explain each one, I run it.
*Checkpoint:* `pytest` runs.

**M1. Data.** Loader, cleaning, and tests for every known problem above.
*Checkpoint:* reproduces 108 usable trains, 54 each way, and the 97.5 / 74.5 minute medians.

**M2. Smallest simulator `[ARYAMAN]`.** Two trains, three stations, one loop. I write the event queue, the rule for entering a segment, and the overtake.
*Checkpoint:* matches a case I solved by hand.

**M3. Full corridor.** Real stations, 2016 passenger trains, no freight, no disturbances.
*Checkpoint:* trains run close to schedule. No two trains break the segment rule. No train passes another outside a station.

**M4. Viewer.** One self-contained HTML file that replays a log.
- Track view with moving trains, coloured by type, red when waiting
- Time-distance chart: distance on one axis, time on the other, one line per train. Crossing lines are overtakes, flat lines are waits
- Play, pause, speed, and click a train to see why it is waiting

*Checkpoint:* I can point at a delay and explain it.

**M5. Freight and disturbances.** Find where the corridor saturates.
*Checkpoint:* a plot of delay against trains per day, with the bend visible.

**M6. Choke points.** Run both methods above and test H1.
*Checkpoint:* a one-page `FINDINGS.md`, with charts and limits.

**M7. Policies `[ARYAMAN]`.** I write policies 2 to 5. You write the experiment runner.
*Checkpoint:* a table of all policies with confidence intervals, and who loses under each.

**M8. Optimiser.** Only if M7 shows room for improvement.

## Layout

```
data/raw/        downloaded files, not committed
src/railsim/     data.py  model.py  engine.py  policies.py  metrics.py
viewer/          replay.html
experiments/     configs and runner
tests/
ASSUMPTIONS.md
FINDINGS.md
```

Keep `engine.py` independent of plotting and files. A policy is a function: state in, decision out. It must not change the state.

## Rules for honest results

- Never write "this would reduce delays on Indian Railways by X%". Write "in this model, with these assumptions".
- Report results that go against my ideas just as clearly.
- If the model can't reproduce the undisturbed timetable, fix that before comparing policies.

## Start here

1. Read this file and list anything unclear or contradictory.
2. Do M0 with me, one command at a time.
3. Stop.

## Sources

1. Shukla, *Track Allocation in Indian Railways*, UCLA capstone: https://escholarship.org/uc/item/0sn0942s
2. Railway Supply, Kavach 4.0 commissioning, 2026: https://www.railway.supply/kavach-4-0-commissioning-sets-a-472-km-indian-railways-record/
3. Wikipedia, Gaya-Pandit Deen Dayal Upadhyaya Junction section
4. RSTGCN delay prediction paper: https://arxiv.org/abs/2510.01262
5. CAG Report No. 22 of 2021 (Railways), Chapter 2: https://cag.gov.in
6. Related algorithm work on Indian data, useful before M8: https://www.ijcai.org/proceedings/2024/641
