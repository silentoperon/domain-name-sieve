"""Sweep the free field in ANY TLD, not only in .com.

`free_com_sieve.py` does .com and is calibrated on it. This one does .bio, .ai,
.nl, .dev and whatever else is needed, because the result per TLD varies
widely: measured on the same 38 names, .com was 5% free, .ai 10% and .bio 52%.

THE ANCHOR HAS TO BE REGISTERED IN THAT TLD, and that is where I walked into
it. My first calibration took vendor names I knew from .com and appended .ai
and .bio, on the assumption that a company that size must own them everywhere.
The lookup came back NXDOMAIN, and I nearly concluded that DNS was blind to .ai
and .bio. Those domains were simply not registered: a vendor's site sits on
whatever label it picked. The anchor was wrong, not the measurement. A large
company in .com says NOTHING about the same name in another TLD.

So this file carries its own anchor list per TLD, and the sieve refuses to run
for a TLD with no known anchor. No result beats a result that means nothing.

THE FOUR STATES, the same as in the .com sieve:

    NOERROR   -> TAKEN
    NXDOMAIN  -> CANDIDATE-FREE, still has to pass a second source
    SERVFAIL  -> DELEGATED BUT BROKEN, so taken
    none      -> NOT MEASURED, and that is reported separately

The errors go one way on purpose: anything that is not NXDOMAIN drops out of
the candidate list. A sieve result can therefore never hand over a taken name
as free.

RDAP IS NOT A SECOND SOURCE FOR EVERY TLD. For .com both rdap.verisign.com and
rdap.org answer; for .ai rdap.org gave 302 and then 429 on everything, and a
429 is not a result. Where no second source exists the verdict stays
CANDIDATE-free, and that word appears in the output.

    bash: python3 free_tld_sieve.py --tld bio --file names.txt
          TLD=ai OUT=path.json python3 free_tld_sieve.py aphelion vestiga
"""
from __future__ import annotations
import json, os, re, subprocess, sys

STATUS = re.compile(r"status:\s*([A-Z]+)")
QUESTION = re.compile(r"^;([^\s;]+)\.\s+IN\s+NS", re.M)
CHUNK = max(1, min(60, int(os.environ.get("CHUNK", "25"))))
RESOLVER = os.environ.get("RESOLVER", "1.1.1.1")

# Per TLD: domains I know FOR CERTAIN are registered IN THAT TLD, plus two
# nonsense labels that certainly are not. Without an anchor the sieve does not
# run.
ANCHORS = {
    "com": ["google.com", "cloudflare.com", "github.com"],
    "bio": ["lamina.bio", "tessera.bio", "marea.bio"],
    "ai":  ["perplexity.ai", "character.ai", "mistral.ai"],
    "nl":  ["nu.nl", "marktplaats.nl", "rijksoverheid.nl"],
    "dev": ["web.dev", "go.dev", "chrome.dev"],
    "io":  ["github.io", "keybase.io", "itch.io"],
    "co":  ["t.co", "angel.co", "vimeo.co"],
}
NONSENSE = ["qzxvmbnklwprdd", "xkcvbnmqwertzz"]


def _chunk(fqdns: list[str], seconds: int = 4) -> dict[str, str]:
    """One dig call for several names. THE ANSWER IS MATCHED ON THE NAME AND
    NOT ON THE POSITION: if one question drops out, every later name would get
    its neighbour's answer, silently and towards the untrue side. `+question`
    puts the question asked into each answer block."""
    arg = ["dig", f"@{RESOLVER}", f"+time={seconds}", "+tries=1",
           "+noall", "+comments", "+question"]
    for d in fqdns:
        arg += ["NS", d]
    try:
        r = subprocess.run(arg, capture_output=True, text=True,
                           timeout=20 + 4 * len(fqdns))
    # NO ANSWER IS NOT A STATUS. A timeout returns nothing, and so does a
    # missing `dig`: subprocess.run raises FileNotFoundError there, which used
    # to end the run in a traceback halfway through _calibrate. An empty result
    # reaches the caller as NOT MEASURED, so a missing dig now fails the
    # calibration in words, the way free_com_sieve.py already did.
    except Exception:
        return {}
    out = {}
    for block in r.stdout.split(";; ->>HEADER<<-")[1:]:
        st, q = STATUS.search(block), QUESTION.search(block)
        if st and q:
            out[q.group(1).lower()] = st.group(1)
    return out


def _calibrate(tld: str) -> None:
    if tld not in ANCHORS:
        raise SystemExit(
            f"\n  NO CALIBRATION ANCHOR FOR .{tld}.\n"
            f"  This sieve does not run for a TLD where I know no domain that\n"
            f"  is CERTAINLY registered in it. A large company in .com is no\n"
            f"  anchor for .{tld}: a vendor whose .com is famous may own\n"
            f"  nothing at all under .{tld}. Add an anchor to ANCHORS at the\n"
            f"  top of this file.\n")
    taken = ANCHORS[tld]
    free = [f"{n}.{tld}" for n in NONSENSE]
    u = _chunk(taken + free)
    print(f"\n  CALIBRATION .{tld}")
    ok_all = True
    for d in taken:
        ok = u.get(d) == "NOERROR"
        ok_all &= ok
        print(f"    {d:<22} {u.get(d)}   (has to be NOERROR)"
              f"{'' if ok else '  <-- WRONG'}")
    for d in free:
        ok = u.get(d) == "NXDOMAIN"
        ok_all &= ok
        print(f"    {d:<22} {u.get(d)}   (has to be NXDOMAIN)"
              f"{'' if ok else '  <-- WRONG'}")
    if not ok_all:
        raise SystemExit(
            "\n  CALIBRATION FAILED - the result of this sieve would mean "
            "nothing.\n"
            "  Watch the trap: an anchor that answers NXDOMAIN may simply be "
            "a\n"
            "  domain that does not exist. Check the anchor before you suspect "
            "the\n"
            "  instrument. Stopped.\n")
    print("  calibration good")


def main(argv: list[str]) -> None:
    tld = os.environ.get("TLD", "bio")
    if "--tld" in argv:
        i = argv.index("--tld")
        tld = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    names: list[str] = []
    if "--file" in argv:
        i = argv.index("--file")
        names = [r.strip().lower()
                 for r in open(argv[i + 1], encoding="utf-8") if r.strip()]
        argv = argv[:i] + argv[i + 2:]
    names += [a.lower() for a in argv if not a.startswith("-")]
    names = sorted({re.sub(r"[^a-z0-9-]", "", n) for n in names if n})

    _calibrate(tld)
    if not names:
        print("\n  no names given\n")
        return
    print(f"\n  {len(names)} names, .{tld}, resolver {RESOLVER}")

    res: dict[str, str] = {}
    for i in range(0, len(names), CHUNK):
        res.update(_chunk([f"{n}.{tld}" for n in names[i:i + CHUNK]]))

    # second round, one question per name, for whatever gave no answer
    silent = [n for n in names if f"{n}.{tld}" not in res]
    if silent:
        print(f"  second round on {len(silent)} not measured, "
              f"one question each")
        for n in silent:
            res.update(_chunk([f"{n}.{tld}"], seconds=6))

    def bucket(kind):
        return sorted(n for n in names if res.get(f"{n}.{tld}") == kind)

    taken = bucket("NOERROR")
    cand = bucket("NXDOMAIN")
    broken = sorted(n for n in names
                    if res.get(f"{n}.{tld}") in ("SERVFAIL", "REFUSED"))
    unmeasured = sorted(n for n in names if f"{n}.{tld}" not in res)

    print(f"\n  TAKEN (NOERROR):              {len(taken)}")
    print(f"  DELEGATED BUT BROKEN:         {len(broken)}"
          f"   (SERVFAIL - taken as well)")
    print(f"  CANDIDATE-FREE (NXDOMAIN):    {len(cand)}"
          f"   ({100*len(cand)//max(1,len(names))}%)")
    print(f"  NOT MEASURED:                 {len(unmeasured)}"
          f"   (no answer, not a zero)")
    if unmeasured:
        print("    " + " ".join(unmeasured))
    if cand:
        print("\n  candidate-free:")
        for i in range(0, len(cand), 6):
            print("    " + "  ".join(f"{n:<16}" for n in cand[i:i + 6]))

    # Which TLD has a second source and which does not. This is no footnote:
    # where no second source exists the verdict stays CANDIDATE-free and may
    # not be written down as free.
    SECOND = {
        "com": "confirm_com.py does verisign AND rdap.org",
        "bio": "rdap.org, calibrated in name_surfaces.py (google.bio 200, "
               "qzxvmbnklwprdd.bio 404) - note that this source THROTTLES: a "
               "429 is not a 404",
        "dev": "rdap.org, same source and the same throttle",
        "nl":  "rdap.org, same source and the same throttle",
    }
    second = SECOND.get(
        tld, f"NO second source known for .{tld}. For .ai rdap.org gave 302 "
             f"and then 429 on everything, and a 429 is not a result. This "
             f"stays CANDIDATE-free and may not be written down as free.")
    print(f"\n  second source: {second}\n")

    path = os.environ.get("OUT")
    if path:
        # OUT=results/x.json HAS TO MAKE results/, and OUT=x.json has no
        # directory to make: os.path.dirname of a bare filename is the empty
        # string, which makedirs rejects with FileNotFoundError. Without this
        # the write crashed AFTER the whole sweep, so the work was done and the
        # output lost. The other two writers carry the same four lines.
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        json.dump({"tld": tld, "resolver": RESOLVER, "measured": len(names),
                   "calibration": f"calibrated on {ANCHORS[tld]} and two "
                                  f"nonsense labels; runs on every run",
                   "taken": len(taken), "delegated_but_broken": len(broken),
                   "candidate_free": len(cand),
                   "not_measured": unmeasured,
                   "WHAT_THIS_IS_NOT": f"NXDOMAIN is candidate-free and not "
                                       f"free. Second source: {second}",
                   "names": cand},
                  open(path, "w", encoding="utf-8"), ensure_ascii=False,
                  indent=2)
        print(f"  written: {path}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
