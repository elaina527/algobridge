# Minimum number of desks

Each task occupies one desk from integer time `s` up to, but excluding, integer time `e`. Its interval is `[s, e)`. A desk becomes available for another task at the exact time the previous task ends. Find the minimum number of desks needed to accommodate all tasks.

## Input

The first line contains the number of tasks `n`, where `0 ≤ n ≤ 200000`. Each of the next `n` lines contains two integers `s e`, where `0 ≤ s < e ≤ 1000000000`. Tasks may have identical times and may appear in any order.

## Output

Print one integer. If there are no tasks, print `0`.

## Sample 1

```text
4
1 4
2 5
4 6
6 8
```

```text
2
```

## Sample 2

```text
3
1 2
1 2
1 2
```

```text
3
```
