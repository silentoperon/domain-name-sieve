"""Confirm a list of candidate-free .com names at the REGISTRY, with checks.

`free_com_sieve.py` produces candidates on DNS (NXDOMAIN). That is not a
verdict: a registered domain with no nameservers also answers NXDOMAIN. Here
every candidate goes past the registry itself.

TWO SOURCES, because a registry with a silent outage answers 404 everywhere and
that reads as a clean sweep:

    rdap.verisign.com  - the registry of .com itself
    rdap.org           - the bootstrap

And CHECKS THAT HAVE TO ANSWER 200, on every round, or the script stops:
google.com and cloudflare.com. That is exactly the mistake I made with .eu -
europa.eu and google.eu both answered 404, so EURid publishes no RDAP there,
and without that check I would have written down "7 of 7 free".

A name counts as FREE only when BOTH sources answer 404. Where they differ it
is filed separately as DISAGREE, because then I do not know.

    bash: python3 confirm_com.py --file list.txt
          WIDTH=6 OUT=path.json python3 confirm_com.py ...
"""
from __future__ import annotations
import json, os, sys, threading as _th, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
# A plain, generic client name. Never anything personal in a User-Agent.
HEADERS = {"User-Agent": "domain-name-sieve/1.0"}
SOURCES = {"verisign": "https://rdap.verisign.com/com/v1/domain/{}.com",
           "rdap.org": "https://rdap.org/domain/{}.com"}
_THROTTLE = {k: _th.Semaphore(3) for k in SOURCES}
# These two have to answer 200 at both sources, on every round.
ANCHOR_TAKEN = ("google", "cloudflare")


def code(url, source, seconds=15, tries=4):
    """HTTP code, or 0 when it could not be measured. 429 and 0 are NO
    verdict."""
    for i in range(tries):
        try:
            with _THROTTLE[source]:
                r = urllib.request.Request(url, headers=HEADERS)
                with urllib.request.urlopen(r, timeout=seconds) as a:
                    return a.status
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or i + 1 == tries:
                return e.code
        except Exception:
            if i + 1 == tries:
                return 0
        time.sleep(2 * (i + 1))
    return 0


def calibrate():
    print("  CALIBRATION - these two have to answer 200 at both sources")
    ok_all = True
    for name in ANCHOR_TAKEN:
        for source, u in SOURCES.items():
            c = code(u.format(name), source)
            print(f"    {name}.com at {source:<10} {c}")
            if c != 200:
                ok_all = False
    if not ok_all:
        raise SystemExit("\n  CALIBRATION FAILED - a 404 from this registry "
                         "would mean nothing now. Stopped.")
    print("  calibration good\n")


def one(name):
    out = {"name": name}
    for source, u in SOURCES.items():
        out[source] = code(u.format(name), source)
    v, r = out["verisign"], out["rdap.org"]
    if v == 404 and r == 404:
        out["verdict"] = "FREE"
    elif v == 200 or r == 200:
        out["verdict"] = "TAKEN"
    elif 0 in (v, r) or 429 in (v, r):
        out["verdict"] = "NOT MEASURED"
    else:
        out["verdict"] = "DISAGREE"
    return out


def main():
    a = sys.argv[1:]
    if a[:1] == ["--file"]:
        names = [x.strip().lower() for x in open(a[1]) if x.strip()]
    else:
        names = [x.lower() for x in a]
    if not names:
        raise SystemExit(__doc__)
    width = max(1, min(10, int(os.environ.get("WIDTH", "6"))))
    print(f"  {len(names)} candidates, width {width}\n")
    calibrate()

    rows = []
    with ThreadPoolExecutor(max_workers=width) as ex:
        for i, r in enumerate(ex.map(one, names), 1):
            rows.append(r)
            if i % 50 == 0:
                print(f"    {i}/{len(names)}")

    for k in ("FREE", "TAKEN", "DISAGREE", "NOT MEASURED"):
        g = [r for r in rows if r["verdict"] == k]
        print(f"\n  {k}: {len(g)}")
        if k in ("DISAGREE", "NOT MEASURED") and g:
            for r in g[:30]:
                print(f"    {r['name']:<16} verisign {r['verisign']}  "
                      f"rdap.org {r['rdap.org']}")
        elif k == "FREE":
            for i in range(0, min(len(g), 400), 8):
                print("    " + "  ".join(f"{r['name']:<14}"
                                         for r in g[i:i + 8]))

    p = os.environ.get("OUT") or os.path.join(
        HERE, "results", "com-confirmed.json")
    # OUT=file.json IS THE DOCUMENTED FORM, and os.path.dirname of a bare
    # filename is the empty string, which makedirs rejects with
    # FileNotFoundError. That crashed AFTER the whole measurement had run, so
    # the work was done and the output lost. Only make a directory when the
    # path names one.
    d = os.path.dirname(p)
    if d:
        os.makedirs(d, exist_ok=True)
    # MERGE ON NAME, DO NOT OVERWRITE. On 4 December I ran this script four
    # times on separate short lists, and each run threw the previous one away:
    # after the fourth round 28 of the 110 measured names were in the file. The
    # measurement was fine, the register lied. Same mistake that
    # name_surfaces.py made on 3 December, where merging is already in place.
    # A new verdict replaces an old one for THE SAME name, except when the new
    # one is NOT MEASURED and the old one held a real verdict: not knowing may
    # not erase a measurement.
    held = {}
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                h = json.load(f)
            held = {r["name"]: r for r in (h if isinstance(h, list) else [h])
                    if isinstance(r, dict) and "name" in r}
        except Exception as e:
            print(f"\n  NOTE: {p} could not be read ({e}); nothing merged")
    fresh = kept = 0
    for r in rows:
        o = held.get(r["name"])
        if (o and r["verdict"] == "NOT MEASURED"
                and o.get("verdict") != "NOT MEASURED"):
            kept += 1
            continue
        fresh += 0 if o else 1
        held[r["name"]] = r
    out = sorted(held.values(), key=lambda r: r["name"])
    json.dump(out, open(p, "w", encoding="utf-8"), indent=1,
              ensure_ascii=False)
    print(f"\n  written: {p}  ({fresh} new, {len(out)} in the register"
          + (f", {kept} time(s) a non-measurement left a verdict alone)"
             if kept else ")"))


if __name__ == "__main__":
    main()
