"""Score the first alarm per complete video with the IWDD 2027 onset tolerance."""

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from import_mivia_annotations import WINDOW_SECONDS
from media_audit import read_manifest, sha256_file, source_revision, write_json


def score(records):
    counts = Counter()
    errors = []
    for row in records:
        onset, alarm = row['onset'], row['alarm']
        if onset is None:
            counts['tn' if alarm is None else 'negative_false_alarms'] += 1
        elif alarm is None:
            counts['fn'] += 1
        else:
            errors.append(abs(alarm - onset))
            # IWDD counts a mistimed alarm as FP. FN means no alarm at all.
            counts['tp' if onset - 3 <= alarm <= onset + 10 else 'mistimed'] += 1
    tp, fn = counts['tp'], counts['fn']
    fp = counts['negative_false_alarms'] + counts['mistimed']
    return {
        'videos': len(records),
        'tp': tp,
        'fp': fp,
        'fn': fn,
        'tn': counts['tn'],
        'negative_false_alarms': counts['negative_false_alarms'],
        'mistimed': counts['mistimed'],
        'precision': tp / max(1, tp + fp),
        'recall': tp / max(1, tp + fn),
        'f1': 2 * tp / max(1, 2 * tp + fp + fn),
        'mean_absolute_onset_error_seconds': sum(errors) / len(errors) if errors else None,
    }


def summarize(records):
    by_condition = {}
    for field in ('time_of_day', 'lighting', 'label'):
        groups = defaultdict(list)
        for row in records:
            groups[row[field] or 'unknown'].append(row)
        by_condition[field] = {name: score(group) for name, group in groups.items()}
    return {'overall': score(records), 'by_condition': by_condition, 'predictions': records}


def windows(duration):
    # Scan at a one-second stride, including the final partial stride. No annotation crops.
    if not 0 < duration < math.inf:
        raise ValueError('Invalid video duration')
    for offset in range(max(0, math.ceil(duration - WINDOW_SECONDS)) + 1):
        end = min(duration, WINDOW_SECONDS + offset)
        yield max(0, end - WINDOW_SECONDS), end


def first_alarm(path, duration, predict, threshold):
    for start, end in windows(duration):
        confidence = predict(path, start, end)
        if not 0 <= confidence <= 1:
            raise ValueError('Invalid probability')
        if confidence >= threshold:
            # This is the first instant all input frames are available.
            return end, confidence
    return None, None


def evaluation_threshold(split, threshold, validation_report, manifest_sha, checkpoint_sha):
    if split == 'test':
        if not validation_report or threshold is not None:
            raise ValueError('Use --validation-report alone to freeze the selected validation threshold.')
        report = json.loads(validation_report.read_text())
        if (
            report['split'] != 'val'
            or report['manifest_sha256'] != manifest_sha
            or report['checkpoint_sha256'] != checkpoint_sha
            or report['stride_seconds'] != 1
            or report['window_seconds'] != WINDOW_SECONDS
        ):
            raise ValueError('Validation settings do not match this evaluation.')
        threshold = report['threshold']
    if threshold is None or not 0 < threshold <= 1:
        raise ValueError('Provide a threshold in (0, 1].')
    return threshold


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--data-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--split', choices=('val', 'test'), default='val')
    parser.add_argument('--threshold', type=float)
    parser.add_argument('--validation-report', type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output path.')
    digest = sha256_file(args.manifest)
    checkpoint_sha = sha256_file(args.checkpoint)
    try:
        threshold = evaluation_threshold(
            args.split, args.threshold, args.validation_report, digest, checkpoint_sha
        )
    except ValueError as exc:
        parser.error(str(exc))
    import torch
    from torchvision.models.video import r3d_18
    from train_action_model import FRAME_SIZE, MEAN, NUM_FRAMES, STD, read_clip

    ckpt = torch.load(args.checkpoint, map_location='cpu', weights_only=True)
    labels = ckpt['labels']
    if (
        ckpt['run']['config']['manifest_sha256'] != digest
        or set(labels) != {'no_dumping', 'dynamic_dumping', 'static_dumping'}
        or ckpt['num_frames'] != NUM_FRAMES
        or ckpt['frame_size'] != FRAME_SIZE
        or ckpt['mean'] != MEAN.flatten().tolist()
        or ckpt['std'] != STD.flatten().tolist()
    ):
        parser.error('Expected an IWDD checkpoint and its original manifest and preprocessing.')
    rows = read_manifest(args.manifest, args.data_root, {args.split})
    if len({row['video_sha256'] for row in rows}) != len(rows):
        parser.error('Expected one annotation per video.')
    model = r3d_18(weights=None, num_classes=len(labels))
    model.load_state_dict(ckpt['model_state_dict'])
    model.eval()

    @torch.inference_mode()
    def predict(path, start, end):
        clip = read_clip(args.data_root / path, start, end)
        probabilities = model(clip.unsqueeze(0)).softmax(dim=1)[0]
        return 1 - probabilities[labels.index('no_dumping')].item()

    records = []
    for row in rows:
        duration = float(row['duration_seconds'])
        alarm, confidence = first_alarm(row['video_path'], duration, predict, threshold)
        onset = float(row['onset_seconds']) if row['onset_seconds'] else None
        if (
            row['label'] not in labels
            or (onset is None) != (row['label'] == 'no_dumping')
            or (onset is not None and not 0 <= onset < duration)
        ):
            raise ValueError(f'Invalid onset for {row["video_path"]}')
        records.append(
            {
                'video': row['video_path'],
                'onset': onset,
                'alarm': alarm,
                'confidence': confidence,
                'label': row['label'],
                'time_of_day': row['time_of_day'],
                'lighting': row['lighting'],
            }
        )
    report = summarize(records)
    report.update(
        split=args.split,
        threshold=threshold,
        window_seconds=WINDOW_SECONDS,
        stride_seconds=1,
        manifest_sha256=digest,
        checkpoint_sha256=checkpoint_sha,
        source_commit=source_revision(),
    )
    write_json(args.output, report)
    print(report['overall'])


if __name__ == '__main__':
    main()
