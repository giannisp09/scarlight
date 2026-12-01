"""Exercise the installed review quickstarts in Chromium, outside the source checkout."""

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


def run_smoke(screenshot: Path | None, executable: str | None):
    command = shutil.which("scarlight")
    if not command:
        raise RuntimeError("Activate the virtual environment with the installed wheel.")
    with tempfile.TemporaryDirectory() as work:
        env = {**os.environ, "SCARLIGHT_HOME": str(Path(work) / "empty-home")}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        process = subprocess.Popen([command, "dashboard", "--port", str(port)], cwd=work, env=env)
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("The dashboard exited before serving its first page.")
                try:
                    with urlopen(url, timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("The dashboard did not start.")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=executable)
                page = browser.new_page(viewport={"width": 1340, "height": 900}, device_scale_factor=1)
                failures = []
                page.on("pageerror", lambda exc: failures.append(str(exc)))
                page.goto(url)
                page.get_by_role("link", name="Open sample session").click()
                expect(page.get_by_role("heading", name="Access logging review")).to_be_visible()
                cite = page.get_by_role("button", name=re.compile(r"Inspect m\d+, citation matched"))
                cite.first.click()
                expect(page.locator("mark").first).to_be_visible()
                for kind, label in (("markdown", "Markdown"), ("json", "JSON")):
                    with page.expect_download() as downloading:
                        page.get_by_role("button", name=label, exact=True).click()
                    downloaded = Path(downloading.value.path()).read_text(encoding="utf-8")
                    expected = subprocess.check_output(
                        [command, "debrief", "--demo", "--format", kind], cwd=work, env=env, text=True
                    )
                    assert downloaded.rstrip("\n") == expected.rstrip("\n"), f"{label} differs from CLI"
                    if kind == "json":
                        fixture = json.loads(downloaded)
                        expect(page.get_by_text(fixture["findings"][0]["title"], exact=True)).to_be_visible()
                        expect(page.get_by_text(fixture["open_questions"][0], exact=True)).to_be_visible()
                if screenshot:
                    page.evaluate("window.scrollTo(0, 0)")
                    page.screenshot(path=str(screenshot), full_page=True, animations="disabled")
                page.get_by_role("link", name="Skill comparison").click()
                expect(page.get_by_role("table")).to_be_visible()
                page.get_by_text("Inspect the prompt diff").click()
                expect(page.get_by_text("--- v1.md", exact=False)).to_be_visible()
                assert not failures, failures
                browser.close()
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--chrome-executable", help="Use an already installed Chromium browser")
    args = parser.parse_args()
    run_smoke(args.screenshot, args.chrome_executable)
