"""Adaptive response handling: FULL_REPLACEMENT (one fenced file) or PATCH (search/replace hunks against a named base).

A patch is only ever turned into a complete candidate file on the server, against the exact code that was sent to
the model. A stale base, a missing anchor or an ambiguous anchor rejects the patch; nothing is applied partially."""
from __future__ import annotations

import re

PATCH_MIN_LINES = 40      # below this a full file is cheaper and safer than patch metadata
HUNK = re.compile(r"<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n?>>>>>>> REPLACE", re.S)
PATCH_BLOCK = re.compile(r"```patch(?:[ \t]+base=([0-9a-f]{6,64}))?[ \t]*\n(.*?)```", re.S)


class PatchError(Exception):
    pass


def response_mode_for(code: str) -> str:
    return "PATCH" if code.count("\n") + 1 >= PATCH_MIN_LINES else "FULL_REPLACEMENT"


def instruction(mode: str, sha12: str, fence: str) -> str:
    if mode == "PATCH":
        return (f"Response format: the file is long, so prefer a focused patch. Return ONE ```patch base={sha12} block containing one or more hunks of the form\n"
                "<<<<<<< SEARCH\n(exact existing lines, unique in the file)\n=======\n(replacement lines)\n>>>>>>> REPLACE\n"
                f"If the change touches most of the file, return the complete file in one ```{fence} block instead.")
    return f"Response format: return the complete updated file in ONE ```{fence} block."


def extract_patch(text: str):
    m = PATCH_BLOCK.search(text)
    if not m:
        return None
    hunks = [(a, b) for a, b in HUNK.findall(m.group(2))]
    return {"base": m.group(1), "hunks": hunks}


def apply_patch(code: str, patch: dict, base_sha: str) -> str:
    if not patch["hunks"]:
        raise PatchError("The patch contains no valid SEARCH/REPLACE hunk.")
    if patch["base"] and not base_sha.startswith(patch["base"]):
        raise PatchError("The patch was written against a different code revision.")
    out = code
    for i, (search, replace) in enumerate(patch["hunks"], 1):
        n = out.count(search)
        if not search.strip() or n != 1:
            raise PatchError(f"Hunk {i} does not match the code exactly once (found {n} places).")
        out = out.replace(search, replace, 1)
    if "def solve" not in out and "function solve" not in out:
        raise PatchError("The patched file no longer defines solve(payload).")
    return out if out.endswith("\n") else out + "\n"
