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
| Running lines used | 1 per direction | See below | 1, or 1 plus a shared third line |

## Measured on OpenStreetMap (extract of 2026-12-26, (c) OpenStreetMap contributors, ODbL)

- **Distances:** Sasaram to DDU is 102.3 km along the track. Station positions are in `corridor.py`.
- **Muthani (MTGE):** 42.1 km from Sasaram and 5.4 km before Bhabua Road, which fits the timetable.
- **Running lines:** three Indian Railways tracks on most of the section, not two, plus two
  Eastern Dedicated Freight Corridor tracks alongside. When the third line opened, and how
  it is used, is unknown.
- **Names:** OpenStreetMap swaps Kumahu and Khurmabad Road compared with the timetable data.
  We follow the timetable data.
- **Completeness:** tracks have gaps of up to a few km. Sidings are mapped at about half of the
  stations. There are no signals or signalling types.

## Still open

- What "358 trains" means. My reading of source [1]: per day, both directions.
- Whether the third line existed in 2016 and which trains use it.
- Platforms at DDU and SSM, and all freight settings.
