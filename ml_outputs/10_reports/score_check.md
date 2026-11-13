# Score check (safety scoring)

Experienced-rider rides (named by the team): run_20261018T165607, run_20261018T160306, run_20261004T171924

- run_20261018T165607: overall 7.2, rank 11/16 of the fully measured rides
- run_20261018T160306: overall 10.0, PARTIAL score (vibration ride) - not ranked
- run_20261004T171924: not in the labelled dataset, cannot be scored

Rider groups (fully measured rides only):

- female: 14 rides, median overall 7.4, harsh moments 31, critical 0
- male: 2 rides, median overall 7.3, harsh moments 4, critical 0
- experienced: 1 rides, median overall 7.2, harsh moments 1, critical 0
- not experienced: 15 rides, median overall 7.4, harsh moments 34, critical 0

```
rank                 run  overall  base  harsh  critical  partial  experienced gender  cat_braking  cat_smoothness  cat_speed_breakers  cat_starting  cat_turns
   1 run_20261016T174457     8.16  8.16      0         0    False        False female         10.0            6.28                6.74         10.00       8.83
   2 run_20261004T170013     8.11  8.36      1         0    False        False female         10.0            7.09                6.14         10.00       9.06
   3 run_20261018T163617     7.80  8.30      2         0    False        False female         10.0            7.43                6.34         10.00       8.08
   4 run_20261018T164655     7.60  8.10      2         0    False        False female         10.0            7.77                3.36         10.00       8.83
   5 run_20261016T172550     7.51  8.01      2         0    False        False female         10.0            7.10                6.30         10.00       7.17
   6 run_20261004T173822     7.48  7.48      0         0    False        False female         10.0            5.34                7.32         10.00       6.42
   7 run_20261016T174017     7.45  7.45      0         0    False        False female         10.0            5.15                6.37          5.50       9.49
   8 run_20261018T161940     7.43  7.68      1         0    False        False   male         10.0            6.72                3.76         10.00       8.00
   9 run_20261018T172449     7.42  7.67      1         0    False        False female         10.0            6.52                3.14         10.00       8.70
  10 run_20261016T175118     7.33  7.83      2         0    False        False female         10.0            5.07                7.38          9.95       8.51
  11 run_20261018T165607     7.17  7.42      1         0    False         True female         10.0            7.01                2.18          9.08       7.90
  12 run_20261018T174914     7.07  7.82      3         0    False        False   male         10.0            6.81                5.78          6.45       8.84
  13 run_20261003T172454     6.93  7.18      1         0    False        False female         10.0            5.74                6.78          3.49       7.98
  14 run_20261018T173551     6.19  7.44      5         0    False        False female         10.0            4.51                5.56         10.00       8.76
  15 run_20261004T172847     6.09  6.84      3         0    False        False female         10.0            3.88                6.31          7.00       7.64
  16 run_20261003T173043     3.86  5.86     11         0    False        False female         10.0            2.49                2.76         10.00       5.97
   - run_20261018T150500    10.00 10.00      0         0     True        False   male         10.0             NaN                 NaN         10.00        NaN
   - run_20261018T160306    10.00 10.00      0         0     True         True female         10.0             NaN                 NaN         10.00        NaN
   - run_20261018T155402     9.87  9.87      0         0     True        False female         10.0             NaN                 NaN          9.55        NaN
   - run_20261018T161137     9.80  9.80      0         0     True        False   male         10.0             NaN                 NaN          9.29        NaN
   - run_20261018T154542     9.43  9.43      0         0     True        False female         10.0             NaN                 NaN          8.02        NaN
   - run_20261016T171847     9.34  9.34      0         0     True        False female         10.0             NaN                 NaN          7.69        NaN
```
