"""Decode the Storm controller: rolling-horizon fleet planner.

Every tick the controller
  1. syncs each drone's plan (hub visits, deliveries, recon sweeps) with the world,
  2. improves all plans together with a large-neighbourhood search (LNS), and
  3. turns the first step of every plan into one safe action.

Plans are scored in estimated final-score points, so value, lateness, freshness,
early bonus, battery, charging time and drone time all share one currency.
Search effort is counted in simulated legs (not wall time), so runs are deterministic.
"""

from __future__ import annotations

import math
import random

from skyfleet.helpers import DRONE_SPECS, segment_intersects_circle

# ---- tunables ---------------------------------------------------------------
TOTAL_WEIGHTED = 48000.0   # typical sum(reward * priority) on a map
MU_LO = 0.03               # points one drone-tick is worth when that class is idle a lot
MU_HI = 0.15               # ... and when every drone of the class is busy
DETOUR = 1.25              # detours are arcs, not two straight lines
KE = 0.015                 # points one battery unit is worth
KW = 2.4e-4                # points per unit of useful work
RET = 0.6                  # share of the return leg charged as drone time
M0 = 2.5                   # battery reserve (flat)
MF = 0.045                # battery reserve (share of planned drain)
RECON_VALUE = 2.0          # points per hidden order revealed
LEGS_PER_TICK = 5000       # search budget
MAX_HUB_STOPS = 3
RISK = (0.70, 0.90)        # confidence when 0 / 1 ticks before the deadline
IDLE_PULL = 1.0
DISC = 0.010               # value lost per tick of delay (new orders keep arriving)
LATE = 225.0               # points factor for a late (grace-window) delivery
FLEET = (0.15, 0.50)        # budget share for HEAVY, RUNNER (rest SCOUT)

PW = {"STANDARD": 1.0, "URGENT": 2.0, "CRITICAL": 4.0}
HUB_R = 24.5
DROP_R = 19.5
BAD = -1e9


class SearchBudget(Exception):
    """Deterministic upper bound on work in a single decision."""


class SkyFleetController:
    def select_fleet(self, config: dict) -> list[dict] | None:
        budget = int(config["fleet_budget"])
        cap = int(config["max_fleet_size"])
        cost = {k: int(v["cost"]) for k, v in config["drone_specs"].items()}
        nh = int(round(FLEET[0] * budget / cost["HEAVY"]))
        nr = int(round(FLEET[1] * budget / cost["RUNNER"]))
        best = None
        for r in range(max(0, nr - 1), nr + 2):
            left = budget - nh * cost["HEAVY"] - r * cost["RUNNER"]
            if left < 0:
                continue
            s = min(cap - nh - r, left // cost["SCOUT"])
            if s < 0 or nh + r + s < 1:
                continue
            waste = left - s * cost["SCOUT"]
            key = (waste + 12 * abs(r - nr), r)
            if best is None or key < best[0]:
                best = (key, r, s)
        if best is None:  # budget larger or smaller than the usual mix can use
            for h in range(cap + 1):
                for r in range(cap + 1 - h):
                    left = budget - h * cost["HEAVY"] - r * cost["RUNNER"]
                    if left < 0:
                        continue
                    s = min(cap - h - r, left // cost["SCOUT"])
                    if h + r + s < 1:
                        continue
                    key = (-(h + r + s), abs(h - 3) + abs(r - 7), h)
                    if best is None or key < best[0]:
                        best = (key, r, s, h)
            if best is None:
                return None
            nh = best[3]
        classes = ["HEAVY"] * nh + ["RUNNER"] * best[1] + ["SCOUT"] * best[2]
        hubs = config["hubs"]
        return [
            {"drone_class": c, "home_hub": hubs[i % len(hubs)]["id"]}
            for i, c in enumerate(classes)
        ]

    def __init__(self, config: dict) -> None:
        self.end = int(config["max_ticks"])
        self.rng = random.Random(20261228)
        self.hubs = [(float(h["x"]), float(h["y"])) for h in config["hubs"]]
        self.hub_ids = [h["id"] for h in config["hubs"]]
        self.hub_ix = {h: i for i, h in enumerate(self.hub_ids)}
        self.pads = [int(h["charge_pads"]) for h in config["hubs"]]
        self.zones = {("zone", z["id"]): z for z in config.get("initial_recon_zones", [])}
        self.plans: dict = {}
        self.orders: dict = {}
        self.seen_at = [1.0] * len(self.hubs)
        self.seen_ids: dict = {}
        self.legs = 0
        self.busy = {"SCOUT": 0.7, "RUNNER": 0.9, "HEAVY": 0.9}   # share of drones with work (smoothed)
        self.cls: dict = {}
        self.ways: dict = {}
        self.surge: dict = {}
        self.committed = set()
        self.returning = {}
        self.reserve_at = {}
        self.errors: list = []      # (tick, error text) kept for local debugging

    # ---- world model --------------------------------------------------------
    def _sync(self, state: dict) -> None:
        now = self.now = int(state["tick"])
        horizon = 100
        sched = [(now, state["wind"]["vx"], state["wind"]["vy"])]
        sched += [(int(w["tick"]), w["vx"], w["vy"]) for w in state["wind_forecast"]]
        self.wind = []
        self.wchg = []
        k = 0
        for i in range(horizon + 1):
            while k + 1 < len(sched) and sched[k + 1][0] <= now + i:
                k += 1
            nxt = sched[k + 1][0] - now if k + 1 < len(sched) else 999
            self.wind.append((0.35 * sched[k][1], 0.35 * sched[k][2]))
            self.wchg.append(nxt - i)
        # storm tracks (same update rule as the engine)
        self.storms = []
        for s in state["storms"]:
            x, y, vx, vy, r = s["x"], s["y"], s["vx"], s["vy"], s["radius"]
            big = max(r, s["target_radius"])
            low = s["base_radius"]
            status = s["surge_status"]
            old = self.surge.get(s["id"])
            if status == "CALM":
                start = None
            elif old is not None and old[0] is not None:
                start = old[0]
            else:  # a warning always comes 10 ticks before the surge
                start = now + 10 if status == "WARNING" else now
            falling = status == "SURGE" and old is not None and r < old[1] - 0.01
            self.surge[s["id"]] = (start, r)
            track = [(x, y, r)]
            for i in range(1, horizon + 1):
                wx, wy = self.wind[i]
                x += vx + 0.15 * wx / 0.35
                y += vy + 0.15 * wy / 0.35
                if x < 0.0:
                    x, vx = -x, abs(vx)
                elif x > 1000.0:
                    x, vx = 2000.0 - x, -abs(vx)
                if y < 0.0:
                    y, vy = -y, abs(vy)
                elif y > 1000.0:
                    y, vy = 2000.0 - y, -abs(vy)
                if start is None:
                    rad = r
                elif falling:
                    rad = max(low, r - (big - low) / 5.0 * i)
                else:  # engine rule: linear five-tick ramp after start_tick
                    rad = low + (big - low) * min(1.0, max(0.0, (now + i - start) / 5.0))
                track.append((x, y, rad))
            self.storms.append(track)
        self.nfz = [
            (z["x"], z["y"], z["radius"], int(z["start_tick"]), int(z["end_tick"]))
            for z in state["no_fly_zones"]
        ]
        self.outage = [[] for _ in self.hubs]
        for b in state["hub_blackouts"]:
            self.outage[self.hub_ix[b["hub_id"]]].append((int(b["start_tick"]), int(b["end_tick"])))

        for i, periods in enumerate(self.outage):
            merged = []
            for lo, hi in sorted(periods):
                if merged and lo <= merged[-1][1] + 1:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
                else:
                    merged.append((lo, hi))
            self.outage[i] = merged
        # orders -> compact tuples
        # 0 x,1 y,2 w,3 pts,4 deadline,5 expire,6 early,7 span,8 decay,9 first,10 work,11 hub
        total = TOTAL_WEIGHTED
        self.orders = {}
        self.free = []
        for o in state["orders"]:
            oh = self.hubs[self.hub_ix[o["origin_hub_id"]]]
            pw = PW[o["priority"]]
            val = o["base_reward"] * pw / total
            if o["id"] not in self.seen_ids:
                self.seen_ids[o["id"]] = 1
                self.seen_at[self.hub_ix[o["origin_hub_id"]]] += val * 100
            work = KW * (o["weight"] + 2.0) * math.hypot(o["x"] - oh[0], o["y"] - oh[1])
            self.orders[o["id"]] = (
                o["x"], o["y"], o["weight"], val, o["deadline_tick"], o["expire_tick"],
                60.0 if pw > 1.0 else 0.0, max(1, o["deadline_tick"] - o["spawn_tick"]),
                o["decay_rate"] if o["perishable"] else 0.0, o["first_loaded_tick"], work,
                self.hub_ix[o["hub_id"]],
            )
            if o["status"] == "AVAILABLE":
                self.free.append(o["id"])
        self.live_zones = {("zone", z["id"]): z for z in state["recon_zones"]}
        self.zones.update(self.live_zones)

        tot = sum(self.seen_at)
        # drones
        self.dr = {}
        self.ids = []
        for d in state["drones"]:
            if d["crashed"]:
                self.plans.pop(d["id"], None)
                continue
            spec = DRONE_SPECS[d["drone_class"]]
            dock = -1
            for i, h in enumerate(self.hubs):
                if math.hypot(d["x"] - h[0], d["y"] - h[1]) <= 24.99:
                    dock = i
            self.ids.append(d["id"])
            # 0 x,1 y,2 bat,3 W,4 dock,5 speed,6 base,7 cap,8 maxbat,9 sensor,10 cargo
            self.dr[d["id"]] = (
                d["x"], d["y"], d["battery"], d["payload_weight"], dock, spec["max_speed"],
                spec["base_drain"], spec["max_payload"], spec["max_battery"],
                spec["sensor_radius"], d["cargo"], MU_LO + (MU_HI - MU_LO) * self.busy[d["drone_class"]] ** 2,
            )
            self.cls[d["id"]] = d["drone_class"]
        free = self.is_free = {o: 1 for o in self.free}
        for did in self.ids:
            d = self.dr[did]
            cargo = d[10]
            out = []
            for st in self.plans.get(did, ()):
                if st[0] == 0:
                    keep = tuple(o for o in st[2] if o in free)
                    if out and out[-1][0] == 0 and out[-1][1] == st[1]:
                        out[-1] = (0, st[1], out[-1][2] + keep)
                    else:
                        out.append((0, st[1], keep))
                elif st[0] == 1:
                    if st[1] in self.orders and (st[1] in cargo or st[1] in free):
                        out.append(st)
                elif self._zone_open(st[1]):
                    out.append(st)
            while out and out[0][0] == 0 and not out[0][2] and d[4] == out[0][1]:
                out.pop(0)
            while out and out[-1][0] == 0 and not out[-1][2]:
                out.pop()
            self.plans[did] = tuple(out)
        self.memo = {}
        self.travel = {}
        self.score = {did: self._eval(self.dr[did], self.plans[did])[0] for did in self.ids}

    def _zone_open(self, zid) -> bool:
        z = self.zones[zid]
        if self.now < z["active_tick"]:
            return True
        return zid in self.live_zones

    # ---- leg model ----------------------------------------------------------
    def _leg(self, d, px, py, cx, cy, r, t, w):
        """Return (ticks, battery, x, y, penalty) for flying from p into circle (c, r)."""
        self.legs += 1
        if self.legs > 18000:
            raise SearchBudget
        # Repeated insertions share legs. Count cache hits in the search budget.
        key = (d[5], px, py, cx, cy, r, t, w)
        hit = self.travel.get(key)
        if hit is not None:
            return hit
        answer = self._estimate(d, px, py, cx, cy, r, t, w)
        if len(self.travel) < 12000:
            self.travel[key] = answer
        return answer

    def _estimate(self, d, px, py, cx, cy, r, t, w):
        dx = cx - px
        dy = cy - py
        dist = math.sqrt(dx * dx + dy * dy)
        rem = dist - r
        if rem <= 0.0:
            return 0, 0.0, px, py, 0.0
        i = t - self.now
        if i > 100:
            i = 100
        s = d[5]
        ux = dx / dist
        uy = dy / dist
        wx, wy = self.wind[i]
        perp = wx * uy - wy * ux
        g = max(1.0, math.sqrt(max(0., s * s - perp * perp)) + wx * ux + wy * uy)
        n = int(rem / g) + 1
        chg = self.wchg[i]
        if n > chg and i + chg <= 100:
            wx, wy = self.wind[i + chg]
            perp = wx * uy - wy * ux
            g2 = max(1.0, math.sqrt(max(0., s * s - perp * perp)) + wx * ux + wy * uy)
            n = chg + int((rem - g * chg) / g2) + 1
            g = (g * chg + g2 * (n - chg)) / n
        go = n * g
        rate = d[6] + 0.12 * w + 0.035 * g
        e = n * rate
        pen = 0.0
        for tr in self.storms:
            j = i + (n >> 1)
            sx, sy, sr = tr[j if j < 100 else 100]
            q = (sx - px) * ux + (sy - py) * uy
            q = 0.0 if q < 0.0 else dist if q > dist else q
            j = i + int(q / g)
            sx, sy, sr = tr[j if j < 100 else 100]
            mx = px + ux * q - sx
            my = py + uy * q - sy
            m = math.sqrt(mx * mx + my * my)
            if m < sr:
                half = math.sqrt(sr * sr - m * m)
                if q <= 0.0 or q >= dist or (cx - sx) ** 2 + (cy - sy) ** 2 < sr * sr or (px - sx) ** 2 + (py - sy) ** 2 < sr * sr:
                    inside = min(half + 10.0, dist) / g + 1.0
                    n += int(inside * 0.8 + 0.5)
                    e += inside * rate * 3.0
                else:
                    ex = self._detour(q, dist - q, sr + 8.0 - m)
                    n += int(ex / g + 0.7)
                    e += ex / g * rate
        for zx, zy, zr, a, b in self.nfz:
            if t + n < a or t > b:
                continue
            q = (zx - px) * ux + (zy - py) * uy
            q = 0.0 if q < 0.0 else dist if q > dist else q
            tq = t + q / g
            mx = px + ux * q - zx
            my = py + uy * q - zy
            m = math.sqrt(mx * mx + my * my)
            if m < zr:
                reach = math.sqrt(zr * zr - m * m) / g + 1.0
                if tq + reach < a or tq - reach > b:
                    continue
                dz = math.sqrt((cx - zx) ** 2 + (cy - zy) ** 2)
                if dz + r - 1.0 < zr:
                    deep = (zr - dz) / g + 1.0
                    if t + n + deep + 1.0 >= a and t + n - deep <= b:
                        over = min(b, t + n + deep) - max(a, t + n - deep) + 1.0
                        pen += 6.5 * max(1.0, over)
                        e += 12.0
                elif (px - zx) ** 2 + (py - zy) ** 2 < zr * zr and a <= t <= b:
                    pen += 6.5
                    e += 9.0
                    n += 1
                elif q > 0.0:
                    ex = self._detour(q, max(5.0, dist - q), zr + 6.0 - m)
                    n += int(ex / g + 0.7)
                    e += ex / g * rate
        if go >= dist:
            return n, e, cx, cy, pen
        return n, e, px + ux * go, py + uy * go, pen

    @staticmethod
    def _detour(a, b, h):
        a = max(a, 1.0)
        b = max(b, 1.0)
        return DETOUR * (math.sqrt(a * a + h * h) - a + math.sqrt(b * b + h * h) - b)

    # ---- plan evaluation ----------------------------------------------------
    def _eval(self, d, stops):
        """Return (points, first_charge_ticks, battery_deficit)."""
        now = self.now
        orders = self.orders
        px, py, bat, w, hub = d[0], d[1], d[2], d[3], d[4]
        cap = d[7] + 1e-6
        maxb = d[8]
        t = now
        t0 = now
        en = 0.0
        val = 0.0
        etot = 0.0
        short = 0.0
        k0 = 0
        first = True
        pend = []
        loadt = {}
        cur = ()
        for st in stops:
            kind = st[0]
            if kind == 1:
                o = orders[st[1]]
                n, e, px, py, pen = self._leg(d, px, py, o[0], o[1], DROP_R, t, w)
                t += n
                en += e + 0.3
                val -= pen
                pend.append((o, t, st[1]))
                w -= o[2]
                t += 1
            elif kind == 2:
                z = self.zones[st[1]]
                n, e, px, py, pen = self._leg(d, px, py, z["x"], z["y"], d[9] - 3.0, t, w)
                t += n
                en += e
                val -= pen
                pend.append((None, t, st[1]))
            else:
                hx, hy = self.hubs[st[1]]
                n, e, px, py, pen = self._leg(d, px, py, hx, hy, HUB_R, t, w)
                t += n
                en += e
                val -= pen
                shift = 0
                if en > 0.0:
                    need = en * (1.0 + MF) + M0
                    if bat < need:
                        if hub >= 0:
                            if need > maxb:
                                short += need - maxb
                                need = maxb
                            shift = max(0, math.ceil((need - bat) / 9.0 - 1e-9))
                            bat = min(maxb, bat + 9.0 * shift)
                            for a, b in self.outage[hub]:
                                if t0 + shift > a and t0 <= b:
                                    shift += b + 1 - max(a, t0)
                        else:
                            short += need - bat
                    bat -= en
                    etot += en
                if first:
                    k0 = shift
                    first = False
                if pend:
                    val += self._value(pend, shift, loadt, cur)
                    pend = []
                t += shift
                hub = st[1]
                t0 = t
                en = 0.0
                cur = st[2]
                if cur:
                    for oid in cur:
                        w += orders[oid][2]
                        loadt[oid] = t
                    if w > cap:
                        return BAD, 0, 0.0
                    t += 1
        # closing leg to the nearest useful hub
        if stops or hub < 0:
            bx = None
            for i, h in enumerate(self.hubs):
                q = math.hypot(h[0] - px, h[1] - py)
                for a, b in self.outage[i]:
                    if a <= t + q / d[5] <= b:
                        q += 60.0
                if bx is None or q < bx[0]:
                    bx = (q, h)
            tb = t
            n, e, px, py, pen = self._leg(d, px, py, bx[1][0], bx[1][1], HUB_R, t, w)
            val -= pen * 0.5
            if n > 0 and t + n > self.end:
                e *= max(0.0, (self.end - t) / n)
                n = max(0, self.end - t)
            en += e
            t = tb + RET * n
        shift = 0
        if en > 0.0:
            need = en * (1.0 + MF) + M0
            if bat < need:
                if hub >= 0:
                    if need > maxb:
                        short += need - maxb
                        need = maxb
                    shift = max(0, math.ceil((need - bat) / 9.0 - 1e-9))
                    for a, b in self.outage[hub]:
                        if t0 + shift > a and t0 <= b:
                            shift += b + 1 - max(a, t0)
                else:
                    short += need - bat
            etot += en
        if first:
            k0 = shift
        if pend:
            val += self._value(pend, shift, loadt, cur)
        t += shift
        val -= d[11] * (t - now) + KE * etot
        if short > 0.0:
            val -= 20.0 + 2.0 * short
        return val, k0, short

    def _value(self, pend, shift, loadt, cur):
        v = 0.0
        for o, t, oid in pend:
            t += shift
            if o is None:
                z = self.zones[oid]
                if t < z["active_tick"]:
                    v -= 3.0
                elif t <= z["expire_tick"] and t < self.end - 15:
                    v += RECON_VALUE * z["hidden_order_count"] * (1.0 - 0.6 * t / self.end)
                continue
            if t > o[5] or t >= self.end:
                continue
            f = 1.0
            if o[8] > 0.0:
                a = o[9]
                if a is None:
                    a = loadt.get(oid, t)
                    if oid in cur:
                        a += shift
                f = 1.0 - o[8] * (t - a)
                if f < 0.35:
                    f = 0.35
            slack = o[4] - t
            if slack >= 0:
                p = 700.0 + o[6] * slack / o[7]
                if slack < 2:
                    c = RISK[slack]
                    p = p * c + LATE * (1.0 - c)
            else:
                p = LATE
            v += (o[3] * f * p + o[10]) * (1.0 - DISC * (t - self.now))
        return v

    # ---- search -------------------------------------------------------------
    def _best_insert(self, did, oid):
        """Best way to add one job to one drone's plan (memoised)."""
        plan = self.plans[did]
        d = self.dr[did]
        base = self.score[did]
        best = (0.0, None)
        cands = []
        n = len(plan)
        if oid in self.zones:
            st = (2, oid)
            for j in range(n + 1):
                cands.append(plan[:j] + (st,) + plan[j:])
        else:
            o = self.orders[oid]
            st = (1, oid)
            if oid in d[10]:
                for j in range(n + 1):
                    cands.append(plan[:j] + (st,) + plan[j:])
            elif oid in self.is_free and o[2] <= d[7]:
                h = o[11]
                hx, hy = self.hubs[h]
                lead = max(0.0, math.hypot(hx - d[0], hy - d[1]) - 25.0) + max(0.0, math.hypot(hx - o[0], hy - o[1]) - 45.0)
                if self.now + lead / (d[5] + 7.0) <= o[5]:
                    nh = 0
                    for i, s in enumerate(plan):
                        if s[0] == 0:
                            nh += 1
                            if s[1] == h:
                                merged = plan[:i] + ((0, h, s[2] + (oid,)),)
                                for j in range(i + 1, min(n, i + 6) + 1):
                                    cands.append(merged + plan[i + 1:j] + (st,) + plan[j:])
                    if nh < MAX_HUB_STOPS:
                        stop = (0, h, (oid,))
                        for i in range(n + 1):
                            if (i < n and plan[i][0] == 0 and plan[i][1] == h) or (i > 0 and plan[i - 1][0] == 0 and plan[i - 1][1] == h):
                                continue
                            head = plan[:i] + (stop,)
                            for j in range(i, min(n, i + 3) + 1):
                                cands.append(head + plan[i:j] + (st,) + plan[j:])
        for c in cands:
            v = self._eval(d, c)[0]
            if v - base > best[0]:
                best = (v - base, c)
        return best

    def _insert_all(self, jobs):
        """Greedy: each job in turn goes to the drone that gains the most."""
        # One cache per drone and plan. Only update the winning row.
        left = []
        if not jobs:
            return left
        memo = self.memo
        plans = self.plans
        rows = {did: memo.setdefault((did, plans[did]), {}) for did in self.ids}
        for offset, oid in enumerate(jobs):
            if self.legs > 12500:
                left.extend(jobs[offset:])
                break
            gain = 1e-6
            winner = None
            for did in self.eligible[oid]:
                row = rows[did]
                hit = row.get(oid)
                if hit is None:
                    hit = row[oid] = self._best_insert(did, oid)
                if hit[0] > gain:
                    gain, route = hit
                    winner = did
            if winner is None:
                left.append(oid)
            else:
                plans[winner] = route
                self.score[winner] += gain
                rows[winner] = memo.setdefault((winner, route), {})
        return left

    def _strip(self, did, drop):
        out = []
        for st in self.plans[did]:
            if st[0] == 0:
                ld = tuple(o for o in st[2] if o not in drop)
                if ld or not st[2]:
                    out.append((0, st[1], ld))
            elif st[1] not in drop:
                out.append(st)
        while out and out[-1][0] == 0 and not out[-1][2]:
            out.pop()
        self.plans[did] = tuple(out)
        self.score[did] = self._eval(self.dr[did], self.plans[did])[0]

    def _rescue(self):
        """Repair plans whose battery does not reach the next hub."""
        for did in self.ids:
            d = self.dr[did]
            v, _, short = self._eval(d, self.plans[did])
            dark = d[4] >= 0 and any(a <= self.now + 4 and b > self.now + 6 for a, b in self.outage[d[4]])
            if short <= 0.0 and not dark:
                continue
            plan = self.plans[did]
            best = (v, plan)
            opts = [()]
            for i in range(min(len(plan), 4) + 1):
                for h in range(len(self.hubs)):
                    opts.append(plan[:i] + ((0, h, ()),) + plan[i:])
            for c in opts:
                nv = self._eval(d, c)[0]
                if nv > best[0]:
                    best = (nv, c)
            self.score[did], self.plans[did] = best

    def _jobs_in(self, did):
        return [st[1] for st in self.plans[did] if st[0] != 0]

    def _search(self):
        rng = self.rng
        self._rescue()
        self.eligible = {z: self.ids for z in self.zones}
        for oid, o in self.orders.items():
            if oid in self.is_free:
                self.eligible[oid] = [i for i in self.ids if self.dr[i][7] >= o[2]]
            else:
                self.eligible[oid] = [i for i in self.ids if oid in self.dr[i][10]]
        assigned = {}
        for did in self.ids:
            for j in self._jobs_in(did):
                assigned[j] = 1
        pool = [o for o in self.orders if o not in assigned]
        for z in self.zones:
            if z not in assigned and self._zone_open(z) and self.now >= self.zones[z]["active_tick"] - 12:
                pool.append(z)
        worth = {o: v[3] * 1000.0 for o, v in self.orders.items()}
        worth.update({z: 20.0 for z in self.zones})
        pool.sort(key=lambda o: (-worth[o], str(o)))
        # Scale search effort with the number of outstanding options.
        stop = self.legs + (6000 if len(pool) >= 12 else LEGS_PER_TICK)
        pool = self._insert_all(pool)
        self.checkpoint = (dict(self.plans), dict(self.score))
        if not self.ids:
            return
        guard = 0
        while self.legs < stop and guard < 150:
            guard += 1
            snap = (dict(self.plans), dict(self.score), pool)
            before = sum(self.score.values())
            mode = rng.random()
            busy = [x for x in self.ids if self.plans[x]]
            if not busy:
                break
            victims = {}
            a = busy[int(rng.random() * len(busy))]
            if mode < 0.35:
                victims[a] = self._jobs_in(a)
            elif mode < 0.6 and len(busy) > 1:
                ha = [st[1] for st in self.plans[a] if st[0] == 0]
                same = [x for x in busy if x != a and any(st[0] == 0 and st[1] in ha for st in self.plans[x])]
                b = same[int(rng.random() * len(same))] if same else busy[int(rng.random() * len(busy))]
                victims[a] = self._jobs_in(a)
                victims[b] = self._jobs_in(b)
            else:
                for _ in range(1 + int(rng.random() * 3)):
                    x = busy[int(rng.random() * len(busy))]
                    js = self._jobs_in(x)
                    victims.setdefault(x, []).append(js[int(rng.random() * len(js))] if js else "")
            out = []
            for did, js in victims.items():
                js = list(dict.fromkeys(j for j in js if j))
                self._strip(did, js)
                out += js
            jobs = [(-worth[j] * (0.4 + rng.random()), j) for j in out + pool]
            jobs.sort(key=lambda item: item[0])
            pool = self._insert_all([j for _, j in jobs])
            if sum(self.score.values()) <= before + 1e-7:
                self.plans, self.score, pool = snap

    # ---- navigation ---------------------------------------------------------
    def _aim(self, p, q, s, wx, wy):
        """Displacement command whose wind-shifted result heads straight to q."""
        ax = q[0] - p[0] - wx
        ay = q[1] - p[1] - wy
        if ax * ax + ay * ay <= s * s:
            return ax, ay
        dx = q[0] - p[0]
        dy = q[1] - p[1]
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return 0.0, 0.0
        ux = dx / dist
        uy = dy / dist
        perp = wx * uy - wy * ux
        if abs(perp) >= s:
            return ux * s, uy * s
        g = max(1.0, math.sqrt(max(0., s * s - perp * perp)) + wx * ux + wy * uy)
        return ux * g - wx, uy * g - wy

    def _fly(self, d, way, goal, r, limit=45, estimate=False, offset=0):
        """Simulate flying through way-points; return cost and first command."""
        x, y = d[0], d[1]
        cost = 0.0
        cmd = None
        k = 0
        hit = []
        used = 0.0
        for i in range(offset, limit + offset):
            if (x - goal[0]) ** 2 + (y - goal[1]) ** 2 <= r * r and k >= len(way) - 1:
                break
            s = d[5]
            wx, wy = self.wind[i]
            for tr in self.storms:
                a = tr[i]
                if (x - a[0]) ** 2 + (y - a[1]) ** 2 <= a[2] * a[2]:
                    s *= 0.55
                    break
            for z in self.nfz:
                if z[3] <= self.now + i <= z[4] and (x - z[0]) ** 2 + (y - z[1]) ** 2 <= z[2] * z[2]:
                    s *= 0.5
                    break
            while k < len(way) - 1 and math.hypot(way[k][0] - x, way[k][1] - y) < 0.6 * s:
                k += 1
            ax, ay = self._aim((x, y), way[k], s, wx, wy)
            tx = min(1000.0, max(0.0, x + ax))
            ty = min(1000.0, max(0.0, y + ay))
            if cmd is None:
                cmd = (tx, ty)
            nx = min(1000.0, max(0.0, tx + wx))
            ny = min(1000.0, max(0.0, ty + wy))
            e = d[6] + 0.12 * d[3] + 0.035 * math.hypot(nx - x, ny - y)
            for a in self.storms:
                a = a[i]
                if segment_intersects_circle(x, y, nx, ny, a[0], a[1], a[2] + 0.05):
                    e *= 2.4
                    hit.append(a)
                    break
            for z in self.nfz:
                if z[3] <= self.now + i <= z[4] and segment_intersects_circle(x, y, nx, ny, z[0], z[1], z[2] + 0.05):
                    e += 6.0
                    cost += 7.0
                    hit.append(z)
                    break
            used += e
            cost += 0.45 + 0.05 * e
            x, y = nx, ny
        else:
            cost += 0.02 * math.hypot(goal[0] - x, goal[1] - y) + 5.0
        if estimate:
            reached = math.hypot(goal[0] - x, goal[1] - y) <= r
            return (used if reached and not any(len(z) == 5 for z in hit) else 1e6), cmd
        if used > d[2] - 1.0:
            cost += 20.0 + used - d[2]
        return cost, cmd, hit

    def _navigate(self, did, goal, r, after):
        """Pick a landing point inside the goal circle, then dodge hazards."""
        d = self.dr[did]
        x, y = d[0], d[1]
        near = (x - goal[0], y - goal[1])
        nn = math.hypot(near[0], near[1]) or 1.0
        spots = [goal, (goal[0] + near[0] / nn * (r - 0.5), goal[1] + near[1] / nn * (r - 0.5))]
        if after is not None:
            ax, ay = after[0] - goal[0], after[1] - goal[1]
            an = math.hypot(ax, ay)
            if an > 1.0:
                spots.insert(0, (goal[0] + ax / an * (r - 0.5), goal[1] + ay / an * (r - 0.5)))
                spots.insert(1, (goal[0] + ax / an * r * 0.5, goal[1] + ay / an * r * 0.5))
        clamp = lambda q: (min(1000.0, max(0.0, q[0])), min(1000.0, max(0.0, q[1])))
        for z in self.nfz:
            zx, zy = goal[0] - z[0], goal[1] - z[1]
            zn = math.hypot(zx, zy)
            if 1.0 < zn < z[2] + r + 5.0:
                spots.append((goal[0] + zx / zn * (r - 0.5), goal[1] + zy / zn * (r - 0.5)))
        spots = [clamp(q) for q in spots]
        best = None
        for i, sp in enumerate(spots):
            c, cmd, hit = self._fly(d, [sp], goal, r)
            c += 0.001 * i
            if cmd is not None and (best is None or c < best[0] - 1e-9):
                best = (c, cmd, hit, [sp])
        if best is None:
            return goal
        old = self.ways.get(did)
        if old is not None and old[0] == goal and best[2]:
            way = old[1]
            for cut in range(len(way) - 1):
                c, cmd, hit = self._fly(d, way[cut:], goal, r)
                if cmd is not None and c - 0.8 < best[0]:
                    best = (c - 0.8, cmd, hit, way[cut:])
        # hazards on the way: add up to three detour way-points, one at a time
        for _ in range(3):
            cost, _, hits, way = best
            if not hits:
                break
            tried = {}
            for c in hits:
                key = (round(c[0] / 40.0), round(c[1] / 40.0))
                if key in tried or len(tried) > 1:
                    continue
                tried[key] = 1
                for pos in range(len(way)):
                    src = (x, y) if pos == 0 else way[pos - 1]
                    dx, dy = way[pos][0] - src[0], way[pos][1] - src[1]
                    nn = math.hypot(dx, dy) or 1.0
                    for side in (-1.0, 1.0):
                        for pad in (5.0, 20.0, 45.0):
                            for sh in (0.0, -0.6, 0.6):
                                q = (
                                    c[0] + (-dy / nn * side + sh * dx / nn) * (c[2] + pad),
                                    c[1] + (dx / nn * side + sh * dy / nn) * (c[2] + pad),
                                )
                                if not (0.0 <= q[0] <= 1000.0 and 0.0 <= q[1] <= 1000.0):
                                    continue
                                new = way[:pos] + [q] + way[pos:]
                                cst, cmd, hit = self._fly(d, new, goal, r)
                                if cmd is not None and cst < best[0] - 1e-9:
                                    best = (cst, cmd, hit, new)
            if best[0] >= cost - 1e-9:
                break
        self.ways[did] = (goal, best[3])
        return best[1]

    # ---- actions ------------------------------------------------------------
    def _spot(self, st):
        if st[0] == 0:
            return self.hubs[st[1]]
        if st[0] == 1:
            return self.orders[st[1]][:2]
        z = self.zones[st[1]]
        return (z["x"], z["y"])

    def _act(self, did, need_pad):
        d = self.dr[did]
        plan = self.plans[did]
        now = self.now
        dock = d[4]
        while plan and plan[0][0] == 0 and plan[0][1] == dock:
            loads = plan[0][2]
            rest = plan[1:]
            w = sum(self.orders[o][2] for o in loads)
            k = self._eval((d[0], d[1], d[2], d[3] + w) + d[4:], rest)[1] if rest else 0
            if k > 0 and d[2] < d[8] - 0.01:
                need_pad[dock] += 1
                return {"type": "CHARGE", "drone_id": did, "hub_id": self.hub_ids[dock], "debug_label": "charge_%d" % k}
            if loads:
                return {"type": "LOAD", "drone_id": did, "hub_id": self.hub_ids[dock], "order_ids": list(loads), "debug_label": "load_x%d" % len(loads)}
            plan = rest
        if not plan:
            return None
        if dock >= 0:
            k = self._eval(d, plan)[1]
            if k > 0 and d[2] < d[8] - 0.01:
                need_pad[dock] += 1
                return {"type": "CHARGE", "drone_id": did, "hub_id": self.hub_ids[dock], "debug_label": "charge_%d" % k}
        st = plan[0]
        goal = self._spot(st)
        after = self._spot(plan[1]) if len(plan) > 1 else min(self.hubs, key=lambda h: math.hypot(h[0] - goal[0], h[1] - goal[1]))
        if st[0] == 1:
            if math.hypot(d[0] - goal[0], d[1] - goal[1]) <= 19.99:
                return {"type": "DELIVER", "drone_id": did, "order_id": st[1], "debug_label": "drop_" + st[1]}
            r, tag = DROP_R, "to_" + st[1]
        elif st[0] == 2:
            r, tag = d[9] - 2.0, "recon_" + st[1][1]
            if math.hypot(d[0] - goal[0], d[1] - goal[1]) <= r:
                return {"type": "IDLE", "drone_id": did, "debug_label": tag}
        else:
            r, tag = HUB_R, "hub_" + self.hub_ids[st[1]]
        x, y = self._navigate(did, goal, r, after)
        return {"type": "MOVE", "drone_id": did, "x": x, "y": y, "debug_label": tag}

    def _idle(self, did, need_pad, headed):
        """No profitable job: wait at a useful hub and top up if a pad is spare."""
        d = self.dr[did]
        now = self.now
        dock = d[4]
        tot = sum(self.seen_at)
        best = None
        for i, h in enumerate(self.hubs):
            dist = max(0.0, math.hypot(h[0] - d[0], h[1] - d[1]) - HUB_R)
            n, e, _, _, pen = self._leg(d, d[0], d[1], h[0], h[1], HUB_R, now, d[3])
            if e * (1 + MF) + M0 > d[2] and i != dock:
                pull = -1e6 + d[2] - e
            else:
                want = self.seen_at[i] / tot * len(self.ids)
                pull = IDLE_PULL * min(1.5, want - headed[i]) - 0.12 * n - pen
                for a, b in self.outage[i]:
                    if now + n <= b and now + n + 8 >= a and d[2] < 0.7 * d[8]:
                        pull -= 2.0
            if now > self.end - 15 and (i == dock or e + .1 <= d[2]):
                pull = -dist
            if best is None or pull > best[0]:
                best = (pull, i)
        i = best[1]
        headed[i] += 1
        if i != dock:
            x, y = self._navigate(did, self.hubs[i], HUB_R, None)
            return {"type": "MOVE", "drone_id": did, "x": x, "y": y, "debug_label": "stage_" + self.hub_ids[i]}
        if d[2] < d[8] - 0.01 and need_pad[dock] < self.pads[dock]:
            need_pad[dock] += 1
            return {"type": "CHARGE", "drone_id": did, "hub_id": self.hub_ids[dock], "debug_label": "top_up"}
        return {"type": "IDLE", "drone_id": did, "debug_label": "ready"}

    def decide(self, state: dict) -> list[dict]:
        try:
            return self._decide(state)
        except Exception as err:  # never forfeit a map: one safe tick, then replan
            self._note(state, err)
            self.plans = {}
            return self._fallback(state)

    def _note(self, state, err) -> None:
        if len(self.errors) < 50:
            self.errors.append((state["tick"], repr(err)[:120]))

    def _fallback(self, state: dict) -> list[dict]:
        """Planner-free tick: drop cargo in reach, else head for a reachable hub around hazards."""
        orders = {o["id"]: o for o in state["orders"]}
        storms = state["storms"]
        # treat zones that are about to start as closed already
        zones = [z for z in state["no_fly_zones"] if z["start_tick"] <= state["tick"] + 2]
        wx = 0.35 * state["wind"]["vx"]
        wy = 0.35 * state["wind"]["vy"]
        acts = []
        for d in state["drones"]:
            if d["crashed"]:
                continue
            did = d["id"]
            x, y = d["x"], d["y"]
            docked = [h for h in state["hubs"] if math.hypot(h["x"] - x, h["y"] - y) <= 24.9]
            if docked:
                acts.append({"type": "CHARGE", "drone_id": did, "hub_id": docked[0]["id"], "debug_label": "safe_charge"})
                continue
            here = any(math.hypot(z["x"] - x, z["y"] - y) <= z["radius"] for z in zones)
            drop = [c for c in d["cargo"] if c in orders and math.hypot(orders[c]["x"] - x, orders[c]["y"] - y) <= 19.9]
            if drop and not here and d["battery"] > 12.0:
                acts.append({"type": "DELIVER", "drone_id": did, "order_id": drop[0], "debug_label": "safe_drop"})
                continue
            spec = DRONE_SPECS[d["drone_class"]]
            s = spec["max_speed"]
            if any(math.hypot(q["x"] - x, q["y"] - y) <= q["radius"] for q in storms):
                s *= 0.55
            if here:
                s *= 0.5
            rate = spec["base_drain"] + 0.12 * d["payload_weight"]
            # cheapest hub: battery for the trip, plus surcharges for hazards and outages
            goal = None
            for h in state["hubs"]:
                gap = math.hypot(h["x"] - x, h["y"] - y)
                need = gap * (0.035 + rate / max(6.0, spec["max_speed"] - math.hypot(wx, wy)))
                if any(segment_intersects_circle(x, y, h["x"], h["y"], q["x"], q["y"], q["radius"]) for q in storms):
                    need += 12.0
                if any(segment_intersects_circle(x, y, h["x"], h["y"], z["x"], z["y"], z["radius"]) for z in zones):
                    need += 8.0
                key = (need + 3.0 > d["battery"], need + (10.0 if h["power_status"] == "OUTAGE" else 0.0), h["id"])
                if goal is None or key < goal[0]:
                    goal = (key, h)
            hx, hy = goal[1]["x"], goal[1]["y"]
            base = math.atan2(hy - y - wy, hx - x - wx)
            step = min(s, math.hypot(hx - x - wx, hy - y - wy))
            best = None
            for k in range(25):
                turn = (k + 1) // 2 * (0.24 if k % 2 else -0.24)
                tx = min(1000.0, max(0.0, x + step * math.cos(base + turn)))
                ty = min(1000.0, max(0.0, y + step * math.sin(base + turn)))
                nx = min(1000.0, max(0.0, tx + wx))
                ny = min(1000.0, max(0.0, ty + wy))
                c = math.hypot(hx - nx, hy - ny) + 0.01 * k
                for z in zones:
                    if segment_intersects_circle(x, y, nx, ny, z["x"], z["y"], z["radius"] + 1.0):
                        c += 400.0
                for q in storms:
                    if segment_intersects_circle(x, y, nx, ny, q["x"], q["y"], q["radius"] + 1.0):
                        c += 60.0
                if best is None or c < best[0]:
                    best = (c, tx, ty)
            acts.append({"type": "MOVE", "drone_id": did, "x": best[1], "y": best[2], "debug_label": "safe_rtb"})
        return acts

    def _landing(self, did, index):
        """Estimate a complete descent, aiming just inside the dock boundary."""
        d = self.dr[did]
        h = self.hubs[index]
        dx, dy = d[0] - h[0], d[1] - h[1]
        gap = math.hypot(dx, dy)
        if gap <= 24.99:
            return 0., None
        edge = (h[0] + 24.4 * dx / gap, h[1] + 24.4 * dy / gap)
        best = self._fly(d, [edge], h, HUB_R, estimate=True)
        if best[0] + 2 > d[2]:
            old = self.ways.get(did)
            self._navigate(did, h, HUB_R, None)
            route = self.ways.get(did)
            if old is not None:
                self.ways[did] = old
            if route and route[0] == h:
                alt = self._fly(d, route[1], h, HUB_R, estimate=True)
                if alt[0] < best[0]:
                    best = alt
        # If the hub is behind a moving storm, a short controlled hold
        # can save more energy than crossing it immediately.
        if best[0] + .1 > d[2]:
            spent = 0.
            for delay in range(1, min(18, self.end - self.now)):
                if any(a <= self.now + delay <= b and math.hypot(d[0]-x, d[1]-y) <= r + .1
                       for x,y,r,a,b in self.nfz):
                    break
                spent += 1.44 if any(math.hypot(d[0]-tr[delay-1][0], d[1]-tr[delay-1][1])
                                     <= tr[delay-1][2] + .1 for tr in self.storms) else .6
                if spent >= d[2] - 1:
                    break
                later, _ = self._fly(d, [edge], h, HUB_R, estimate=True, offset=delay)
                if later + spent + .1 <= d[2] and later + spent < best[0]:
                    best = later + spent, None
        return best

    def _guard(self, did, act):
        """Check the actual command after planning and protect a reachable dock."""
        d = self.dr[did]
        x, y, bat, weight, dock = d[:5]
        now = self.now
        if dock >= 0:
            self.returning.pop(did, None)
            self.committed.discard(did)
        if dock >= 0 and d[10]:
            planned = {st[1] for st in self.plans[did] if st[0] == 1}
            unused = [o for o in d[10] if o not in planned and self.orders[o][5] > now]
            if unused:
                return dict(type="UNLOAD", drone_id=did, hub_id=self.hub_ids[dock],
                            order_ids=unused, debug_label="release")
        if act["type"] == "CHARGE" and dock >= 0:
            if not self.pads[dock] or any(a <= now <= b for a,b in self.outage[dock]):
                return dict(type="IDLE", drone_id=did, debug_label="outage")
        if (act["type"] == "LOAD" and bat < d[8] - 1 and self.pads[dock]
                and not any(a <= now <= b for a,b in self.outage[dock])):
            # Reserve an extra tick of charge for a low-margin storm exit.
            t, px, py = 1, x, y
            cargo = weight + sum(self.orders[j][2] for j in act["order_ids"])
            for stop in self.plans[did][1:]:
                if stop[0] != 1 or t >= 40:
                    break
                o = self.orders[stop[1]]
                n, _, px, py, _ = self._leg(d, px, py, o[0], o[1], DROP_R, now+t, cargo)
                t += n + 1
                cargo -= o[2]
                if t < min(40, self.end-now) and any(
                        math.hypot(o[0]-tr[t][0], o[1]-tr[t][1]) < tr[t][2]+25
                        for tr in self.storms) and bat < .50 * d[8] and self.reserve_at.get(did) != now-1:
                    self.reserve_at[did] = now
                    return dict(type="CHARGE", drone_id=did, hub_id=self.hub_ids[dock], debug_label="weather reserve")
        if act["type"] != "MOVE":
            if dock >= 0 or not any(start == now + 1 and math.hypot(x-zx, y-zy) < r + .1
                                    for zx,zy,r,start,end in self.nfz):
                return act
            act = dict(type="MOVE", drone_id=did, x=x-self.wind[0][0],
                       y=y-self.wind[0][1], debug_label="escape")
        wx, wy = self.wind[0]
        def blocked(tx, ty):
            speed = d[5]
            if any(math.hypot(x-tr[0][0], y-tr[0][1]) <= tr[0][2] for tr in self.storms):
                speed *= .55
            factor = min(1., speed / max(1e-8, math.hypot(tx-x, ty-y)))
            tx, ty = x + (tx-x)*factor, y + (ty-y)*factor
            nx = min(1000., max(0., tx + wx))
            ny = min(1000., max(0., ty + wy))
            for zx, zy, r, start, end in self.nfz:
                if start <= now <= end and segment_intersects_circle(x, y, nx, ny, zx, zy, r + .05):
                    return True
                if now < start <= now + 6:
                    # Preserve time to escape a circle before it closes.
                    if math.hypot(nx - zx, ny - zy) <= r + 1 - (start - now - 1) * d[5] * .45:
                        return True
            return False

        tag = act["debug_label"]
        low = bat < min(48., .55 * d[8])
        danger = blocked(act["x"], act["y"])
        if (tag.startswith("stage_") and self.end - now <= 8
                and bat > (self.end - now) * 1.44 + .2 and not danger
                and not any(a < self.end and math.hypot(x-zx, y-zy) <= r+1
                            for zx,zy,r,a,b in self.nfz)):
            return dict(type="IDLE", drone_id=did, debug_label="finish")
        # A new delivery leg may cross a moving storm after the first drop.
        # Verify an exit with the remaining payload before entering the cell.
        if dock < 0 and low and tag.startswith(("to_", "recon_")) and not danger:
            nx = min(1000., max(0., act["x"] + wx))
            ny = min(1000., max(0., act["y"] + wy))
            entering = any(segment_intersects_circle(x, y, nx, ny, *tr[0])
                           for tr in self.storms)
            if entering and did not in self.committed:
                burn = 2.4 * (d[6] + .12 * weight + .035 * math.hypot(nx-x, ny-y))
                projected = (nx, ny, bat-burn) + d[3:]
                for h in self.hubs:
                    gap = max(24.4, math.hypot(nx-h[0], ny-h[1]))
                    edge = (h[0]+24.4*(nx-h[0])/gap, h[1]+24.4*(ny-h[1])/gap)
                    need, _ = self._fly(projected, [edge], h, HUB_R, estimate=True, offset=1)
                    if need + burn + .5 <= bat:
                        break
                else:
                    if any(self._landing(did, i)[0] + .1 < bat for i in range(len(self.hubs))):
                        self.committed.add(did)
        if dock < 0 and low and (tag.startswith(("hub_", "stage_")) or danger or did in self.committed):
            dest = self.ways.get(did, (None,))[0]
            target = self.hubs.index(dest) if dest in self.hubs else -1
            old = self.returning.get(did)
            cost, cmd = self._landing(did, target) if target >= 0 else (1e6, None)
            if danger or cost + 3 > bat or old is not None or cmd is None or did in self.committed:
                options = []
                for i in range(len(self.hubs)):
                    energy, aim = (cost, cmd) if i == target else self._landing(did, i)
                    if energy < 1e6 and (not blocked(*aim) if aim else not danger):
                        options.append((energy - (1.5 if old == i and energy + .1 < bat else 0), i, aim))
                if options:
                    _, i, aim = min(options)
                    self.returning[did] = i
                    if not aim:
                        return dict(type="IDLE", drone_id=did, debug_label="storm hold")
                    return dict(type="MOVE", drone_id=did, x=aim[0], y=aim[1], debug_label="land")
        if danger:
            # Reject the segment even when the route scorer accepts a penalty.
            if dock < 0:
                for i in sorted(range(len(self.hubs)), key=lambda i: math.dist((x,y), self.hubs[i])):
                    energy, aim = self._landing(did, i)
                    if aim and energy < bat and not blocked(*aim):
                        return dict(type="MOVE", drone_id=did, x=aim[0], y=aim[1], debug_label="divert")
            if not blocked(x - wx, y - wy):
                return dict(type="IDLE", drone_id=did, debug_label="zone wait")
            for j in range(16):
                angle = j * math.pi / 8
                tx = min(1000., max(0., x + d[5] * math.cos(angle)))
                ty = min(1000., max(0., y + d[5] * math.sin(angle)))
                if not blocked(tx, ty):
                    return dict(type="MOVE", drone_id=did, x=tx, y=ty, debug_label="evacuate")
        return act

    def _decide(self, state: dict) -> list[dict]:
        self.legs = 0
        self._sync(state)
        kept = self.checkpoint = (dict(self.plans), dict(self.score))
        try:
            self._search()
        except SearchBudget:
            self.plans, self.score = self.checkpoint
        except Exception as err:  # keep last tick's plans, they are already synced
            self._note(state, err)
            self.plans, self.score = kept
        self.legs = 0
        need_pad = [0] * len(self.hubs)
        headed = [0] * len(self.hubs)
        acts = {}
        for did in self.ids:
            a = self._act(did, need_pad)
            if a is not None:
                acts[did] = a
                for st in reversed(self.plans[did]):
                    if st[0] == 0:
                        headed[st[1]] += 1
                        break
        for c in self.busy:
            mine = [x for x in self.ids if self.cls[x] == c]
            if mine:
                now = sum(1 for x in mine if x in acts) / len(mine)
                self.busy[c] += 0.05 * (now - self.busy[c])
        for did in self.ids:
            if did not in acts:
                acts[did] = self._idle(did, need_pad, headed)
        result = []
        claimed = set()
        for did in self.ids:
            act = self._guard(did, acts[did])
            d = self.dr[did]
            if act["type"] == "LOAD":
                ids = act["order_ids"]
                if (not ids or len(set(ids)) != len(ids) or
                        any(o not in self.is_free or o in claimed or self.orders[o][11] != d[4] for o in ids)
                        or d[3] + sum(self.orders[o][2] for o in ids) > d[7] + 1e-6):
                    act = dict(type="IDLE", drone_id=did, debug_label="review")
                    self.plans[did] = ()
                else:
                    claimed.update(ids)
            elif act["type"] == "DELIVER" and act["order_id"] not in d[10]:
                act = dict(type="IDLE", drone_id=did, debug_label="review")
                self.plans[did] = ()
            elif act["type"] == "MOVE":
                act["x"] = min(1000., max(0., act["x"]))
                act["y"] = min(1000., max(0., act["y"]))
            result.append(act)
        return result
