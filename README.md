# domain-name-sieve

Four command-line tools that ask whether a domain name is still free, and that
report separately when they could not tell. They were written during a long
search for a company name, after the search kept producing answers that read as
free and were not. One round of seven names read as seven of seven free, because
the registry being asked publishes no RDAP at all. In another round, 139 names
that DNS called candidate-free went to the registry and 6 of them were
registered.

```
free_com_sieve.py    DNS sweep over .com. 25 names per dig call, 20 dig calls
                     in parallel. Largest run so far: 37,999 names.
free_tld_sieve.py    the same four states, one TLD per run, for the seven TLDs
                     it has anchors for. Sequential, no thread pool.
confirm_com.py       the registry check for .com, at two sources:
                     rdap.verisign.com and rdap.org.
name_surfaces.py     eight columns for one name (GitHub, PyPI, HuggingFace,
                     .com, .bio, .dev, .nl, and the GitHub handle with a -bio
                     suffix), plus a Europe PMC publication count. Four of the
                     eight count towards its `free` score.
```

Each file opens with a docstring naming the rule that is in it and the mistake
that put it there.

## What each script calibrates

A sieve measures nothing once the source it asks has changed its answer. Three
of the four scripts therefore ask about domains whose answer is known before
they look at any name, and stop the run when one of those answers comes back
wrong. What they ask differs per script, so here it is per script.

| script | registered anchors | nonsense labels | stops on failure |
|---|---|---|---|
| `free_com_sieve.py` | 3 (`google.com`, `cloudflare.com`, `github.com`) | 3 | yes |
| `free_tld_sieve.py` | 3 for the one TLD being swept | 2 | yes |
| `confirm_com.py` | 2 (`google`, `cloudflare`), at both sources | none | yes |
| `name_surfaces.py` | in comments only, never asked at runtime | none | no |

`free_com_sieve.py` is the only one with three anchors on each side:

```
  CALIBRATION
    google.com            NOERROR   (has to be NOERROR)
    cloudflare.com        NOERROR   (has to be NOERROR)
    github.com            NOERROR   (has to be NOERROR)
    qzxvmbnklwprdd.com    NXDOMAIN   (has to be NXDOMAIN)
    xkcvbnmqwertzz.com    NXDOMAIN   (has to be NXDOMAIN)
    zzqxwvbnmlkjhgf.com   NXDOMAIN   (has to be NXDOMAIN)
  calibration good
```

Checking only the registered side misses a resolver that answers NOERROR for
everything. The other side is the one that actually went wrong: `europa.eu` and
`google.eu` both answer 404 at rdap.org, because EURid publishes no RDAP there,
and a source that answers the same thing for everything turns a round of seven
names into seven free names. The comment at the `.nl` column of
`name_surfaces.py` records why `.eu` is absent from that script altogether.

`confirm_com.py` calibrates one direction. Its two anchors have to answer 200 at
both sources, which is four checks per run; it asks no nonsense label, so a
source answering 200 to everything would pass its check.

`free_tld_sieve.py` keeps an anchor list per TLD and refuses to run for a TLD it
has no anchor for. That rule is in the file after a calibration failure that was
right to fail: the first `.ai` and `.bio` anchors were vendor names known from
`.com` with `.ai` and `.bio` appended, on the assumption that a company that
size must own them everywhere. They came back NXDOMAIN, which read as DNS being
blind to `.ai`. Those domains were simply not registered.

The seven anchored TLDs are `com`, `bio`, `ai`, `nl`, `dev`, `io` and `co`. Each
is 3 registered anchors plus 2 nonsense labels, and all seven passed on
5 December 2026, 35 of 35:

```bash
for t in com bio ai nl dev io co; do TLD=$t python3 free_tld_sieve.py; done
```

`name_surfaces.py` is the exception in the table. It documents an anchor per
column in a comment (`google.nl` 200, `sidn.nl` 200, `google.bio` 200,
`qzxvmbnklwprdd.bio` 404) but asks none of them at runtime and gates nothing on
them. A column of it can be wrong without the run saying so.

## NXDOMAIN is candidate-free, not free

A DNS query is cheap enough to put tens of thousands of names through one sweep,
which a registry query is not. It cannot answer the question on its own: a
registered domain whose owner has removed its nameservers also answers
NXDOMAIN. So the word in the output of both DNS sieves is `CANDIDATE-FREE`, and
their JSON carries a `WHAT_THIS_IS_NOT` field saying the same in a sentence.
Every candidate still has to pass `confirm_com.py`, which writes `FREE` only
when both registry sources answer 404.

The gap is measured. Of 139 candidates that went on to the registry, 6 were
registered, which is 4.3% wrong in the direction where you start telling people
the name is yours.

Everything that is not NXDOMAIN drops out of the candidate list, SERVFAIL and
REFUSED included. A SERVFAIL means a delegation exists, and a delegation exists
only for a registered domain; the answer says so itself in an extended error
code. A SERVFAIL that was free in fact costs one candidate out of thousands.

## A 429 is not a 404

Not being able to measure is a third state. It has its own line in the output
and its own field in the JSON, and it is never folded into either verdict.

This is the failure that is easiest to miss, because a throttled source looks
like a working one. rdap.org throttles hard: a bulk round of 69 names at
`WIDTH=16` drew a 429 for 47 of the `.dev` lookups and 32 of the `.bio`
lookups. Those names came out looking dead, and their literature count was
skipped, which leaves an empty column that reads as "nothing found" and means
"never asked". Narrowing to `WIDTH=8` was not enough either: 38 of 53 names
still drew a 429.

What is in the code because of that:

- `code()` retries on 429 and 503 with a rising wait, and returns the HTTP code
  it last saw. It returns 0 only when the request raised something that was not
  an HTTP error at all. The verdict is what reads 429 and 0 as the same thing,
  not `code()` itself.
- `pmc()` returns -1 for unmeasured and keeps that apart from a count of zero.
- `gh_free()` returns -1 when `gh` is not on the path, 0 when `gh` ran and the
  failure was unrecognised, and 404 or 200 otherwise. Both -1 and 0 land in the
  row's `unknown` list, so an unknown GitHub handle cannot reach 4 of 4 free and
  cannot drop a name quietly either.
- The register in `name_surfaces.py` merges field by field, and a field that
  says nothing does not overwrite a field that said something. A 429, a 503, a
  -1 and a `None` say nothing; a 0 counts as a result. Nine fields are merged
  that way.
- `confirm_com.py` merges a row at a time, with the same rule one level up: a
  fresh `NOT MEASURED` leaves an earlier real verdict in place, and the run
  prints how many times that happened.
- Both DNS sieves run a second pass, one query per name, over everything that
  gave no answer in the bulk pass.
- `.ai` has no second source. rdap.org answered 302 and then 429 on everything,
  so `free_tld_sieve.py` prints in words that an `.ai` result stays
  candidate-free and may not be written down as free.

## Running them

Python 3, standard library only; all four run on 3.9.6 and 3.13.3. `dig` has to
be on the path for the two DNS sieves. Without it every anchor comes back
`None`, the calibration fails in words and the script exits 1. Both sieves ask a
public resolver directly (`RESOLVER=1.1.1.1` by default) rather than the system
resolver. The GitHub columns of `name_surfaces.py` shell out to the `gh` CLI: a
missing `gh` reads -1, and a `gh` that ran but failed for a reason the script
does not recognise, being logged out among them, reads 0.

```bash
# sweep .com, then confirm the candidates at the registry
python3 free_com_sieve.py --file words.txt
python3 -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))["names"]))' \
    results/free-com-sieve.json > candidates.txt
python3 confirm_com.py --file candidates.txt

# another TLD (writes no file unless OUT is set)
OUT=results/bio.json python3 free_tld_sieve.py --tld bio --file words.txt

# all columns for a handful of names
python3 name_surfaces.py aphelion vestiga
```

`confirm_com.py` takes bare labels, not domains: it appends `.com` itself. The
candidate list from `free_com_sieve.py` is bare labels too, so it feeds straight
in.

In `free_com_sieve.py`, `confirm_com.py` and `name_surfaces.py`, `--file` has to
be the first argument. Anywhere else it is read as a name and measured as one.
`free_tld_sieve.py` accepts `--file` and `--tld` at any position and drops
arguments starting with a dash.

Three of the four scripts write to `results/` by default and take `OUT=path` to
override it. `free_tld_sieve.py` writes nothing unless `OUT` is set; its result
only reaches the terminal. All three writers create the directory in `OUT` when
the path names one, and accept a bare `OUT=file.json` when it does not.

| script | writes by default | environment knobs |
|---|---|---|
| `free_com_sieve.py` | `results/free-com-sieve.json` | `WIDTH` 20 (max 40), `CHUNK` 25 (max 60), `RESOLVER`, `OUT` |
| `free_tld_sieve.py` | nothing | `CHUNK` 25 (max 60), `RESOLVER`, `TLD` (default `bio`), `OUT` |
| `confirm_com.py` | `results/com-confirmed.json` | `WIDTH` 6 (max 10), `OUT` |
| `name_surfaces.py` | `results/name-surfaces.json` | `WIDTH` 8 (max 24), `RDAP` 4 (max 8), `OUT` |

Beside those knobs, `confirm_com.py` holds a fixed limit of three requests in
flight per source, and `name_surfaces.py` opens the eight columns of one name in
a pool of four.

The two DNS sieves replace their output file. The two registry scripts merge
into it, because one of them used to replace it: run four times on separate
short lists, it kept 28 of 110 measured names.

## What the measurements showed

These numbers come from the name search the tools were built for. The source
files are JSON with Dutch names in the author's own notes and are not part of
this repository, so a reader cannot check them here; each filename is given so
the number behind it can be traced on request.

**Length decides availability in `.com`.** Free `.com` by letter count, pooled
over rounds 15 to 18 (`naam-achttiende-ronde-samenstelling.json`):

| letters | free / measured | share |
|---|---|---|
| 3 | 0 / 9 | 0% |
| 4 | 0 / 47 | 0% |
| 5 | 0 / 105 | 0% |
| 6 | 0 / 93 | 0% |
| 7 | 1 / 69 | 1% |
| 8 | 2 / 33 | 6% |
| 9 | 13 / 33 | 39% |
| 10 | 9 / 25 | 36% |
| 11 | 5 / 9 | 55% |
| 12 | 4 / 8 | 50% |

Across the 254 measured names of six letters or fewer, not one had a free
`.com`. The break sits at nine letters. A separate round of scientific
adjectives put the same line in different words: 0 of 53 free at 6 and 7
letters, 13 of 38 at 10, 14 of 21 at 12, 4 of 5 at 14, mean length 11.02 for the
free ones against 8.74 for the taken ones
(`naam-vijfentwintigste-ronde-bijvoeglijk.json`).

**Occupancy tracks how ordinary the material is.** Candidate-free share on DNS
per kind of word (`naam-zesentwintigste-ronde-twee-gewone-woorden.json`):

| material | candidate-free |
|---|---|
| two ordinary words joined | 42% (1174 of 2780) |
| scientific adjective | 22% over all lengths, 0% under 8 letters |
| nature image | 50% |
| technical term | 83% |
| concatenated coinage | 91% |

**The same name is not equally free everywhere.** On one set of 38 names, `.com`
was 5% candidate-free, `.ai` 10% and `.bio` 52% (`naam-tld-ai-en-bio.json`).
`.com` was the tightest of the three and `.ai` had twice its room. That same
file also carries a sentence calling `.ai` scarcer than `.com`, which its own
table contradicts: 10% candidate-free is more room than 5%, not less.

**The largest single sweep** ran 37,999 names through the DNS sieve: 32,844
taken, 1,257 delegated but broken, 3,847 candidate-free, 51 not measured
(`naam-vrije-com-zeef.json`).

## What these tools do not do

They do not check trademarks. Eight free surfaces say nothing about a registered
mark in the relevant class; that needs TMview or a trademark attorney. They do
not check web reputation, company-name collisions, or whether someone is already
trading under the name. They do not value a domain or say whether a taken one is
for sale.

The Europe PMC column answers whether a name is already a term in the scientific
literature, which is a findability question and not a legal one. It measures the
phrase as it is passed in, so a two-word name given as one concatenated string
returns zero for reasons of spelling rather than novelty.

Five limits in the code itself:

- `name_surfaces.py` calibrates nothing at runtime, as above.
- `confirm_com.py` files a source that keeps answering 503 as `DISAGREE` instead
  of `NOT MEASURED`. Neither verdict releases a name, so nothing gets called
  free on it, but the two states are not cleanly separated.
- The merge guard in `name_surfaces.py` counts 0 as a result. For `pmc` that is
  right, since 0 publications is a real count. For an HTTP column a 0 means the
  request failed, so a failed request in a later round can replace an earlier
  real code for that column.
- The second DNS pass retries only what gave no answer. A name that drew a
  SERVFAIL is left as taken and never asked again.
- `free_tld_sieve.py` strips every character outside `a-z0-9-` from the names it
  is given, without saying so in the output. The other three measure the string
  they were handed.

## License

Apache-2.0, Niels Karel Snooij, 2026. See `LICENSE`.
