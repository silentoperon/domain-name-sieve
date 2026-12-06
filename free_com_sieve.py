"""Search the free .com field instead of inventing names and hoping.

For seven rounds I did it the other way round: think up names, measure `.com`,
think up more. That is expensive per name, so the sample stayed small - 33
short pronounceable words, of which 5 had a free `.com`. With a first sieve
that is hundreds of times faster the order can be reversed: sweep the whole
field first, then READ what is free.

THE SIEVE IS DNS, AND IT IS CALIBRATED. A `.com` without delegation answers
NXDOMAIN; a taken one answers NOERROR. The first calibration ran against eight
domains whose RDAP result was already in hand, and DNS and RDAP agreed on 8 of
8. The anchors below are a later, neutral set - three domains that are
certainly registered and three nonsense labels that are certainly not:

    google.com      NOERROR     qzxvmbnklwprdd.com   NXDOMAIN
    cloudflare.com  NOERROR     xkcvbnmqwertzz.com   NXDOMAIN
    github.com      NOERROR     zzqxwvbnmlkjhgf.com  NXDOMAIN

AND THE THREE STATES, because this is the third time in one day that I nearly
got it wrong. NXDOMAIN is NO proof of free: a registered domain with no
nameservers also answers NXDOMAIN. A query that goes unanswered is neither
one of the two:

    NOERROR   -> TAKEN (done, do not measure further)
    NXDOMAIN  -> CANDIDATE-FREE, still has to pass RDAP
    SERVFAIL  -> DELEGATED BUT BROKEN, so taken. Checked against abeyance.com
                 and abscond.com at two resolvers, and the answer says so
                 itself in an extended error code: "Not Authoritative at
                 delegation abeyance.com." A delegation exists only for a
                 registered domain. I almost filed this as "not measured",
                 which puts it closer to free than it is.
    none      -> NOT MEASURED, and that is reported separately

The errors here go one way ON PURPOSE. Anything that is not NXDOMAIN drops out
of the candidate list, and every candidate still has to pass RDAP afterwards.
A SERVFAIL that was free in fact costs me one candidate (and I have candidates
to spare), while no sieve result can hand a TAKEN name over as free.

My Mac has lied about DNS before, so the query goes straight to a public
resolver rather than through the system resolver.

    bash: python3 free_com_sieve.py --file list.txt
          WIDTH=20 RESOLVER=1.1.1.1 OUT=path.json python3 free_com_sieve.py ...
"""
from __future__ import annotations
import json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
RESOLVER = os.environ.get("RESOLVER", "1.1.1.1")
STATUS = re.compile(r"status:\s*([A-Z]+)")
QUESTION = re.compile(r"^;([^\s;]+)\.\s+IN\s+NS", re.M)
# How many questions go into ONE dig call. Eight questions cost 0.26 s against
# 8 separate calls of ~0.3 s each, so this is the whole speed-up.
CHUNK = max(1, min(60, int(os.environ.get("CHUNK", "25"))))
# The calibration that makes this sieve valid. It runs on EVERY run, and if it
# fails the script stops: a sieve without a working check measures nothing.
ANCHOR_TAKEN = ["google.com", "cloudflare.com", "github.com"]
ANCHOR_FREE = ["qzxvmbnklwprdd.com", "xkcvbnmqwertzz.com",
               "zzqxwvbnmlkjhgf.com"]


def _chunk(domains, seconds=4):
    """One dig call with many questions. Returns {domain: status}.

    THE ANSWER IS MATCHED ON THE NAME AND NOT ON THE POSITION, and that is the
    whole reason this function is written the way it is. If one question drops
    out, position matching shifts the entire list and every later name gets its
    neighbour's answer - silently, and towards the untrue side. `+question` puts
    the question asked into each answer block, so every answer carries its own
    name. Checked with a nonsense name mixed in: 4 of 4 matched correctly. A
    domain that gets NO block back is absent from the result, and the caller
    reads that as NOT MEASURED.
    """
    arg = ["dig", f"@{RESOLVER}", f"+time={seconds}", "+tries=1", "+noall",
           "+comments", "+question"]
    for d in domains:
        arg += ["NS", d]
    try:
        r = subprocess.run(arg, capture_output=True, text=True,
                           timeout=seconds * len(domains) + 20)
    except Exception:
        return {}
    out = {}
    for block in r.stdout.split(";; ->>HEADER<<-")[1:]:
        st = STATUS.search(block)
        q = QUESTION.search(block)
        if st and q:
            out[q.group(1).lower()] = st.group(1)
    return out


def status(domain, seconds=4, tries=2):
    """NOERROR / NXDOMAIN / None. None is NOT MEASURED, not a result."""
    for _ in range(tries):
        u = _chunk([domain], seconds)
        if domain.lower() in u:
            return u[domain.lower()]
    return None


def calibrate(width):
    """The check. If it fails, the whole round's result is invalid."""
    with ThreadPoolExecutor(max_workers=width) as ex:
        taken = list(ex.map(status, ANCHOR_TAKEN))
        free = list(ex.map(status, ANCHOR_FREE))
    print("  CALIBRATION")
    for d, s in zip(ANCHOR_TAKEN, taken):
        print(f"    {d:<22}{s}   (has to be NOERROR)")
    for d, s in zip(ANCHOR_FREE, free):
        print(f"    {d:<22}{s}   (has to be NXDOMAIN)")
    ok = (all(s == "NOERROR" for s in taken)
          and all(s == "NXDOMAIN" for s in free))
    if not ok:
        raise SystemExit("\n  CALIBRATION FAILED - the result of this sieve "
                         "would mean nothing. Stopped.\n"
                         "  Watch the trap: an anchor that answers NXDOMAIN "
                         "may simply be a domain that does not exist. Check "
                         "the anchor before you suspect the instrument.")
    print("  calibration good\n")


def main():
    a = sys.argv[1:]
    if a[:1] == ["--file"]:
        names = [x.strip().lower() for x in open(a[1]) if x.strip()]
    else:
        names = [x.lower() for x in a]
    if not names:
        raise SystemExit(__doc__)
    width = max(1, min(40, int(os.environ.get("WIDTH", "20"))))
    print(f"  {len(names)} names, width {width}, resolver {RESOLVER}\n")
    calibrate(min(6, width))

    chunks = [names[i:i + CHUNK] for i in range(0, len(names), CHUNK)]
    print(f"  {len(chunks)} chunks of {CHUNK}\n")

    def do(chunk):
        u = _chunk([f"{n}.com" for n in chunk])
        return [{"name": n, "dns": u.get(f"{n}.com")} for n in chunk]

    out = []
    with ThreadPoolExecutor(max_workers=width) as ex:
        for i, row in enumerate(ex.map(do, chunks), 1):
            out.extend(row)
            if i % 40 == 0:
                print(f"    {len(out)}/{len(names)}")

    # A SECOND ROUND ON WHATEVER WAS NOT MEASURED. A bulk round that lets a
    # timeout through as a result hands over names that look "not taken".
    silent = [r for r in out if r["dns"] is None]
    if silent:
        print(f"\n  second round on {len(silent)} not measured, "
              f"one question each")
        with ThreadPoolExecutor(max_workers=max(4, width // 2)) as ex:
            for r, s2 in zip(silent,
                             ex.map(lambda r: status(f"{r['name']}.com"),
                                    silent)):
                r["dns"] = s2

    taken = [r for r in out if r["dns"] == "NOERROR"]
    cand = [r for r in out if r["dns"] == "NXDOMAIN"]
    broken = [r for r in out if r["dns"] in ("SERVFAIL", "REFUSED")]
    unmeasured = [r for r in out if r["dns"] is None]
    print(f"\n  TAKEN (NOERROR):              {len(taken)}")
    print(f"  DELEGATED BUT BROKEN:         {len(broken)}"
          f"   (SERVFAIL - taken as well)")
    print(f"  CANDIDATE-FREE (NXDOMAIN):    {len(cand)}"
          f"   -> still has to pass RDAP")
    print(f"  NOT MEASURED:                 {len(unmeasured)}"
          f"   (no answer, not a zero)")
    if unmeasured:
        print(f"    {', '.join(r['name'] for r in unmeasured[:20])}")

    p = os.environ.get("OUT") or os.path.join(
        HERE, "results", "free-com-sieve.json")
    # OUT=file.json IS THE DOCUMENTED FORM, and os.path.dirname of a bare
    # filename is the empty string, which makedirs rejects with
    # FileNotFoundError. That crashed AFTER the whole measurement had run, so
    # the work was done and the output lost. Only make a directory when the
    # path names one.
    d = os.path.dirname(p)
    if d:
        os.makedirs(d, exist_ok=True)
    json.dump({"calibration": "three registered anchors and three nonsense "
                              "labels, both directions, on every run; the "
                              "script stops when it fails",
               "resolver": RESOLVER, "measured": len(out),
               "taken": len(taken), "delegated_but_broken": len(broken),
               "candidate_free": len(cand),
               "not_measured": [r["name"] for r in unmeasured],
               "WHAT_THIS_IS_NOT": "NXDOMAIN is candidate-free and not free. "
                                   "Every name here still has to pass RDAP.",
               "names": sorted(r["name"] for r in cand)},
              open(p, "w"), indent=1, ensure_ascii=False)
    print(f"\n  written: {p}")


if __name__ == "__main__":
    main()
