# Verified Findings

Checks each factual claim in an incident report (times, speeds, limits, durations, counts) against machine records, and reports `match`, `conflict`, `not_settled` or `not_checkable` with a citation it can defend.

```
python3 plearun_cli.py REPORT RECORDS_DIR > findings.json   # --explain: reasoning to stderr
make test                                                     # offline, standard library only
```
Python 3.8+, no dependencies, no network. `findings.json` is the output for the provided sample.

## How it works
1. **Read.** Encoding by content (UTF-8 BOM, UTF-8, UTF-16, cp1252 with its 5 undefined bytes passed through). Lines split on CR/LF only.
2. **Parse** into evidence rows that remember their file, row, exact quote and *which clock* produced the time. Camera CSV and notes CSV columns are found by header name; markers, repeated headers and bad rows are skipped. Nested JSON is read by a small span-tracking parser so every value maps to a line. WebVTT cue times stay relative. A reading exported twice (epoch and ISO) counts once.
3. **Times.** Epoch s/ms/us/ns, ISO with or without offset, US dates, `HH:MM`. Naive stamps use the offset that the same file's ISO stamps carry.
4. **Claims.** Sentences become clauses, and each quantity becomes one claim whose text is copied verbatim. A sentence with no quantity is `not_checkable`.
5. **Clocks.** An *anchor* is an event (911 call, stop, on scene...) logged once on two clocks. It gives an offset *interval*. Anchors are combined with Marzullo's intersection algorithm (as in NTP). Two clocks are aligned only when at least two anchors agree, which is never true with a single anchor. Unaligned comparisons carry a slack equal to the largest disagreement seen (at least 120 s).
6. **Judge** with one rule. `match` only if every relevant row supports the claim. `conflict` only if every relevant row contradicts it beyond tolerance plus clock slack. Otherwise `not_settled`. Cameras cannot identify a vehicle, so they never create a conflict. Counts never conflict either, because a log can be partial or include other incidents. `HH:MM` claims are tried on both sides of midnight.
7. **Gate.** The cited row is re-read from the file, and the quote must be an exact substring or the finding drops to `not_settled`.

**Citations.** For CSV and JSON, `row` is the 1-based physical line in the file (marker and header lines count). For WebVTT it is the 1-based cue number.

## Three hardest decisions
1. **Not aligning the sample's clocks.** Each clock pair shares at most one anchor. Where two exist (notes vs. transcript), they disagree by about 5 minutes. Aligning on CAM-03's stop gives "on scene 2m01s after the stop" (a match). Aligning on CAM-07's gives 31 s (a conflict). The notes give 20 to 79 s. Because the evidence cannot decide, the answer is `not_settled`.
2. **Cameras are circumstantial.** CAM-03 reads 61 mph two seconds after its own 0 mph, so readings do not identify the car. Naively, camera readings near 21:14 (62, 61) would "conflict" with 58 mph. The officer's recorded "58 in a 45" is the evidence that settles the speed.
3. **Granularity and row numbering.** One finding per fact, and physical-line rows. Both are documented assumptions, and both are isolated in one place each, so they are easy to change.

## What it gets wrong
- Events are linked by keywords. Negations ("did not stop") and multiple vehicles or units can mislink. Ambiguous rows are dropped, which costs recall.
- A note's `HH:MM` time is placed on the incident date, so a note written after midnight lands on the wrong day. (Report claims are checked against both days.)
- Absolute report times are compared against each record's own clock plus slack, because the report's own clock is unknown. A source that shares no event with any other source keeps the default 120 s slack. If such a clock is minutes off, the tool can still call a conflict on a single row.
- It is deliberately conservative: borderline claims become `not_settled`.

## What breaks first on real records
Free-text event linking, then timezone and DST handling for files that carry only epoch or naive stamps. After that, camera evidence: real exports with plate or lane columns would make it decisive, but this format cannot.

## Tools used
Python 3 (standard library), `unittest`, git. An AI coding assistant was used to analyse the sample data, compare design options, and draft code, tests and documentation. I reviewed, ran and verified everything, and can explain each line.
