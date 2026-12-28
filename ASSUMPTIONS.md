# Assumptions

Anything not taken directly from a source goes here, before it is used in the code.

## Used in the model

| Assumption | Value | Reason | Plausible range |
|---|---|---|---|
| Segment rule | `automatic` | `absolute` is also available. OpenStreetMap has no signalling data here | either |
| Headway | 4 min | Not from a source; several distinct trains are timetabled 3 to 4 minutes apart | 3 to 8 min |
| Loops | 1 per station per direction | OpenStreetMap shows sidings at about half the stations, but not which direction uses them | 1 to 3 |
| Time lost by an unplanned stop | 2 min | Rough estimate of braking, slow loop entry and restarting | 1 to 5 min |
| Free running time | 10th percentile of scheduled times per train type, both directions together | The track is the same and times towards DDU look padded | 0 to 20th percentile |
| Top speed | 130 km/h | Source [2] in CLAUDE.md is from 2026; assumed to hold for 2016 | 110 to 130 km/h |
| Shared slots | Two trains cannot run on the same day if they enter within 1 min of each other, or are within 1 min at half or more of the stations | The timetable has no running days. One train per slot is kept at random | not set |
| Running lines used | 1 per direction, unless a run says it has a third track | See below | none, all for one direction, or shared by both |

## Third track (used in FINDINGS section 6)

| What | Value | Reason | Plausible range |
|---|---|---|---|
| Who uses it | Both cases are run: one direction only, or shared by both | Unknown | - |
| Which track a train takes | The one that should get it to the next station first; on a tie, goods trains take the third | Simple rule, uses normal running times only | - |
| Changing track | Possible at every station, costs no time | Guess; crossovers are not all on the map | only at some stations |
| Oncoming trains | May enter a stretch as soon as the last train has left it | Guess; setting the route takes time in reality | 0 to 3 min |
| Third track at stations | Holds one train, and has a platform | Same as the main line | - |
| Closed track (fault) | Closes the direction's own track only | A fault rarely blocks every track | - |
| Tracks at the last station | Both cases are run: they merge and share one arrival gap, or each has its own | OpenStreetMap shows separate ways in, but shared with the Patna line for the last 4 km or so (FINDINGS section 8). Patna trains are not modelled, so reality is probably in between | - |

## Things to build (used in FINDINGS section 7)

| What | Value | Reason | Plausible range |
|---|---|---|---|
| Length of the Ganj Khawaja bypass | 2.7 km | News report of a railway tender, March 2026 (Patna Press); not confirmed officially | - |
| Goods trains that can use the bypass | 10, 25 and 50% are all run | Unknown. Those that do not need DDU, for example Gaya to Patna | 10 to 50% |
| Joining the line from the bypass | Trains wait beside the line, without limit, and cross no other track | Simplification | - |
| Length of separate tracks into DDU | 3 km | Guess. The map suggests they are already separate (FINDINGS section 8) | 1 to 8.9 km |
| Length of two extra loops | 2 km | Guess: 700 m of standing room each, plus the ends | 1.5 to 3 km |
| Fourth track | Gives each direction a second track on that stretch; no extra room at the stations | Simplification. The map already shows four tracks on part of Ganj Khawaja-DDU | - |

## Patna line and big changes (used in FINDINGS section 9)

| What | Value | Reason | Plausible range |
|---|---|---|---|
| Junction with the Patna line | 4.3 km from DDU, two tracks for each direction from there | Measured on OpenStreetMap; how the tracks are shared out is a guess | - |
| Patna passenger trains | 2016 timetable between Kuchman and DDU, 42 each way before removing clashes | Same source as the others | - |
| Patna goods trains | 40 a day, each way, synthetic | Guess | 0 to 80 |
| Crossing at the junction | Trains of the two lines never cut across each other | Simplification; the map shows one flyover | - |
| Waiting to join | Patna trains wait beside our line, without limit | Simplification | - |
| Fourth track through a station | Each direction gets its own second place there, when both neighbouring stretches have the track | Follows from building it through | - |
| Trains closer together | The gap at DDU shrinks by the same amount | Simplification | - |
| Weak stretches (FINDINGS section 10) | One stretch with 6, 8 or 10 min between trains, or 50% slower; or every stretch drawn from 3, 4, 4, 5, 6 and 8 min | Invented, to see what would follow. 10 min is about one goods train at a time | - |
| Kudra-Sasaram signalling (FINDINGS section 11) | 5 min, 6 min, or one goods train at a time (6 to 9 min) between trains, on all tracks | Whether automatic signals are missing there is inferred from news reports; the gap is a guess | 4 to 9 min |
| Goods trains sent another way | Chosen at random, and leave this model completely | The other route is not modelled | - |

## Station limits

| Assumption | Value | Reason | Plausible range |
|---|---|---|---|
| Room at a station | One train on the main line, plus one per loop. When full, trains queue on the segment outside | CLAUDE.md model | - |
| Platforms at stations in between | On every main line and every loop | The timetable plans trains to be overtaken during their stop at Kumahu, Kudra, Muthani, Bhabua Road and Durgauti, so loops there need one. With platforms on every loop, 9% of eastbound trains finish over 5 min late on an ordinary day; with only those five plus Saidraja and Ganj Khawaja, 14%; with none, 27%. OpenStreetMap shows platforms at 8 of the 13 stations, but its mapping is incomplete | main line only, to every loop |
| Planned stops | A train never leaves before its planned time, and needs a platform. A train whose arrival and departure are the same minute does not stop | Timetable. Train 53521 has only one stop of a minute or more, although it is a stopping passenger train | - |
| Loop length | 700 m | Rough guess at a standard goods loop; longer trains cannot be held | 600 to 750 m |
| Platforms at DDU for trains from Sasaram | 4 | OpenStreetMap shows 4 platform structures, so up to about 8 faces, shared with all other lines | 2 to 6 |
| Platforms at Sasaram for trains from DDU | 2 | OpenStreetMap shows 2 platform structures, shared by both directions | 1 to 3 |
| Gap between arrivals at the last station | 5 min | Guess: slower approach than on open line | 4 to 8 min |
| Platform time of a train that ends there | 30 min | Guess. Others keep theirs until their planned departure | 15 to 60 min |

Goods trains use no platform: they are assumed to run straight into a yard that is never full.

## Goods trains (all synthetic)

| Assumption | Value | Reason | Plausible range |
|---|---|---|---|
| Number per day, each way | 40 in the example; swept in the experiment | Unknown | 0 to 140 |
| Speed on a clear line | 55 km/h, the same for every goods train | Middle of the range in CLAUDE.md | 40 to 75 km/h |
| Length | 650 m | Guess at a full-length train that still fits a loop | 600 to 1400 m |
| Hours | All day, evenly spread with a random moment in each slot | Unknown | all day, or a window |
| Time lost by an unplanned stop | 5 min | Guess: heavier than passenger trains | 3 to 10 min |

## Faults (all guesses, no source)

| Assumption | Value | Plausible range |
|---|---|---|
| Train enters late | 40% of trains, 20 min on average, at most 120 | 20 to 60%, 10 to 40 min |
| Planned stop takes longer | 10% of stops, 2 to 6 min | 5 to 20% |
| Slow running on one segment | 5% of trains, 5 to 15 min | 2 to 10% |
| Segment closed | Every second day in each direction, 20 to 60 min | 0 to 1 a day |

## Dispatching rules (M7)

| Assumption | Value | Reason | Plausible range |
|---|---|---|---|
| Worth of a passenger-train minute | 1, 3 and 10 goods minutes | A choice, not a fact, so all three are reported | 1 to 10 or more |
| Goods priority windows | 22:00-06:00 and 10:00-18:00 | The original idea, and the hours when few passenger trains enter | any |
| Patience of speed groups | 5 min per station | 3 and 5 did about equally well on four trial days that are not in the results; 10 and 15 did worse at 140 goods trains | 3 to 15 min |
| How far back least total delay looks | 60 min | Enough to see the queue behind a train; not tuned | 30 to 120 min |

Planner (M8). Set on four trial days that are not in the results; not tuned further.

| Setting | Value | Reason |
|---|---|---|
| Looks ahead | 90 min for trains still to enter | Longer plans took longer to solve |
| Plans again | every 20 min, or when a train is not in the plan | Faults only show afterwards |
| Free choice of order | only trains within 30 min of each other | Others would not meet; keeps the problem small |
| Search effort | 0.2 solver units, about 5 s per plan | Three times the effort found nothing better in four sample plans |

Changing the priority window does not change when goods trains run: they still enter all day.

## How much the guesses matter (M5, `python experiments/saturation.py --sensitivity`)

- **Where the corridor saturates depends on the gaps between trains.** The gap between arrivals
  at DDU sets a hard limit: 288 trains a day at 5 min, 180 at 8 min. The simulated bend sits
  just below the limit, so it mostly reflects that guess. It is not a measured capacity.
- **Passenger-first costs more total delay than first come, first served once goods traffic is
  heavy.** That held in all 11 variants tested. The crossover was between 0 and 57 goods
  trains a day towards DDU, depending on the variant.
- "Total delay" counts every train equally and counts early arrival as a gain.
- Above the limit the queue grows every day, so the delay there depends on how many days are
  simulated (3) and has no meaning of its own.

## Measured on OpenStreetMap (extract of 2026-12-26, (c) OpenStreetMap contributors, ODbL)

- **Distances:** Sasaram to DDU is 102.3 km along the track. Station positions are in `corridor.py`.
- **Muthani (MTGE):** 42.1 km from Sasaram and 5.4 km before Bhabua Road, which fits the timetable.
- **Running lines:** counted every 200 m by `python -m railsim.tracks`
  (results in `experiments/results/tracks.csv`). Three Indian Railways tracks on every stretch
  from Sasaram to Ganj Khawaja, usually four from there to DDU, plus two Eastern Dedicated
  Freight Corridor tracks alongside. Within 1 km of a station is left out. Extra tracks near
  Ganj Khawaja and DDU may belong to other routes.
- **Age of the third line:** unknown. The map as it was at the end of 2016 and of 2019 shows two
  tracks, but it also lacks the freight corridor, part of which already ran trains in 2016, so
  that proves nothing. Wikipedia says two tracks, without a source.
- **Names:** OpenStreetMap swaps Kumahu and Khurmabad Road compared with the timetable data.
  We follow the timetable data.
- **Completeness:** the running lines have no gap between Sasaram and DDU. Sidings are mapped at about half of the
  stations. There are no signals or signalling types.

## Still open

- What "358 trains" means. My reading of source [1]: per day, both directions.
- Whether the third line existed in 2016, which trains use it, and in which direction.
- How many platforms at DDU and SSM our trains can really use, and all goods and fault settings.
