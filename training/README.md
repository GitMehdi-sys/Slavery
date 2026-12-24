# Temporal action model training

See [public outdoor camera datasets and GPU access](PUBLIC_CAMERA_ACCESS.md) for the [Colab and Kaggle notebook](MEVA_GPU.ipynb), the Street Scene samples and the access status of the waste collection datasets.

This directory provides a training path for **observable action labels**. It does not train a generic “good/bad person” or intent score. The checked-in YOLO11 model still detects people and objects; the training scripts add a separate clip-level R3D-18 temporal classifier.

## Benchmark work carried forward from [issue #1](https://github.com/GitMehdi-sys/Slavery/issues/1)

The MEVA experiments cover everyday actions. The dumping benchmark is still pending.

1. Obtain written permission to train and evaluate on MIVIA-IWDD-500, including permitted storage and processing locations. An alternative source needs rights for both uses, videos with and without dumping, event start times, static/dynamic labels and a separate test split. Report alternative results under that dataset's own name.
2. Choose a processing location allowed by the terms. Only the MEVA experiments support in-memory streaming today. To keep benchmark footage off a personal computer, run the file-based workflow on an approved remote machine or implement streaming for the chosen source before fetching media.
3. Audit every video and annotation pair. For MIVIA, use the 400 development videos for training and validation. Freeze the model and threshold before evaluating the 100 held-out videos. Report event precision, recall, F1, onset timing and false alarms using the official protocol.

## Six-second handling experiment, 24 December 2026

On four held-out cameras the model classified **20/72 windows correctly (27.8%)**. Each of the four classes had 18 test windows. A constant guess would get 18/72. The 80% goal requires at least 58/72. This result does not justify deploying the classifier. The ten-action studies below use different labels and partitions, so their scores cannot measure improvement here.

| Partition | Days in March 2018 | Cameras | Recordings | Windows | Missing usable track | Top-1 |
|---|---|---:|---:|---:|---:|---:|
| Train | 5, 7, 9, 11, 12 | 10 | 70 | 240 | 14 | — |
| Validation | 13 | 5 | 16 | 32 | 26 | 2/32 |
| Test | 15 | 4 | 19 | 72 | 0 | 20/72 |

The most common failure depended on the camera. Only six validation windows had a usable person track. Every test window had a track, but the chosen person may be a bystander. Of 22 test windows predicted as put-downs, six were correct. Four true put-downs were classified as pickups, and five pickups as put-downs. Two cameras supplied 67/72 test windows. Results are sensitive to the small number of recordings.

### Data and method

The [frozen manifest](handling_windows.json) records public MEVA recording IDs, event IDs, center frames, label mappings, splits and SHA-256 hashes of the retrieved ranges. Credit goes to Kitware Inc. and IARPA for [MEVA](https://mevadata.org/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The index uses the same [pinned annotations](https://gitlab.kitware.com/meva/meva-data-repo/-/tree/421841a75577b697c314e952e585aecbb1b99e17/annotation/DIVA-phase-2/MEVA/kitware-meva-training) as the expanded experiment below. [Selection](handling_split.py) used seed 721 and favored larger subjects. Windows do not overlap within a recording. Cameras, dates and recordings are separate across these three partitions. Earlier experiments can contain some of the same source material. Each window is centered using an annotation, so this measures classification given an event time.

The T4 streamed 344 windows and processed 19 RGB frames per window at three samples per second. [YOLO11n-pose, ByteTrack and YOLO11s](handling_tracks.py) supplied within-window person tracks, joints and nearby objects. The tracker starts fresh for every window. Downloads and decoding used memory only. Extraction took about 330 seconds after indexing and model setup. Peak PyTorch CUDA allocation was about 720 MiB, excluding the decoder and runtime.

[The classifier](handling_model.py) summarizes pose, motion, visibility and wrist proximity. It combines one four-class ridge model with two specialists for carry versus other and pickup versus put-down. Other includes texting, opening a door, sitting down and standing up. Validation accuracy and then cross-entropy selected a penalty of 0.5. Missing tracks count as errors. The final column in each confusion matrix counts those misses. The test evaluator checks the manifest and checkpoint against the validation selection.

### Reproduce the handling run

Use an empty output directory. The extractor needs a CUDA device with H.264 decoding. The T4 ran PyTorch 2.14.1+cu130, torchvision 0.29.1+cu130, PyNvVideoCodec 3.0.0, Ultralytics 8.4.254, lap 0.5.14, OpenCV 5.1.0.95, NumPy 2.4.6 and requests. Local fitting used PyTorch 2.8.0+cpu and NumPy 2.5.5.

```bash
python training/handling_split.py
python training/handling_tracks.py
python training/handling_model.py
# Only after freezing the selection
python training/handling_model.py --evaluate
```

For a separate GPU machine, copy only `sources.json` from `training/outputs/handling/` and the extractor with `meva_ranges.py`, `meva_stream.py` and `meva_scale_extract.py`. Run `python handling_tracks.py --work-dir .` there. Copy `observations/traces.json.gz` back to the matching subdirectory under `training/outputs/handling/`. Keep all generated outputs private. Rerun an interrupted extraction with the same configuration to resume it. Use a fresh model directory with `--out` for a new fit.

### Offline review diagnostic

For an authorized local constant-rate video that includes the frame at six seconds, supply a convex zone in normalized frame coordinates. The example rectangle is illustrative. The video must start three seconds before the action of interest.

```bash
python training/handling_review.py example.mp4 --zone '[[0.2,0.2],[0.8,0.2],[0.8,0.9],[0.2,0.9]]'
```

The [diagnostic](handling_review.py) abstains on missing or ambiguous tracks, weak score separation, or insufficient evidence. It checks for a visible wrist near a newly observed item in the zone, a same-class detection remaining nearby for one second and subsequent wrist withdrawal. These geometry checks can confuse different items. The object list covers backpacks, handbags, suitcases, bottles, cups and books. A review zone supplies location only. None of these inputs establishes waste, permission or a violation. The margin is uncalibrated and the rules have synthetic tests only. The score above measures the classifier alone. No review request is transmitted. The [production contract](../docs/CONDUCT_EVENT_PIPELINE.md#future-temporal-proposal-contract) still requires independent validation and evidence controls.

## Expanded MEVA experiment, 23 December 2026

The new model scored **21/80 (26.25%)** on previously unused recordings. On the earlier 69-recording comparison it scored 17/69 (24.6%). The previous best there is 26/69 (37.7%). We kept the earlier checkpoint and application unchanged. The 80% target would require 64 correct predictions on the independent recordings.

| Partition | Recordings | Windows | Automatic top-1 | Given the annotated person |
|---|---:|---:|---:|---:|
| Training, March 5, 7, 9, 11 and 12 | 280 | 2,500 | — | — |
| Validation, March 13 | 40 | 40 | 15/40 | 19/40 |
| Independent test, March 15 | 80 | 80 | 21/80 | 38/80 |
| Earlier comparison | 69 | 69 | 17/69 | — |

[meva_scale.json](meva_scale.json) indexes 2,620 new, nonoverlapping event windows. It contains a label, recording ID, actor coordinates, frame interval, byte range and SHA-256 checksum for each example. Attribution goes to Kitware Inc. and IARPA for [MEVA](https://mevadata.org/), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We mapped ten actions from [Kitware annotations at revision 421841a](https://gitlab.kitware.com/meva/meva-data-repo/-/tree/421841a75577b697c314e952e585aecbb1b99e17/annotation/DIVA-phase-2/MEVA/kitware-meva-training) and sampled eight frames spanning about 1.9 seconds around each annotated event. Video was streamed from public S3 to Colab and decoded in memory. No raw clips were saved locally.

We excluded prior windows and held out whole recordings and days. Some training recordings occur in earlier experiments. Both new evaluation partitions use one event per previously unused recording and equal counts per action. Sampling favors larger subjects. Cameras, sites and staged activities can recur. The model receives the event window in advance. These results measure ten-way classification, not continuous detection, new-site accuracy or dumping.

### Detector and tracking audit

| Measure on independent recordings | YOLO11n at 640 | YOLO11s at 1088 |
|---|---:|---:|
| Person boxes matched | 713/2,197 | 1,011/2,197 |
| Vehicle boxes matched | 192/435 | 231/435 |
| Bag boxes matched | 8/70 | 11/70 |
| Bicycle boxes matched | 2/77 | 23/77 |
| Person boxes assigned to one track, overlap only | 717/2,123 | 984/2,123 |
| Person boxes assigned to one track, velocity and gap handling | 728/2,123 | 1,004/2,123 |

The [audit](meva_scale_report.py) matches detections to annotated boxes of the same category at IoU of at least 0.5 and confidence of at least 0.25. These counts measure recall against available annotations. They do not establish precision. The tracking check considers annotated people present in at least three sampled frames and assigns at most one predicted track to each person. [Association](meva_scale_tracks.py) can extend a track using lower-confidence detections. It operates only within a clip. Actor annotations were used for training and a separate diagnostic. Automatic predictions use image data only. The 17 additional correct predictions with annotated tracks show that selecting and following the right person remains a problem.

### Model and reproducibility

The [training run](meva_scale_fit.py) used a pretrained torchvision Video Swin Tiny on a Colab T4. The frozen prefix produced descriptors from tracked crops. Both final attention blocks, normalization and the classifier were updated for 12 epochs. A class-weighted loss included extra penalties for vehicle actions versus carrying, picking up versus putting down, standing versus sitting, and talking versus texting. Selection used validation accuracy with cross-entropy as the tie-breaker. Epoch 5 won with nearby object evidence. The test labels stayed local. Training and selection finished before test predictions.

The local folder `training/outputs/meva_scale/` contains the tuned final stage and classifier in `tuned.pt`, the selection record, epoch history, per-clip predictions and `report.json`. The model requires the original pretrained prefix. The new pipeline is separate from the deployed application.

To repeat on a CUDA machine with H.264 hardware decoding, run `python training/meva_scale_bundle.py` locally and extract the resulting `gpu_bundle.zip` in a fresh workspace. The original GPU used PyTorch 2.14.1+cu130, torchvision 0.29.1+cu130, PyNvVideoCodec 3.0.0, Ultralytics 8.4.254, NumPy and requests. In that workspace run `python meva_scale_run.py` and then `python meva_scale_run.py --evaluate` after freezing the checkpoint. Preserve each run in a separate directory.

For inference from the repository root on a CUDA machine with those dependencies, use `python training/meva_scale_predict.py --example 0` or `python training/meva_scale_predict.py --video path/to/video.mp4 --center 3`. The ten output scores are uncalibrated. For the local audit, [index creation](meva_scale_index.py) uses the pinned GitLab archive, [split selection](meva_scale_split.py) defines the recording partitions and [object extraction](meva_scale_objects.py) prepares the ground truth. The [report script](meva_scale_report.py) verifies the checkpoint, split membership, labels and predictions.

## Seven-frame SigLIP 2 experiment

The combined model tied the previous best at **26/69 (37.7%)** on the ten-action comparison. Reaching 80% requires at least 56 correct predictions. The existing moving-region model and the application were left unchanged.

| Model | Validation | Initial 30 | Reserve 39 | Top-1 | Macro F1 |
|---|---:|---:|---:|---:|---:|
| Moving regions | 8/20 | 12 | 14 | 26/69 | 0.306 |
| Video Swin with moving regions | 10/20 | 10 | 15 | 25/69 | 0.327 |
| SigLIP 2 with Video Swin and moving regions | 8/20 | 9 | 17 | 26/69 | 0.317 |

Against moving regions, the new model fixed seven errors and lost seven correct predictions. It recognized 3/8 texting actions, up from 0/8. It missed all eight pickups and all four stand-up actions. This comparison has been reused across experiments. It cannot establish performance at a new camera site or accuracy on waste dumping.

A separate [two-stage experiment](meva_siglip_pairs.py) grouped inverse actions and learned their direction separately. It scored 87/214 in training-fold selection and 10/20 on validation. This missed the requirement to exceed both 93/214 and 10/20, so it did not advance to the comparison.

[The feature extractor](meva_siglip_features.py) uses [SigLIP 2 Large](https://huggingface.co/google/siglip2-large-patch16-256) at seven points within each six-second window. It reuses the automatic person and motion proposals from the Video Swin run. Each proposal receives a score from the central frames, changes over time and the match to [short action descriptions](meva_siglip_prompts.py). Training-only annotations supply a separate diagnostic crop. The proposal inputs for validation and comparison exclude action labels and annotated locations.

On four held-out training days the same local classifier recognized 61/214 events from the first candidate, 88/214 using all candidates, and 98/214 with the annotated participant supplied. These are diagnostics on the training data. Even when given a participant, it missed 116 actions. Additional training data should distinguish visually similar actions across new recordings and cameras.

The [trainer](meva_siglip.py) selects the higher validation accuracy, with the training-fold count breaking ties. The standalone fit got 6/20 on validation. Combining with Video Swin, CLIP and motion raised this to 8/20. The combined checkpoint reproduced byte-for-byte in a second training run. Files under `training/outputs/meva_siglip/model/` include the classifier, validation result, comparison result and a CSV with paired predictions.

To repeat, start with the previous Video Swin descriptors in `training/outputs/meva_swin/`, its `main` checkpoint and fold scores, and the motion feature cache. Run `python training/meva_siglip_bundle.py` from the project root. Unpack the resulting `training/outputs/meva_siglip/public.zip` into a fresh CUDA workspace with FFmpeg, PyTorch, OpenCV, NumPy, requests and Transformers. The Colab run used Transformers 5.24.1. Run `python meva_siglip_features.py train val` there. Copy `captions.pt` and the numbered train and val tensors from `semantic/` into `training/outputs/meva_siglip/`. Train from the project root with `python training/meva_siglip.py --out training/outputs/semantic_repeat`.

After selection, run `python meva_siglip_features.py test` in the CUDA workspace, copy the two numbered test tensors to the same local cache and run `python training/meva_siglip.py --out training/outputs/semantic_repeat --evaluate`. A separate [CUDA prediction script](meva_siglip_predict.py) accepts a video path and `--start` in seconds. It ranks the ten actions without a background class.

## Video Swin GPU experiment

On 23 December 2026, the Video Swin model correctly classified **25 of 69 recordings (36.2%)**. The earlier moving-region model remains the accuracy leader at **26 of 69 (37.7%)**. The target of 80% requires 56 correct predictions. No existing model was replaced.

| Model | Training folds | Validation | Initial 30 | Reserve 39 | Combined top-1 | Macro F1 |
|---|---:|---:|---:|---:|---:|---:|
| Moving regions | 80/214 | 8/20 | 12 | 14 | 26/69 | 0.306 |
| Video Swin with moving regions | 88/214 | 10/20 | 10 | 15 | 25/69 | 0.327 |
| Same with 556 extra sequences | 88/214 | 9/20 | — | — | — | — |

The first Video Swin fit reproduced the same weights on a second run from cached descriptors. Its validation score won the comparison with the expanded variant. The checkpoint was frozen before scoring the 69 recordings. It corrected three previous errors and introduced four. It missed all eight pickups and seven of eight texting examples. Future experiments need more independent scenes and better evidence about which actor performed each action. These ten-action results do not measure waste dumping.

The local checkpoint and per-recording scores are in `training/outputs/meva_swin/main/` under `classifier.pt`, `test.json` and `comparison.csv`. The selection record in `training/outputs/meva_swin/selection.json` includes the checkpoint digest. The previous best remains at `training/outputs/meva_regions/classifier.pt`.

### Repeat the Video Swin experiment

[meva_swin_features.py](meva_swin_features.py) reads the central 2.4 seconds of each six-second window. Faster R-CNN proposes people in three frames. Motion peaks supply additional crops. A frozen Video Swin B encoder processes 16 frames in each direction. Only training windows receive a separate crop from the actor annotations. The extractor streams checksum-verified public ranges in memory and writes numerical tensors.

[meva_swin.py](meva_swin.py) combines these features with the existing moving-region features. It trains class-balanced linear classifiers, scores whole clips and individual regions, and estimates blend weights by holding out each of four training days in turn. The 556 optional sequences are additional events from training recordings. Validation accuracy decides which checkpoint advances to the 69-recording comparison. Training-fold accuracy breaks ties. Prior experiments have used this comparison set, so a fresh site-level test is still needed.

Run from the repository root with the moving-region dependencies, FFmpeg, CUDA-enabled PyTorch and torchvision. The GPU extraction run used a Colab T4, PyTorch 2.14.1+cu130, torchvision 0.29.1+cu130 and OpenCV 4.14.0. The local fit used CPU PyTorch 2.8.0. Use a fresh cache when changing encoders or preprocessing. The commands assume the existing CLIP and motion feature cache under `training/outputs/region_features`. The moving-region commands below rebuild it.

```bash
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python training/meva_swin_features.py train val extra
python training/meva_swin.py --features swin_features --main-only --out training/outputs/swin_main_repeat
python training/meva_swin.py --features swin_features --out training/outputs/swin_extra_repeat
```

After selecting and freezing the checkpoint, extract comparison features and score the selected run. Replace the output path if a different checkpoint wins validation.

```bash
python training/meva_swin_features.py test
python training/meva_swin.py --features swin_features --out training/outputs/swin_main_repeat --evaluate
```

The local experiment stores its extracted tensors under `training/outputs/meva_swin`. With CUDA and the encoder dependencies, use `--predict VIDEO --start SECONDS` in place of `--evaluate` for a six-second clip. The output ranks ten ordinary actions. It does not establish whether dumping occurred.

## Additional appearance and motion examples

The two follow-up experiments share the existing ten labels, 214 training clips, 20 validation clips and fixed 69-recording comparison set. The minimum count for 60% top-1 accuracy is 42 of 69. The trials keep the moving-region weights intact. Neither updates the application detector.

The extra examples come from the [Kitware MEVA annotations](https://gitlab.kitware.com/meva/meva-data-repo/-/tree/421841a75577b697c314e952e585aecbb1b99e17/annotation/DIVA-phase-2/MEVA/kitware-meva-training) and the public video source credited below. They reuse 137 training recordings. The search yielded 6,269 labeled intervals in 163 training recordings. To reduce near duplicates the sampler favored larger subjects, different cameras and recordings, and centers more than four seconds from earlier selections in the same recording. The examples are additional actions from familiar scenes. They add no independent test locations.

- [meva_examples.json](meva_examples.json) indexes 560 event centers, 56 per action. It stores the annotation event ID, frame interval, selected box, source size, byte range and checksum. For multi-actor events the tallest annotated box at the event center was used. The frame classifier learns visual appearance from the crop. Its scores are averaged across inverse pairs so that still images cannot choose the motion direction.
- [meva_motion_examples.json](meva_motion_examples.json) links 556 of those same events to video ranges using zero-based indexes into the first file. Four centers were too close to the recording start. Each sequence supplies seven frames spanning 2.4 seconds. The model compares their optical flow with the corresponding central part of a six-second window. The two experiments reuse events, so their example counts cannot be added.
- Both experiments use annotations for training only. For each held-out training day the auxiliary classifiers exclude every example from that day. The original blend settings were selected on the training days. Fold scores are used for selection and should not be treated as independent accuracy estimates.

The additional appearance data improved the training selection count from 80 to 84 out of 214, tied the previous validation result at 8/20 and fell from 26/69 to 23/69 on the fixed comparison. The model missed every pickup and texting example.

The motion experiment used all 556 short sequences. It scored 81/214 across the training folds and 7/20 on validation. The moving-region model scored 80/214 and 8/20 respectively. Five validation predictions changed, losing one correct heavy-carry classification and fixing no errors. The validation comparison is in `training/outputs/meva_motion_examples/validation_comparison.csv`. The new model did not advance to the 69-recording evaluation. The best measured result remains 26/69 (37.7%) from the moving-region model.

Use Python 3.12 with the moving-region dependencies below. The scripts reuse local numerical features under `training/outputs/region_features`. A cold run adds about 375 MB for the single frames or 1.17 GB for the motion sequences, plus the six-second inputs. Video is decoded in memory. Choose fresh output directories for repeated runs.

```bash
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
nice -n 15 .venv/bin/python training/meva_examples.py --output-dir training/outputs/appearance_repeat
nice -n 15 .venv/bin/python training/meva_examples.py --output-dir training/outputs/appearance_repeat --evaluate
nice -n 15 .venv/bin/python training/meva_motion_examples.py --output-dir training/outputs/motion_repeat
```

If the motion run is interrupted during extraction, rerun the same command with the same feature cache. Each finished sequence contributes a small tensor stored under a directory named for the annotation indexes. The loader reuses those tensors, verifies the checksums of newly streamed video ranges and combines the results into `motion_examples.pt`. Up to two video decoders run at once. The cache stores numerical features. Training uses a fresh output directory to protect completed models.

Both scripts accept `--predict path/to/video.mp4 --start 0` and `--evaluate` with the corresponding output directory. Predictions rank ten actions even when none applies.

## Train and evaluate the moving-region model

[meva_regions.py](meva_regions.py) compares up to six areas of motion in each six-second clip. It combines CLIP image and text similarities, optical flow from 13 frames, and the positions of actions seen in similar scenes during training. It also compares forward and reversed motion for three pairs of actions. The pairs cover entering and leaving vehicles, picking up and putting down objects, and sitting down and standing up. Four variants compete on balanced accuracy across held-out training days. All 214 training clips contribute to the scene model. The local classifiers use regions close to annotated people or objects.

[meva_regions.json](meva_regions.json) contains training geometry derived from the [Kitware MEVA annotations](https://gitlab.kitware.com/meva/meva-data-repo/-/tree/421841a75577b697c314e952e585aecbb1b99e17/annotation/DIVA-phase-2/MEVA/kitware-meva-training) and the MEVA examples credited below. The key is the video range checksum from the three training indexes. Each value contains the original frame size, the geometry file checksum, and the closest available box per annotated participant within 30 frames of the window center. The file contains no validation or test locations. At prediction time the model proposes regions using only video frames.

On the 214 training windows the strongest region matched an annotated person or object in 75 cases. At least one of the six regions matched in 160 cases. A match uses a center distance normalized by the larger of region size and actor height, plus a size penalty, with total cost below one. This measures training coverage only. The forward and reverse motion variant won on held-out training days with 80 correct classifications. These folds were used to select the model.

| Model | Validation | Initial test | Reserve | Combined top-1 | Combined macro F1 |
|---|---:|---:|---:|---:|---:|
| Pose | 7/20 | 9/30 | 11/39 | 20/69 (29.0%) | 0.247 |
| Moving regions | 8/20 | 12/30 | 14/39 | 26/69 (37.7%) | 0.306 |

The new model needs 16 more correct answers to reach 60% on these recordings. It recognized 13 of 16 vehicle entries and exits. It missed all object pickups and texting examples. The local file `training/outputs/meva_regions/comparison.csv` pairs the predictions with the previous model. Retraining on one CPU thread from cached features reproduced the saved scores exactly. Using two threads changed scores by less than 0.0005 and left all training and validation predictions unchanged.

Use Python 3.12 and FFmpeg 5.1 or newer from the repository root. The saved model and scores are local to this machine under `training/outputs/meva_regions`. For a local file, `--start` is the time in seconds at the beginning of the six-second window.

```bash
uv pip install --python .venv/bin/python -r training/requirements-focus.txt
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
.venv/bin/python training/meva_regions.py --example 0
.venv/bin/python training/meva_regions.py --predict path/to/video.mp4 --start 0
```

To repeat the run, choose a fresh output directory. The optional feature cache stores numerical features and text embeddings so that interrupted runs can resume. Use a new cache after changing the feature extraction code. Omit `--feature-cache` to stream every clip again. The scripts keep video in memory.

```bash
nice -n 12 .venv/bin/python training/meva_regions.py --feature-cache training/outputs/region_features --output-dir training/outputs/regions_repeat
nice -n 12 .venv/bin/python training/meva_regions.py --feature-cache training/outputs/region_features --output-dir training/outputs/regions_repeat --evaluate
```

The local `training/outputs/meva_regions/class_breakdown.csv` distinguishes training location matches from test classifications. The selected regions matched 13 of 25 training examples of texting and 14 of 19 pickups. On the 69 test clips, the classifier predicted exiting a vehicle 22 times, with 7 correct. It made no pickup predictions. That leaves both locating the action and separating similar movements as open problems.

Every input receives a ranking of the same ten actions. There is no background or dumping label. Multiple people may act at once, and a stationary person using a phone can attract little motion. The same cameras can recur across dates. These recordings have already been used for model comparisons, so an independent evaluation at new sites is still needed.

## Train and use the pose model

[meva_more.json](meva_more.json) adds 79 six-second clips from 79 previously unused recordings on the four training days. The source is the same [Kitware MEVA training set](https://gitlab.kitware.com/meva/meva-data-repo/-/tree/421841a75577b697c314e952e585aecbb1b99e17/annotation/DIVA-phase-2/MEVA/kitware-meva-training) credited below. Each entry maps the source action to one of ten labels, records the event frames and identifies a video byte range with its checksum. The additional ranges total about 299 MB. Video is streamed into memory. Only the indexes, weights and reports need to persist.

[meva_pose.py](meva_pose.py) uses YOLO11n-pose to follow people across ten frames, YOLO11n for scene objects and CLIP ViT-B/32 for visual and text features. It fits linear classifiers and chooses the blend by holding out one training day at a time. The 20 development clips and 69 test recordings stay separate from fitting and weight selection.

| Method | Development | Initial test | Reserve | Both test groups | Combined macro F1 |
|---|---:|---:|---:|---:|---:|
| Original R3D-18, 43 training clips | 4/20 | 8/30 | 9/39 | 17/69 (24.6%) | 0.187 |
| Pose model, 214 training clips | 7/20 | 9/30 | 11/39 | 20/69 (29.0%) | 0.247 |

Repeating the pose fit on the previous 135 training clips gave 17/69. The local file `training/outputs/meva_pose/comparison.csv` pairs the predictions by recording. With the extra clips the model recognized three more object placements and one more texting example, and missed one more phone call. It missed every pickup, standing-up and phone-call example. Reaching 90% requires 63 correct. These small test groups have been used to compare multiple experiments and cameras can recur across days. Performance at other sites remains unknown.

Run from the repository root with Python 3.12 and FFmpeg 5.1 or later. The saved model is in `training/outputs/meva_pose/classifier.pt`. The first run needs the pretrained weights and access to MEVA for streamed examples.

```bash
uv pip install --python .venv/bin/python -r training/requirements-pose.txt
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE
.venv/bin/python training/meva_pose.py --example 0
.venv/bin/python training/meva_pose.py --predict path/to/video.mp4 --start 0
```

Use a fresh directory to reproduce training and evaluation. The commands write `classifier.pt`, `validation.json` and `test.json`.

```bash
nice -n 12 .venv/bin/python training/meva_pose.py --output-dir training/outputs/pose_repeat
nice -n 12 .venv/bin/python training/meva_pose.py --output-dir training/outputs/pose_repeat --evaluate
```

The experiment ranks ten actions in a preselected six-second window. Scores are uncalibrated. A person may be missed or the crop may follow a bystander. There is no background or dumping class. The application detector remains unchanged.

## Compare earlier ten-action classifiers

All three classifiers use six-second MEVA windows centered on annotated actions. Keep the original classifier as the accuracy baseline. Fusion improved on the development split, then made two more errors than the original across the 69 additional recordings.

| Evaluation group | Original | Context | Fusion |
|---|---:|---:|---:|
| Development | 4/20 | 7/20 | 5/20 |
| Initial test | 8/30 | 6/30 | 10/30 |
| Reserve | 9/39 | 4/39 | 5/39 |
| Both test groups | 17/69 | 10/69 | 15/69 |

Fusion improved combined macro F1 from 0.187 to 0.220. It recognized three of five sitting-down clips where the original missed all five. It missed all eight talking-on-phone clips, including three the original recognized. All models missed all four standing-up examples. The initial test and reserve have different class distributions and are too small for reliable deployment estimates.

Use the repository root with Python 3.12 and FFmpeg 5.1 or later. The commands below use the saved checkpoints. The model files are local to this machine and ignored by Git. Keep the pretrained encoder caches available for prediction.

```bash
uv pip install --python .venv/bin/python -r training/requirements-focus.txt
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
.venv/bin/python training/meva_fusion.py --example 0
.venv/bin/python training/meva_context.py --example 0
.venv/bin/python training/meva_actions.py --example 0
```

Replace `--example 0` with `--predict path/to/video.mp4 --start 0` for a local video. The scores rank ten actions and are uncalibrated. Every window receives an action ranking even if none of the actions apply. There is no background class, person tracking or waste dumping label. A crowd or camera movement can draw the crop away from the action.

| Script | Default output under training/outputs | Approach |
|---|---|---|
| `meva_actions.py` | `meva_actions` | Original full-frame R3D-18 with 43 training windows |
| `meva_context.py` | `meva_context_v2` | 135 training windows, optical flow, CLIP image changes and action descriptions |
| `meva_fusion.py` | `meva_fusion` | Full-frame R3D-18 with 135 training windows and a weighted combination of video and image features |

The two expanded experiments add 92 non-overlapping windows from 67 recordings on the same four training days. `meva_extra.json` records the additions. The expanded input is about 586 MB of streamed video ranges per training pass. `meva_test.json` and `meva_reserve.json` cover 69 additional recordings from March 13 and 15. All three new indexes use the Kitware annotation revision and MEVA license described below. Each index records the original action, annotation digest, event frames, recording, byte range and video digest. The video data stays in memory. The pretrained CLIP ViT-B/32 and R3D-18 weights are cached separately.

The image encoder samples five frames in the full scene and the area with strongest motion. Optical flow measures horizontal speed and signed vertical movement. The direction classifier also uses reversed changes for three pairs of inverse actions. The context model gives half of its weight to optical flow, a quarter to direction, and a quarter to text similarity. These choices were selected on the original 20 validation windows. Fusion retrains the video classifier, then searches quarter-step weights that include at least 25% video. It gives equal weight to balanced accuracy across held-out training days and balanced accuracy on the validation set. This makes the 20 windows development data.

### Reproduce the runs and evaluate

Choose empty output paths for training. If using saved models, run the evaluation command without path arguments.

```bash
nice -n 12 .venv/bin/python training/meva_actions.py --output-dir training/outputs/repeat_base
nice -n 12 .venv/bin/python training/meva_context.py --output-dir training/outputs/repeat_context
nice -n 12 .venv/bin/python training/meva_fusion.py --output-dir training/outputs/repeat_fusion
nice -n 12 .venv/bin/python training/evaluate_meva_context.py \
    --baseline training/outputs/repeat_base \
    --context training/outputs/repeat_context \
    --fusion training/outputs/repeat_fusion
```

The evaluator writes `test.json` under the fusion output directory with predictions, confusion matrices, top-1 accuracy and macro F1. It checks the 30 initial test recordings and 39 reserve recordings separately. The initial test informed the decision to develop fusion. The reserve was set aside for the final comparison. The initial set has three clips per action. The reserve has five each for seven actions, one for setting down an object, two for sitting down and one for standing up. The three evaluation groups have distinct recordings, but share days and may share locations and actors. These results are preliminary.

## Train the ten-action MEVA classifier

This experiment ranks ten observable actions in a six-second video window. It covers entering and exiting a vehicle, carrying a heavy object, opening a building door, picking up and setting down objects, sitting down, standing up, talking on a phone and texting. The eight-clip pilot below remains available for object transfer, which had only one usable validation example in this selection.

From the repository root, use Python 3.12 with `training/requirements.txt` installed and FFmpeg 5.1 or newer. These Linux commands limit CPU threads and put Torch's pretrained weights in memory-backed storage.

```bash
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export TORCH_HOME="$(mktemp -d /dev/shm/meva-torch.XXXXXXXX)"
nice -n 15 python training/meva_actions.py
nice -n 15 python training/meva_actions.py --example 0
```

The training command streams about 230 MB once from public S3 and checks the byte ranges and SHA-256 digests. Videos and extracted features stay in memory. Torch downloads about 127 MiB of backbone weights on first use. Keep the same `TORCH_HOME` for subsequent calls to reuse them. The only run outputs are the classifier parameters and validation report in `training/outputs/meva_actions/`. Use `--output-dir PATH` on both commands to select a different run. Training refuses to overwrite an existing run.

Use `--example 0` through `--example 19` to stream one validation clip and compare its label with the ranking. For an existing authorized video, use `--predict path/to/video.mp4 --start 12` to score the window starting at 12 seconds. All scores are uncalibrated. The classifier always ranks the ten known actions, even for unrelated footage. There is no background class, actor tracking, identity inference, event localization or integration with the review queue.

### Model and data

- A frozen Kinetics-400 R3D-18 encoder maps 16 sampled RGB frames to 512 features. Only training examples contribute to the centering mean and the 100 full-batch, class-weighted AdamW steps on the linear classifier. Validation runs once with the trained parameters. The confusion matrix lists actual labels down rows and predicted labels across columns, in `run.labels` order.
- The index contains 43 training windows from March 7, 9, 11 and 12, 2018 and 20 validation windows from March 13 and 15. Each class has three to five training windows and two validation windows. These are 63 windows across 46 original recordings. They are centered on labeled actions and exclude overlapping windows in the same recording. Concurrent activities outside the selected labels or missing annotations can still occur. People and camera locations may recur across days.
- `meva_actions.json` records clip offsets, source action names, original annotation spans, checksums and normalized labels. The 47 entries with `person_` source names use the [Kitware training annotations](https://gitlab.kitware.com/meva/meva-data-repo/-/tree/421841a75577b697c314e952e585aecbb1b99e17/annotation/DIVA-phase-2/MEVA/kitware-meva-training) under `DATE/HH/ID.activities.yml`. The other 16 use the example annotations in the MEVA bucket. Both use the MEVA attribution and video layout below. This is a custom development subset with no independent test partition.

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
