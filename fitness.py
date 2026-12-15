def coverage_by_width(widths, variants):
    masks = dict.fromkeys(widths, 0)
    for index, variant in enumerate(variants):
        for width in variant.detected:
            masks[width] |= 1 << index
    return masks


def coverage_mask(candidate, masks):
    covered = 0
    for width in candidate:
        covered |= masks[width]
    return covered


def coverage_count(candidate, masks):
    return coverage_mask(candidate, masks).bit_count()


def marginal_gain(width, covered, masks):
    return (masks[width] & ~covered).bit_count()
