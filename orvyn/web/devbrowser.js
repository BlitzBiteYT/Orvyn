// Trusted controller inside a disposable network namespace. Only pixels leave it.
const { chromium } = require("/driver/package"),
  fs = require("fs"),
  readline = require("readline"),
  { spawn } = require("child_process");
const options = JSON.parse(fs.readFileSync("/options", "utf8"));
const emit = (obj) => process.stdout.write(JSON.stringify(obj) + "\n");
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function main() {
  const app = spawn(options.argv[0], options.argv.slice(1), {
    stdio: ["ignore", "ignore", "inherit"],
  });
  app.once("exit", () => {
    emit({ error: "Application stopped. Check the profile and port." });
    process.exit(1);
  });
  const browser = await chromium.launch({
    executablePath: "/usr/lib/chromium/chromium",
    chromiumSandbox: true,
    args: [
      "--disable-gpu",
      "--disable-background-networking",
      "--disable-breakpad",
      "--no-first-run",
    ],
  });
  const { width, height, route } = options;
  const origin = "http://127.0.0.1:8000";
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: 1,
    locale: "en-US",
    timezoneId: "UTC",
    colorScheme: "light",
    acceptDownloads: false,
    serviceWorkers: "block",
    reducedMotion: "reduce",
  });
  await context.route("**/*", (r) =>
    new URL(r.request().url()).origin === origin ? r.continue() : r.abort(),
  );
  const page = await context.newPage();
  page.on("popup", (p) => p.close().catch(() => {}));
  let ready = false;
  for (let t = 0; t < 40; t++) {
    try {
      const res = await page.goto(origin + route, {
        timeout: 1800,
        waitUntil: "load",
      });
      if (res?.ok()) {
        ready = true;
        break;
      }
    } catch {}
    await sleep(200);
  }
  if (!ready) throw Error("readiness");
  await page.evaluate(() => document.fonts.ready.then(() => true));
  await sleep(150);
  let seq = 0,
    selection = 0,
    last,
    lastUrl,
    nav = 0,
    lastNav;
  page.on("framenavigated", () => nav++);
  async function shot() {
    if (new URL(page.url()).origin !== origin) throw Error("origin");
    const image = await page.screenshot({
      type: "png",
      animations: "disabled",
      mask: [page.locator("input,textarea,[contenteditable]")],
      timeout: 4000,
    });
    if (image.length > 4194304) throw Error("limit");
    return image;
  }
  async function frame(stale = false) {
    const current = nav,
      url = page.url();
    const image = await shot();
    if (current !== nav || url !== page.url())
      throw Error("navigation during capture");
    last = image;
    lastUrl = url;
    lastNav = nav;
    emit({
      stale,
      browser: browser.version(),
      captured: new Date().toISOString(),
      frame: image.toString("base64"),
      seq: ++seq,
      route: new URL(page.url()).pathname,
      width,
      height,
    });
  }
  await frame();
  if (options.capture) {
    await browser.close();
    process.exit(0);
  }
  for await (const line of readline.createInterface({ input: process.stdin })) {
    const a = JSON.parse(line);
    if (a.seq !== seq) {
      emit({ error: "Frame changed. Retry." });
      continue;
    }
    if (["click", "inspect"].includes(a.type)) {
      const latest = await shot();
      if (lastNav !== nav || lastUrl !== page.url() || !latest.equals(last)) {
        await frame(true);
        continue;
      }
    }
    if (a.type === "inspect") {
      const element = await page.evaluate(
        ([x, y]) => {
          let el = document.elementFromPoint(x, y);
          if (el) el = el.closest("button,a,[role],label") || el;
          if (!el) return null;
          const { x: left, y: top, width, height } = el.getBoundingClientRect();
          return {
            tag: el.localName,
            role: (el.getAttribute("role") || "").slice(0, 60),
            selector: el.id
              ? "#" + CSS.escape(el.id).slice(0, 100)
              : el.localName,
            label: el.matches("button,a") ? el.innerText.slice(0, 100) : "",
            bounds: [left, top, width, height].map(Math.round),
            scroll: [scrollX, scrollY],
          };
        },
        [a.x, a.y],
      );
      emit({ element, selected: seq, selection: ++selection });
      continue;
    }
    if (a.type === "click") await page.mouse.click(a.x, a.y);
    if (a.type === "wheel") await page.mouse.wheel(0, a.delta);
    if (a.type === "key") await page.keyboard.press(a.key);
    await sleep(25);
    await frame();
  }
}
main().catch((e) => {
  console.error(e);
  emit({
    error:
      "Preview unavailable. Check Chromium isolation, route and port 8000.",
  });
  process.exit(1);
});
