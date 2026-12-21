#!/usr/bin/env python3
"""Check that radiod's RX888 log lines still parse with sigmond's integrity parser.

  hamsci/rate-line-check.py [--src SRC_DIR] [--sigmond SIGMOND_LIB]

It lifts the format strings of the once-a-minute rate line and the FX3 counter
line out of src/rx888.c, prints them from a small C program (the same printf
radiod uses) in the C locale and in en_US.UTF-8 (thousands separators, as some
stations print), and feeds each line to sigmond.integrity.parse_line.  It exits
1 when a line fails to parse or parses to the wrong values.

en_US.UTF-8 need not be installed: the script builds it with localedef into a
temporary directory when the system lacks it.
"""
import argparse, os, re, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument('--src', default=os.path.join(here, '..', 'src'))
ap.add_argument('--sigmond', default=os.path.expanduser('~/hamsci/repos/sigmond/lib'))
args = ap.parse_args()
sys.path.insert(0, args.sigmond)
from sigmond.integrity import parse_line  # noqa: E402

code = open(os.path.join(args.src, 'rx888.c')).read()

def fmt_after(marker):
    """The concatenated string literals of the fprintf whose format holds marker."""
    i = code.index(marker)
    start = code.rindex('fprintf(stderr,', 0, i) + len('fprintf(stderr,')
    lits, j = [], start
    while True:
        m = re.compile(r'\s*("(?:[^"\\]|\\.)*"|PRIu32)').match(code, j)
        if not m:
            break
        lits.append(m.group(1))
        j = m.end()
    return ' '.join(lits)

RATE = fmt_after('RX888 measured sample rate: ')
FX3 = fmt_after('RX888 FX3 reports PIB errors')

# (format, C arguments, expected parse) for each case
cases = [
    (RATE, '129601187.2, 129600000.0, 9.16, "+29667", "+0", "+0", 0ULL, "n/a", "n/a"',
     dict(kind='rate', rate_hz=129601187.2, nominal_hz=129600000.0, ppm=9.16, xfers_ok=29667,
          xfers_failed=0, xfers_short=0, missing_samples=0, fx3_pib=None, fx3_dma_ppm=None)),
    (RATE, '129598433.9, 129600000.0, -12.08, "+29660", "+2", "+1", 1296000ULL, "+0", "   -12.07 ppm"',
     dict(kind='rate', rate_hz=129598433.9, ppm=-12.08, xfers_failed=2, xfers_short=1,
          missing_samples=1296000, fx3_pib=0, fx3_dma_ppm=-12.07)),
    (RATE, '64800000.0, 64800000.0, 0.0, "+14830", "+0", "+0", 0ULL, "+4294967295", "    +0.03 ppm"',
     dict(kind='rate', fx3_pib=4294967295, fx3_dma_ppm=0.03)),
    (RATE, '127676196.2, 129600000.0, -14844.17, "+29225", "+12", "+3", 4194304ULL, "+0", "-14844.20 ppm"',
     dict(kind='rate', ppm=-14844.17, xfers_ok=29225, xfers_failed=12, xfers_short=3,
          missing_samples=4194304, fx3_pib=0, fx3_dma_ppm=-14844.20)),
    (FX3, '3u, 0x1234u, 0u, 7u, " (CHANGED: firmware reset)", "FX3 OVERFLOW: ADC samples dropped before USB"',
     dict(kind='fx3', pib=3, faults=0, boot=7, reset=True)),
    (FX3, '0u, 0u, 2u, 7u, "", "investigate"',
     dict(kind='fx3', pib=0, faults=2, boot=7, reset=False)),
]

tmp = tempfile.mkdtemp()
env = dict(os.environ)
locales = subprocess.run(['locale', '-a'], capture_output=True, text=True).stdout.lower()
if 'en_us.utf8' not in locales:
    subprocess.run(['localedef', '-i', 'en_US', '-f', 'UTF-8', os.path.join(tmp, 'en_US.UTF-8')],
                   check=True, capture_output=True)
    env['LOCPATH'] = tmp

body = '\n'.join(f'  fprintf(stdout,{f},{a});' for f, a, _ in cases)
c = f'''#include <stdio.h>
#include <locale.h>
#include <inttypes.h>
int main(void){{
  setlocale(LC_ALL,"");
{body}
  return 0;
}}
'''
with open(os.path.join(tmp, 'fmt.c'), 'w') as f:
    f.write(c)
exe = os.path.join(tmp, 'fmt')
r = subprocess.run(['cc', '-Wall', '-Wextra', '-Wformat=2', '-Werror', '-o', exe, os.path.join(tmp, 'fmt.c')],
                   capture_output=True, text=True)
if r.returncode:
    print(r.stderr); sys.exit('rate-line-check: the format strings do not compile with their arguments')

bad = 0
for loc in ('C', 'en_US.UTF-8'):
    out = subprocess.run([exe], env=dict(env, LC_ALL=loc), capture_output=True, text=True, check=True).stdout
    lines = out.splitlines()
    assert len(lines) == len(cases), lines
    for line, (_, _, want) in zip(lines, cases):
        got = parse_line('radiod[123]: ' + line)
        ok = got is not None and all(
            abs(got[k] - v) < 1e-6 if isinstance(v, float) else got[k] == v for k, v in want.items())
        print(('ok   ' if ok else 'FAIL ') + f'[{loc}] {line}')
        if not ok:
            print(f'     parsed: {got}')
            bad += 1
if bad:
    sys.exit(f'rate-line-check: {bad} line(s) failed')
print('rate-line-check: all lines parse')
