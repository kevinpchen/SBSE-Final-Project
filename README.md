# Selecting Five Browser Widths for Responsive Regression Testing

Kevin Chen · CS-UY 3943, Section I · Raz Saremi · Fall 2026

This project tests whether five viewport widths chosen on two template collections still catch CSS layout regressions in a third. Playwright measures which widths catch each fault. The Python search then uses those measurements to select and evaluate five-width sets.

## Live demo

Run this from the repository directory with Python 3.10 or newer.

```sh
python3 search.py --demo Bootstrap
```

The command runs the search live against the included measurements from the actual browser fixtures. It holds out Bootstrap and prints the mutation pilot. During the search, the terminal shows each completed GA generation, followed by random search checkpoints at the same evaluation counts. Each line pauses briefly to give the audience time to read it. The demo summary shows the selected widths and held-out detections for GA, random search, greedy, and evenly spaced widths. The full benchmark runs without those pauses. The browser and plotting dependencies are only needed to regenerate the raw measurements and figures. Use `Bulma` or `Pico` to switch collections.

For the included Bootstrap run at seed 0, the GA first reaches 35 of 36 training bugs after 118 evaluations. Random search reaches the same score after 508 evaluations. Both catch 16 of 18 Bootstrap bugs, using different widths. The included `data/demo-bootstrap.txt` shows an example of the terminal output. The two screenshots in `evidence/` show the clean and modified Album template at the same 650 px width.

## Reproduce the experiment

Use Python 3.10 or newer and Node.js 18 or newer. The recorded run used Python 3.13.1, Node.js 25.9.0, Playwright 1.61.1, and Chromium 149.0.7827.55 on an Apple M3 Pro with macOS 15.3.2. The project does not need a remote server. Downloads in the first two setup steps install Playwright and its browser.

```sh
npm ci
npx playwright install chromium
npm run measure
npm run evidence
python3 search.py
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python analysis.py
```

On Linux, `npx playwright install --with-deps chromium` installs the browser and system libraries where needed. The measurement runs known local copies of the templates. The renderer uses local assets and blocks external requests. Fonts and rendering can differ by system, and runtime varies with hardware. To reproduce the reported search independently of such differences, skip the measurement step and use the included `data/measurements.json`. Run `python3 search.py --output-dir /path/to/results` to preserve the supplied raw results while rerunning the experiment.

## Benchmark and settings

- Six pages each from Bootstrap, Bulma Templates, and Pico CSS. Each page has one clipping, one overlap, and one horizontal overflow variant, for 54 variants total.
- 200 viewport widths from 320 to 1514 CSS pixels in 6 px increments. The height is 900 px. A check catches a variant if it passes on the clean page and fails on the modified page using a 2 px tolerance.
- `cases.json` specifies each page using eight entries in order: clipping selector, maximum height in line units, overlap anchor selector, overlap moved selector, upward shift in pixels, inclusive CSS width interval, minimum-width target selector, and minimum width in pixels. Selectors use the first matching element.
- Each split holds out a full collection. Fitness counts distinct bugs caught on the other two collections. The held-out set measures transfer.
- The GA uses 40 initial candidates, tournament size 3, union crossover, one-width replacement mutation, and one elite. Its budget is 1,000 fitness evaluations including the initial candidates. Random search uses the same initial candidates and budget.
- The mutation pilot compares probabilities 0.30, 0.10, and 0.60 with seeds 100 through 104 in both directions on the two training collections. Ties follow that order. The selected rates are 0.10 when holding out Bootstrap or Bulma and 0.30 when holding out Pico.
- The final runs use seeds 0 through 29. Greedy, evenly spaced widths, and device presets share the five-width limit. Greedy performs 990 single-width marginal-gain calculations per split. The fixed presets perform no fitness search.
- The primary comparison uses a paired sign-flip test over the 30 per-seed differences in mean held-out recall. Mann–Whitney U and Vargha–Delaney A12 are supplemental. The recorded times cover search only and exclude browser measurement and the tuning pilot.

## Files

| File or directory | Contents |
| --- | --- |
| `measure.mjs`, `server.mjs`, `cases.json` | Browser measurements and the fault definitions |
| `fixtures/` | Local template snapshots, asset origins, and licenses |
| `fitness.py`, `search.py` | Fitness calculation, search algorithms, and statistical analysis |
| `analysis.py`, `figures/` | Plotting script and generated charts |
| `data/measurements.json` | Clean and modified failures and detected widths for each variant |
| `data/search_runs.csv` | 180 stochastic runs and 9 deterministic method-by-fold runs |
| `data/tuning_runs.csv` | 90 pilot runs used to select mutation rates |
| `data/convergence.csv` | 4,680 paired-budget training checkpoints |
| `data/summary.json` | Aggregated outcomes, settings, timing, and tests |
| `evidence/` | A clean and modified browser screenshot pair |
| `Responsive_Width_Report.pdf`, `slides/` | Final report and presentation |

## Main result

The GA averaged 89.94% held-out recall, compared with 90.06% for random search. The mean paired difference was −0.12 percentage points (paired p = 0.900). Greedy and evenly spaced widths both averaged 90.74%. The device preset baseline averaged 81.48%. These results describe the three template collections and the seeded faults in the included benchmark.
