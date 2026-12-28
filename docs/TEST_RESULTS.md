# Final audit · engine 2.1.0

## Official checker

All four public maps passed AST and restricted-import validation, sandbox loading, fleet validation, timing and repeated-run equality of scores, frames and events. Zero public crashes, NFZ violations and invalid actions. Local checks cannot certify future private results.

| Map | Init CPU ms | Decision CPU ms | Mean wall ms | Peak wall ms |
| --- | --- | --- | --- | --- |
| Valley Ops | 15.56 | 1683.52 | 7.143 | 30.545 |
| Gale Corridor | 23.81 | 2504.14 | 16.073 | 147.204 |
| Cold Chain Surge | 19.68 | 2431.58 | 20.719 | 67.090 |
| Frontier Relay | 21.55 | 3324.88 | 29.064 | 163.544 |

Limits are 5,000 ms initialization CPU, 30,000 ms decision CPU per map and 2,000 ms wall time per decision. Peak cached insertion rows observed in the generated runs were 76. Caches are rebuilt every tick.

## Findings and fixes

- The uploaded ZIP duplicated the controller under two names and contained six compiled cache files. Its official engine and scenario sources matched the original. Both input archives were preserved.
- Return targets could oscillate on low charge. The revised controller checks landing energy and favors a previously selected reachable dock. It can delay a return to let a storm move.
- The previous route scorer could accept an active NFZ penalty. The new action filter checks the wind-adjusted segment and upcoming activation.
- The previous simulation horizon was fixed at 240. The controller now reads the configured limit, handles overlapping outage windows, avoids charging without power and checks that a load still fits.
- A loaded drone could discard its delivery plan and continue carrying the item. Docked drones can release it. A cold-chain stress case exposed a storm crossing after the first drop. The revised check forecasts escape before a low-energy drone commits to that leg.
- The generator runs recorded 0 controller exceptions. Waiting through an outage still consumes time. Fewer failed charge requests do not imply that all waiting disappeared.

## Targeted checks

empty, horizon rejection, last tick, impossible deadline, weight limit, paired perishables, blackout and one pad, low battery preparation, unreachable dock with finite safe hold, changing wind, announced NFZ, moving and surging storm, reveal and next tick load, expired cargo and reassignment, 36 drafts, overlapping recon and order ID, overlapping outages, 205 simultaneous orders over five ticks, planner and outer fallback. The last check deliberately injected exceptions in an external test harness and verified valid engine actions. No fault injection is present in the submitted file.

## Integrity

The controller is a single UTF-8 file. Its only imports are __future__, math, random and skyfleet.helpers. ZIP contents, class, method signatures, file equality and CRC were checked locally.

SHA-256 of the controller

`2c4b7f52b98037433633b86928c5a346b56758f4e9ddf5d470c96ee0f2ef8ae3`
