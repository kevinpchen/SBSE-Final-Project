import argparse
import csv
import json
import math
import random
import statistics
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter, sleep

from fitness import coverage_by_width, coverage_count, coverage_mask, marginal_gain


COLLECTIONS = ("Bootstrap", "Bulma", "Pico")
DEFECT_TYPES = ("clipping", "overlap", "overflow")
METHODS = ("ga", "random", "greedy", "evenly_spaced", "device")
DEVICE_WIDTHS = (360, 390, 768, 1024, 1440)
WIDTH_COUNT = 5
GRID_SIZE = 200
VARIANTS_PER_COLLECTION = 18
SEEDS = tuple(range(30))
EVALUATIONS = 1000
POPULATION_SIZE = 40
TOURNAMENT_SIZE = 3
MUTATION_CANDIDATES = (0.30, 0.10, 0.60)
PILOT_SEEDS = tuple(range(100, 105))
GA_SEED_OFFSET = 10000
PERMUTATIONS = 200000
PERMUTATION_SEED = 20261
BOOTSTRAP_RESAMPLES = 20000
BOOTSTRAP_SEED = 20262


@dataclass(frozen=True)
class Variant:
    id: str
    collection: str
    page: str
    defect_type: str
    detected: frozenset[int]


@dataclass(frozen=True)
class Dataset:
    widths: tuple[int, ...]
    browser: str
    height: int
    variants: tuple[Variant, ...]


def measured_widths(raw, allowed, label):
    if not isinstance(raw, list) or any(type(width) is not int or width not in allowed for width in raw):
        raise ValueError(f"{label} must contain only integers from the viewport grid")
    if len(raw) != len(set(raw)):
        raise ValueError(f"{label} contains duplicate widths")
    return frozenset(raw)


def load_dataset(path):
    with path.open(encoding="utf-8") as source:
        raw = json.load(source)
    if not isinstance(raw, dict):
        raise ValueError("Measurements must be a JSON object")

    widths = raw.get("widths")
    if (
        not isinstance(widths, list)
        or len(widths) != GRID_SIZE
        or any(type(width) is not int or width <= 0 for width in widths)
        or widths != sorted(set(widths))
    ):
        raise ValueError(f"widths must contain {GRID_SIZE} strictly increasing positive integers")

    browser = raw.get("browser")
    height = raw.get("height")
    if not isinstance(browser, str) or not browser.strip() or type(height) is not int or height <= 0:
        raise ValueError("Measurements require a browser name and a positive integer viewport height")

    entries = raw.get("variants")
    if not isinstance(entries, list):
        raise ValueError("variants must be a list")
    allowed = set(widths)
    variants = []
    ids = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Each variant must be a JSON object")
        variant_id = entry.get("id")
        if not isinstance(variant_id, str) or not variant_id.strip() or variant_id in ids:
            raise ValueError(f"Missing or duplicate variant ID {variant_id!r}")
        ids.add(variant_id)
        collection = entry.get("collection")
        page = entry.get("page")
        defect_type = entry.get("type")
        if collection not in COLLECTIONS or not isinstance(page, str) or not page.strip():
            raise ValueError(f"{variant_id} requires a known collection and a page name")
        if defect_type not in DEFECT_TYPES:
            raise ValueError(f"{variant_id} has unknown defect type {defect_type!r}")
        clean = measured_widths(entry.get("clean_failed"), allowed, f"{variant_id}.clean_failed")
        modified = measured_widths(entry.get("modified_failed"), allowed, f"{variant_id}.modified_failed")
        detected = measured_widths(entry.get("detected"), allowed, f"{variant_id}.detected")
        if detected != modified - clean:
            raise ValueError(f"{variant_id}.detected must equal modified_failed minus clean_failed")
        variants.append(Variant(variant_id, collection, page, defect_type, detected))

    counts = Counter(variant.collection for variant in variants)
    if any(counts[collection] != VARIANTS_PER_COLLECTION for collection in COLLECTIONS):
        raise ValueError(f"Expected {VARIANTS_PER_COLLECTION} variants per collection. Found {dict(counts)}")

    page_types = {}
    for variant in variants:
        page_types.setdefault((variant.collection, variant.page), Counter())[variant.defect_type] += 1
    expected_types = Counter(DEFECT_TYPES)
    for (collection, page), types in page_types.items():
        if types != expected_types:
            raise ValueError(f"{collection}/{page} must have exactly one variant per defect type")
    return Dataset(tuple(widths), browser, height, tuple(variants))


def sample_candidate(widths, rng):
    return frozenset(rng.sample(widths, WIDTH_COUNT))


def checkpoints():
    return (*range(POPULATION_SIZE, EVALUATIONS, POPULATION_SIZE - 1), EVALUATIONS)


def genetic_search(widths, initial_population, score, rng, mutation_probability=MUTATION_CANDIDATES[0], on_checkpoint=None):
    population = [(score(candidate), candidate) for candidate in initial_population]
    evaluations = len(population)
    elite = max(population, key=lambda individual: individual[0])
    if on_checkpoint is not None:
        on_checkpoint((evaluations, elite[0]))
    while evaluations < EVALUATIONS:
        next_population = [elite]
        offspring_count = min(POPULATION_SIZE - 1, EVALUATIONS - evaluations)
        for _ in range(offspring_count):
            parents = [
                max(rng.sample(population, TOURNAMENT_SIZE), key=lambda individual: individual[0])[1]
                for _ in range(2)
            ]
            child = sample_candidate(sorted(parents[0] | parents[1]), rng)
            if rng.random() < mutation_probability:
                outgoing = rng.choice(sorted(child))
                incoming = rng.choice(widths)
                while incoming in child:
                    incoming = rng.choice(widths)
                child = (child - {outgoing}) | {incoming}
            next_population.append((score(child), child))
        population = next_population
        evaluations += offspring_count
        elite = max(population, key=lambda individual: individual[0])
        if on_checkpoint is not None:
            on_checkpoint((evaluations, elite[0]))
    return elite[1], evaluations


def random_search(widths, initial_population, score, rng, on_checkpoint=None):
    candidates = iter(initial_population)
    best_candidate = next(candidates)
    best_score = score(best_candidate)
    for candidate in candidates:
        fitness = score(candidate)
        if fitness > best_score:
            best_candidate, best_score = candidate, fitness
    evaluations = len(initial_population)
    if on_checkpoint is not None:
        on_checkpoint((evaluations, best_score))
    for checkpoint in checkpoints()[1:]:
        for _ in range(checkpoint - evaluations):
            candidate = sample_candidate(widths, rng)
            fitness = score(candidate)
            if fitness > best_score:
                best_candidate, best_score = candidate, fitness
        evaluations = checkpoint
        if on_checkpoint is not None:
            on_checkpoint((evaluations, best_score))
    return best_candidate, evaluations


def greedy_search(widths, masks):
    available = list(widths)
    selected = set()
    covered = 0
    evaluations = 0
    for _ in range(WIDTH_COUNT):
        width = max(available, key=lambda width: marginal_gain(width, covered, masks))
        evaluations += len(available)
        available.remove(width)
        selected.add(width)
        covered |= masks[width]
    return frozenset(selected), evaluations


def evenly_spaced_widths(widths):
    return tuple(widths[round(index * (len(widths) - 1) / (WIDTH_COUNT - 1))] for index in range(WIDTH_COUNT))


def device_widths(widths):
    available = set(widths)
    device = []
    for nominal in DEVICE_WIDTHS:
        nearest = min(available, key=lambda width: (abs(width - nominal), width))
        device.append(nearest)
        available.remove(nearest)
    return tuple(device)


def timed_call(function, *args, **kwargs):
    started = perf_counter()
    result = function(*args, **kwargs)
    return result, perf_counter() - started


def run_record(held_out, seed, method, candidate, evaluations, runtime, train_masks, test_masks, type_masks):
    train_detected = coverage_count(candidate, train_masks)
    test_coverage = coverage_mask(candidate, test_masks)
    test_detected = test_coverage.bit_count()
    train_total = VARIANTS_PER_COLLECTION * (len(COLLECTIONS) - 1)
    test_total = VARIANTS_PER_COLLECTION
    row = {
        "held_out": held_out,
        "seed": seed,
        "method": method,
        "widths": " ".join(map(str, sorted(candidate))),
        "evaluations": evaluations,
        "runtime_seconds": runtime,
        "train_detected": train_detected,
        "train_total": train_total,
        "train_recall": train_detected / train_total,
        "test_detected": test_detected,
        "test_total": test_total,
        "test_recall": test_detected / test_total,
    }
    for defect_type, mask in type_masks.items():
        detected = (test_coverage & mask).bit_count()
        total = mask.bit_count()
        row[f"test_{defect_type}_detected"] = detected
        row[f"test_{defect_type}_total"] = total
        row[f"test_{defect_type}_recall"] = detected / total if total else None
    return row


def tune_mutation(dataset, held_out):
    inner_collections = [collection for collection in COLLECTIONS if collection != held_out]
    validations = {probability: [] for probability in MUTATION_CANDIDATES}
    pilot_runs = []
    for validation_collection in inner_collections:
        train_collection = next(collection for collection in inner_collections if collection != validation_collection)
        training = [variant for variant in dataset.variants if variant.collection == train_collection]
        validating = [variant for variant in dataset.variants if variant.collection == validation_collection]
        train_masks = coverage_by_width(dataset.widths, training)
        validation_masks = coverage_by_width(dataset.widths, validating)

        def training_score(candidate):
            return coverage_count(candidate, train_masks)

        for seed in PILOT_SEEDS:
            sampling_rng = random.Random(seed)
            initial_population = [sample_candidate(dataset.widths, sampling_rng) for _ in range(POPULATION_SIZE)]
            for probability in MUTATION_CANDIDATES:
                (candidate, evaluations), runtime = timed_call(
                    genetic_search, dataset.widths, initial_population, training_score,
                    random.Random(seed + GA_SEED_OFFSET), probability
                )
                detected = coverage_count(candidate, validation_masks)
                recall = detected / len(validating)
                validations[probability].append(recall)
                pilot_runs.append({
                    "held_out": held_out,
                    "training_collection": train_collection,
                    "validation_collection": validation_collection,
                    "seed": seed,
                    "mutation_probability": probability,
                    "widths": " ".join(map(str, sorted(candidate))),
                    "evaluations": evaluations,
                    "runtime_seconds": runtime,
                    "train_detected": training_score(candidate),
                    "train_total": len(training),
                    "validation_detected": detected,
                    "validation_total": len(validating),
                    "validation_recall": recall,
                })

    candidates = [
        {"mutation_probability": probability, "mean_validation_recall": statistics.mean(values)}
        for probability, values in validations.items()
    ]
    best = max(candidates, key=lambda candidate: candidate["mean_validation_recall"])
    return {
        "selected_mutation_probability": best["mutation_probability"],
        "pilot_seeds": PILOT_SEEDS,
        "inner_collections": inner_collections,
        "candidates": candidates,
    }, pilot_runs


def run_fold(dataset, held_out, mutation_probability, seeds=SEEDS, on_checkpoint=None):
    training = [variant for variant in dataset.variants if variant.collection != held_out]
    testing = [variant for variant in dataset.variants if variant.collection == held_out]
    train_masks = coverage_by_width(dataset.widths, training)
    test_masks = coverage_by_width(dataset.widths, testing)
    type_masks = dict.fromkeys(DEFECT_TYPES, 0)
    for index, variant in enumerate(testing):
        type_masks[variant.defect_type] |= 1 << index

    def training_score(candidate):
        return coverage_count(candidate, train_masks)

    def record(seed, method, candidate, evaluations, runtime):
        return run_record(
            held_out, seed, method, candidate, evaluations, runtime, train_masks, test_masks, type_masks
        )

    def capture_checkpoints(method, trace):
        if on_checkpoint is None:
            return trace.append

        def capture(point):
            generation = len(trace)
            trace.append(point)
            evaluations, detected = point
            on_checkpoint(method, generation, evaluations, detected / len(training))

        return capture

    rows = []
    convergence = []
    for seed in seeds:
        sampling_rng = random.Random(seed)
        initial_population = [sample_candidate(dataset.widths, sampling_rng) for _ in range(POPULATION_SIZE)]
        ga_trace = []
        random_trace = []
        (ga_candidate, ga_evaluations), ga_runtime = timed_call(
            genetic_search, dataset.widths, initial_population, training_score,
            random.Random(seed + GA_SEED_OFFSET), mutation_probability,
            capture_checkpoints("ga", ga_trace)
        )
        (random_candidate, random_evaluations), random_runtime = timed_call(
            random_search, dataset.widths, initial_population, training_score, sampling_rng,
            capture_checkpoints("random", random_trace)
        )
        rows.append(record(seed, "ga", ga_candidate, ga_evaluations, ga_runtime))
        rows.append(record(seed, "random", random_candidate, random_evaluations, random_runtime))
        for method, trace in (("ga", ga_trace), ("random", random_trace)):
            for generation, (evaluations, best_score) in enumerate(trace):
                convergence.append({
                    "held_out": held_out,
                    "seed": seed,
                    "method": method,
                    "generation": generation,
                    "evaluations": evaluations,
                    "best_train_detected": best_score,
                    "train_total": len(training),
                    "best_train_recall": best_score / len(training),
                })

    (greedy_candidate, greedy_evaluations), greedy_runtime = timed_call(greedy_search, dataset.widths, train_masks)
    spaced, spaced_runtime = timed_call(evenly_spaced_widths, dataset.widths)
    device, device_runtime = timed_call(device_widths, dataset.widths)
    rows.append(record(None, "greedy", greedy_candidate, greedy_evaluations, greedy_runtime))
    rows.append(record(None, "evenly_spaced", spaced, 0, spaced_runtime))
    rows.append(record(None, "device", device, 0, device_runtime))
    return rows, convergence


def distribution(values):
    if not values:
        return {"n": 0, "mean": None, "median": None, "stdev": None, "min": None, "max": None, "iqr": None}
    if len(values) > 1:
        first, _, third = statistics.quantiles(values, n=4, method="inclusive")
        stdev = statistics.stdev(values)
    else:
        first = third = values[0]
        stdev = 0.0
    return {
        "n": len(values),
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "stdev": stdev,
        "min": min(values),
        "max": max(values),
        "iqr": third - first,
    }


def method_summary(rows, test_key="test_recall"):
    test = distribution([row[test_key] for row in rows if row[test_key] is not None])
    return {
        "n": test["n"],
        "mean_train_recall": statistics.mean(row["train_recall"] for row in rows),
        "mean_test_recall": test["mean"],
        "median_test_recall": test["median"],
        "stdev_test_recall": test["stdev"],
        "min_test_recall": test["min"],
        "max_test_recall": test["max"],
        "test_recall_iqr": test["iqr"],
        "mean_runtime_seconds": statistics.mean(row["runtime_seconds"] for row in rows),
        "median_runtime_seconds": statistics.median(row["runtime_seconds"] for row in rows),
    }


def sign_flip_test(differences):
    rng = random.Random(PERMUTATION_SEED)
    observed = abs(sum(differences))
    active = [difference for difference in differences if difference]
    extreme = 0
    for _ in range(PERMUTATIONS):
        bits = rng.getrandbits(len(active))
        total = sum(difference if bits & (1 << index) else -difference for index, difference in enumerate(active))
        extreme += abs(total) >= observed
    return {
        "test": "two-sided paired sign-flip permutation test",
        "p_value": (extreme + 1) / (PERMUTATIONS + 1),
        "permutations": PERMUTATIONS,
        "extreme_permutations": extreme,
        "permutation_seed": PERMUTATION_SEED,
    }


def bootstrap_interval(differences):
    rng = random.Random(BOOTSTRAP_SEED)
    n = len(differences)
    estimates = sorted(sum(rng.choices(differences, k=n)) / n for _ in range(BOOTSTRAP_RESAMPLES))
    interval = []
    for percentile in (0.025, 0.975):
        index = (len(estimates) - 1) * percentile
        lower = int(index)
        interval.append(estimates[lower] + (estimates[lower + 1] - estimates[lower]) * (index - lower))
    return interval


def paired_summary(rows):
    indexed = {(row["held_out"], row["seed"], row["method"]): row for row in rows}
    fold_differences = {
        held_out: [
            indexed[held_out, seed, "ga"]["test_detected"] - indexed[held_out, seed, "random"]["test_detected"]
            for seed in SEEDS
        ]
        for held_out in COLLECTIONS
    }
    count_differences = [sum(counts) for counts in zip(*fold_differences.values())]
    total_per_seed = VARIANTS_PER_COLLECTION * len(COLLECTIONS)
    differences = [difference / total_per_seed for difference in count_differences]
    stats = distribution(differences)
    return {
        **sign_flip_test(count_differences),
        "comparison": "ga minus random",
        "unit": "per-seed mean difference in held-out recall across the three collections",
        "n_seeds": len(SEEDS),
        "mean_difference": stats["mean"],
        "median_difference": stats["median"],
        "stdev_difference": stats["stdev"],
        "difference_iqr": stats["iqr"],
        "mean_difference_bootstrap_ci_95": bootstrap_interval(differences),
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "wins": sum(difference > 0 for difference in count_differences),
        "ties": sum(difference == 0 for difference in count_differences),
        "losses": sum(difference < 0 for difference in count_differences),
        "seed_differences": dict(zip(SEEDS, differences)),
        "by_fold": {
            held_out: distribution([difference / VARIANTS_PER_COLLECTION for difference in fold_differences[held_out]])
            for held_out in COLLECTIONS
        },
    }


def mann_whitney(ga_scores, random_scores):
    ga_n = len(ga_scores)
    random_n = len(random_scores)
    cross_pairs = ga_n * random_n
    u_statistic = sum(
        (ga_score > random_score) + 0.5 * (ga_score == random_score)
        for ga_score in ga_scores
        for random_score in random_scores
    )
    pooled_n = ga_n + random_n
    ties = Counter([*ga_scores, *random_scores])
    tie_correction = sum(count ** 3 - count for count in ties.values()) / (pooled_n * (pooled_n - 1))
    variance = (cross_pairs / 12) * (pooled_n + 1 - tie_correction)
    p_value = 1.0
    if variance > 0:
        distance = max(0.0, abs(u_statistic - cross_pairs / 2) - 0.5)
        p_value = math.erfc(distance / math.sqrt(2 * variance))
    return {
        "test": "two-sided Mann–Whitney U with normal approximation and tie and continuity corrections",
        "comparison": "ga versus random",
        "unit": "mean held-out recall across the three collections per seed",
        "ga_n": ga_n,
        "random_n": random_n,
        "u_statistic": u_statistic,
        "p_value": p_value,
        "vargha_delaney_a12": u_statistic / cross_pairs,
        "interpretation": "supplemental rank comparison because same-seed observations are paired",
    }


def summarize(dataset, rows, tuning):
    by_fold = {}
    by_fold_type = {}
    overall = {}
    for held_out in COLLECTIONS:
        methods = {
            method: [row for row in rows if row["held_out"] == held_out and row["method"] == method]
            for method in METHODS
        }
        by_fold[held_out] = {method: method_summary(records) for method, records in methods.items()}
        by_fold_type[held_out] = {
            defect_type: {
                method: method_summary(records, f"test_{defect_type}_recall")
                for method, records in methods.items()
            }
            for defect_type in DEFECT_TYPES
        }
    for method in METHODS:
        seeds = SEEDS if method in ("ga", "random") else (None,)
        seed_rows = []
        for seed in seeds:
            matching = [row for row in rows if row["method"] == method and row["seed"] == seed]
            seed_rows.append({
                "train_recall": statistics.mean(row["train_recall"] for row in matching),
                "test_recall": statistics.mean(row["test_recall"] for row in matching),
                "runtime_seconds": statistics.mean(row["runtime_seconds"] for row in matching),
            })
        overall[method] = method_summary(seed_rows)

    scores = {
        method: [
            sum(row["test_detected"] for row in rows if row["method"] == method and row["seed"] == seed)
            for seed in SEEDS
        ]
        for method in ("ga", "random")
    }
    return {
        "dataset": {
            "browser": dataset.browser,
            "viewport_height": dataset.height,
            "grid_size": len(dataset.widths),
            "min_width": dataset.widths[0],
            "max_width": dataset.widths[-1],
            "variant_count": len(dataset.variants),
            "zero_detection_variants": sum(not variant.detected for variant in dataset.variants),
            "variants_by_collection": dict(Counter(variant.collection for variant in dataset.variants)),
            "variants_by_type": dict(Counter(variant.defect_type for variant in dataset.variants)),
            "detectable_by_collection": {
                held_out: sum(bool(variant.detected) for variant in dataset.variants if variant.collection == held_out)
                for held_out in COLLECTIONS
            },
        },
        "settings": {
            "seeds": SEEDS,
            "widths_per_candidate": WIDTH_COUNT,
            "evaluations_per_stochastic_run": EVALUATIONS,
            "population_size": POPULATION_SIZE,
            "tournament_size": TOURNAMENT_SIZE,
            "mutation_candidates": MUTATION_CANDIDATES,
            "elite_count": 1,
            "ga_seed_offset": GA_SEED_OFFSET,
            "fitness": "number of training variants detected at one or more selected widths",
            "initial_population": "shared between GA and random for each seed and reused across folds",
            "stochastic_tiebreak": "first encountered among equal fitness values",
            "greedy_tiebreak": "lower width among equal marginal gains",
            "greedy_evaluations": "individual marginal gain calculations",
            "overall_aggregation": "mean of three folds per seed, then a distribution across seeds",
            "runtime": "seconds for candidate selection and training scoring, excluding shared initial sampling, tuning and held-out scoring",
            "tuning_tiebreak": "first mutation probability in the candidate order among equal means",
            "evenly_spaced_rule": "grid indexes nearest to the 0%, 25%, 50%, 75% and 100% positions",
            "device_mapping": "nearest available grid width for each nominal width, with lower widths breaking ties",
        },
        "baseline_widths": {
            "evenly_spaced": evenly_spaced_widths(dataset.widths),
            "device": {"nominal": DEVICE_WIDTHS, "mapped": device_widths(dataset.widths)},
        },
        "tuning": tuning,
        "by_fold": by_fold,
        "by_fold_type": by_fold_type,
        "overall": overall,
        "paired_test": paired_summary(rows),
        "mann_whitney": mann_whitney(scores["ga"], scores["random"]),
    }


def demo(dataset, held_out):
    seed = SEEDS[0]
    print(f"Running the mutation pilot with {held_out} held out (seed {seed} for the live search)", flush=True)
    tuning, _ = tune_mutation(dataset, held_out)
    mutation_probability = tuning["selected_mutation_probability"]
    for candidate in tuning["candidates"]:
        rate = candidate["mutation_probability"]
        recall = candidate["mean_validation_recall"]
        print(f"  Mutation {rate:.2f}  {recall:.1%}", flush=True)
    print(f"Selected mutation probability {mutation_probability:.2f}", flush=True)

    def show_progress(method, generation, evaluations, recall):
        if generation == 0:
            label = "GA" if method == "ga" else "Random"
            print(f"\n{label} checkpoints", flush=True)
            print("Checkpoint  Evaluations  Best training recall", flush=True)
        print(f"{generation:>10}  {evaluations:>11}  {recall:>20.1%}", flush=True)
        sleep(0.12)

    rows, _ = run_fold(dataset, held_out, mutation_probability, seeds=(seed,), on_checkpoint=show_progress)
    print("\nFinal results")
    demo_labels = {"ga": "GA", "random": "Random", "greedy": "Greedy", "evenly_spaced": "Evenly spaced"}
    for row in rows:
        label = demo_labels.get(row["method"])
        if label is None:
            continue
        print(
            f"{label} widths {row['widths']}  "
            f"training {row['train_detected']}/{row['train_total']}  "
            f"held-out {row['test_detected']}/{row['test_total']}"
        )


def write_table(path, rows):
    with path.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    project = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Compare five-width searches on held-out webpage collections.")
    parser.add_argument("--measurements", type=Path, default=project / "data" / "measurements.json")
    parser.add_argument("--output-dir", type=Path, default=project / "data")
    parser.add_argument("--demo", choices=COLLECTIONS, help="stream checkpoints and show results for one fold at seed 0")
    args = parser.parse_args()

    try:
        dataset = load_dataset(args.measurements)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.demo:
        demo(dataset, args.demo)
        return

    rows = []
    convergence = []
    tuning = {}
    pilot_runs = []
    for held_out in COLLECTIONS:
        tuning[held_out], fold_pilot_runs = tune_mutation(dataset, held_out)
        pilot_runs.extend(fold_pilot_runs)
        mutation_probability = tuning[held_out]["selected_mutation_probability"]
        fold_rows, fold_convergence = run_fold(dataset, held_out, mutation_probability)
        rows.extend(fold_rows)
        convergence.extend(fold_convergence)
    summary = summarize(dataset, rows, tuning)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "search_runs.csv"
    convergence_path = args.output_dir / "convergence.csv"
    summary_path = args.output_dir / "summary.json"
    write_table(csv_path, rows)
    write_table(convergence_path, convergence)
    write_table(args.output_dir / "tuning_runs.csv", pilot_runs)
    summary_path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(rows)} search results to {csv_path}")
    print(f"Wrote {len(convergence)} checkpoints to {convergence_path}")
    print(f"Wrote the analysis to {summary_path}")


if __name__ == "__main__":
    main()
