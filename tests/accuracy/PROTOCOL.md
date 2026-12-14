# Proctoring accuracy study (ground truth)

Purpose: measure precision, recall and F1 for each detection signal on real people, cameras and rooms, and tune the
thresholds in `apps/web/src/lib/headpose.ts` and `monitor.ts` from the results. No accuracy figure is claimed until this
study has run.

## Design
- 40 volunteers, each doing a 25-minute scripted proctored attempt (Hexaware employees, written consent; recordings
  deleted after labelling).
- 7 scenarios, each 60-90 s, in random order: typing with glances at the keyboard (normal); looking sideways for 10 s;
  phone in hand; phone face-up on the desk; a second person entering; leaving the seat; reading notes on the lap.
- Conditions: 3 lighting levels (normal office, dim < 50 lux, backlit window), 3 cameras (720p laptop, 1080p USB,
  phone used as a webcam), distances 40 / 70 / 100 cm, with and without glasses.
- Record the screen and the camera with OBS on the volunteer's laptop (local file, not uploaded to HexaIQ).

## Labelling
- Two reviewers label every behaviour interval in `ground_truth_template.csv` format, independently.
- Agreement between the reviewers must reach Cohen's kappa >= 0.8 before scoring; disagreements are resolved by a third.

## Scoring
`python tests/accuracy/score_study.py --base <site> --email <evaluator> --truth study.csv` prints TP, FP, FN,
precision, recall and F1 per signal. Report per lighting, camera and glasses group as well as overall.

## Pass criteria
| Signal | Criterion |
|---|---|
| Typing with glances down | <= 2 false positives per student-hour |
| looking_away | recall >= 0.90 |
| phone_detected | precision >= 0.90, recall >= 0.80 |
| multiple_faces | recall >= 0.95 within 5 s |
| Glasses vs none | F1 drop <= 0.05 |
| Dim light | F1 drop <= 0.10 |

## In the product
Between studies, reviewers label live signals as correct or false alarm (Accuracy page); that gives field precision per
signal. The Scoring agreement tab runs blind human grading against the AI's prompt scores.
