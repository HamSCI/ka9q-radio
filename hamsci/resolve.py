#!/usr/bin/env python3
"""Resolve the merge conflicts the fleet build knows about; refuse any other.

Run in a worktree where `git merge` has stopped on conflicts. Each conflicted
path must have a rule below. A path without one, a conflict that is not a plain
content conflict (delete/modify, add/add without a base is fine), or a hunk a
rule does not recognise makes this exit 1 with the merge left as it is.

Rules (recorded from the dechirp merge, a5bf7b80):
  union         ours, then theirs, for every hunk
  cases         src/dump.c: union of switch cases; adds the `break;` that
                ends ours' last case (the shared one sits after the hunk)
  makewords     src/Makefile: both sides hold the same variable assignments
                and recipe lines; merge them word by word (CFILES and HFILES
                sorted, others in order, a new word placed before the next
                word both sides share); a hunk where each side adds a rule
                (optional # comments, `target:` line, tab recipe) keeps both
                rules, in target-name order, a blank line apart
  includes      src/rx888.c: union, but only when every conflicting hunk on
                both sides holds nothing but #include lines (and blanks);
                any other hunk refuses (recorded from sample-drop-test, whose
                drop_test.h include meets pilot-v2's pilot_chan.h)
  radio_status  src/radio_status.c: the one hunk where dechirp's joint sweep
                handler replaced the per-field cases; take theirs, and move
                pilot-v2's PILOT_ENABLE case ahead of `case SWEEP_RATE:`
"""
import subprocess, sys

RULES = {
    '.gitignore': 'union',
    'src/Makefile': 'makewords',
    'src/dump.c': 'cases',
    'src/radio.h': 'union',
    'src/status.h': 'union',
    'src/radio_status.c': 'radio_status',
    'src/rx888.c': 'includes',
}

def git(*args):
    return subprocess.run(('git',) + args, check=True, capture_output=True, text=True).stdout

def refuse(msg):
    print('resolve.py: REFUSED: ' + msg, file=sys.stderr)
    sys.exit(1)

def hunks(text):
    """Split into ('text', lines) and ('conflict', ours, theirs) parts."""
    out, lines, i = [], text.splitlines(keepends=True), 0
    plain = []
    while i < len(lines):
        if lines[i].startswith('<<<<<<< '):
            out.append(('text', plain)); plain = []
            ours, theirs, side = [], [], 'ours'
            i += 1
            while i < len(lines) and not lines[i].startswith('>>>>>>> '):
                l = lines[i]
                if l.startswith('||||||| '):
                    side = 'base'
                elif l.startswith('=======') and l.rstrip('\n') == '=======':
                    side = 'theirs'
                elif side == 'ours':
                    ours.append(l)
                elif side == 'theirs':
                    theirs.append(l)
                i += 1
            if i == len(lines):
                refuse('unterminated conflict marker')
            out.append(('conflict', ours, theirs))
        else:
            plain.append(lines[i])
        i += 1
    out.append(('text', plain))
    return out

def union(path, parts):
    res = []
    for p in parts:
        res += p[1] if p[0] == 'text' else p[1] + p[2]
    return res

def includes(path, parts):
    for p in parts:
        if p[0] == 'conflict' and not all(l.strip() == '' or l.startswith('#include ')
                                          for l in p[1] + p[2]):
            refuse(f'{path}: a conflicting hunk holds more than #include lines')
    return union(path, parts)

def cases(path, parts):
    res = []
    for n, p in enumerate(parts):
        if p[0] == 'text':
            res += p[1]
            continue
        ours, theirs = p[1], p[2]
        after = parts[n + 1][1] if n + 1 < len(parts) else []
        if not theirs or not theirs[0].lstrip().startswith('case ') \
           or not ours or not ours[0].lstrip().startswith('case ') \
           or not after or after[0].strip() != 'break;':
            refuse(f'{path}: hunk is not two runs of switch cases')
        last = [l for l in ours if l.strip()][-1]
        res += ours
        if last.strip() != 'break;':
            res.append(after[0])
        res += theirs
    return res

def mergewords(a, b, sort):
    if sort:
        return sorted(set(a) | set(b))
    out = list(a)
    for i, w in enumerate(b):
        if w in out:
            continue
        nxt = next((x for x in b[i + 1:] if x in out), None)
        out.insert(out.index(nxt) if nxt is not None else len(out), w)
    return out

def makekey(line):
    if not line.strip():
        return ''
    if line.startswith('\t'):
        return '\t' + ' '.join(line.split()[:2])
    if '=' in line and line.split('=')[0].strip().isidentifier():
        return line.split('=')[0].strip()
    return None

def makerule(lines):
    """(target, lines) if lines are exactly one make rule, else None."""
    i = 0
    while i < len(lines) and lines[i].startswith('#'):
        i += 1
    if i >= len(lines) or lines[i].startswith(('\t', ' ')) or ':' not in lines[i] or '=' in lines[i].split(':')[0]:
        return None
    target = lines[i].split(':')[0].strip()
    if not target or not all(l.startswith('\t') for l in lines[i + 1:]) or len(lines) == i + 1:
        return None
    return target, lines

def makewords(path, parts):
    res = []
    for p in parts:
        if p[0] == 'text':
            res += p[1]
            continue
        ours, theirs = p[1], p[2]
        ro, rt = makerule(ours), makerule(theirs)
        if ro and rt and ro[0] != rt[0]:
            first, second = sorted((ro, rt))
            res += first[1] + ['\n'] + second[1]
            continue
        ko, kt = [makekey(l) for l in ours], [makekey(l) for l in theirs]
        if ko != kt or None in ko:
            refuse(f'{path}: hunk sides do not hold the same assignments/recipe lines')
        for lo, lt, k in zip(ours, theirs, ko):
            if k == '':
                res.append(lo)
            elif k.startswith('\t'):
                head = lo.split()[:2]
                words = mergewords(lo.split()[2:], lt.split()[2:], False)
                res.append('\t' + ' '.join(head + words) + '\n')
            else:
                words = mergewords(lo.split('=', 1)[1].split(), lt.split('=', 1)[1].split(), k in ('CFILES', 'HFILES'))
                res.append(f'{k} = ' + ' '.join(words) + '\n')
    return res

def radio_status(path, parts):
    conflicts = [p for p in parts if p[0] == 'conflict']
    if len(conflicts) != 1:
        refuse(f'{path}: expected 1 conflict hunk, found {len(conflicts)}')
    ours, theirs = conflicts[0][1], conflicts[0][2]
    start = [k for k, l in enumerate(ours) if l.lstrip().startswith('case PILOT_ENABLE:')]
    if len(start) != 1 or any(l.strip() for l in theirs):
        refuse(f'{path}: conflict hunk is not the recorded sweep/PILOT_ENABLE one')
    k = start[0]
    end = next((j for j in range(k, len(ours)) if ours[j].strip() == 'break;'), None)
    if end is None:
        refuse(f'{path}: PILOT_ENABLE case has no break')
    pilot = ours[k:end + 1]
    rest = [l for j, l in enumerate(ours) if not k <= j <= end]
    # The rest of ours is the old per-field SWEEP_PERIOD body, which dechirp's handler replaces
    if not any('sweep_period' in l for l in rest):
        refuse(f'{path}: ours side is not the old SWEEP_PERIOD body')
    res = []
    for p in parts:
        res += p[1] if p[0] == 'text' else theirs
    anchor = [j for j, l in enumerate(res) if l.lstrip().startswith('case SWEEP_RATE:')]
    if len(anchor) != 1:
        refuse(f'{path}: cannot find a unique case SWEEP_RATE:')
    return res[:anchor[0]] + pilot + res[anchor[0]:]

def main():
    unmerged = {}
    for line in git('ls-files', '-u', '-z').split('\0'):
        if not line:
            continue
        meta, path = line.split('\t', 1)
        unmerged.setdefault(path, set()).add(int(meta.split()[2]))
    if not unmerged:
        refuse('no conflicts to resolve (is a merge in progress?)')
    unknown = sorted(p for p in unmerged if p not in RULES)
    if unknown:
        refuse('no recorded resolution for: ' + ', '.join(unknown))
    for path, stages in sorted(unmerged.items()):
        if not {2, 3} <= stages:
            refuse(f'{path}: not a content conflict (stages {sorted(stages)})')
    done = {}
    for path in sorted(unmerged): # resolve all before writing any: a refusal leaves the merge untouched
        with open(path) as f:
            parts = hunks(f.read())
        rule = RULES[path]
        res = {'union': union, 'includes': includes, 'cases': cases, 'makewords': makewords, 'radio_status': radio_status}[rule](path, parts)
        if any(l.startswith(('<<<<<<< ', '>>>>>>> ', '=======')) for l in res):
            refuse(f'{path}: markers left after resolution')
        done[path] = res
    for path, res in done.items():
        with open(path, 'w') as f:
            f.writelines(res)
        git('add', '--', path)
        print(f'resolve.py: {path}: {RULES[path]}')

if __name__ == '__main__':
    main()
