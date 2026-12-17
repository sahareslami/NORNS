# Claims of the Paper
This page lists the main claims of the paper, the figure that supports each one
and the result to expect from the full evaluation (`bash reproduce.sh`). The
simulator is deterministic, so the numbers should match exactly.

## Expected Numbers
How much lower the GC cost of NORNS is than that of THRESHOLD-ORACLE, the best
static threshold for each corpus and IO-storage-cost-ratio:

| Experiment | Corpus A | Corpus B | Corpus C | Corpus D | OneDrive | Average |
| --- | --- | --- | --- | --- | --- | --- |
| Main (Fig. 6) | 3.7% | 19.7% | 8.6% | 6.2% | 6.0% | 8.8% |
| Lifetime-aware packing (Fig. 9) | 3.3% | 20.9% | 11.0% | 8.2% | 4.8% | 9.7% |
| Fixed IO budget (Fig. 10) | 3.5% | 21.4% | 12.9% | 4.3% | – | 10.5% |
| Weekly-varying IO budget (Fig. 10) | 3.4% | 20.9% | 12.3% | 4.3% | – | 10.2% |

Fig. 6 and 9 are averaged over the ratios 5, 10 and 15; Fig. 10 uses ratio 10.

## Claims
1. **NORNS improves both IO and storage overhead over any static threshold**
   (§5.2, Fig. 5). The NORNS points lie to the lower left of the threshold curve
   in every corpus.
2. **NORNS has a lower GC cost than threshold-based GC** (§5.4, Fig. 1 and 6).
   It is 8.8% lower on average than THRESHOLD-ORACLE, and about 22% (Corpus C) to
   56% (OneDrive) lower than the thresholds used in practice (5% to 10%).
3. **No single threshold suits every corpus and ratio** (§3.2 and §5.3, Fig. 3).
   The best threshold ranges from 2% (Corpus C) to 32% (Corpus B).
4. **NORNS collects containers at different garbage levels** (§5.4, Fig. 7). Its
   distribution is spread out, most clearly in Corpus B, while that of
   THRESHOLD-ORACLE peaks at its threshold.
5. **NORNS adapts to a change of the ratio without tuning** (§5.5, Fig. 8). When
   the ratio rises from 5 to 15 on day 500, its storage overhead rises from about
   7% to 12% (Corpus A) and 8% to 13% (Corpus B), and its GC cost stays below
   that of THRESHOLD-ORACLE.
6. **NORNS keeps its advantage under lifetime-aware packing** (§5.6, Fig. 9). Its
   GC cost is 9.7% lower on average.
7. **NORNS keeps its advantage under a limited IO budget** (§5.7, Fig. 10). Its GC
   cost is 10.5% lower on average with a fixed budget and 10.2% with a varying one.
