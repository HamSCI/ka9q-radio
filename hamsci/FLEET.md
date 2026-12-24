# The HamSCI fleet build of ka9q-radio

The fleet runs Phil Karn's ka9q-radio with a few changes we have offered him
as pull requests.  The fleet branch holds nothing of its own.  We build it
locally as `fleet-integration` and publish it as `fleet` on HamSCI/ka9q-radio.  It starts from upstream (`ka9q/main`) and merges each PR branch on top,
in a fixed order.  A script rebuilds it from those parts at any time.

## The rule

Nothing lives only on the fleet branch.  Every change starts as a branch off
upstream and goes to Phil as a pull request.  The fleet branch only composes
those branches.  The one exception, this `hamsci/` directory, touches no
upstream file.

So the way back to Phil's own code stays short.  Drop a branch from the list
and rebuild, or drop them all and run upstream.

## What goes in

> **2026-12-24:** rebuilt on ka9q/main 4a4bb64c.  Phil has merged or superseded every branch
> below except pilot-v2 (#268), so the fleet build is upstream plus pilot-v2 only.  See the
> notes at the end of `fleet-branches.txt`; the table below is the older, longer list.

`fleet-branches.txt` lists the branches, one per line, in merge order:

| branch | PR | what it does |
|---|---|---|
| slip-fix | ka9q/ka9q-radio#267 | keeps the rx888 input count in step with the A/D; reports losses |
| pilot-v2 | ka9q/ka9q-radio#268 | TS-1 pilot edge detector; input epoch and anchor pair in status |
| dechirp | ka9q/ka9q-radio#303 | dechirp channels from the config file, on the input counter; sweep epoch |
| block-skip | ka9q/ka9q-radio#304 | a channel that falls 2 or more ring lengths behind advances RTP time over the blocks it skips |
| spectrum-prio | ka9q/ka9q-radio#318 | spectrum threads run below the demods |
| fx3-stats | pending | reads the FX3's GETSTATS counters each minute; the rate line ends `; FX3 PIB errors (n/a\|+N)`; built on slip-fix |
| fft-late | ka9q/ka9q-radio#326 | counts input blocks the front end overwrites before the forward FFT reads them; logs `FFT LATE` per episode and `FFT margin` once a minute |
| radiod-mlock | pending | radiod locks its memory (mlockall MCL_ONFAULT) so compaction can't migrate the buffers usbfs copies RX888 transfers into and stall the FFT input; radiod@.service sets LimitMEMLOCK=infinity |

## Where it lives

- `HamSCI/ka9q-radio`, branch `fleet`: the build stations install.
- `HamSCI/ka9q-radio`, branch `fft-late`: the one PR branch kept here; the rebuild
  list names it through a git remote called `hamsci`.
- `mijahauan/ka9q-radio`: the PR branches.  The pull requests come from there,
  so the branches stay there until Phil merges or closes them.  Its own `fleet`
  branch mirrors HamSCI's until sigmond installs from HamSCI.
- HamSCI's `main`: the fleet build of the current sigmond release.  Michael had it
  fast-forwarded to the v3.97 build (3eb5c76b) on 2026-12-13, so a station clone that
  fetches `main` alone still reaches the release pin.  It moves by fast-forward when a
  release takes a new build.  When a rebuild rewrites `fleet`, moving `main` takes a
  force push, and that needs Michael's OK first.  (sigmond's `smd align` also widens a
  single-branch clone when it cannot find the pin, since sigmond 1276da6.)

To publish a rebuild:

```
hamsci/fleet-rebuild.sh --fetch --tag
git push hamsci fleet-integration:fleet
git push -f hamsci fleet-integration+hamsci
```

The branch moves by force when a rebuild rewrites it (a branch dropped from
the list, a new upstream).  Tell the other maintainers first.

## Rebuild

From any worktree of the clone:

```
hamsci/fleet-rebuild.sh --fetch            # rebuild fleet-integration on ka9q/main
hamsci/fleet-rebuild.sh --branch scratch   # build into another branch instead
hamsci/fleet-rebuild.sh --upstream <ref>   # build on some other upstream commit
```

The script works in a temporary worktree.  It merges each branch with
`--no-ff`.  When a merge stops on conflicts, `resolve.py` applies the
resolutions we recorded and refuses anything new.  A refusal stops the script,
and the target branch stays where it stood.  Then resolve the new conflict by
hand, teach `resolve.py` the rule, and run the script again.

The script dates every commit at the newest input commit.  The same inputs
therefore give the same commit hashes, and a second run changes nothing.  It
never pushes.

If a worktree has the target branch checked out, the script moves it there
with `git reset --keep`, which refuses rather than lose local changes.

Build as usual afterwards: `cd src && make -j8 ENABLE_RX888=1`.  Remove
`src/config_paths.h` first if you want radiod's startup lines to name the new
commit; make only regenerates that file when the Makefile changes.

Then run `hamsci/rate-line-check.py`.  It prints radiod's rx888 rate and FX3
lines from the format strings in `src/rx888.c` and checks that sigmond's
integrity parser reads them (`--sigmond` names sigmond's `lib/`).

## When Phil merges or supersedes a branch

1. Fetch upstream and confirm the change landed there (or what replaced it).
2. Delete the branch's line from `fleet-branches.txt`.
3. Rebuild.  If a later branch now conflicts with upstream, rebase that branch
   onto upstream and update its PR, rather than teaching `resolve.py` around it.
4. Check that clients still work.  Phil may renumber status tags (below).

## Back to pure upstream

Build and install `ka9q/main` itself.  No fleet file needs to come along.  Our
config keys keep radiod running there: upstream warns about each key it does
not know (`[section] key "pilot" not found`, or a "did you mean" hint) and
carries on.  The features behind those keys go away with the code, though.  A
dechirp channel comes up as a plain channel on the same frequency, and the
pilot detector and its status fields disappear.

## Provisional status tag numbers

Our PRs claim these status tag numbers.  Phil has not accepted them yet.

| PR | tags | fields |
|---|---|---|
| pilot-v2 (#268) | 218, 228-240 | input epoch, anchor pair, pilot edge and quality, PILOT_ENABLE |
| dechirp (#303) | 216-217 | sweep epoch sample and fraction |

If Phil merges a PR under other numbers, clients (ka9q-python, hf-timestd and
anything else that decodes these fields) must follow his numbers, and the fleet
moves to his version of the change.

## Version marker

radiod prints its git identity at startup (repository, branch decoration,
commit hash).  It takes those from `git` when make generates
`src/config_paths.h`.  It offers no version string a build flag can extend.
To mark a fleet build without editing upstream code, run the script with
`--tag`.  It tags the new head `fleet-integration+hamsci` in the local clone,
and radiod's "Git branch:" line then shows that tag.
