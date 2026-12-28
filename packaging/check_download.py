"""Ask a real Firefox, on Windows, whether it warns about each download.

Usage: python packaging/check_download.py URL [URL...]

Firefox asks Google about every unsigned program it downloads, and shows «this
file contains a virus» when the answer is bad. The answer depends on the file
and also on the address it comes from: on 28/12/2026 a test build was marked
only because of the GitHub storage it was kept in (see PLAN.md, R.5).

A harmless file that Google keeps marked as dangerous is asked about first. If
Firefox accepts it, the check is not really asking and must not end in green.
"""

import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from selenium import webdriver

KNOWN_BAD = "https://testsafebrowsing.appspot.com/s/badrep.exe"
TRIES = 3  # what comes from the internet is asked for again before failing

# The same download Firefox makes when a link is clicked, warning included.
DOWNLOAD = """
const [url, target, done] = arguments;
(async () => {
  try {
    const { Downloads } = ChromeUtils.importESModule("resource://gre/modules/Downloads.sys.mjs");
    const download = await Downloads.createDownload({ source: { url }, target });
    await download.start();
    done("ok");
  } catch (error) {
    done(error.becauseBlockedByReputationCheck
      ? "blocked: " + error.reputationCheckVerdict
      : "error: " + error.message);
  }
})();
"""


def open_firefox() -> webdriver.Firefox:
    options = webdriver.FirefoxOptions()
    options.add_argument("-headless")
    # A Firefox driven by a program has its protection off: on, as people have it.
    for name in ("malware", "phishing", "blockedURIs", "downloads", "downloads.remote"):
        options.set_preference(f"browser.safebrowsing.{name}.enabled", True)
    service = webdriver.FirefoxService(service_args=["--allow-system-access"])
    driver = webdriver.Firefox(options=options, service=service)
    driver.set_script_timeout(300)
    return driver


def ask(driver: webdriver.Firefox, url: str) -> str:
    """``ok``, ``blocked: …`` (Firefox warns) or ``error: …`` (no download)."""
    answer = ""
    for _ in range(TRIES):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            target = Path(folder) / Path(urlsplit(url).path).name
            answer = driver.execute_async_script(DOWNLOAD, url, str(target))
        if not answer.startswith("error"):
            break
    return answer


def main(urls: list[str]) -> int:
    if not urls:
        raise SystemExit(__doc__)
    driver = open_firefox()
    try:
        with driver.context(driver.CONTEXT_CHROME):
            control = ask(driver, KNOWN_BAD)
            if not control.startswith("blocked"):
                print(f"::error::Firefox no está preguntando a Google ({control}): no vale.")
                return 1
            failed = False
            for url in urls:
                answer = ask(driver, url)
                print(f"{url}: {answer}", flush=True)
                if answer != "ok":
                    failed = True
                    print(f"::error::Firefox avisa al descargar {url} ({answer})")
    finally:
        driver.quit()
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
