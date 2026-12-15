"""Sort events, releasing desks before reassigning them at the same time."""
import sys


def main():
    n = int(sys.stdin.readline())
    events = []
    for _ in range(n):
        start, end = map(int, sys.stdin.readline().split())
        events.extend(((start, 1), (end, -1)))
    active = peak = 0
    for _, delta in sorted(events):
        active += delta
        peak = max(peak, active)
    print(peak)


if __name__ == "__main__":
    main()
