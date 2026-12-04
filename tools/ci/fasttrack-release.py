"""Prepare Fast Track assets from the release plan and publish the verified pair."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


TEMP = Path(os.environ["RUNNER_TEMP"])
NAMES = ("install.sh", "website.tar.gz")


def receipt(directory, commit):
    return {"commit": commit, "files": {
        name: "sha256:" + hashlib.sha256((directory / name).read_bytes()).hexdigest()
        for name in NAMES
    }}


def release_url(version):
    return f'{os.environ["GITHUB_SERVER_URL"]}/{os.environ["GITHUB_REPOSITORY"]}/releases/download/{version}'


def build(version, commit):
    directory = TEMP / "fasttrack" / version
    # Run main's builder. The selected Git objects are read as data.
    subprocess.run(["tools/build-fasttrack", "--ref", commit, "--base-url", release_url(version), "--output", directory], check=True)
    return receipt(directory, commit)


def prepare(verify):
    expected = json.loads(os.environ["QUALIFIED_ASSETS"]) if verify else {}
    prepared = {}
    for line in (TEMP / "plan").read_text().splitlines():
        version, commit, state = line.split()
        newest = version == os.environ["NEWEST"]
        if not newest and state != "tagged":
            continue
        if subprocess.run(["git", "cat-file", "-e", f"{commit}:fasttrack/install.sh"],
                          stderr=subprocess.DEVNULL).returncode:
            continue
        try:
            identity = build(version, commit)
            if verify and expected.get(version) != identity:
                raise ValueError("the assets differ from the read-only qualification")
            prepared[version] = identity
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            if newest:
                raise
            print(f"::warning::{version}: unable to prepare the older release assets: {error}", file=sys.stderr)
    if verify:
        (TEMP / "verified-fasttrack.json").write_text(json.dumps(prepared))
    else:
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print("assets=" + json.dumps(prepared, separators=(",", ":")), file=output)


def missing_assets(version, release, identity):
    files = identity["files"]
    present = set()
    invalid = []
    for asset in release["assets"]:
        name = asset["name"]
        if name not in files or asset["state"] != "uploaded" or asset.get("digest") != files[name]:
            invalid.append(name)
        present.add(name)
    missing = [name for name in NAMES if name not in present]
    problems = []
    if invalid:
        problems.append("unexpected or mismatched release asset: " + ", ".join(invalid))
    if missing and not release["isDraft"]:
        problems.append("the published release is missing a qualified asset: " + ", ".join(missing))
    if problems:
        if not release["isDraft"]:
            if missing:
                digests = ", ".join(f"{name} ({files[name]})" for name in missing)
                problems.append(
                    "If the release permits adding missing files, rebuild from the verified commit:\n"
                    f"  tools/build-fasttrack --ref {identity['commit']} --base-url {release_url(version)} "
                    f"--output dist/{version}\nVerify and upload only the missing files matching {digests}. Then rerun Release."
                )
            problems.append("Publish a new release for corrections to existing assets or if the release is immutable.")
        raise ValueError(f"{version}: " + "\n".join(problems))
    return [TEMP / "fasttrack" / version / name for name in missing]


def verify_public(version, commit):
    identity = build(version, commit)
    result = subprocess.check_output(["gh", "release", "view", version, "--json", "tagName,isDraft,isPrerelease,assets"])
    release = json.loads(result)
    if release["tagName"] != version or release["isDraft"] or release["isPrerelease"]:
        raise ValueError(f"{version}: published release metadata mismatch")
    missing_assets(version, release, identity)


def publish(version, commit):
    directory = TEMP / "fasttrack" / version
    identity = receipt(directory, commit)
    if json.loads((TEMP / "verified-fasttrack.json").read_text()).get(version) != identity:
        raise ValueError(f"{version}: release assets have not been verified")
    tagged = subprocess.check_output(["git", "rev-parse", f"refs/tags/{version}^{{commit}}"], text=True).strip()
    if tagged != commit:
        raise ValueError(f"{version}: tag differs from the qualified commit")
    notes = TEMP / "notes" / f"{version}.md"
    latest = "--latest" if version == os.environ["NEWEST"] else "--latest=false"
    fields = "tagName,isDraft,isPrerelease,name,body,assets"
    view = subprocess.run(["gh", "release", "view", version, "--json", fields], capture_output=True, text=True)
    if view.returncode:
        subprocess.run(["gh", "release", "create", version, "--verify-tag", latest, "--title", version,
                        "--notes-file", notes, *(directory / name for name in NAMES)], check=True)
        return

    release = json.loads(view.stdout)
    if (release["tagName"] != version or release["name"] != version or release["isPrerelease"]
            or release["body"].rstrip() != notes.read_text().rstrip()):
        raise ValueError(f"{version}: existing release metadata differs from the plan")
    missing = missing_assets(version, release, identity)
    if release["isDraft"]:
        if missing:
            subprocess.run(["gh", "release", "upload", version, *missing], check=True)
        subprocess.run(["gh", "release", "edit", version, "--draft=false", latest], check=True)


if __name__ == "__main__":
    try:
        if sys.argv[1] == "publish":
            publish(*sys.argv[2:])
        elif sys.argv[1] == "verify-public":
            verify_public(*sys.argv[2:])
        elif sys.argv[1] in ("prepare", "verify"):
            prepare(verify=sys.argv[1] == "verify")
        else:
            raise SystemExit("Expected prepare, verify, verify-public or publish")
    except (OSError, subprocess.CalledProcessError, ValueError) as failure:
        raise SystemExit(str(failure))
