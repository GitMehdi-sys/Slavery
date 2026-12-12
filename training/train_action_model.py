#!/usr/bin/env python3
"""Fine-tune a temporal video classifier and evaluate on a held-out test split."""

import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision.models.video import R3D_18_Weights, r3d_18


NUM_FRAMES = 16
FRAME_SIZE = 112
MEAN = torch.tensor([0.43216, 0.394666, 0.37645]).view(3, 1, 1, 1)
STD = torch.tensor([0.22803, 0.22145, 0.216989]).view(3, 1, 1, 1)


class ClipDataset(Dataset):
    def __init__(self, rows, data_root, labels, augment=False):
        self.rows = rows
        self.data_root = data_root
        self.label_to_id = {label: index for index, label in enumerate(labels)}
        self.augment = augment

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        video_path = self.data_root / row['video_path']
        start, end = float(row['start_seconds']), float(row['end_seconds'])
        sample_times = np.linspace(start, end, NUM_FRAMES, endpoint=False)
        cap = cv2.VideoCapture(str(video_path))
        frames = []
        try:
            for timestamp in sample_times:
                cap.set(cv2.CAP_PROP_POS_MSEC, float(timestamp) * 1000)
                ok, frame = cap.read()
                if not ok or frame is None:
                    raise RuntimeError(f"Could not decode training clip: {video_path} at {timestamp:.3f}s")
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frame = cv2.resize(frame, (FRAME_SIZE, FRAME_SIZE), interpolation=cv2.INTER_AREA)
                frames.append(frame)
        finally:
            cap.release()

        # R3D-18 expects [channels, time, height, width].
        clip = torch.from_numpy(np.stack(frames)).permute(3, 0, 1, 2).float() / 255.0
        if self.augment and random.random() < 0.5:
            clip = torch.flip(clip, dims=(3,))
        clip = (clip - MEAN) / STD
        return clip, self.label_to_id[row['label']]


def read_manifest(path, data_root):
    with path.open(newline='', encoding='utf-8') as stream:
        rows = [row for row in csv.DictReader(stream) if row.get('status') == 'valid']
    if not rows:
        raise SystemExit(f'No valid rows in {path}. Run training/prepare_dataset.py first.')
    for row in rows:
        if not (data_root / row['video_path']).is_file():
            raise SystemExit(f"Missing video referenced by cleaned manifest: {row['video_path']}")
    sessions = {}
    for row in rows:
        sessions.setdefault(row['session_id'], set()).add(row['split'])
    leaked = [session for session, splits in sessions.items() if len(splits) != 1]
    if leaked:
        raise SystemExit(f'Session leakage found for {len(leaked)} sessions; re-run prepare_dataset.py.')
    return rows


def macro_f1(confusion):
    scores = []
    for index in range(len(confusion)):
        tp = int(confusion[index, index])
        fp = int(confusion[:, index].sum()) - tp
        fn = int(confusion[index, :].sum()) - tp
        denom = (2 * tp) + fp + fn
        scores.append((2 * tp / denom) if denom else 0.0)
    return float(np.mean(scores)) if scores else 0.0


def evaluate(model, loader, device, num_labels):
    model.eval()
    confusion = np.zeros((num_labels, num_labels), dtype=np.int64)
    loss_sum = 0.0
    seen = 0
    criterion = nn.CrossEntropyLoss()
    with torch.no_grad():
        for clips, targets in loader:
            clips, targets = clips.to(device), targets.to(device)
            logits = model(clips)
            loss_sum += float(criterion(logits, targets).item()) * targets.shape[0]
            preds = logits.argmax(dim=1)
            for actual, predicted in zip(targets.cpu().tolist(), preds.cpu().tolist()):
                confusion[actual, predicted] += 1
            seen += targets.shape[0]
    return {
        'count': int(seen),
        'loss': loss_sum / max(seen, 1),
        'accuracy': float(confusion.trace() / max(confusion.sum(), 1)),
        'macro_f1': macro_f1(confusion),
        'confusion_matrix': confusion.tolist(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, default=Path('training/data/raw'))
    parser.add_argument('--manifest', type=Path, default=Path('training/data/cleaned/manifest.csv'))
    parser.add_argument('--output-dir', type=Path, default=Path('training/outputs/action_model'))
    parser.add_argument('--epochs', type=int, default=20)
    parser.add_argument('--batch-size', type=int, default=4)
    parser.add_argument('--learning-rate', type=float, default=1e-4)
    parser.add_argument('--seed', type=int, default=17)
    parser.add_argument('--workers', type=int, default=0)
    parser.add_argument('--from-scratch', action='store_true', help='Skip Kinetics-400 pretrained initialization.')
    args = parser.parse_args()

    if args.epochs < 1 or args.batch_size < 1:
        raise SystemExit('--epochs and --batch-size must be positive.')
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)

    data_root = args.data_root.resolve()
    rows = read_manifest(args.manifest, data_root)
    labels = sorted({row['label'] for row in rows})
    splits = {name: [row for row in rows if row['split'] == name] for name in ('train', 'val', 'test')}
    missing = [name for name, subset in splits.items() if not subset]
    if missing:
        raise SystemExit(f"Missing split(s): {', '.join(missing)}. Provide session-separated train, val, and test clips.")
    for label in labels:
        absent = [name for name, subset in splits.items() if not any(row['label'] == label for row in subset)]
        if absent:
            raise SystemExit(f"Label '{label}' has no clip in: {', '.join(absent)}")

    for split_name, subset in splits.items():
        print(f'{split_name}: {len(subset)} clips | {dict(Counter(row["label"] for row in subset))}')
    print(f'Action classes: {labels}')
    print('Warning: small test counts make metrics unstable; review per-class support before interpreting results.')

    loaders = {
        'train': DataLoader(ClipDataset(splits['train'], data_root, labels, augment=True), batch_size=args.batch_size, shuffle=True, num_workers=args.workers),
        'val': DataLoader(ClipDataset(splits['val'], data_root, labels), batch_size=args.batch_size, shuffle=False, num_workers=args.workers),
        'test': DataLoader(ClipDataset(splits['test'], data_root, labels), batch_size=args.batch_size, shuffle=False, num_workers=args.workers),
    }
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    weights = None if args.from_scratch else R3D_18_Weights.KINETICS400_V1
    model = r3d_18(weights=weights)
    model.fc = nn.Linear(model.fc.in_features, len(labels))
    model.to(device)

    train_counts = Counter(row['label'] for row in splits['train'])
    class_weights = torch.tensor([len(splits['train']) / (len(labels) * train_counts[label]) for label in labels], dtype=torch.float32, device=device)
    criterion = nn.CrossEntropyLoss(weight=class_weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=1e-4)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = args.output_dir / 'best_action_model.pt'
    best_val_f1 = -1.0

    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss, total_seen, total_correct = 0.0, 0, 0
        for clips, targets in loaders['train']:
            clips, targets = clips.to(device), targets.to(device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(clips)
            loss = criterion(logits, targets)
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item()) * targets.shape[0]
            total_seen += targets.shape[0]
            total_correct += int((logits.argmax(1) == targets).sum().item())

        val_metrics = evaluate(model, loaders['val'], device, len(labels))
        print(
            f"epoch {epoch:02d}/{args.epochs} "
            f"train_loss={total_loss / max(total_seen, 1):.4f} "
            f"train_acc={total_correct / max(total_seen, 1):.3f} "
            f"val_loss={val_metrics['loss']:.4f} val_macro_f1={val_metrics['macro_f1']:.3f}"
        )
        if val_metrics['macro_f1'] > best_val_f1:
            best_val_f1 = val_metrics['macro_f1']
            torch.save({
                'architecture': 'torchvision.r3d_18',
                'model_state_dict': model.state_dict(),
                'labels': labels,
                'num_frames': NUM_FRAMES,
                'frame_size': FRAME_SIZE,
                'mean': MEAN.flatten().tolist(),
                'std': STD.flatten().tolist(),
                'best_validation_macro_f1': best_val_f1,
            }, checkpoint_path)

    checkpoint = torch.load(checkpoint_path, map_location=device, weights_only=True)
    model.load_state_dict(checkpoint['model_state_dict'])
    test_metrics = evaluate(model, loaders['test'], device, len(labels))
    test_metrics['labels'] = labels
    test_metrics['per_class'] = {}
    matrix = np.asarray(test_metrics['confusion_matrix'])
    for index, label in enumerate(labels):
        support = int(matrix[index, :].sum())
        tp = int(matrix[index, index])
        precision = tp / max(int(matrix[:, index].sum()), 1)
        recall = tp / max(support, 1)
        test_metrics['per_class'][label] = {
            'support': support,
            'precision': precision,
            'recall': recall,
            'f1': (2 * precision * recall / max(precision + recall, 1e-12)),
        }
    test_metrics['checkpoint'] = str(checkpoint_path)
    test_metrics['note'] = 'Held-out clip classification only; not a moral or intent score.'
    report_path = args.output_dir / 'test_metrics.json'
    report_path.write_text(json.dumps(test_metrics, indent=2), encoding='utf-8')
    print(f'Test metrics: {report_path}')
    print(json.dumps(test_metrics, indent=2))


if __name__ == '__main__':
    main()
