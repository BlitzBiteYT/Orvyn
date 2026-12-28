"""Run from the checkout with python -m scripts.connect_benchmark. No live network."""

import math
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from orvyn import operations, store
from orvyn.connect import adapters, service
from tests.test_connect import Connect


def report(name, samples):
    print(
        name,
        len(samples),
        "samples, milliseconds, p95",
        round(sorted(samples)[math.ceil(len(samples) * 0.95) - 1], 2),
        "maximum",
        round(max(samples), 2),
    )


def bench_stop():
    fixture = Connect()
    try:
        fixture.setUp()
        fixture.account("discord", "123")
        fixture.change(
            "grant", name="work", worker="M01", tool="discord.send", level="ask"
        )

        def invoke(index):
            with closing(store.connect()) as db:
                return service.run(
                    db,
                    {
                        "op": "invoke",
                        "alias": "work",
                        "worker": "M01",
                        "tool": "discord.send",
                        "args": {"text": str(index)},
                        "revision": service.team(db)["revision"],
                    },
                )

        entered, release = Event(), Event()

        def hold(*_):
            entered.set()
            if not release.wait(10):
                raise TimeoutError
            return "response"

        samples = []
        with (
            patch.object(adapters, "send", side_effect=hold),
            ThreadPoolExecutor(max_workers=1) as executor,
        ):
            for i in range(31):
                entered.clear()
                release.clear()
                job = executor.submit(invoke, i)
                try:
                    if not entered.wait(10):
                        raise RuntimeError("Fixture never reached remote send.")
                    start = time.perf_counter()
                    operations.emergency(fixture.db, "all")
                    samples.append((time.perf_counter() - start) * 1000)
                    assert operations.stopped(fixture.db)
                finally:
                    release.set()
                assert job.result()["state"] == "accepted"
                operations.emergency(fixture.db, "all", clear=True)
        report("Local stop commit during held delivery", samples[1:])
    finally:
        fixture.doCleanups()


def bench_search():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
        print("Chromium", browser.version)
        page = browser.new_page()
        page.set_content('<div id="cx-view"></div>')
        page.add_style_tag(path="orvyn/web/connect.css")
        page.add_script_tag(
            content="const btn=()=>'<button>page</button>',$=s=>document.querySelector(s),esc=x=>String(x).replace(/[&<>]/g,'');"
        )
        page.add_script_tag(path="orvyn/web/connect.js")
        samples = page.evaluate("""() => {
        cx={catalog:{Development:Array.from({length:1000},(_,i)=>"Integration "+i)}};
        const samples=[];
        for(let i=0;i<31;i++){
            cxQuery="integration";
            const start=performance.now();
            cxView();
            document.body.getBoundingClientRect();
            samples.push(performance.now()-start);
            if(document.querySelectorAll(".cx-card").length!==48 || !document.querySelector("#cx-count").textContent.endsWith("of 1000")) throw Error("Missing results");
        }
        return samples.slice(1);
        }""")
        report("Local search with layout", samples)
        browser.close()


if __name__ == "__main__":
    bench_stop()
    bench_search()
