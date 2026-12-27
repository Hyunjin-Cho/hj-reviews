"""Line ranges: [[1, 40], [80, 95]], both ends included."""


def ranges_valid(ranges, total):
    return isinstance(ranges, list) and all(isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair) and 1 <= pair[0] <= pair[1] <= total for pair in ranges)


def merged(ranges):
    out = []
    for start, end in sorted(ranges):
        if out and start <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return out


def runs(numbers):
    """Rising numbers as ranges: 1, 2, 3, 7 becomes [1, 3], [7, 7]."""
    return merged([n, n] for n in numbers)


def covers(read, required):
    spans = merged(read)
    return all(any(a <= start and b >= end for a, b in spans) for start, end in required)


def missing_ranges(read, required):
    gaps, index, seen = [], 0, merged(read)
    for start, end in merged(required):
        while index < len(seen) and seen[index][0] <= end:
            left, right = seen[index]
            if left > start:
                gaps.append([start, left - 1])
            start = max(start, right + 1)
            if right > end:
                break
            index += 1
        if start <= end:
            gaps.append([start, end])
    return gaps


def count(ranges):
    return sum(b - a + 1 for a, b in merged(ranges))
