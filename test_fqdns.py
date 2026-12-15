#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
    test_fqdns.py - v0.3.0

        usage: python test_fqdns.py

    Checks how fqdns.py parses EdgeOS configuration lines and how it decides
    which addresses to add and to delete.

    Runs on the machine you develop on, not on the router: it only needs a
    Python interpreter and the ability to resolve 'localhost'. No DNS query
    leaves the host, so the results do not depend on the network.
"""

import os
import re
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, 'fqdns.py')

# Shorthand for the EdgeOS command prefix every configuration line carries.
G = 'set firewall group address-group '

# A group that already holds two addresses, as 'show configuration commands'
# would report it.
EXISTING = G + 'FQDN-Test address 127.0.0.1\n' + G + 'FQDN-Test address 127.0.0.2'

results = []


def run_script(args):
    """Run fqdns.py and return (stdout, stderr, returncode)."""
    proc = subprocess.Popen(
        [sys.executable, SCRIPT] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        )
    out, err = proc.communicate()
    # Python 3 hands back bytes, Python 2.7 hands back str
    if not isinstance(out, str):
        out = out.decode('utf-8', 'replace')
        err = err.decode('utf-8', 'replace')
    return out, err, proc.returncode


def check(label, got, expected):
    ok = sorted(got) == sorted(expected)
    results.append(ok)
    print('%-48s %s' % (label, 'PASS' if ok else 'FAIL'))
    if not ok:
        print('    expected: %s' % sorted(expected))
        print('    got     : %s' % sorted(got))


def check_commands(label, desc, addr, expected):
    """Assert on the configuration lines the script prints on stdout."""
    out, err, rc = run_script([desc, addr])
    if rc != 0:
        results.append(False)
        print('%-48s FAIL (exit %d)' % (label, rc))
        print('    stderr: %s' % err.strip()[-400:])
        return
    check(label, [l.strip() for l in out.splitlines() if l.strip()], expected)


def check_lookups(label, desc, expected):
    """Assert on which FQDNs the script actually tried to resolve.

    Used for the parsing tests, so that they do not depend on those names
    resolving, or even existing.
    """
    out, err, rc = run_script(['--debug', desc, ''])
    found = re.findall(r"get_hostnames\(fqdn = '([^']*)'\)", err)
    check(label, found, expected)


###
### Splitting the input into commands
###
# The wrapper passes one command per line...
check_commands(
    'multi-line input, as the wrapper passes it',
    G + 'FQDN-A description FQDN-localhost\n' + G + 'FQDN-B description FQDN-localhost', '',
    [G + 'FQDN-A address 127.0.0.1', G + 'FQDN-B address 127.0.0.1'])

# ...but a hand-written call may put everything on one line.
check_commands(
    'single-line input, as the CLI example passes it',
    G + 'FQDN-A description FQDN-localhost ' + G + 'FQDN-B description FQDN-localhost', '',
    [G + 'FQDN-A address 127.0.0.1', G + 'FQDN-B address 127.0.0.1'])

# An FQDN may itself start with 'set', and must not be read as a new command.
check_lookups(
    "FQDN starting with 'set', after a comma and a space",
    G + "FQDN-T description 'FQDN-localhost, setup.example.com'",
    ['localhost', 'setup.example.com'])

check_lookups(
    "FQDN starting with 'set', directly after a comma",
    G + 'FQDN-T description FQDN-localhost,setup.example.com',
    ['localhost', 'setup.example.com'])

###
### Reading the description
###
# EdgeOS quotes a description that contains spaces, so it then spans several
# whitespace-separated words.
check_lookups(
    'quoted description holding several FQDNs',
    G + "FQDN-T description 'FQDN-a.example.com, b.example.com'",
    ['a.example.com', 'b.example.com'])

check_commands(
    'quoted description holding a single FQDN',
    G + "FQDN-T description 'FQDN-localhost'", '',
    [G + 'FQDN-T address 127.0.0.1'])

# Only descriptions carrying the prefix are ours to manage.
check_lookups(
    'description without the prefix is ignored',
    G + 'FQDN-T description something-else', [])

###
### Malformed or empty input
###
check_commands('empty input, as on a fresh install', '', '', [])
check_commands('description keyword without a value', G + 'FQDN-T description', '', [])

###
### Resolving and reconciling
###
# Several FQDNs resolving to the same address must yield one command.
check_commands(
    'two FQDNs resolving to the same address are de-duplicated',
    G + 'FQDN-T description FQDN-localhost,localhost', '',
    [G + 'FQDN-T address 127.0.0.1'])

# An address the FQDNs no longer resolve to is deleted.
check_commands(
    'address no longer resolved is deleted',
    G + 'FQDN-Test description FQDN-localhost', EXISTING,
    ['delete firewall group address-group FQDN-Test address 127.0.0.2'])

# But a DNS failure must not empty the group: better a stale address than a
# firewall rule that silently stops matching.
check_commands(
    'failed lookup keeps the addresses of the group',
    G + 'FQDN-Test description FQDN-nx.invalid', EXISTING, [])

check_commands(
    'one failed lookup of several keeps the addresses',
    G + 'FQDN-Test description FQDN-localhost,nx.invalid', EXISTING, [])

print('')
print('%d of %d checks passed.' % (results.count(True), len(results)))
sys.exit(0 if all(results) else 1)
