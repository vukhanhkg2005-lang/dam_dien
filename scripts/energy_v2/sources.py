"""Fetch only explicit public sources. Default is a verified, offline cache read."""
import argparse
import hashlib
import json
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".local/ml/v2"
OUT = ROOT / "data/energy_v2"
BMW = ROOT / "data/energy"
RW = "Electric_Vehicle_and_Battery_Data.zip"
RDR = "https://rdr.kuleuven.be/api/"
KU = {
    "BEV energy dynamic data_V2.zip": dict(bytes=162310975, md5="cc2d63758b411c0f8d4b61bdaa1fff1c"),
    "readme_V2.txt": dict(bytes=2004, md5="af00ec7244a6680beed61d34d4a8ed9b"),
}
ARCHIVE = dict(bytes=85985096, sha256="e72521395e00dcf9788347eba1d13af15e930057786cb881259ba611dee82a98",
               url="https://publications.rwth-aachen.de/record/979878/files/" + RW)
BASE = dict(bytes=36778460, sha256="fb59fa697344794321319c7e9d73968d563ee78500f2b173d445f78ff3cc40f5")
WINDOWS_SHA = "2aa8b3e9607a62ae99952d459ebb70af72b8318c12f01c683bd4dd4adeba1ba6"


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def check(path, spec):
    if path.stat().st_size != spec["bytes"]:
        raise ValueError(f"Wrong size for {path.name}. Check for a login page or incomplete download.")
    sha = digest(path)
    if (("sha256" in spec and sha != spec["sha256"]) or
            ("md5" in spec and digest(path, "md5") != spec["md5"]) or
            not {"sha256", "md5"}.intersection(spec)):
        raise ValueError(f"Digest mismatch for {path.name}")
    return sha


def verify_archive(path):
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if not names or len(names) != len(set(names)) or archive.testzip() is not None:
                raise ValueError("Duplicate or damaged ZIP entries")
    except zipfile.BadZipFile as exc:
        raise ValueError("Expected ZIP data") from exc


def acquire(path, spec, download=None, refresh=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if download and (refresh or not path.exists()):
        with tempfile.TemporaryDirectory(dir=path.parent) as staging:
            temp = Path(staging) / path.name
            download(temp)
            sha = check(temp, spec)
            if path.suffix == ".zip":
                verify_archive(temp)
            temp.replace(path)
            return sha
    sha = check(path, spec)
    if path.suffix == ".zip":
        verify_archive(path)
    return sha


def transfer(url, path, limit):
    with urllib.request.urlopen(url, timeout=180) as response, path.open("wb") as dest:
        while block := response.read(1024 * 1024):
            if dest.tell() + len(block) > limit:
                raise ValueError("Unexpected download size")
            dest.write(block)


def rwth_browser(path):
    """Let Chrome open the public download link on sites requiring JavaScript."""
    from playwright.sync_api import sync_playwright, Error
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", downloads_path=str(path.parent))
        try:
            page = browser.new_page(accept_downloads=True)
            with page.expect_download(timeout=180000) as event:
                try:
                    page.goto(ARCHIVE["url"], wait_until="domcontentloaded", timeout=120000)
                except Error as exc:
                    if "Download is starting" not in str(exc):
                        raise
            event.value.save_as(path)
        finally:
            browser.close()


def ku_metadata():
    url = RDR + "datasets/:persistentId/versions/2.0?persistentId=doi:10.48804/8KPDTW"
    with urllib.request.urlopen(url, timeout=30) as response:
        if response.headers.get_content_type() != "application/json":
            raise ValueError("KU Leuven RDR unavailable. Check public access on its homepage.")
        data = json.load(response)["data"]
    files = {f["dataFile"]["filename"]: f["dataFile"] for f in data["files"] if not f["restricted"]}
    urls = {}
    for name, expected in KU.items():
        f = files[name]
        if f["filesize"] != expected["bytes"] or f["md5"] != expected["md5"]:
            raise ValueError("RDR V2 metadata changed")
        urls[name] = RDR + "access/datafile/" + str(int(f["id"]))
    return urls


def fetch(source, online, refresh, browser):
    if source == "ku":
        urls = ku_metadata() if online and (refresh or any(not (CACHE / n).exists() for n in KU)) else {}
        for name, spec in KU.items():
            def download(path):
                transfer(urls[name], path, spec["bytes"])
            print(name, acquire(CACHE / name, spec, download if urls else None, refresh))
        print("KU files quarantined. Review README and schema before admitting to a new snapshot.")
    else:
        if source == "bmw":
            path, spec = CACHE.parent / "bmw.zip", BASE
            url = json.loads((BMW / "manifest.json").read_bytes())["sources"]["bmw.zip"]["url"]
            # A refresh must never replace the v1 cache.
            refresh = False
        else:
            path, spec, url = CACHE / RW, ARCHIVE, ARCHIVE["url"]
        def download(target):
            if source == "rwth" and browser:
                rwth_browser(target)
            else:
                transfer(url, target, spec["bytes"])
        print(source, acquire(path, spec, download if online else None, refresh))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", choices=("bmw", "rwth", "ku"), nargs="+")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--browser", action="store_true", help="RWTH via installed Chrome and Playwright")
    args = parser.parse_args()
    if (args.refresh or args.browser) and not args.online:
        parser.error("--refresh and --browser require --online")
    failures = []
    for source in args.sources:
        try:
            fetch(source, args.online, args.refresh, args.browser)
        except (OSError, KeyError, ValueError, ImportError) as exc:
            failures.append(f"{source} ({type(exc).__name__}) {str(exc).split('?')[0][:150]}")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
