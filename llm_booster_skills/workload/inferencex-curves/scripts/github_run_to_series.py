#!/usr/bin/env python3
"""A GitHub Actions sweep run -> the same series JSON the plot scripts read.

Point it at the run (or job) URL of a CI sweep that uploads aiperf artifacts:

    github_run_to_series.py --url https://github.com/OWNER/REPO/actions/runs/123 --list
    github_run_to_series.py --url https://github.com/OWNER/REPO/actions/runs/123 \
        --gpus 8 --out ci_series.json

It downloads the run's artifacts, unpacks them, finds every
`profile_export_aiperf.json` inside, and reduces each to one point -- the exact
same conversion `aiperf_to_series.py` applies to a local sweep, so a CI run and a
local run can be plotted against each other without a second code path.

Authentication: artifact download requires a token even for public repositories,
and unauthenticated API calls are rate-limited to the point of uselessness. The
token is taken from --token, then $GITHUB_TOKEN, then $GH_TOKEN, then
`gh auth token`. With none of those, use --zip on an artifact you downloaded from
the run page by hand; that path needs no network at all.
"""

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from aiperf_to_series import point_from_case  # noqa: E402

API = "https://api.github.com"
# Artifact names worth unpacking when the user does not name one explicitly.
DEFAULT_PATTERNS = [
    "*aiperf*",
    "*agentic*",
    "*bench*",
    "*bmk*",
    "*conc*",
    "*profile*",
    "*result*",
    "*sweep*",
]


def parse_url(url):
    """OWNER/REPO/runs/RUN_ID[/job/JOB_ID] out of a run or job URL."""
    m = re.search(r"github\.com/([^/]+)/([^/]+)/actions/runs/(\d+)(?:/job/(\d+))?", url)
    if not m:
        sys.exit(
            f"cannot parse a run id out of {url!r}\n"
            "expected .../OWNER/REPO/actions/runs/<run id>[/job/<job id>]"
        )
    return m.group(1), m.group(2), m.group(3), m.group(4)


def find_token(explicit):
    if explicit:
        return explicit
    for var in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(var):
            return os.environ[var]
    if shutil.which("gh"):
        try:
            out = subprocess.run(
                ["gh", "auth", "token"], capture_output=True, text=True, timeout=20
            )
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except (subprocess.SubprocessError, OSError):
            pass
    return None


class StripAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """Artifact downloads 302 to blob storage, which rejects the GitHub token.

    urllib replays every header on a redirect, so the Authorization header
    follows the request to Azure and comes back as
    "InvalidAuthenticationInfo". Drop it whenever the host changes -- the
    redirect URL carries its own signature.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        if (
            urllib.parse.urlsplit(newurl).netloc
            != urllib.parse.urlsplit(req.full_url).netloc
        ):
            for store in ("headers", "unredirected_hdrs"):
                hdrs = getattr(new, store, None)
                if hdrs:
                    setattr(
                        new,
                        store,
                        {k: v for k, v in hdrs.items() if k.lower() != "authorization"},
                    )
        return new


_OPENER = urllib.request.build_opener(StripAuthOnRedirect)


def request(url, token, binary=False, timeout=180):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "inferencex-curves/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with _OPENER.open(
            urllib.request.Request(url, headers=headers), timeout=timeout
        ) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        body = e.read()[:300].decode("utf-8", "replace")
        hint = ""
        if e.code in (401, 403):
            hint = (
                "\nNo usable token. Set GITHUB_TOKEN, run `gh auth login`, or download the "
                "artifact zip from the run page and pass --zip."
            )
        elif e.code == 404:
            hint = "\n404 also means 'no access to this repo with this token'."
        sys.exit(f"HTTP {e.code} for {url}\n{body}{hint}")
    except urllib.error.URLError as e:
        sys.exit(
            f"cannot reach {url}: {e.reason}\n"
            f"(HTTPS_PROXY={os.environ.get('HTTPS_PROXY', '<unset>')})"
        )
    return raw if binary else json.loads(raw)


def list_artifacts(owner, repo, run_id, token):
    blob = request(
        f"{API}/repos/{owner}/{repo}/actions/runs/{run_id}/artifacts?per_page=100",
        token,
    )
    return blob.get("artifacts", [])


def select(artifacts, patterns):
    chosen = [
        a
        for a in artifacts
        if any(fnmatch.fnmatch(a["name"].lower(), p.lower()) for p in patterns)
    ]
    # A run whose artifact names match nothing we guessed is better handled by
    # taking everything than by silently producing an empty chart.
    return chosen or artifacts


def unpack(owner, repo, artifact, token, workdir):
    dest = workdir / re.sub(r"[^A-Za-z0-9._-]", "_", artifact["name"])
    dest.mkdir(parents=True, exist_ok=True)
    url = f"{API}/repos/{owner}/{repo}/actions/artifacts/{artifact['id']}/zip"
    print(
        f"  downloading {artifact['name']} "
        f"({artifact.get('size_in_bytes', 0) / 1e6:.1f} MB)",
        file=sys.stderr,
    )
    blob = request(url, token, binary=True)
    tmp = dest.with_suffix(".zip")
    tmp.write_bytes(blob)
    with zipfile.ZipFile(tmp) as zf:
        zf.extractall(dest)
    tmp.unlink()
    return dest


def cases_under(root):
    """Every directory holding aiperf_artifacts/profile_export_aiperf.json."""
    return sorted(
        {
            p.parent.parent
            for p in root.rglob("profile_export_aiperf.json")
            if p.parent.name == "aiperf_artifacts"
        }
    )


def describe(root, limit=12):
    """What the artifact actually contained -- printed when no cases were found."""
    names = sorted({p.name for p in root.rglob("*") if p.is_file()})
    print(
        f"  no aiperf exports here. {len(names)} distinct file name(s), first {limit}:",
        file=sys.stderr,
    )
    for n in names[:limit]:
        print(f"    {n}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", help="run or job URL")
    src.add_argument(
        "--zip",
        dest="zips",
        action="append",
        help="an artifact zip already on disk (repeatable, no token needed)",
    )
    ap.add_argument(
        "--gpus", type=int, help="GPUs serving in that run (divides throughput)"
    )
    ap.add_argument(
        "--artifact",
        action="append",
        default=[],
        help="artifact name or glob to unpack (repeatable); default: guess, "
        "else take everything",
    )
    ap.add_argument(
        "--token", help="GitHub token; else $GITHUB_TOKEN, $GH_TOKEN, `gh auth token`"
    )
    ap.add_argument("--workdir", help="where to unpack (default: a temp dir)")
    ap.add_argument("--keep", action="store_true", help="keep the unpacked artifacts")
    ap.add_argument(
        "--max-mb",
        type=float,
        default=512,
        help="refuse to download more than this in total (default 512)",
    )
    ap.add_argument("--label", help='"series" field written into each point')
    ap.add_argument("--out", help="output JSON (default: stdout)")
    ap.add_argument(
        "--list", action="store_true", help="show the run and its artifacts, then exit"
    )
    args = ap.parse_args()

    workdir = (
        Path(args.workdir)
        if args.workdir
        else Path(tempfile.mkdtemp(prefix="ci-sweep-"))
    )
    workdir.mkdir(parents=True, exist_ok=True)
    roots = []

    if args.url:
        owner, repo, run_id, job_id = parse_url(args.url)
        token = find_token(args.token)
        if not token:
            print(
                "! no token found; API calls will be rate-limited and artifact download "
                "will fail. See --help.",
                file=sys.stderr,
            )
        run = request(f"{API}/repos/{owner}/{repo}/actions/runs/{run_id}", token)
        print(
            f"{owner}/{repo} run {run_id}: {run.get('name')} "
            f"[{run.get('status')}/{run.get('conclusion')}] "
            f"branch {run.get('head_branch')} {run.get('created_at')}",
            file=sys.stderr,
        )
        artifacts = list_artifacts(owner, repo, run_id, token)

        if args.list:
            if not artifacts:
                print(
                    "no artifacts on this run -- the sweep results are probably only in the "
                    "job log, which this script does not parse.",
                    file=sys.stderr,
                )
            for a in artifacts:
                print(
                    f"  {a['id']:>12}  {a.get('size_in_bytes', 0) / 1e6:>8.1f} MB  "
                    f"{'expired' if a.get('expired') else 'ok':>7}  {a['name']}"
                )
            return
        if not artifacts:
            sys.exit("no artifacts on this run; nothing to convert")
        if args.gpus is None:
            sys.exit("--gpus is required (how many GPUs served that run)")

        chosen = select(artifacts, args.artifact or DEFAULT_PATTERNS)
        total_mb = sum(a.get("size_in_bytes", 0) for a in chosen) / 1e6
        print(
            f"  {len(chosen)} artifact(s) selected, {total_mb:.0f} MB", file=sys.stderr
        )
        if total_mb > args.max_mb:
            for a in chosen[:20]:
                print(
                    f"    {a.get('size_in_bytes', 0) / 1e6:>8.1f} MB  {a['name']}",
                    file=sys.stderr,
                )
            sys.exit(
                f"selection is {total_mb:.0f} MB, over --max-mb {args.max_mb}. Narrow it "
                f"with --artifact 'agentic_*conc[0-9]_*' (repeatable) or raise --max-mb."
            )

        for a in chosen:
            if a.get("expired"):
                print(f"  skipping expired artifact {a['name']}", file=sys.stderr)
                continue
            roots.append(unpack(owner, repo, a, token, workdir))
    else:
        if args.gpus is None:
            sys.exit("--gpus is required (how many GPUs served that run)")
        for z in args.zips:
            dest = workdir / Path(z).stem
            dest.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(z) as zf:
                zf.extractall(dest)
            roots.append(dest)

    points = []
    for root in roots:
        cases = cases_under(root)
        if not cases:
            describe(root)
            continue
        print(f"  {root.name}: {len(cases)} case(s)", file=sys.stderr)
        for case in cases:
            pt = point_from_case(case, args.gpus)
            if pt:
                if args.label:
                    pt["series"] = args.label
                pt["source"] = (
                    root.name if case.name == root.name else f"{root.name}/{case.name}"
                )
                points.append(pt)

    if not points:
        sys.exit(
            f"no aiperf cases found under {workdir}\n"
            "If this run publishes results some other way, unpack it by hand and feed the "
            "aiperf artifacts to aiperf_to_series.py."
        )

    points.sort(key=lambda p: p["conc"])
    blob = json.dumps(points, indent=1)
    if args.out:
        Path(args.out).write_text(blob + "\n")
        print(
            f"wrote {args.out}  ({len(points)} points: "
            f"conc {','.join(str(p['conc']) for p in points)})",
            file=sys.stderr,
        )
    else:
        print(blob)

    if args.keep or args.workdir:
        print(f"unpacked artifacts kept in {workdir}", file=sys.stderr)
    else:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
