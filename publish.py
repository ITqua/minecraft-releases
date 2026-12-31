#!/usr/bin/env python3
"""Publish a release: GitHub release with a zip and the single files, then releases.json (read by ameth.me/mc and FreeLauncher).

Put the new build (exactly one jar) into the project's release/ folder, then:

  python publish.py pragmatico 0.1.3 --uk "..." --pl "..." --en "..."   (repeat --uk/--pl/--en for more lines)
  python publish.py pragmatico 0.1.3 ... --dry-run   builds the zip and prints the entry, changes and uploads nothing

Publishing the same version again replaces its files and its entry. Needs `gh` logged in with write access to REPO.
"""
import argparse, datetime, hashlib, json, pathlib, re, subprocess, sys, tempfile, zipfile

REPO = "ITqua/minecraft-releases"
HERE = pathlib.Path(__file__).resolve().parent
# id (= page name on the site): project folder next to this one, zip name, files for the zip besides the jar
PRODUCTS = {
    "pragmatico": ("pragmatico", "pragmatico.zip", []),
    "mob-backports": ("backports", "mob-backports-forge-1.20.1.zip", []),
    "reimagined-intro": ("modport/intro", "reimagined-intro-forge-1.20.1.zip", ["LICENSE-reimagined-intro.txt"]),
    "free-launcher": ("freelauncher", "FreeLauncher.zip", ["FreeLauncher.exe", "SHA256SUMS.txt"]),
}


def run(*cmd):
    subprocess.run(cmd, cwd=HERE, check=True)


def asset(tag, path, algo):
    data = path.read_bytes()
    return {"url": f"https://github.com/{REPO}/releases/download/{tag}/{path.name}", "size": len(data),
            algo: hashlib.new(algo, data).hexdigest()}


def manifest_version(jar):
    with zipfile.ZipFile(jar) as z:
        m = re.search(r"^Implementation-Version: (\S+)", z.read("META-INF/MANIFEST.MF").decode(), re.M)
    return m and m[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("product", choices=PRODUCTS)
    ap.add_argument("version")
    for l in ("uk", "pl", "en"):
        ap.add_argument("--" + l, action="append", required=True, help=f"change note ({l}, repeatable)")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    folder, zip_name, extra = PRODUCTS[a.product]
    release = HERE.parent / folder / "release"
    jars = list(release.glob("*.jar"))
    if len(jars) != 1:
        sys.exit(f"{release}: expected exactly one jar, found {[j.name for j in jars]}")
    if manifest_version(jars[0]) != a.version:  # FreeLauncher compares this one
        sys.exit(f"{jars[0].name}: Implementation-Version is {manifest_version(jars[0])}, not {a.version}")

    if not a.dry_run:
        run("git", "pull", "--ff-only", "-q")
    index = HERE / "releases.json"
    products = json.loads(index.read_text("utf-8"))
    tag = f"{a.product}-{a.version}"
    archive = release / zip_name
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in [jars[0], *(release / e for e in extra)]:
            z.write(f, f.name)
    entry = {"version": a.version, "date": a.date, "notes": {"uk": a.uk, "pl": a.pl, "en": a.en},
             "zip": asset(tag, archive, "sha256"), "jar": asset(tag, jars[0], "sha512")}
    files = [archive, jars[0]]
    if "FreeLauncher.exe" in extra:  # the launcher updates itself file by file
        files.append(release / "FreeLauncher.exe")
        entry["exe"] = asset(tag, files[-1], "sha512")
    print(json.dumps(entry, ensure_ascii=False, indent=2))
    if a.dry_run:
        return
    product = products[a.product]
    product["versions"] = [entry] + [v for v in product["versions"] if v["version"] != a.version]

    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as t:
        t.write("\n\n".join("\n".join("- " + n for n in notes) for notes in (a.en, a.uk, a.pl)))
    title = f"{product['name']} {a.version}"
    exists = subprocess.run(["gh", "release", "view", tag, "-R", REPO], capture_output=True).returncode == 0
    if exists:
        run("gh", "release", "upload", tag, *map(str, files), "--clobber", "-R", REPO)
        run("gh", "release", "edit", tag, "--title", title, "--notes-file", t.name, "-R", REPO)
    else:
        run("gh", "release", "create", tag, *map(str, files), "--title", title, "--notes-file", t.name, "-R", REPO)
    pathlib.Path(t.name).unlink()

    # last: from here on the site and the launcher offer the new files
    index.write_text(json.dumps(products, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n")
    run("git", "add", "releases.json")
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=HERE).returncode:
        run("git", "commit", "-q", "-m", title)
    run("git", "push", "-q")
    print(f"published {title}: https://github.com/{REPO}/releases/tag/{tag}")


if __name__ == "__main__":
    main()
