"""The four surfaces for a name, in parallel, with the literature alongside.

FOUR PLUS ONE. The four surfaces (GitHub, PyPI, HuggingFace, .com) are five
seconds of work and say NOTHING about trademarks; that stays with TMview. The
fifth sieve was added on 1 December:

    IS THE NAME ALREADY A TERM?

One candidate came back 4 of 4 free on the surfaces and carried 20 publications
in Europe PMC. A name that is already a term of art can never become the first
hit for its own name, on a web search or in a scholarly index. That is not a
legal risk but a findability risk, and it is permanent.

Three extra columns ride along (.bio, .dev, .nl) plus the GitHub handle with a
suffix. They do NOT count towards `free`, so every verdict stored earlier stays
comparable.

    bash: python3 name_surfaces.py name1 name2 ...
          python3 name_surfaces.py --file list.txt
          WIDTH=8 RDAP=4 OUT=path.json python3 name_surfaces.py ...

The GitHub column goes through the `gh` CLI. Not logged in reads 0 and no `gh`
on the path reads -1; both land in `unknown`, and neither is a taken name.
"""
from __future__ import annotations
import json, os, sys, threading as _th, time as _t
import urllib.parse, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
# A plain, generic client name. Never anything personal in a User-Agent.
HEADERS = {"User-Agent": "domain-name-sieve/1.0"}


# rdap.org throttles. On 3 December 2026 a bulk round of 69 names at WIDTH=16
# drew a 429 for 47 of the .dev and 32 of the .bio lookups, and because a 429 is
# not a 404 the `bio_route` flag collapsed, the literature went unmeasured, and
# the ranking called those names dead. A 429 is neither TAKEN nor FREE.
# Four turned out to be too wide as well: a round of 53 names at WIDTH=8 drew a
# 429 again on 38 of the 53. Adjustable, so a bulk round can run narrow and a
# single name can run fast.
_RDAP = _th.Semaphore(max(1, min(8, int(os.environ.get("RDAP", "4")))))


def code(url, seconds=12, tries=4):
    """HTTP code, or 0 when it could not be measured. 429 and 0 are NO
    verdict."""
    throttled = "rdap.org" in url
    for i in range(tries):
        try:
            r = urllib.request.Request(url, headers=HEADERS)
            if throttled:
                with _RDAP:
                    with urllib.request.urlopen(r, timeout=seconds) as a:
                        return a.status
            with urllib.request.urlopen(r, timeout=seconds) as a:
                return a.status
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or i + 1 == tries:
                return e.code
        except Exception:
            if i + 1 == tries:
                return 0
        _t.sleep(2 * (i + 1))
    return 0


def gh_free(name):
    """404 = free, 200 = taken, 0 = unknown, -1 = NOT MEASURED.

    NO gh ON THE PATH IS NOT AN ANSWER. `subprocess.run(["gh", ...])` raises
    FileNotFoundError when the CLI is not installed, which ended the whole run
    in a traceback, and the README said the column "reads 0". Both are wrong:
    -1 says the question was never asked, the same convention `pmc()` uses, and
    `unknown` below picks it up because -1 is neither 200 nor 404.
    """
    import subprocess
    try:
        r = subprocess.run(["gh", "api", f"users/{name}", "--silent"],
                           capture_output=True, text=True)
    except (FileNotFoundError, OSError):
        return -1
    if r.returncode == 0:
        return 200
    if "Not Found" in r.stderr or "404" in r.stderr:
        return 404
    return 0


def pmc(phrase, tries=4):
    """Number of publications, or -1 when it is NOT MEASURED.

    Europe PMC answered 503 Service Temporarily Unavailable repeatedly on
    3 December 2026, and across a bulk round of two hundred names a single
    attempt is therefore not a measurement. A 503 is not a zero: without this
    retry a name leaves the sieve as "0 publications", or rejected, while it is
    unmeasured. Rising wait, and -1 stays -1 so that the caller keeps the
    difference between zero and not knowing.
    """
    q = urllib.parse.quote_plus(f"\"{phrase}\"")
    url = ("https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
           f"query={q}&format=json&pageSize=1")
    for i in range(tries):
        try:
            r = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(r, timeout=45) as a:
                return json.load(a).get("hitCount", -1)
        except Exception:
            if i + 1 < tries:
                _t.sleep(2 * (i + 1))
    return -1


def check(name):
    flat = name.lower().replace(" ", "").replace("-", "")
    out = {"name": name, "flat": flat}
    with ThreadPoolExecutor(4) as ex:
        f = {
            # THROUGH gh, NOT through the open API. Without a token GitHub cuts
            # off at 60 per hour and then answers 403, and a 403 is NOT a taken
            # name. On 1 December that counted 23 names as taken wrongly.
            "gh": ex.submit(gh_free, flat),
            "pypi": ex.submit(code, f"https://pypi.org/pypi/{flat}/json"),
            "hf": ex.submit(
                code,
                f"https://huggingface.co/api/organizations/{flat}/overview"),
            "com": ex.submit(
                code, f"https://rdap.verisign.com/com/v1/domain/{flat}.com"),
            # .bio and .dev IN ADDITION, not instead. Measured on 3 December:
            # .com is taken for 21 of 22 pleasant words and .bio is free for 19
            # of 20, so .com is the requirement that costs every pretty name.
            # These two columns do NOT count towards `free`, so every verdict
            # stored earlier stays comparable. Calibrated through rdap.org with
            # redirects: google.bio 200, qzxvmbnklwprdd.bio 404.
            "bio": ex.submit(code, f"https://rdap.org/domain/{flat}.bio"),
            "dev": ex.submit(code, f"https://rdap.org/domain/{flat}.dev"),
            # .nl IN ADDITION, because for a Dutch-speaking audience a .nl
            # substitutes for a .com. CALIBRATED, and that calibration is the
            # whole reason this line reads the way it does: google.nl 200 and
            # sidn.nl 200, so the .nl registry ANSWERS and a 404 there is
            # really free. For .eu that does NOT hold: europa.eu and google.eu
            # both answer 404, so EURid publishes no RDAP here and every .eu
            # 404 is "not measured". That is why .eu is absent; a column that
            # always answers 404 reads as seven of seven free.
            "nl": ex.submit(code, f"https://rdap.org/domain/{flat}.nl"),
            # The GitHub handle WITH a suffix. The route ".bio plus a suffix"
            # exists precisely because the bare name is taken, so `bio_route`
            # was not allowed to require that bare name - and it did, which
            # made it return zero on 3 December for exactly the three names it
            # was built for.
            "ghsuf": ex.submit(gh_free, f"{flat}-bio"),
        }
        for k, v in f.items():
            out[k] = v.result()
    out["free"] = sum(1 for k in ("gh", "pypi", "hf", "com")
                      if out[k] == 404)
    # UNKNOWN IS NOT TAKEN. A 403 or a 0 means we do not know, and then the
    # name may not drop out quietly.
    out["unknown"] = [k for k in ("gh", "pypi", "hf", "com")
                      if out[k] not in (200, 404)]
    out["unknown_extra"] = [k for k in ("bio", "dev", "nl", "ghsuf")
                            if out[k] not in (200, 404)]
    # The route "name.bio plus a suffix on GitHub" does NOT ask for the bare
    # GitHub name to be free; with any pleasant word it is taken. It asks for a
    # place for the code (the name with a suffix, or PyPI, or HuggingFace) and
    # a domain that can be bought.
    place = (out["ghsuf"] == 404 or out["pypi"] == 404 or out["hf"] == 404)
    out["bio_route"] = place and (out["bio"] == 404 or out["dev"] == 404
                                  or out["nl"] == 404)
    # THE LITERATURE MAY NOT HANG OFF A MEASURED DOMAIN, and this is the second
    # time in one day that I write that down. The first time I repaired `code()`
    # (retry on 429) and the ranking (UNMEASURED first) and left THIS branch
    # alone. Result on 3 December, round of real words: seven names came back
    # with an EMPTY literature column, because their .bio AND their .dev AND
    # their .nl all three answered 429, `bio_route` therefore went False, and
    # the gate below skipped the measurement. An empty column reads as "not
    # interesting" and is in fact "I never asked".
    #
    # The gate is there to save requests, so it stays - but it may only close
    # when the name is REALLY dead, and dead is only what has been MEASURED. As
    # soon as one surface is unknown, measure the literature.
    unknown = bool(out["unknown"] or out["unknown_extra"])
    out["pmc"] = (pmc(name)
                  if (out["free"] == 4 or out["bio_route"] or unknown)
                  else None)
    return out


# A FRESH ROW MAY NOT MAKE AN OLD ONE WORSE. This used to be an unconditional
# overwrite one row at a time, which is the same three-valued mistake as a 429
# passing for "taken": a bulk round that gets throttled produces rows with
# UNMEASURED fields, and those then erased an earlier real result.
#
# Checked over 26 versions of this register in the history: no field went from
# a real result to 429 or empty. The semaphore and the retry on 429 kept ahead
# of it. That is not a reason to leave the hole open; it is the reason it can
# still be closed with nothing to repair afterwards.
MEASURED_FIELDS = ("com", "bio", "dev", "nl", "gh", "ghsuf", "hf", "pypi",
                   "pmc")


def _measured(v) -> bool:
    """A result that says something. 429 and 503 were throttled, -1 and None
    were never asked, so those four say nothing. A 0 does say something: for
    `pmc` it is a real count of zero publications."""
    return isinstance(v, int) and v not in (429, 503, -1)


def _merge(old, new_row):
    """Field by field: keep the old value where the new one says nothing and
    the old one does. The rest of the new row goes through as it is."""
    new = dict(new_row)
    for field in MEASURED_FIELDS:
        if not _measured(new.get(field)) and _measured(old.get(field)):
            new[field] = old[field]
            new.setdefault("kept_from_an_earlier_round", []).append(field)
    return new


def main():
    arg = sys.argv[1:]
    if arg and arg[0] == "--file":
        names = [l.strip() for l in open(arg[1])
                 if l.strip() and not l.startswith("#")]
    else:
        names = arg
    if not names:
        raise SystemExit(__doc__)
    print(f"  {len(names)} names\n")
    print(f"  {'name':<24}{'gh':>5}{'pypi':>6}{'hf':>5}{'com':>6}"
          f"{'bio':>5}{'dev':>5}{'nl':>5}{'-bio':>6}{'free':>6}{'PMC':>7}")
    rows = []
    # WIDTH=n for a bulk round. Above ~24 GitHub or PMC throttles.
    width = max(1, min(24, int(os.environ.get('WIDTH', '8'))))
    with ThreadPoolExecutor(width) as ex:
        for r in ex.map(check, names):
            rows.append(r)
            p = "" if r["pmc"] is None else str(r["pmc"])
            flag = "  <<<" if r["free"] == 4 and r["pmc"] == 0 else ""
            print(f"  {r['name']:<24}{r['gh']:>5}{r['pypi']:>6}{r['hf']:>5}"
                  f"{r['com']:>6}{r['bio']:>5}{r['dev']:>5}{r['nl']:>5}"
                  f"{r['ghsuf']:>6}"
                  f"{r['free']:>6}{p:>7}{flag}"
                  + ("  UNKNOWN: "
                     + ",".join(r["unknown"] + r["unknown_extra"])
                     if (r["unknown"] or r["unknown_extra"]) else ""),
                  flush=True)
    good = [r for r in rows if r["free"] == 4 and r["pmc"] == 0]
    extra = [r for r in rows if r["free"] != 4 and r.get("bio_route")
             and r["pmc"] == 0]
    # pmc() returns -1 when the API fails (Europe PMC answered 503 repeatedly
    # on 3 December). Such a name dropped out of `good` below without a sound
    # and therefore looked rejected while it was UNMEASURED. Not knowing is not
    # a rejection.
    unmeasured = [r for r in rows if r["pmc"] == -1]
    print(f"\n  4 of 4 free: {sum(1 for r in rows if r['free']==4)}")
    print(f"  of those, ZERO in the literature: {len(good)}")
    for r in good:
        print(f"    {r['name']}")
    print(f"  via .bio or .dev, with .com taken: {len(extra)}")
    for r in extra:
        d = [t for t in ("bio", "dev", "nl") if r.get(t) == 404]
        w = [t for t, n in (("ghsuf", f"{r['flat']}-bio"), ("pypi", "PyPI"),
                            ("hf", "HuggingFace")) if r[t] == 404]
        print(f"    {r['name']}  (.{'/.'.join(d)} free; code at "
              f"{', '.join(w) if w else 'NOWHERE'})")
    if unmeasured:
        print(f"\n  LITERATURE NOT MEASURED (API error, not a zero): "
              f"{len(unmeasured)}")
        for r in unmeasured:
            print(f"    {r['name']}  ({r['free']} of 4 free) - run again")
    # MERGE, do not overwrite. This file is a register of everything ever
    # tested; a bulk round that overwrites it erases the previous round, and
    # then a name measured yesterday is unmeasured tomorrow. Keyed on name,
    # newest measurement wins. OUT=path for a file of your own.
    p = os.environ.get("OUT") or os.path.join(
        HERE, "results", "name-surfaces.json")
    # OUT=file.json IS THE DOCUMENTED FORM, and os.path.dirname of a bare
    # filename is the empty string, which makedirs rejects with
    # FileNotFoundError. That crashed AFTER the whole measurement had run, so
    # the work was done and the output lost. Only make a directory when the
    # path names one.
    d = os.path.dirname(p)
    if d:
        os.makedirs(d, exist_ok=True)
    existing = []
    if os.path.exists(p):
        try:
            existing = json.load(open(p))
            if not isinstance(existing, list):
                existing = []
        except Exception:
            existing = []
    per_name = {r.get("name", "").lower(): r for r in existing}
    for r in rows:
        k = r["name"].lower()
        old = per_name.get(k)
        per_name[k] = r if old is None else _merge(old, r)
    merged = sorted(per_name.values(), key=lambda r: r.get("name", ""))
    json.dump(merged, open(p, "w"), indent=1, ensure_ascii=False)
    print(f"\n  written: {p}  ({len(rows)} new, {len(merged)} in the "
          f"register)")


if __name__ == "__main__":
    main()
