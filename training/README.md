# Temporal action model training

This directory provides a training path for **observable action labels**. It does not train a generic “good/bad person” or intent score. The checked-in YOLO11 model still detects people and objects; the training scripts add a separate clip-level R3D-18 temporal classifier.

## What remains for [issue #1](https://github.com/GitMehdi-sys/Slavery/issues/1)

A full training and validation pass succeeded on eight streamed MEVA clips. The dumping benchmark is still pending.

1. Obtain written permission to train and evaluate on MIVIA-IWDD-500, including permitted storage and processing locations. An alternative source needs rights for both uses, videos with and without dumping, event start times, static/dynamic labels and a separate test split. Report alternative results under that dataset's own name.
2. Choose a processing location allowed by the terms. Only the MEVA pilot supports in-memory streaming today. To keep benchmark footage off a personal computer, run the file-based workflow on an approved remote machine or implement streaming for the chosen source before fetching media.
3. Audit every video and annotation pair. For MIVIA, use the 400 development videos for training and validation. Freeze the model and threshold before evaluating the 100 held-out videos. Report event precision, recall, F1, onset timing and false alarms using the official protocol.

## Stream a small public pilot

From the repository root, use Python 3.12 with `training/requirements.txt` installed and FFmpeg 5.1 or newer on the path. Run a single training and validation pass with limited CPU threads on Linux.

```bash
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 nice -n 15 python training/train_action_model.py --meva-stream --from-scratch --epochs 1
```

The loader reads one byte range at a time from MEVA's public S3 bucket. It rejects full-file responses, checks the expected range and SHA-256, then sends H.264 packets through FFmpeg in memory. Each epoch transfers about 25 MB across eight recordings. No footage is cached. Training runs on the machine that starts the command. It writes model checkpoints and metrics (about 510 MiB) to `training/outputs/meva_pilot/` by default. Use `--output-dir` to change this. The example skips downloading pretrained weights.

Five training clips and three validation clips cover picking up, setting down and transferring objects. Splits use separate recording days. Cameras and actors can recur. This pilot checks the training pipeline only. It has no dumping labels or independent test set and cannot establish benchmark accuracy.

**Attribution and changes.** The [Multiview Extended Video with Activities dataset](https://mevadata.org/) by Kitware Inc. and the Intelligence Advanced Research Projects Activity (IARPA) is provided under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) ([source notice](https://mevadata.org/resources/MEVA-data-license.txt)). `meva_pilot.json` contains a subset of activity labels in lowercase, original frame spans, annotation hashes and derived byte ranges. For recording ID `ID`, use its date and start hour to find `examples/annotations/DATE/HH/ID.activities.yml` and `drops-123-r13/DATE/HH/ID.r13.avi` in the [public bucket](https://mevadata-public-01.s3.amazonaws.com/). Each range starts at the preceding keyframe. The decoder samples 16 frames from a six-second window centered on the event spans, resizing each to 112 × 112 RGB.

## MIVIA and other data sources

The MIVIA-IWDD dataset is intended for the ignored local `training/data/raw/mivia_iwdd500/` directory; the video files are not committed to Git. It supports a narrow three-class benchmark: `no_dumping`, `static_dumping`, and `dynamic_dumping`. It does not provide broad “good/bad” labels, personal names, or identity matches. The official repository currently says dataset license terms are still to be added, and the [IWDD 2027 contest page](https://mivia.unisa.it/iwddcontest2027/) provides videos by request. Use the footage only under the organizer's written access terms, keep it local, and do not redistribute it. This is a benchmark experiment, not an approved deployment dataset.

The closest benchmark source is:

- [MIVIA-IWDD-500](https://github.com/MiviaLab/IllegalWasteDumping) is a 500-video CCTV dumping benchmark with 400 training videos, a 100-video public test set, binary dump/no-dump labels, and static/dynamic subtypes. The [official 2027 contest rules](https://mivia.unisa.it/iwddcontest2027/) provide training videos by request and allow those samples for training/validation. The official Drive folders list the videos, but the repository has no general-purpose dataset license. Obtain written terms for the intended use before downloading. The fetch script is ready to use after access is granted; it does not bypass access controls.

Other possible sources for **general action research** are:

- [VIRAT Video Dataset](https://viratdata.org/) is surveillance-style video with annotated activity classes and train/validation partitions. Ground-camera data requires accepting the [VIRAT usage agreement](https://viratdata.org/resources/VIRAT-Video-Data-Set-Protection-Agreement-1-4-11.pdf); that agreement requires protecting personal information and prohibits seeking identities. Its action taxonomy will not directly provide labels such as this site's cleaning or littering rules.
- [AVA Actions](https://research.google.com/ava/) provides spatial and temporal labels for atomic actions in movie clips. Google's [download page](https://sites.research.google/gr/ava/download/) documents the labels and says the dataset is offered under CC BY 4.0. Movie footage is a different camera domain and does not establish site-specific conduct or intent.

AVA and VIRAT can help explore general action recognition; neither is a substitute for a site-held-out test set or labels that match the actions you need. Check each source's current access and use terms before downloading. The training script uses torchvision's Kinetics-400 pretrained R3D-18 weights by default; that initializes the video model but does not provide site action labels.

## Collect and label the target actions

1. Define a short list of visible, time-bounded actions. Write observable start/end rules and an `uncertain` path. Avoid labels like “bad,” “suspicious,” “stealing,” “lazy,” or “deserves penalty”; intent and moral value cannot be determined from a clip alone.
2. Capture or use video only when the site owner has approved the purpose, access, retention, and the applicable notice/consent process. Keep source clips in a private directory; do not commit footage or face crops to Git.
3. Annotate each event with the action label, start/end seconds, recording session, train/val/test split, and an auditable permission reference. Do not include a person's name, face embedding, or identity label.
4. Split by entire recording session and, where possible, by camera/site. Never put clips from the same source recording or session into different splits. Keep test sessions untouched until final evaluation.
5. Include examples of the target action, visually similar actions with a different label, ordinary activity, occlusion, different lighting, and clips where the action is uncertain. Have a second reviewer audit labels and record disagreements.

The `permission_ref` field is an audit pointer, not proof of authorization. Keep its supporting records in the approved private system. Keep private data, annotations and permission records outside Git.

## Fetch the benchmark and prepare it

Use Python 3.12 and install `training/requirements.txt`. Before downloading, keep the written grant, terms, permitted splits, retention limits and expiry in the approved private system. Set `GRANT_REF` to that record's identifier. Keep credentials outside the repository. If required, supply the authorized gdown cookie file with `--cookies-file`. Omit `--include-public-test` from both commands if access covers development only.

```bash
python -m pip install -r training/requirements.txt
root=training/data/raw/mivia_iwdd500
manifest=training/data/cleaned/mivia_manifest.csv
python training/fetch_mivia_iwdd.py --permission-ref "${GRANT_REF:?}" --include-public-test
python training/import_mivia_annotations.py --permission-ref "$GRANT_REF" --include-public-test
python training/prepare_dataset.py --data-root "$root" --annotations "$root/annotations.csv" \
  --output "$manifest" --rejected training/data/cleaned/mivia_rejected.csv
```

The [public test folder](https://drive.google.com/drive/folders/1OnA3rHn5uKAMEuHsQc11oxueTT-TQQwJ) is named `VALIDATION_SET` on Drive. Keep that name on disk. The importer always assigns it to `test`. Only `TRAINING_SET` contributes to the development split.

For an independently recorded size check, add `--drive-index /private/drive-files.json` to the fetch command. The JSON maps each top-level Drive folder ID to a dictionary of relative paths such as `TRAINING_SET/videos/vid0001.mp4`. Each value is a pair `[file_id, size_in_bytes]` from Drive metadata. The fetcher checks all listed paths and IDs before transfer and compares byte counts even when the HTTP response lacks a length header.

Stop on any failed command. A partial directory containing only labels cannot pass import.

1. Fetch checks distinct Drive IDs and requires 400 development video/label pairs and, when requested, 100 public test pairs. Each transfer uses a staging path, verifies the transport length when offered, parses JSON or decodes video, then records file ID, bytes and SHA-256 in a hidden per-folder JSON inventory. Rerun the command to retry interrupted files. Local hashes detect subsequent changes. They do not attest to organizer provenance or detect upstream changes under the same Drive ID. Use a new root for a new release.
2. Import reads one JSON per video, checks decoded duration to within 50 ms and validates onset, label and event type. It records all problems in `annotations.audit.json` and fails on missing, duplicate, corrupt or extra media. Positive and negative samples use four-second windows centered on onset or midpoint and shifted inside the video. Both use the whole recording when shorter than four seconds.
3. The seeded, stratified validation split comes only from development videos. Video IDs stand in for unavailable recording session IDs, so camera/session independence is unverified. Public test videos remain separate. Cleaning checks decoded frame counts, time ranges, source hashes and split leakage. The adjacent `.card.json` records the source revision, private permission reference, split settings, checksums, labels, exact sample assignments and rejections. Keep it private with the manifest. Reject any release with missing items or rejected rows.

The same pipeline can use separately collected, authorized clips. Start with `training/annotations.template.csv`:

```csv
video_path,start_seconds,end_seconds,label,session_id,split,permission_ref
session_001/camera_a.mp4,12.0,16.0,cleaning,session_001,train,approval-record-001
```

`video_path` is relative to the data root. `session_id` is the complete capture session, not an individual event. Keep sessions exclusive to exactly one of `train`, `val`, or `test`.

Run the cleaner:

```bash
python training/prepare_dataset.py
```

It checks required fields, paths, clip times, decodability, permission references, labels, and session/content split leakage. It hashes source files and writes valid rows to `training/data/cleaned/manifest.csv`; invalid rows and reasons go to `training/data/cleaned/rejected.csv`. Review the rejection list and labels before training.

## Train and evaluate

```bash
run=training/outputs/action_model
python training/train_action_model.py --data-root "$root" --manifest "$manifest" \
  --output-dir "$run" --epochs 20 --batch-size 1 --patience 5
```

The trainer uses 16 frames and class-weighted loss. Only train and validation videos are opened. Validation clip macro-F1 selects `best_action_model.pt`. Each epoch saves `last.pt` with optimizer state, plus an epoch JSON containing the configuration, seed, software and weights, class counts, device, wall time, process peak RSS and peak allocated CUDA memory when available. To resume, repeat the command with `--resume` and a larger total epoch count. Keep other arguments unchanged. Use a separate output directory for each new experiment.

Batch size one is the conservative CPU default. A two-thread CPU smoke run with three generated training and three validation clips used about 1.15 GiB peak process RSS and 9–15 seconds per epoch without checkpoint I/O. Profile the target GPU and actual footage separately before increasing batch size or workers.

### Full-video IWDD evaluation

Compare thresholds only on validation videos. The example threshold is illustrative. Freeze preprocessing and the selected validation report before using the public test split. Keep the test set out of any later tuning. Test evaluation requires a validation report matching the manifest, checkpoint and window settings. Use a new filename for each report.

```bash
python training/evaluate_events.py --data-root "$root" --manifest "$manifest" \
  --checkpoint "$run/best_action_model.pt" --split val --threshold 0.5 --output "$run/val.json"
python training/evaluate_events.py --data-root "$root" --manifest "$manifest" \
  --checkpoint "$run/best_action_model.pt" --split test \
  --validation-report "$run/val.json" --output "$run/events.json"
```

This offline baseline scans complete videos at one-second intervals, including the last window, without using the ground-truth crop. It sums the two dumping probabilities and emits the first qualifying window's end time. This is a detection instant. The classifier has no onset regression head.

Following the [IWDD 2027 evaluation protocol](https://mivia.unisa.it/iwddcontest2027/), a positive alarm counts as a hit from three seconds before onset through ten seconds after onset, inclusive. An early or late alarm counts as a false positive, as does any alarm on a negative video. A positive video with no alarm counts as a false negative. Reports contain precision, recall, F1, negative false alarms, timing errors and breakdowns by modality, time of day and lighting. Zero denominators report zero. Public-set experiments cannot establish a private contest score or authorize deployment.

Run the offline suite with `python -m unittest discover -s training -v`. It generates media locally and mocks Drive. Keep the [temporal proposal contract](../docs/CONDUCT_EVENT_PIPELINE.md#future-temporal-proposal-contract) in force before considering any UI or edge use.
