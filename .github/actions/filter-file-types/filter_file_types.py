"""Keep the listed files whose identify tags match the given file types.

Applies pre-commit's types, types_or and exclude_types logic (the Classifier
in pre_commit/commands/run.py) to a NUL-separated list of paths, using
identify's tags_from_path as pre-commit does.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence

from identify.identify import ALL_TAGS, tags_from_path


def parse_tags(text: str) -> frozenset[str]:
    """Split a space-separated list of tags."""
    return frozenset(text.split())


def read_names(path: str) -> list[bytes]:
    """Read the NUL-separated paths from the given file."""
    with open(path, "rb") as source:
        return [name for name in source.read().split(b"\0") if name]


def matches(
    tags: set[str],
    types: frozenset[str],
    types_or: frozenset[str],
    exclude_types: frozenset[str],
) -> bool:
    """Match the tags as pre-commit does for a hook."""
    return (
        tags >= types
        and (not types_or or bool(tags & types_or))
        and not tags & exclude_types
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Write the matching paths, each followed by a NUL, to the output."""
    parser = argparse.ArgumentParser(description=__doc__)
    # pre-commit's default types is [file]
    parser.add_argument("--types", default="file")
    parser.add_argument("--types-or", default="")
    parser.add_argument("--exclude-types", default="")
    parser.add_argument("input", help="NUL-separated list of paths to read")
    parser.add_argument("output", help="file to write the kept paths to")
    args = parser.parse_args(argv)

    types = parse_tags(args.types)
    types_or = parse_tags(args.types_or)
    exclude_types = parse_tags(args.exclude_types)

    # pre-commit refuses a hook with a tag identify does not know
    unknown = sorted((types | types_or | exclude_types) - ALL_TAGS)
    if unknown:
        print(
            f"::error::Unknown identify tag(s): {' '.join(unknown)}",
            file=sys.stderr,
        )
        return 1

    # pre-commit leaves out a path that does not exist (os.path.lexists)
    selected = [
        name
        for name in read_names(args.input)
        if os.path.lexists(name)
        and matches(
            tags_from_path(os.fsdecode(name)),
            types,
            types_or,
            exclude_types,
        )
    ]

    with open(args.output, "wb") as target:
        target.write(b"".join(name + b"\0" for name in selected))

    return 0


if __name__ == "__main__":
    sys.exit(main())
