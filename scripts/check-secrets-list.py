#!/usr/bin/env python3
"""Fail when a repository's `secret-names.yaml` breaks the BeeBaby secrets contract.

Usage:
  check-secrets-list.py [REPO_ROOT ...]

For each root (default `.`) the gate reads `secret-names.yaml` at the root. A
root without the file declares a project with no secrets, which passes.
beebaby-infra's `docs/contracts.md` describes the format, and the gate refuses
what `beebaby-deploy` refuses:

    secrets:
      - name: TELEGRAM_BOT_TOKEN
        for: [service]
        description: The bot token that the relay sends with.

* The top-level key is `secrets`, and each entry starts with `  - name: NAME`.
* Each entry has a `for` list of consumers: `service`, `worker`, or `ci-org`.
* A `service` or `worker` name is an environment variable: uppercase letters,
  digits, and underscores, starting with a letter or an underscore.
* A `ci-org` name is a Woodpecker organization secret: lowercase letters,
  digits, and underscores, starting with a letter or an underscore. So
  `ci-org` never shares an entry with `service` or `worker`.
* Other `    key: value` lines are extras, but no entry has a `value` key,
  because the file holds names only.
* A name appears once.

PyYAML is not in the CI images, so the gate reads the line format directly,
the same way the deployment command does.

Output and exit codes:
  0  Every list passes, or no root has one. Prints one summary line to stdout.
  1  A list breaks the format. Prints one line per list to stderr.
  2  A root is not a directory.
"""
import argparse
import re
import sys
from pathlib import Path

FILENAME = "secret-names.yaml"
CONSUMERS = ("service", "worker", "ci-org")
ENVIRONMENT_NAME = re.compile(r"[A-Z_][A-Z0-9_]*\Z")
CI_ORG_NAME = re.compile(r"[a-z_][a-z0-9_]*\Z")
EXTRA = re.compile(r"    ([a-z_]+):(.*)\Z")


class ListError(ValueError):
    """A `secret-names.yaml` text breaks the contract format."""


def check_entry(name, consumers):
    if not consumers:
        raise ListError(f"{FILENAME} gives {name} no for list")
    if "ci-org" in consumers:
        if len(consumers) > 1:
            raise ListError(f"{FILENAME} gives {name} ci-org with another consumer")
        if not CI_ORG_NAME.fullmatch(name):
            raise ListError(f"{FILENAME} gives the ci-org name {name} uppercase letters")
    elif not ENVIRONMENT_NAME.fullmatch(name):
        raise ListError(f"{FILENAME} gives the {consumers[0]} name {name} lowercase letters")


def parse(text):
    """Return each (name, consumers) pair in file order. Raises `ListError`."""
    entries = []
    seen = False
    name = None
    consumers = ()
    for number, line in enumerate(text.splitlines(), 1):
        line = line.rstrip("\r")
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if re.fullmatch(r"secrets:[ ]*", line):
            seen = True
            continue
        if not seen:
            raise ListError(f"{FILENAME} line {number} comes before the secrets key")
        if line.startswith("  - name: "):
            if name is not None:
                check_entry(name, consumers)
                entries.append((name, consumers))
            name = line[len("  - name: "):].rstrip(" ")
            consumers = ()
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                raise ListError(f"{FILENAME} line {number} holds an invalid name")
            if any(prior == name for prior, _ in entries):
                raise ListError(f"{FILENAME} lists {name} twice")
            continue
        if line.startswith("    for: "):
            if name is None:
                raise ListError(f"{FILENAME} line {number} has no name above it")
            value = line[len("    for: "):].rstrip(" ")
            if value.startswith("[") and value.endswith("]"):
                value = value[1:-1]
            parts = tuple(part.strip() for part in value.split(","))
            for part in parts:
                if part not in CONSUMERS:
                    raise ListError(f"{FILENAME} gives {name} the unknown consumer {part}")
            consumers = parts
            continue
        extra = EXTRA.fullmatch(line)
        if extra:
            if extra.group(1) == "value":
                raise ListError(f"{FILENAME} line {number} holds a value, and the list holds names only")
            continue
        raise ListError(f"{FILENAME} line {number} is not a secrets entry")
    if name is not None:
        check_entry(name, consumers)
        entries.append((name, consumers))
    return entries


def names_for(entries, consumer):
    """Return the names whose `for` list holds `consumer`, in list order."""
    return [name for name, consumers in entries if consumer in consumers]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Fail when secret-names.yaml breaks the BeeBaby secrets contract.")
    parser.add_argument("roots", nargs="*", metavar="REPO_ROOT", default=["."])
    args = parser.parse_args(argv)
    for root in args.roots:
        if not Path(root).is_dir():
            print(f"check-secrets-list: {root}: not a directory", file=sys.stderr)
            return 2
    lists = names = 0
    problems = []
    for root in args.roots:
        path = Path(root) / FILENAME
        if not path.is_file():
            continue
        lists += 1
        try:
            names += len(parse(path.read_text(encoding="utf-8")))
        except (ListError, UnicodeDecodeError) as error:
            problems.append(f"check-secrets-list: {path}: {error}")
    if problems:
        for line in problems:
            print(line, file=sys.stderr)
        return 1
    print(f"check-secrets-list: {lists} list(s) name {names} secret(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
