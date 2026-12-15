import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { startServer } from './server.mjs';

const project = new URL('./', import.meta.url);
const cases = JSON.parse(await readFile(new URL('cases.json', project), 'utf8'));
const widths = Array.from({ length: 200 }, (_, index) => 320 + 6 * index);
const height = 900;
const dataPath = new URL('data/', project);
const tolerance = 2;
const mode = process.argv[2];

function createVariants(collection, page, config) {
  const [clip, lines, anchor, moved, shift, range, overflow, minimum] = config;
  return [
    {
      type: 'clipping', target: clip,
      css: `${clip} { max-height: ${lines}lh !important; overflow: hidden !important; }`,
    },
    {
      type: 'overlap', target: moved, anchor, range,
      css: `@media (min-width: ${range[0]}px) and (max-width: ${range[1]}px) { ${moved} { translate: 0 -${shift}px !important; } }`,
    },
    {
      type: 'overflow', target: overflow,
      css: `${overflow} { min-width: ${minimum}px !important; }`,
    },
  ].map(variant => ({
    id: `${collection.toLowerCase()}-${page}-${variant.type}`,
    collection, page, ...variant, clean_failed: [], modified_failed: [], detected: [],
  }));
}

function fixturePath(collection, page) {
  return collection === 'Bulma'
    ? `/fixtures/bulma/templates/${page}.html`
    : `/fixtures/${collection.toLowerCase()}/${page}/index.html`;
}

function checkWidth({ variants, tolerance }) {
  function measure(variant) {
    const element = document.querySelector(variant.target);
    if (!element) throw new Error('Missing target ' + variant.target);

    if (variant.type === 'overflow') {
      const root = document.documentElement;
      return root.scrollWidth > root.clientWidth + tolerance;
    }

    if (variant.type === 'clipping') {
      const clipped = ['hidden', 'clip'].includes(getComputedStyle(element).overflowY);
      return clipped && element.clientHeight > 0 && element.scrollHeight > element.clientHeight + tolerance;
    }

    const anchor = document.querySelector(variant.anchor);
    if (!anchor) throw new Error('Missing anchor ' + variant.anchor);
    const a = anchor.getBoundingClientRect();
    const b = element.getBoundingClientRect();
    const overlapX = Math.min(a.right, b.right) - Math.max(a.left, b.left);
    const overlapY = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    return overlapX > tolerance && overlapY > tolerance
      && getComputedStyle(anchor).visibility === 'visible'
      && getComputedStyle(element).visibility === 'visible';
  }

  return variants.map(variant => {
    const clean = measure(variant);
    const mutation = document.createElement('style');
    const target = document.querySelector(variant.target);
    target.setAttribute('data-benchmark-target', '');
    mutation.textContent = variant.css.replace(variant.target + ' {', '[data-benchmark-target] {');
    document.head.append(mutation);
    try {
      return [clean, measure(variant)];
    } finally {
      mutation.remove();
      target.removeAttribute('data-benchmark-target');
    }
  });
}

async function openFixture(context, origin, collection, name) {
  const page = await context.newPage();
  const missingAssets = new Set();
  page.on('response', response => {
    if (response.status() >= 400) missingAssets.add(new URL(response.url()).pathname);
  });
  await page.goto(origin + fixturePath(collection, name), { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready.then(() => null));
  if (missingAssets.size) {
    await page.close();
    throw new Error(`Missing assets in ${collection}/${name}: ${[...missingAssets].join(', ')}`);
  }
  return page;
}

async function measurePage(context, origin, collection, name, config) {
  const variants = createVariants(collection, name, config);
  const page = await openFixture(context, origin, collection, name);
  try {
    const selectedWidths = mode === '--pilot'
      ? [320, 440, 590, 740, 800, 1010, 1100, 1244, 1460, 1514]
      : widths;
    for (const width of selectedWidths) {
      await page.setViewportSize({ width, height });
      const outcomes = await page.evaluate(checkWidth, { variants, tolerance });
      variants.forEach((variant, index) => {
        const [clean, changed] = outcomes[index];
        if (clean) variant.clean_failed.push(width);
        if (changed) variant.modified_failed.push(width);
        if (!clean && changed) variant.detected.push(width);
      });
    }
    console.log(`${collection.padEnd(9)} ${name.padEnd(25)} ${variants.map(variant =>
      `${variant.type} ${variant.detected.length} (clean fails ${variant.clean_failed.length})`).join(' | ')}`);
    return variants;
  } finally {
    await page.close();
  }
}

async function captureExample(context, origin) {
  const collection = 'Bootstrap';
  const name = 'album';
  const width = 650;
  const [variant] = createVariants(collection, name, cases[collection][name]).filter(
    candidate => candidate.type === 'overlap'
  );
  const page = await openFixture(context, origin, collection, name);
  await page.setViewportSize({ width, height });
  const [[clean, modified]] = await page.evaluate(checkWidth, { variants: [variant], tolerance });
  if (clean || !modified) throw new Error('Screenshot example does not detect the intended overlap');
  const crop = { x: 0, y: 0, width, height: 420 };
  const evidence = new URL('evidence/', project);
  await mkdir(evidence, { recursive: true });
  await page.screenshot({ path: fileURLToPath(new URL('album-clean.png', evidence)), clip: crop, animations: 'disabled' });
  await page.locator(variant.target).first().evaluate(element => element.setAttribute('data-benchmark-target', ''));
  await page.addStyleTag({ content: variant.css.replace(variant.target + ' {', '[data-benchmark-target] {') });
  await page.screenshot({ path: fileURLToPath(new URL('album-overlap.png', evidence)), clip: crop, animations: 'disabled' });
  await page.close();
}

const { server, origin } = await startServer();
let browser;
try {
  browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 800, height }, colorScheme: 'light', reducedMotion: 'reduce' });
  await context.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  const tasks = Object.entries(cases).flatMap(([collection, pages]) =>
    Object.entries(pages).map(([name, config]) => [collection, name, config])
  );
  if (mode === '--evidence') {
    await captureExample(context, origin);
  } else {
    const variants = [];
    for (let index = 0; index < tasks.length; index += 3) {
      const batch = await Promise.all(tasks.slice(index, index + 3).map(args => measurePage(context, origin, ...args)));
      variants.push(...batch.flat());
    }
    if (mode !== '--pilot') {
      await mkdir(dataPath, { recursive: true });
      const temporary = new URL('measurements.tmp', dataPath);
      await writeFile(temporary, JSON.stringify({ widths, browser: browser.version(), height, tolerance, variants }, null, 2) + '\n');
      await rename(temporary, new URL('measurements.json', dataPath));
    }
  }
} finally {
  if (browser) await browser.close();
  await new Promise((resolve) => server.close(resolve));
}
