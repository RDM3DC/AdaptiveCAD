"""Read-only developer context from a separate, explicitly pinned archive.

This optional tool is not part of the CAD kernel or GUI.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PIN = re.compile(r"[0-9a-f]{40}\Z")
MODULES = (
    "agent_query.cjs", "agent_index.cjs", "agent_session.cjs",
    "persistent_index.cjs", "private_storage.cjs", "decode.cjs",
    "core.cjs", "passages.cjs", "associative.cjs", "multiscale.cjs",
    "evidence.cjs", "blind.cjs", "team_sync.cjs", "ingest_record.cjs",
)
# No shell, no user-provided program source, no remote fetch or implicit install.
HISTORY_CHECK = (
    'const t=require(process.argv[1]);'
    't.history(t.gitAt(process.argv[2]),process.argv[3],process.argv[4]);'
)
MAX_REQUEST = 2 * 1024 * 1024
MAX_OUTPUT = 2 * 1024 * 1024


class MemoryError(Exception):
    """A refused or invalid developer-memory operation."""


def invoke(args, cwd, timeout=120):
    env = os.environ.copy()
    env.pop("NODE_OPTIONS", None)
    env.pop("NODE_PATH", None)
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    result = subprocess.run(
        [str(a) for a in args], cwd=cwd, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=timeout, check=False,
    )
    if result.returncode:
        raise MemoryError("local Git or archive command failed")
    return result.stdout


def git(root, *args):
    return invoke(["git", "--no-replace-objects", "-C", root, *args], root)


def pin(value):
    if not isinstance(value, str) or PIN.fullmatch(value) is None:
        raise MemoryError("exact lowercase commit SHA required")


def head(root):
    if Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").strip())).resolve() != root:
        raise MemoryError("checkout root required")
    return git(root, "rev-parse", "HEAD").decode("ascii").strip()


def outside(file, roots):
    if any(file == r or r in file.parents for r in roots):
        raise MemoryError("request, index and output must be outside both repositories")


def read_limited(file, limit):
    with file.open("rb") as stream:
        result = stream.read(limit + 1)
    if len(result) > limit:
        raise MemoryError("file too large")
    return result


def decode_source(data):
    if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        raise MemoryError("unsupported source encoding")
    encoding = ("utf-16-le" if data.startswith(b"\xff\xfe") else
                "utf-16-be" if data.startswith(b"\xfe\xff") else "utf-8")
    text = data.decode(encoding, errors="strict")  # preserve BOM like archive decoder
    if "\x00" in text:
        raise MemoryError("NUL in source")
    return text


def validate_request(data):
    obj = json.loads(decode_source(data))
    if not isinstance(obj, dict) or set(obj) != {"version", "questions"} or type(obj["version"]) is not int or obj["version"] != 1:
        raise MemoryError("invalid request")
    qs = obj["questions"]
    if not isinstance(qs, list) or not 1 <= len(qs) <= 32:
        raise MemoryError("invalid request count")
    ids = []
    for row in qs:
        if not isinstance(row, dict) or set(row) != {"id", "query"}:
            raise MemoryError("question-only request required")
        i, q = row["id"], row["query"]
        if not isinstance(i, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", i) or i in ids:
            raise MemoryError("invalid request ID")
        if not isinstance(q, str) or not q.strip() or len(q.encode("utf-16-le")) > 8000:
            raise MemoryError("invalid query")
        ids.append(i)
    return ids


def verify_result(data, archive, revision, method, ids):
    obj = json.loads(data)
    if (not isinstance(obj, dict) or obj.get("version") != 1 or
            obj.get("revision") != revision or obj.get("method") != method or
            obj.get("limit") != 12 or obj.get("budgetBytes") != 16384):
        raise MemoryError("invalid result identity")
    rows = obj.get("results")
    if not isinstance(rows, list) or len(rows) != len(ids):
        raise MemoryError("invalid result count")
    cached = {}
    total_bytes = 0
    for row, expected in zip(rows, ids):
        if row.get("id") != expected:
            raise MemoryError("result ID mismatch")
        packet = row["packet"]
        if packet.get("version") != 1 or packet.get("revision") != revision or packet.get("offsetUnit") != "UTF-16":
            raise MemoryError("invalid packet identity")
        size = len(json.dumps(packet, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        if type(row.get("bytes")) is not int or row["bytes"] != size or size > 16384:
            raise MemoryError("invalid packet byte budget")
        total_bytes += size
        sources = packet.get("sources")
        if not isinstance(sources, list) or len(sources) > 12:
            raise MemoryError("invalid source count")
        seen = set()
        for s in sources:
            p = s["path"]
            if (not isinstance(p, str) or not p or p.startswith(("-", "/")) or
                    "\\" in p or "\x00" in p or any(x in ("", ".", "..") for x in p.split("/")) or
                    p.startswith("research_memory/") or p in seen):
                raise MemoryError("invalid evidence path")
            seen.add(p)
            if p not in cached:
                raw = git(archive, "show", revision + ":" + p)
                cached[p] = (hashlib.sha256(raw).hexdigest(), decode_source(raw).encode("utf-16-le"))
            digest, utf16 = cached[p]
            a, b = s["startOffset"], s["endOffset"]
            if (s["sha256"] != digest or type(a) is not int or type(b) is not int or
                    not 0 <= a < b <= len(utf16) // 2 or b - a > 1000 or
                    utf16[2*a:2*b].decode("utf-16-le", errors="strict") != s["body"]):
                raise MemoryError("evidence hash or exact span mismatch")
    return {"queries": len(ids), "packetBytes": total_bytes, "uniqueSources": len(cached)}


def run_context(cad, archive, cad_revision, archive_revision, method,
                request, output, index=None, *, release):
    pin(cad_revision)
    pin(archive_revision)
    pin(release)
    if method not in ("associative", "observer"):
        raise MemoryError("explicit method required")
    cad, archive = Path(cad).resolve(strict=True), Path(archive).resolve(strict=True)
    if cad == archive or cad in archive.parents or archive in cad.parents:
        raise MemoryError("separate checkouts required")
    if head(cad) != cad_revision or head(archive) != archive_revision:
        raise MemoryError("checkout revision mismatch")
    # Require exact approved executable bytes, not just a matching branch name.
    for name in MODULES:
        relative = "research_memory/" + name
        file = archive / relative
        if file.resolve(strict=True) != file or not file.is_file():
            raise MemoryError("unsafe archive module")
        approved = git(archive, "show", release + ":" + relative)
        if file.read_bytes() != approved:
            raise MemoryError("archive module differs from approved release")
    # History validation is read-only and uses the pinned release's own validator.
    invoke(["node", "-e", HISTORY_CHECK, archive / "research_memory/team_sync.cjs",
            archive, release, archive_revision], archive)
    request = Path(request).resolve(strict=True)
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise MemoryError("output already exists")
    output = output.parent.resolve(strict=True) / output.name
    outside(request, (cad, archive))
    outside(output, (cad, archive))
    if not request.is_file():
        raise MemoryError("regular request file required")
    request_data = read_limited(request, MAX_REQUEST)
    ids = validate_request(request_data)
    if index is None:
        args = [archive / "research_memory/agent_query.cjs", archive_revision,
                method, request, output]
    else:
        index = Path(index).resolve(strict=True)
        outside(index, (cad, archive))
        args = [archive / "research_memory/agent_index.cjs", "query", archive_revision,
                method, index, request, output]
    invoke(["node", "--max-old-space-size=4096", *args], archive, timeout=300)
    if (head(cad) != cad_revision or head(archive) != archive_revision or
            read_limited(request, MAX_REQUEST) != request_data):
        raise MemoryError("checkout or request changed during query")
    data = read_limited(output, MAX_OUTPUT)
    stats = verify_result(data, archive, archive_revision, method, ids)
    return {"cadRevision": cad_revision, "archiveRevision": archive_revision,
            "archiveRelease": release, "method": method, "cached": index is not None,
            "requestSHA256": hashlib.sha256(request_data).hexdigest(),
            "outputSHA256": hashlib.sha256(data).hexdigest(), **stats}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--archive-release", required=True)
    parser.add_argument("--cad-revision", required=True)
    parser.add_argument("--archive-revision", required=True)
    parser.add_argument("--method", required=True, choices=("associative", "observer"))
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--index", type=Path)
    args = parser.parse_args()
    try:
        result = run_context(Path(__file__).resolve().parents[1], args.archive,
                             args.cad_revision, args.archive_revision,
                             args.method, args.request, args.out, args.index, release=args.archive_release)
        print(json.dumps(result, sort_keys=True))
    except (MemoryError, OSError, ValueError, KeyError, TypeError, AttributeError,
            subprocess.TimeoutExpired):
        print("Research context refused or failed. Check pins, approved modules, "
              "local storage, request and evidence; do not use a failed output.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
