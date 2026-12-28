# Findings so far (M6 to M8)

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

**Outside evidence, from a government audit** (CAG Report 17 of 2018, section 4.5, pages 33-35;
real trains in March 2017, from all routes into Mughalsarai, now DDU):

- 221 passenger trains waited more than 5 minutes outside for a free line or platform, 20 minutes
  on average. Goods trains passing through were held 21 minutes on average (705 trains).
- 13 of 17 trains between Bhabua Road and Mughalsarai had unusually long timetabled times. For
  three trains on the last few km, the audit says this was done to keep up punctuality.

This supports both halves of H1 better than our model does: the queue is real, and so is the
padding. It does not show that the DDU approach is the *main* choke point, because the audit did
not look at the rest of this line. The audit blames lines and platforms; our model has too few
trains at DDU to show a platform shortage, because it leaves out all other routes.

## 4. Which dispatching rule loses the least time, and who pays?

**It depends on what a passenger minute is worth.** Both directions together, same 30 days for
every rule. The last three columns are the average delay when one passenger-train minute counts
as 1, 3 or 10 goods minutes; the best is in bold.

| Rule | Passenger delay | Goods delay | Weight 1 | Weight 3 | Weight 10 |
|---|---|---|---|---|---|
| Passenger first (baseline) | 8.2 | 53.2 | 43.0 | 32.2 | 19.7 |
| First come, first served | 38.5 | 14.7 | **20.1** | 25.9 | 32.5 |
| Speed groups | 45.2 | 18.3 | 24.4 | 30.9 | 38.3 |
| Goods first 22:00-06:00 | 26.3 | 33.5 | 31.9 | 30.2 | 28.2 |
| Goods first 10:00-18:00 | 13.0 | 49.3 | 41.1 | 32.3 | 22.2 |
| Least total delay, weight 1 | 36.6 | 19.6 | 23.4 | 27.5 | 32.2 |
| Least total delay, weight 3 | 17.6 | 27.2 | 25.0 | **22.7** | 20.0 |
| Least total delay, weight 10 | 13.0 | 33.8 | 29.1 | 24.1 | **18.3** |

The scores are good to about ±1 minute. The bold rules win clearly on paired days, also when
early trains count as 0 instead of as a gain.

![Trade-off](experiments/results/rules.png)

**Who pays, compared with passenger first** (minutes per train, + is a loss):

| Rule | Express | Stopping passenger | Goods |
|---|---|---|---|
| First come, first served | +34.9 | -3.0 | -38.5 |
| Goods first 22:00-06:00 | +20.3 | +2.3 | -19.7 |
| Least total delay, weight 3 | +10.8 | -1.4 | -26.0 |
| Least total delay, weight 10 | +5.6 | -1.0 | -19.4 |

- **Express trains pay under every alternative to passenger first.** No rule is better for all.
- **Goods priority at night is not the answer here.** Least total delay with weight 3 or 10 is
  better for passengers and as good or better for goods (within the margin). Many expresses run at night. The midday
  window hurts them less, but then helps goods trains little.
- **Speed groups did worst for passengers**, but this is one simple version of the idea.
- **The winner changes with the guesses** (nine variants, 10 days each). With 40 goods trains a
  day, passenger first is best at weights 3 and 10. At weight 3, least total delay (3 or 10) won
  the other eight. At weight 10 it won five, and passenger first three, two of them too close to call.
- **There is room for improvement.** At weight 1, least total delay loses to first come, first
  served (23.4 against 20.1), although total delay is what it tries to minimise. It judges one
  station at a time. Planning ahead (M8) could do better, but by how much is unknown.

## 5. Does planning ahead beat the simple rules?

**Yes, a little, in this small test.** Only trains towards DDU entering between 00:00 and 06:00
(about 14 passenger and 35 goods trains), 30 random days. These numbers cannot be compared with
section 4, which covers whole days in both directions.

Every 20 minutes the planner plays the next hours forward under each simple rule and keeps the
best. With the solver, OR-Tools then searches for a better order of trains. All rows below are set
to, and scored with, one passenger minute = 3 goods minutes, except where a rule has no weight.

| Rule | Passenger delay | Goods delay | Score |
|---|---|---|---|
| Passenger first | 1.2 | 70.8 | 32.8 |
| First come, first served | 35.6 | 13.6 | 25.6 |
| Least total delay (best M7 rule here) | 10.1 | 33.3 | 20.7 |
| Look ahead, no solver | 4.3 | 38.6 | 19.9 |
| Look ahead with solver | 2.3 | 39.3 | **19.1** |

Differences on the same days:

- With the solver against least total delay: **1.5 ± 1.1 minutes better**, on 21 of 30 days.
  Passenger trains gain 7.8 ± 1.5 minutes and goods trains lose 6.0 ± 1.5.
- The solver itself adds **0.7 ± 0.5** over looking ahead without it. It needs about 7 minutes
  of computing per run instead of 10 seconds.
- Against passenger first, passenger trains do about as well (1.1 ± 1.9 later), while goods
  trains save **31.5 ± 2.8** minutes.
- Without the solver, looking ahead is level with first come, first served at weight 1, and
  2.2 ± 1.3 better than least total delay at weight 10. The solver was only run at weight 3.

The planner cannot foresee faults, and ignores what happens to trains beyond its 90 minutes. The
solver almost never proved its plan was the best one, so a better search might gain more. Whether
the result holds with other guesses, by day, or in the other direction has not been tested.

## 6. What changes with the real third track?

**Sections 1 to 5 leave out a track that exists, so they overstate the waiting.** The map shows
three running lines (`python -m railsim.tracks`). How the third is used is unknown, so we tried
two ways, and two layouts at the end of the line. Same 30 days, 140 goods trains each way, passenger first,
average for trains towards DDU:

| Third track | Tracks at DDU | Delay | Waiting for others | Saved by 1 min closer into DDU |
|---|---|---|---|---|
| None | - | 41.2 | 32.2 | 2.5 ± 0.2 |
| Shared by both directions | merge | 24.5 | 14.5 | 3.2 ± 0.7 |
| Shared by both directions | stay apart | 21.4 | 11.6 | 0.8 ± 0.6 |
| All for this direction | merge | 6.2 | 3.2 | 1.2 ± 0.1 |
| All for this direction | stay apart | 4.5 | 1.4 | 0.2 ± 0.0 |

![Third track](experiments/results/third_track.png)

- **The last stretch into DDU comes first in all five cases**, but when the third track is shared
  and the tracks stay apart, the lead over other stretches is too small to be sure.
- **It matters most if the tracks merge before the platforms.** Keeping them apart saves
  3.1 ± 0.7 minutes per train if the third track is shared, 1.8 ± 0.1 if it is not. On the map
  they do not have to merge with each other, but another line joins them: see section 8.
- **Again, not special to DDU:** the last stretch into Sasaram also comes first, because the model
  gives it the same 5-minute arrival gap.
- Not redone with a third track: the saturation point, the dispatching rules and the planner.

## 7. What would be worth building?

Train-minutes saved a day, both directions together, on 30 random days. Main guess: third track
shared, tracks merge before DDU's platforms, 5 minutes between arrivals, passenger first.

| Build | New track | Saved a day | Saved a day per km |
|---|---|---|---|
| Ganj Khawaja bypass, 50% of goods trains use it | 2.7 km | 716 ± 151 | **265** |
| Ganj Khawaja bypass, 25% | 2.7 km | 541 ± 219 | 200 |
| Separate tracks into DDU | 3 km (guess) | 566 ± 160 | 189 (64 to 566 for 8.9 to 1 km) |
| Fourth track, Kumahu-Khurmabad Road | 5.7 km | 529 ± 195 | 93 |
| Extra loops at Kudra | 2 km (guess) | 158 ± 187 | 79, may be zero |
| Ganj Khawaja bypass, 10% | 2.7 km | 204 ± 188 | 76 |
| Fourth track, Ganj Khawaja-DDU | 8.9 km | 463 ± 206 | 52 |

![Builds](experiments/results/builds.png)

- **Two short builds near DDU give the most per km**: the bypass, if at least a quarter of goods
  trains can use it, and keeping the tracks apart into DDU, if they merge today. Between those
  two the difference is within the margin.
- **The bypass at 50% came first or second per km under all seven sets of guesses.** At 25% it
  falls behind the fourth track if the tracks into DDU are already apart.
- **Separate tracks matter most if arrivals at DDU need long gaps**: at 7 minutes they save the
  most of all. They save nothing if they are apart already, or if only one track runs to DDU.
- **No single stretch stands out for a fourth track.** On 30 trial days most stretches saved 30 to
  70 minutes a day per km, within each other's margins. The one named here is close to a coin toss.
- Counting a passenger-train minute as 3 goods minutes does not change the top three here.
- **Every build is small next to the problem.** Total delay is about 9,400 train-minutes a day, so
  the best build removes about 8%. With 100 goods trains a day each way instead of 140, the
  average goods train loses 24 minutes instead of 33, without building anything here.

**Section 8 changes this ranking:** the map suggests the tracks are already apart, so the separate
tracks drop out and the other savings shrink.

What the bypass figure leaves out: the time its trains save beyond Ganj Khawaja, for example by not
reversing at DDU, and any conflict where the bypass crosses other tracks. Cost is not compared:
only the bypass has a published figure.

## 8. Do the tracks merge before DDU?

**Not with each other, but the Patna line joins them about 4 km out.** Checked on OpenStreetMap
(`python -m railsim.approach`): put one train on each track, and count how many can reach a
platform without two of them ever sharing a piece of track.

| Coming from | Tracks in | Separate ways to a platform, main tracks | Yard tracks too |
|---|---|---|---|
| Sasaram | 4 | 3 | 4 |
| Patna | 2 | 2 | 2 |
| Both together | 6 | **4** | 5 |

- **"Separate tracks into DDU" is probably not a real option as we modelled it.** The three tracks
  from Sasaram already have separate ways in, so in this model building them again saves nothing.
- **The other savings shrink too.** With the tracks apart, the model gives 243 ± 119 train-minutes a
  day for the bypass at 50%, instead of 716 ± 151. It still ranks first per km (90), but its lead over
  the Kumahu-Khurmabad Road fourth track (51) is within the margins. At 10% and 25% its saving may be zero.
- **The real narrow place is shared with a line we do not model.** In the 2016 timetable 42
  passenger trains reach DDU from Patna (by Kuchman), and 54 through Ganj Khawaja. So the
  "already apart" results are probably too kind to the last 4 km, and "merge" blames the wrong tracks.
- This shows what the layout allows, not how it is used. The map does not give each track's
  direction or signalling, may contain mistakes, and has not been checked against a second source.

## 9. What would it take to fix the line?

**If every stretch is equally good, no short piece of track fixes this line: it is full along its
whole length, not at one point.** Section 10 drops that assumption, and place then matters a lot.
This section adds the Patna line's trains on the last 4 km, and measures *time lost*: minutes a
train arrives later than it would on an empty line with the same faults. Today, in this model, that
is 114 hours a day. 140 goods trains a day each way, 30 random days.

| Change | New track | Time lost removed | Passenger, min per train | Goods |
|---|---|---|---|---|
| Today | - | - | 10.0 | 21.0 |
| **Fourth track, whole line** | 98 km | **84% ± 2** | 3.2 | 2.5 |
| Trains 2 minutes apart, not 4 | none | 52% ± 2 | 5.2 | 9.8 |
| 25% of goods trains sent another way | none here | 42% ± 3 | 6.0 | 15.8 |
| Fourth track, half nearest DDU | 50.5 km | 39% ± 2 | 6.4 | 12.4 |
| Goods trains at 75 km/h, not 55 | none | 34% ± 2 | 5.3 | 14.1 |
| Trains 3 minutes apart, not 4 | none | 29% ± 2 | 7.3 | 14.8 |
| 10% of goods trains sent another way | none here | 19% ± 2 | 8.2 | 18.9 |
| Ganj Khawaja bypass, 50% of goods trains use it | 2.7 km | 7% ± 2 | 9.1 | 19.7 |
| Two extra tracks for Patna trains into DDU | 8.6 km | 5% ± 2 | 8.9 | 20.5 |
| 4 more platforms at DDU | - | 1% ± 0 | 9.4 | 21.0 |
| One more loop per direction at every station | 26 km | none | 6.3 | 22.3 |

![Big changes](experiments/results/big_changes.png)

- **A fourth track pays back evenly.** Each km removes about 0.85% of the time lost. Building the
  best places first, from DDU, or from Sasaram gives almost the same line. Halving the time lost
  takes about 60 km of it.
- **The bypass is the best value per km (about three times a fourth track), but it is small.**
- **Without new track:** trains 3 minutes apart plus 25% of goods trains elsewhere removes 57% ± 2.
- **A whole fourth track is about capacity.** With it, 260 goods trains a day each way lose less time
  each (8 minutes) than 60 a day do now (10 minutes).
- **DDU is where trains queue, not what limits the line.** Extra tracks and platforms there remove 5%
  and 1%. This goes against H1 as a cause, although Patna trains are also given about twice as long
  towards DDU as away from it (median 17 against 8 minutes for express trains), which supports H1.
- **The order holds under 11 other sets of guesses** (100 to 170 goods trains, 45 to 65 km/h, 0 to 80
  Patna goods trains, other gaps, other uses of the third track). The whole fourth track removes
  78 to 88%, half of it 35 to 44%, trains one minute closer 23 to 37%, the bypass 5 to 13%.

Be careful with this:
- **The even payback partly follows from what we assumed:** every stretch has the same gap between trains, and
  every station the same loops. A real weak spot would not show; section 10 tests that.
- Trains sent another way still need a path there. The freight corridor beside this line is
  reported to be about 95% full.
- Whether trains can really run 3 minutes apart here is unknown. No costs are compared.
- An early version held goods trains for Patna trains that never come near them, which inflated the
  time lost to 199 hours. It is fixed and tested.

## 10. What if some stretches are weaker?

**Then a short build in the right place wins clearly, and waiting time shows where that is.**
The weak stretches here are invented: the real gap between trains on each stretch is not public.

One weak stretch, average of three places (5 to 9 km long), 10 days. Normal gap between trains is 4 minutes:

| Weak stretch | Hours lost a day | Fourth track there removes | Saved per km there | Saved per km elsewhere |
|---|---|---|---|---|
| None | 113 | 6% | 0.8 h | 0.8 h |
| 6 min between trains | 126 | 13% | 2.1 h | 1.0 h |
| 8 min | 144 | 18% | 3.6 h | 1.1 h |
| 10 min | 188 | 32% | **8.1 h** | 0.8 h |
| Trains run 50% slower | 120 | 10% | 1.7 h | 1.1 h |

![Weak stretches](experiments/results/weak_stretches.png)

- **One bad stretch hurts the whole line.** At 10 minutes, 75 of 188 hours a day come from that
  stretch alone. Bringing its signalling back to normal saves all 75 without new track, more than
  a fourth track there (61 hours).
- **Look for the most waiting per km.** On ten made-up lines where every stretch had its own gap
  (3 to 8 minutes), we chose the stretch with the most waiting per km on some days and measured the
  saving on others. It removed 1.9 ± 0.4% per km, against 0.9 ± 0.3% for an average stretch, and
  beat the average on all 10 lines. Always building nearest DDU gave 0.7 ± 0.5%.
- **So the useful question for the real line is which stretch has the longest gap between trains.**
  Real waiting times per stretch would answer it. Section 11 looks for clues.

Not tested: weak stations, several very bad stretches together, or other traffic levels. The
passenger-first rule still plans with the normal 4-minute gap.

## 11. Where is the real weak stretch?

**The best candidate is Kudra to Sasaram, 25 km, where automatic signalling may still be missing.
This is not confirmed.** It rests on one news report and on finding nothing about the rest.

- In November 2022 East Central Railway invited bids for automatic signalling from DDU to Sonnagar,
  which includes our whole line ([tender notice](https://www.tenderdetail.com/Indian-Tenders/TenderNotice/35039047/78a1a00731b9dc25f062f7ec9068a561), Rs 153.86 crore).
- In June 2026 it was reported working from DDU to Kudra, and from Sasaram to Rafiganj
  ([RailPost](https://www.railpost.in/ecr-ddu-mandal-muthani-station-par-electronic-interlocking-tathha-bhabhua-kudra-khand-mein-automatic-signalling-commission/)).
  The report does not mention Kudra-Sasaram. We found no later report, up to December 2026.

If the signals there are still the old kind, the model gives (30 days, both directions):

| Gap between trains, Kudra-Sasaram (4 min elsewhere) | Hours lost a day | Finish the signals | Fourth track there, 25.3 km | Fourth track near DDU, 25.2 km | Bypass, 50% |
|---|---|---|---|---|---|
| 5 min | 126 | 10% | 26% | 19% | 5% |
| 6 min | 141 | 19% | 31% | 17% | 6% |
| One goods train at a time (6 to 9 min) | 198 | **43%** | 45% | 12% | 4% |

- **Finishing the signals needs no new track** and, if trains must run one at a time there, saves
  almost as much as 25 km of fourth track. If the gap is already near 5 minutes, it saves little.
- The four stretches from Kudra to Sasaram then have the most waiting per km, so real waiting times could confirm it.
- **The 2016 timetable points elsewhere.** Its spare time is between Bhabua Road and DDU, and only
  towards DDU: 2.5 to 5.4 minutes a stretch, against 0.8 to 1.4 between Sasaram and Bhabua Road,
  and 0.4 to 1.6 the other way. Track or signals would slow both directions, so this looks like
  allowance for the queue into DDU. It is also from long before the new signals.
- Timetable gaps between trains cannot show the signalling, because trains of different weekdays
  overlap. OpenStreetMap has no signals mapped here.

## Limits

- The real gap between arrivals at DDU is unknown, and it decides the answer to H1.
- Sections 1 to 5 use one line per direction, without the third line that OpenStreetMap shows.
- The dispatching rules were written for one track. A train they hold back may still leave by the
  third track, but they do not plan for it.
- DDU is modelled only for trains from Sasaram, and in section 9 from Patna. Trains from other lines also use its platforms.
- Averages count every train equally and count early arrival as a gain.
- "Where a wait started" follows the train to blame, step by step, and picks the longest overlap
  when there are several. It is a guide; the easing test is the evidence.

To reproduce: `python experiments/choke_points.py`, then again with `--fcfs`;
`python experiments/compare_rules.py`, then again with `--sensitivity`;
`python experiments/plan_ahead.py`, then again with `--solver` (1 to 2 hours);
`python experiments/third_track.py` (about 15 minutes);
`python experiments/builds.py --shortlist`, then again without it (about 10 minutes).
