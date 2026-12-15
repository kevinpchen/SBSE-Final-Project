import argparse
import csv
import json
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt


COLLECTIONS = ("Bootstrap", "Bulma", "Pico")
METHODS = {
    "ga": ("Genetic algorithm", "#176861"),
    "random": ("Random search", "#aa5628"),
    "greedy": ("Greedy", "#566b8a"),
    "evenly_spaced": ("Evenly spaced", "#778ba4"),
    "device": ("Device presets", "#8c7664"),
}


def convergence(source, destination):
    with (source / "convergence.csv").open(newline="") as table:
        rows = list(csv.DictReader(table))
    figure, axes = plt.subplots(1, 3, figsize=(10.3, 3.5), sharey=True, layout="constrained")
    for fold, axis in zip(COLLECTIONS, axes):
        for method in ("ga", "random"):
            label, color = METHODS[method]
            points = {}
            for row in rows:
                if row["method"] == method and row["held_out"] == fold:
                    points.setdefault(int(row["evaluations"]), []).append(int(row["best_train_detected"]))
            evaluations = sorted(points)
            values = [median(points[number]) for number in evaluations]
            axis.step(evaluations, values, where="post", color=color,
                      linestyle="-" if method == "ga" else "--", linewidth=2, label=label)
        axis.set_title(f"{fold} held out")
        axis.set_xlabel("Fitness evaluations")
        axis.set_xticks([40, 400, 700, 1000])
        axis.set_xlim(20, 1040)
        axis.grid(axis="y", alpha=0.25)
        axis.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Median best score (out of 36)")
    axes[0].legend(loc="lower right", frameon=False, fontsize=8)
    figure.savefig(destination / "convergence.png", dpi=170)
    plt.close(figure)


def held_out(summary, destination):
    overall = summary["overall"]
    figure, axis = plt.subplots(figsize=(8, 3.7), layout="constrained")
    for position, (method, (label, color)) in enumerate(METHODS.items()):
        value = 100 * overall[method]["mean_test_recall"]
        axis.barh(position, value, color=color, height=0.58)
        axis.text(value + 0.7, position, f"{value:.1f}%", va="center", fontsize=11)
    axis.set_yticks(range(len(METHODS)), [label for label, _ in METHODS.values()])
    axis.set_xlim(0, 104)
    axis.set_xticks([0, 20, 40, 60, 80, 100], [f"{value}%" for value in (0, 20, 40, 60, 80, 100)])
    axis.invert_yaxis()
    axis.set_xlabel("Mean fraction of held-out variants detected")
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.tick_params(axis="y", length=0)
    axis.grid(axis="x", alpha=0.25)
    axis.set_axisbelow(True)
    figure.savefig(destination / "held-out-recall.png", dpi=170)
    plt.close(figure)


def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Plot fitness convergence and held-out results.")
    parser.add_argument("--data-dir", type=Path, default=root / "data")
    parser.add_argument("--output-dir", type=Path, default=root / "figures")
    options = parser.parse_args()
    options.output_dir.mkdir(parents=True, exist_ok=True)
    summary = json.loads((options.data_dir / "summary.json").read_text())
    convergence(options.data_dir, options.output_dir)
    held_out(summary, options.output_dir)
    print(f"Wrote convergence and held-out recall charts to {options.output_dir}")


if __name__ == "__main__":
    main()
