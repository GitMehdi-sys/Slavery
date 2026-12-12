# Temporal action model training

This directory provides a training path for **observable action labels**. It does not train a generic “good/bad person” or intent score. The checked-in YOLO11 model still detects people and objects; the training scripts add a separate clip-level R3D-18 temporal classifier.

## Data available now

The MIVIA-IWDD dataset is intended for the ignored local `training/data/raw/mivia_iwdd500/` directory; the video files are not committed to Git. It supports a narrow three-class benchmark: `no_dumping`, `static_dumping`, and `dynamic_dumping`. It does not provide broad “good/bad” labels, personal names, or identity matches. The official repository currently says dataset license terms are still to be added, and the [IWDD 2027 contest page](https://mivia.unisa.it/iwddcontest2027/) provides videos by request. Use the footage only under the organizer's written access terms, keep it local, and do not redistribute it. This is a benchmark experiment, not an approved deployment dataset.

The closest benchmark source is:

- [MIVIA-IWDD-500](https://github.com/MiviaLab/IllegalWasteDumping) is a 500-video CCTV dumping benchmark with 400 training videos, a 100-video public test set, binary dump/no-dump labels, and static/dynamic subtypes. The [official 2027 contest rules](https://mivia.unisa.it/iwddcontest2027/) provide training videos by request and allow those samples for training/validation. The dataset README has not published a general-purpose license, and direct video downloads currently require organizer access. The fetch script is ready to use after access is granted; it does not bypass access controls.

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

The `permission_ref` field is an audit pointer, not proof of authorization. Keep its supporting records in the approved private system. Store data outside Git; only the scripts and empty template belong here.

## Fetch the benchmark and prepare it

Install `training/requirements.txt` and fetch the official MIVIA-IWDD train set plus its public test set:

```bash
pip install -r training/requirements.txt
python training/fetch_mivia_iwdd.py --include-public-test
python training/import_mivia_annotations.py --include-public-test --permission-ref mivia-2027-access-grant-YYYY-MM-DD
```

The importer creates a stratified train/validation split by video from the official 400-video development set and keeps the official 100-video test set separate. The published annotations do not expose source camera/session groups, so this split cannot guarantee session-level independence within the 400-video development set; treat validation results accordingly. It maps positive samples to static/dynamic dumping based on the source annotations and negatives to `no_dumping`; positive clips use the annotated onset with a short surrounding context window. Then clean and validate the files:

```bash
python training/prepare_dataset.py --data-root training/data/raw/mivia_iwdd500 --annotations training/data/raw/mivia_iwdd500/annotations.csv --output training/data/cleaned/mivia_manifest.csv --rejected training/data/cleaned/mivia_rejected.csv
```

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
python training/train_action_model.py --data-root training/data/raw/mivia_iwdd500 --manifest training/data/cleaned/mivia_manifest.csv --epochs 20 --batch-size 4
```

The trainer reads 16 frames per event clip, fine-tunes R3D-18 with class-weighted loss, chooses the checkpoint by validation macro-F1, and evaluates once on the held-out test split. The output is written under ignored `training/outputs/action_model/`:

- `best_action_model.pt`: weights and model input/class metadata;
- `test_metrics.json`: test accuracy, macro-F1, confusion matrix, and per-class precision/recall/F1/support.

Review metrics by action and camera/site condition; report false alerts per camera-hour on full recordings before considering deployment. A small or unrepresentative test set is not evidence of reliable performance. These are action-classification metrics, not a rating of a person's character or intent. Model output should remain a proposal for human review and must not directly change a person's karma or access.

The trained checkpoint is not yet wired into the edge runtime. Do not replace the current movement heuristic with it until it has been evaluated on authorized, held-out site footage and its inference integration has been reviewed.
