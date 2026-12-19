#!/usr/bin/env python3
"""Check the tool table in README.md against the real test count of each tool.

The table has drifted twice: failover-budget said 34 when the suite had 53,
and cost-tag-validator said 9 when the suite had 9, then 20 after the entry
point was covered. A stale count in the portfolio is a small thing, but it is
the kind of small thing that makes a reader doubt the larger numbers.

This script reads the table, clones each tool, runs its own suite, and fails
if the numbers do not agree. It is meant to run in CI on a schedule.

Usage:
    python tools/check_tool_table.py [--owner rahmankhanjohn]

Exit code 0 when every count agrees, 1 otherwise.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

README = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       os.pardir, 'README.md')
TABLE_ROW = re.compile(
    r'^\|\s*\[([a-z0-9-]+)\]\(https://github\.com/[^/]+/([a-z0-9-]+)\)\s*\|'
    r'\s*[^|]*\|\s*(\d+)\s*\|\s*([A-Za-z]+)\s*\|')


def read_table(owner):
    """Return [(repo, claimed_count, language)] from the README tool table."""
    with open(README, encoding='utf-8') as handle:
        lines = handle.read().splitlines()

    rows = []
    for line in lines:
        match = TABLE_ROW.match(line.strip())
        if not match:
            continue
        repo, claimed, language = match.group(2), int(match.group(3)), match.group(4)
        if repo != match.group(1):
            continue
        rows.append((repo, claimed, language))
    return rows


def run(cmd, cwd=None, timeout=900):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=timeout)


def count_python_tests(dest):
    result = run([sys.executable, '-m', 'unittest', 'discover', '-p', 'test_*.py'],
                 cwd=dest)
    match = re.search(r'Ran (\d+) test', result.stderr + result.stdout)
    if not match:
        return None, (result.stderr + result.stdout)[-600:]
    return int(match.group(1)), None


def count_go_tests(dest):
    result = run(['go', 'test', './...', '-v'], cwd=dest)
    text = result.stdout + result.stderr
    names = re.findall(r'^--- PASS: (\w+)', text, re.M)
    if not names:
        return None, text[-600:]
    return len(names), None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--owner', default='rahmankhanjohn')
    args = parser.parse_args()

    rows = read_table(args.owner)
    if not rows:
        print('no rows found in the tool table')
        return 1

    print('tool table lists %d tools' % len(rows))
    print()

    workdir = tempfile.mkdtemp(prefix='tool-table-')
    problems = []

    try:
        for repo, claimed, language in rows:
            dest = os.path.join(workdir, repo)
            clone = run(['git', 'clone', '--depth', '1',
                         'https://github.com/%s/%s.git' % (args.owner, repo), dest],
                        timeout=600)
            if clone.returncode != 0:
                print('%-22s CLONE FAILED' % repo)
                problems.append((repo, 'clone failed'))
                continue

            if language.lower() == 'python':
                actual, detail = count_python_tests(dest)
            elif language.lower() == 'go':
                actual, detail = count_go_tests(dest)
            else:
                print('%-22s unknown language %s' % (repo, language))
                problems.append((repo, 'unknown language %s' % language))
                continue

            if actual is None:
                print('%-22s COULD NOT COUNT (%s)' % (repo, language))
                problems.append((repo, 'could not count: %s' % detail))
                continue

            mark = 'ok' if actual == claimed else 'MISMATCH'
            print('%-22s claimed %-4s actual %-4s %s' % (repo, claimed, actual, mark))
            if actual != claimed:
                problems.append((repo, 'table says %d, suite has %d' % (claimed, actual)))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    print()
    if problems:
        print('%d problem(s) with the tool table' % len(problems))
        for repo, detail in problems:
            print('  %-22s %s' % (repo, detail))
        return 1

    print('ALL TOOL TABLE COUNTS MATCH')
    return 0


if __name__ == '__main__':
    sys.exit(main())
