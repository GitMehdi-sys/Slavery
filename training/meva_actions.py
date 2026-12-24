"""Train or inspect a clip-level linear classifier over frozen R3D-18 features."""

import argparse
import json
import time
from collections import Counter
from pathlib import Path

import meva_stream
import requests
import torch
import torchvision
from media_audit import sha256_file, source_revision, write_json
from torch import nn
from torch.nn import functional as F
from torchvision.models.video import R3D_18_Weights, r3d_18
from train_action_model import (
    FRAME_SIZE,
    NUM_FRAMES,
    macro_f1,
    normalize_clip,
    read_clip,
    save_checkpoint,
)

INDEX = Path(__file__).with_name('meva_actions.json')
WEIGHTS = R3D_18_Weights.KINETICS400_V1
OUTPUT = Path('training/outputs/meva_actions')
SEED = 17
STEPS = 100
LEARNING_RATE = 0.01


def backbone():
    model = r3d_18(weights=WEIGHTS)
    model.fc = nn.Identity()
    return model.eval().requires_grad_(False)


def split_rows(rows):
    windows = {}
    for row in rows:
        start = row['first_frame']
        key = row['recording']
        if any(abs(start - other) < meva_stream.WINDOW for other in windows.setdefault(key, [])):
            raise ValueError('Overlapping clips in action index')
        windows[key].append(start)
        if not any(a <= start + meva_stream.WINDOW // 2 <= b for a, b in row['event_frames']):
            raise ValueError('Action missing from center of clip')
    splits = {key: [row for row in rows if row['split'] == key] for key in ('train', 'val')}
    labels = sorted({row['label'] for row in splits['train']})
    if len(labels) < 2 or set(labels) != {row['label'] for row in splits['val']}:
        raise ValueError('Every action needs training and validation examples')
    if len({row['range_sha256'] for row in rows}) != len(rows):
        raise ValueError('Duplicate clip in action index')
    return splits, labels


@torch.no_grad()
def extract(model, rows, session):
    features = []
    for i, row in enumerate(rows, 1):
        frames = meva_stream.read_frames(row, NUM_FRAMES, FRAME_SIZE, session)
        clip = normalize_clip(frames, augment=False)
        features.append(model(clip.unsqueeze(0)))
        print(f'{row["split"]} {i}/{len(rows)}  {row["label"]}', flush=True)
    return torch.cat(features)


def fit(features, targets, num_classes):
    # Center using only training clips. Each example contributes to a single full-batch update per step.
    mean = features.mean(0)
    x = F.normalize(features - mean)
    torch.manual_seed(SEED)
    head = nn.Linear(x.shape[1], num_classes)
    optimizer = torch.optim.AdamW(head.parameters(), lr=LEARNING_RATE)
    weights = targets.bincount(minlength=num_classes).float().reciprocal()
    for _ in range(STEPS):
        optimizer.zero_grad(set_to_none=True)
        loss = F.cross_entropy(head(x), targets, weight=weights)
        loss.backward()
        optimizer.step()
    return {'mean': mean, 'weight': head.weight.detach(), 'bias': head.bias.detach()}


def scores(head, features):
    x = F.normalize(features - head['mean'])
    return F.linear(x, head['weight'], head['bias']).softmax(dim=1)


def metrics(predictions, truth, labels):
    n = len(labels)
    matrix = (truth * n + predictions).bincount(minlength=n * n).reshape(n, n)
    return {
        'accuracy': (truth == predictions).float().mean().item(),
        'macro_f1': macro_f1(matrix.numpy()),
        'confusion_matrix': matrix.tolist(),
        'correct_by_label': dict(zip(labels, matrix.diag().tolist(), strict=True)),
    }


def train(output):
    rows = meva_stream.read_index(INDEX)
    split_rows(rows)
    output.mkdir(exist_ok=True, parents=True)
    if (output / 'classifier.pt').exists() or (output / 'validation.json').exists():
        raise FileExistsError('Choose a fresh output directory to preserve the previous run')
    start = time.monotonic()
    model = backbone()
    with requests.Session() as session:
        features = extract(model, rows, session)
    train_classifier(rows, features, output, start)


def train_classifier(rows, features, output, start):
    splits, labels = split_rows(rows)
    if len(rows) != len(features) or not torch.isfinite(features).all():
        raise ValueError('Missing or invalid video features')
    targets = torch.tensor([labels.index(row['label']) for row in rows])
    train_mask = torch.tensor([row['split'] == 'train' for row in rows])
    head = fit(features[train_mask], targets[train_mask], len(labels))
    val = metrics(scores(head, features[~train_mask]).argmax(1), targets[~train_mask], labels)
    run = {
        'weights': str(WEIGHTS),
        'labels': labels,
        'seed': SEED,
        'steps': STEPS,
        'learning_rate': LEARNING_RATE,
        'frames': NUM_FRAMES,
        'frame_size': FRAME_SIZE,
        'manifest_sha256': sha256_file(INDEX),
        'source_commit': source_revision(),
        'trainer_sha256': sha256_file(Path(__file__)),
        'torch': str(torch.__version__),
        'torchvision': str(torchvision.__version__),
        'class_counts': {key: dict(Counter(r['label'] for r in rows)) for key, rows in splits.items()},
        'bytes_streamed': sum(r['length'] for rows in splits.values() for r in rows),
        'seconds': round(time.monotonic() - start, 2),
    }
    save_checkpoint(output / 'classifier.pt', {'run': run, 'head': head})
    write_json(output / 'validation.json', {'run': run, 'validation': val})
    print(json.dumps(val))


@torch.no_grad()
def predict(output, video, start, example=None):
    state = torch.load(output / 'classifier.pt', map_location='cpu', weights_only=True)
    run = state['run']
    if (run['weights'], run['frames'], run['frame_size']) != (str(WEIGHTS), NUM_FRAMES, FRAME_SIZE):
        raise ValueError('Classifier requires a different video encoder')
    details = {'experimental': True, 'start_seconds': start}
    if example is None:
        clip = read_clip(video, start, start + meva_stream.WINDOW / 30)
    else:
        if run['manifest_sha256'] != sha256_file(INDEX):
            raise ValueError('Validation index changed since training')
        splits, _ = split_rows(meva_stream.read_index(INDEX))
        if not 0 <= example < len(splits['val']):
            raise ValueError('Invalid validation example number')
        row = splits['val'][example]
        details.update(
            expected=row['label'], recording=row['recording'], start_seconds=row['first_frame'] / 30
        )
        clip = normalize_clip(meva_stream.read_frames(row, NUM_FRAMES, FRAME_SIZE), False)
    values = scores(state['head'], backbone()(clip.unsqueeze(0)))[0]
    ranking = sorted(zip(run['labels'], values.tolist(), strict=True), key=lambda pair: -pair[1])
    return {**details, 'uncalibrated_scores': dict(ranking)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--example', type=int, help='Stream one validation example by zero-based index.')
    source.add_argument('--predict', type=Path, help='Rank actions in a six-second window of a local video.')
    parser.add_argument('--start', type=float, default=0)
    args = parser.parse_args()
    if not 0 <= args.start < float('inf') or (args.start and not args.predict):
        parser.error('--start requires --predict and a nonnegative, finite offset')
    if args.predict or args.example is not None:
        print(json.dumps(predict(args.output_dir, args.predict, args.start, args.example), indent=2))
    else:
        train(args.output_dir)
