"""Build map/receiving.json: which portals send their data to each agency.

An agency B "receives from" A when A's public "Organizations granted access"
list (recipients.csv) names B by its exact display name. Only agencies with a
known portal can be seen as senders, so each agency also gets a
coverage-corrected estimate of its total senders:

    estimate = observed senders / coverage

where coverage is the share of distinct state/local recipient names (in that
snapshot) that belong to a known portal. The 90% range is the set of totals N
for which the observed count is not in either 5% tail of Binomial(N, coverage).
This assumes senders with portals behave like senders without them.

Usage: python3 map/build_receiving.py   (run from the repository root)
"""
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "flock-transparency-map-data" / "data"
OUT = Path(__file__).resolve().parent / "receiving.json"


def log_pmf(k, n, p):
    return (math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
            + k * math.log(p) + (n - k) * math.log(1 - p))


def cdf_le(k, n, p):
    """P(X <= k) for X ~ Binomial(n, p)."""
    if k >= n:
        return 1.0
    return min(1.0, sum(math.exp(log_pmf(i, n, p)) for i in range(k + 1)))


def interval(k, p, alpha=0.05):
    """Totals N consistent with observing k senders at detection rate p."""
    if k == 0:
        return 0, 0
    # lower: smallest N with P(X >= k) >= alpha
    lo, hi = k, k
    while 1 - cdf_le(k - 1, hi, p) < alpha:
        hi *= 2
    while lo < hi:
        mid = (lo + hi) // 2
        if 1 - cdf_le(k - 1, mid, p) >= alpha:
            hi = mid
        else:
            lo = mid + 1
    low = lo
    # upper: largest N with P(X <= k) >= alpha
    lo, hi = k, max(k * 2, int(k / p) + 1)
    while cdf_le(k, hi, p) >= alpha:
        hi *= 2
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if cdf_le(k, mid, p) >= alpha:
            lo = mid
        else:
            hi = mid - 1
    return low, lo


def main():
    agencies = list(csv.DictReader(open(DATA / "agencies.csv", newline="")))
    snapshots = sorted({a["snapshot"] for a in agencies})
    ids = sorted({a["agency_id"] for a in agencies})
    index = {aid: i for i, aid in enumerate(ids)}

    name_to_id = {s: {} for s in snapshots}
    for a in agencies:
        name_to_id[a["snapshot"]].setdefault(a["name"], a["agency_id"])

    senders = {s: defaultdict(set) for s in snapshots}
    names = {s: set() for s in snapshots}
    with open(DATA / "recipients.csv", newline="") as f:
        for r in csv.DictReader(f):
            snap = r["snapshot"]
            if r["type"] == "state_local":
                names[snap].add(r["recipient_raw"])
            target = name_to_id[snap].get(r["recipient_raw"])
            if target and target != r["agency_id"]:
                senders[snap][target].add(r["agency_id"])

    out = {"ids": ids, "method": __doc__.strip().split("\n\n")[1].replace("\n", " "), "snapshots": {}}
    for snap in snapshots:
        cov = sum(1 for n in names[snap] if n in name_to_id[snap]) / max(1, len(names[snap]))
        rows = {}
        for target, src in senders[snap].items():
            k = len(src)
            lo, hi = interval(k, cov)
            rows[target] = {"s": sorted(index[a] for a in src), "est": round(k / cov), "lo": lo, "hi": hi}
        out["snapshots"][snap] = {"coverage": round(cov, 4), "names": len(names[snap]), "agencies": rows}
        print(f"{snap}: coverage {cov:.1%} of {len(names[snap])} names; {len(rows)} agencies with known senders")

    OUT.write_text(json.dumps(out, separators=(",", ":")))
    print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
