# Verified Findings

Checks each factual claim in an incident report (times, speeds, limits, durations, counts) against machine records and reports `match`, `conflict`, `not_settled` or `not_checkable` with a citation it can defend.

```
python3 plearun_cli.py REPORT RECORDS_DIR > findings.json   # --explain: reasoning on stderr
make test                                                     # offline, standard library only
```
`--llm` lets the provider in `mock_llm.py` choose which supporting row to cite. It never decides a verdict.
Python 3.9+ (the provided `mock_llm.py` needs 3.9; the tool itself runs on 3.8). No dependencies, no network. `findings.json` is the sample output.

## How it works
1. **Read.** Encoding by content: a UTF-8 or UTF-16 BOM, then plain UTF-8, then cp1252 (its undefined bytes don't crash). Lines split on CR/LF only.
2. **Parse** into evidence rows that keep file, row, exact quote and the *clock* that produced the time. CSV columns are found by header name, and markers, repeated headers and bad rows are skipped. JSON goes through a span-tracking parser so each value maps to a line. VTT cue times stay relative. Readings duplicated in two formats count once.
3. **Times.** Epoch (s to ns), ISO with or without offset, US dates and `HH:MM`. A naive stamp uses the offset of its own file's ISO stamps, else the most common offset across all files.
4. **Claims.** Each quantity becomes one claim with its text copied verbatim. A sentence with no quantity is `not_checkable`. A header line (SYNTHETIC / FICTIONAL / "Incident ...") gives the incident date and is not checked.
5. **Clocks.** An anchor is an event (911 call, stop, on scene) logged once on two clocks, and gives an offset *interval*. Anchors are combined with Marzullo's algorithm (as in NTP). Two clocks are aligned only if at least two anchors agree, they are a strict majority, and the agreed offset is at most 120 s wide. Unaligned time comparisons carry one case-wide slack: the largest disagreement seen, between 120 s and 900 s.
6. **Judge.** `match` only if every relevant row supports the claim. `conflict` only if every row contradicts it beyond its tolerance (plus clock slack for times). Otherwise `not_settled`. Cameras cannot identify a vehicle and counts may cover other incidents, so neither ever conflicts. `HH:MM` claims are tried on both sides of midnight.
7. **Gate.** The cited row is re-read from the file. If the quote is not an exact substring, the finding becomes `not_settled`.

**Citations.** For CSV and JSON, `row` is the 1-based physical line, with marker and header lines counted. For WebVTT it is the 1-based cue number.

## Three hardest decisions
1. **Not aligning the sample's clocks.** Every clock pair shares a single anchor, except notes and transcript. Their two anchors disagree by about 5 minutes. The "on scene 2 minutes after the stop" claim comes out as 2m01s using CAM-03's stop, 31 s using CAM-07's, and 20–79 s using the notes. The evidence cannot decide, so it is `not_settled`.
2. **Cameras are circumstantial.** CAM-03 reads 61 mph two seconds after its own 0 mph, so a reading does not identify the car. Camera readings near 21:14 (62, 61) would falsely "conflict" with 58 mph. The officer's "58 in a 45" settles it.
3. **Granularity and row numbering.** One finding per fact, and physical-line rows. Both are documented assumptions, each isolated in one place.

## What it gets wrong
- Events are linked by keywords, so negations ("did not stop") or several vehicles or units can mislink them. Ambiguous rows are dropped, which costs recall.
- A note's `HH:MM` is placed on the incident date, so a note written after midnight lands on the wrong day.
- Report times are compared with each record's own clock plus the case-wide slack. A source that shares no event with any other source never has its offset measured. If its clock is minutes off, one row can still produce a conflict.
- It is deliberately conservative: borderline claims become `not_settled`.

## What breaks first on real records
Free-text event linking breaks first. Next is timezone and DST handling for files with only epoch or naive stamps. Then camera evidence, which needs plate or lane columns to be decisive.

## Tools used
Python 3 standard library, `unittest` and git. An AI coding assistant helped analyse the sample data, compare designs, and draft code, tests and docs. 
