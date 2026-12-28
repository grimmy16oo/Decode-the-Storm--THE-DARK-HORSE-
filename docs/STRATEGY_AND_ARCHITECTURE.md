# Strategy and architecture

## Online decisions

1. Draft in Heavy, Runner, Scout order. Allocate approximate budget shares of 15% and 50% to Heavy and Runner, fill remaining slots with Scouts, and test nearby integer combinations. Assign home hubs round-robin. Demand is unknown at draft time.
2. Reconcile plans with current cargo, expired jobs and active recon zones. Track storm position and surge radius, wind changes and announced outage intervals. Keep zone and order identifiers in separate namespaces.
3. Rank insertions across the fleet by expected points. Include priority, deadline, first-load freshness, early bonus, original-hub useful work, battery and time. Test multi-order pickup, alternative drop sequences and recon using the drone sensor range. Reconsider subsets of jobs with a seeded large-neighbourhood search.
4. Simulate trajectories toward several positions in each destination circle. Consider waypoint detours and check the next wind-shifted segment against NFZ boundaries. On a low-margin storm approach, test escape with the cargo still aboard. Keep a recovery hub while alternatives offer little improvement.
5. Charge before loading, wait through outages, and release abandoned cargo at a dock. Transfers become available for replanning on later observations. A same-tick transfer trial on the uploaded planner produced no public handoffs, so that additional coordination was omitted. Near the horizon a drone may hover if it can cover worst-case remaining hover costs.

## Engineering trade-offs

The search reuses flight estimates and per-plan insertion results. It skips incompatible drones and uses simulated-leg counts to bound work independently of processor speed. Forecasts beyond published wind changes use the last known wind. Future delivery times, congestion and surge timing remain estimates. The fixed fleet mix can underserve unusually heavy demand. A docked drone can still wait for power. A failed mission may lose freshness or expire. The planner does not use public scenario names, map-specific branches or future order files.

For a video, explain why the team chose selective recovery margins over continuously charging every drone and why a higher mean did not prevent individual synthetic regressions. Describe only decisions and checks you actually made.
