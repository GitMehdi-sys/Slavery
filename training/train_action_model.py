"""Fine-tune R3D-18 using train and validation clips only."""

import argparse
import platform
import random
import resource
import time
from collections import Counter
from pathlib import Path

import cv2
import meva_stream
import numpy as np
import torch
import torchvision
from media_audit import read_manifest, sha256_file, source_revision, write_json
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision.models.video import R3D_18_Weights, r3d_18

NUM_FRAMES = 16
FRAME_SIZE = 112
MEAN = torch.tensor([0.43216, 0.394666, 0.37645]).view(3, 1, 1, 1)
STD = torch.tensor([0.22803, 0.22145, 0.216989]).view(3, 1, 1, 1)


def read_clip(video_path, start, end, augment=False):
    sample_times = np.linspace(start, end, NUM_FRAMES, endpoint=False)
    cap = cv2.VideoCapture(str(video_path))
    frames = []
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        for timestamp in sample_times:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, int(timestamp * fps)):
                raise RuntimeError(f'Could not seek clip: {video_path} at {timestamp:.3f}s')
            ok, frame = cap.read()
            if not ok or frame is None:
                raise RuntimeError(f'Could not decode clip: {video_path} at {timestamp:.3f}s')
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            frame = cv2.resize(frame, (FRAME_SIZE, FRAME_SIZE), interpolation=cv2.INTER_AREA)
            frames.append(frame)
    finally:
        cap.release()

    return normalize_clip(np.stack(frames), augment)


def normalize_clip(frames, augment):
    # R3D-18 expects [channels, time, height, width].
    clip = torch.from_numpy(frames).permute(3, 0, 1, 2).float() / 255.0
    if augment and random.random() < 0.5:
        clip = torch.flip(clip, dims=(3,))
    clip = (clip - MEAN) / STD
    return clip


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
        if self.data_root is None:
            frames = meva_stream.read_frames(row, NUM_FRAMES, FRAME_SIZE)
            clip = normalize_clip(frames, self.augment)
        else:
            video_path = self.data_root / row['video_path']
            start, end = float(row['start_seconds']), float(row['end_seconds'])
            clip = read_clip(video_path, start, end, self.augment)
        return clip, self.label_to_id[row['label']]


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


def save_checkpoint(path, state):
    tmp = path.with_suffix('.tmp')
    torch.save(state, tmp)
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument(
        '--meva-stream', action='store_true', help='Stream the eight-clip public MEVA pilot in memory.'
    )
    parser.add_argument('--epochs', type=int, default=20)
    parser.add_argument('--batch-size', type=int, default=1)
    parser.add_argument('--learning-rate', type=float, default=1e-4)
    parser.add_argument('--seed', type=int, default=17)
    parser.add_argument('--workers', type=int, default=0)
    parser.add_argument(
        '--from-scratch', action='store_true', help='Skip Kinetics-400 pretrained initialization.'
    )
    parser.add_argument('--resume', action='store_true', help='Continue last.pt in this output directory.')
    parser.add_argument('--patience', type=int, default=5)
    args = parser.parse_args()
    if (
        min(args.epochs, args.batch_size, args.patience) < 1
        or args.workers < 0
        or not 0 < args.learning_rate < float('inf')
    ):
        parser.error(
            'Provide positive epochs, batch size, patience and learning rate, and nonnegative workers.'
        )
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    if args.meva_stream:
        if args.data_root or args.manifest or args.workers:
            parser.error('--meva-stream uses its own index and requires --workers 0.')
        args.manifest = meva_stream.INDEX
        args.output_dir = args.output_dir or Path('training/outputs/meva_pilot')
        data_root = None
        rows = meva_stream.read_index()
    else:
        args.data_root = args.data_root or Path('training/data/raw')
        args.manifest = args.manifest or Path('training/data/cleaned/manifest.csv')
        args.output_dir = args.output_dir or Path('training/outputs/action_model')
        data_root = args.data_root.resolve()
        rows = read_manifest(args.manifest, data_root, {'train', 'val'})
    splits = {name: [r for r in rows if r['split'] == name] for name in ('train', 'val')}
    labels = sorted({row['label'] for row in splits['train']})
    if len(labels) < 2 or set(labels) != {row['label'] for row in splits['val']}:
        parser.error('At least two classes and identical train/validation label sets required.')
    counts = {key: dict(Counter(r['label'] for r in group)) for key, group in splits.items()}
    checkpoint_path = args.output_dir / 'best_action_model.pt'
    latest = args.output_dir / 'last.pt'
    if not args.resume and (checkpoint_path.exists() or latest.exists()):
        parser.error('Existing run. Choose a new --output-dir or --resume.')
    args.output_dir.mkdir(parents=True, exist_ok=True)
    config = {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items() if k != 'resume'}
    config['manifest_sha256'] = sha256_file(args.manifest)
    resume = torch.load(latest, map_location='cpu', weights_only=True) if args.resume else None
    if resume:
        previous = resume['run']['config']
        if not checkpoint_path.exists() or any(
            previous.get(k, False) != v for k, v in config.items() if k != 'epochs'
        ):
            parser.error('Resume requires the original manifest, run configuration and best checkpoint.')
        if args.epochs <= resume['epoch']:
            parser.error('Increase --epochs beyond the completed epoch.')

    loaders = {
        'train': DataLoader(
            ClipDataset(splits['train'], data_root, labels, augment=True),
            batch_size=args.batch_size,
            shuffle=True,
            num_workers=args.workers,
        ),
        'val': DataLoader(
            ClipDataset(splits['val'], data_root, labels),
            batch_size=args.batch_size,
            shuffle=False,
            num_workers=args.workers,
        ),
    }
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    weights = None if args.from_scratch else R3D_18_Weights.KINETICS400_V1
    run = {
        'config': config,
        'class_counts': counts,
        'source_commit': source_revision(),
        'device': str(device),
        'gpu': torch.cuda.get_device_name() if device.type == 'cuda' else None,
        'weights': str(weights),
        'python': platform.python_version(),
        'torch': str(torch.__version__),
        'torchvision': str(torchvision.__version__),
        'opencv': cv2.__version__,
        'numpy': np.__version__,
    }
    print(run, flush=True)
    model = r3d_18(weights=None if resume else weights)
    model.fc = nn.Linear(model.fc.in_features, len(labels))
    model.to(device)

    train_counts = Counter(row['label'] for row in splits['train'])
    class_weights = torch.tensor(
        [len(splits['train']) / (len(labels) * train_counts[label]) for label in labels],
        dtype=torch.float32,
        device=device,
    )
    criterion = nn.CrossEntropyLoss(weight=class_weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=1e-4)
    best_val_f1, start_epoch, stale = -1.0, 1, 0
    if resume:
        model.load_state_dict(resume['model_state_dict'])
        optimizer.load_state_dict(resume['optimizer'])
        start_epoch = resume['epoch'] + 1
        best = torch.load(checkpoint_path, map_location='cpu', weights_only=True)
        if best['run']['config']['manifest_sha256'] != config['manifest_sha256']:
            parser.error('Best checkpoint belongs to another manifest.')
        best_val_f1, stale = resume['best_validation_macro_f1'], resume['stale']
        best_val_f1 = max(best_val_f1, best['best_validation_macro_f1'])
        del resume, best

    for epoch in range(start_epoch, args.epochs + 1):
        # Epoch-specific seeds reproduce shuffle and augmentation across restarts.
        random.seed(args.seed + epoch)
        torch.manual_seed(args.seed + epoch)
        started = time.perf_counter()
        if device.type == 'cuda':
            torch.cuda.reset_peak_memory_stats()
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
            f'epoch {epoch:02d}/{args.epochs} '
            f'train_loss={total_loss / max(total_seen, 1):.4f} '
            f'train_acc={total_correct / max(total_seen, 1):.3f} '
            f'val_loss={val_metrics["loss"]:.4f} val_macro_f1={val_metrics["macro_f1"]:.3f}'
        )
        improved = val_metrics['macro_f1'] > best_val_f1
        stale = 0 if improved else stale + 1
        best_val_f1 = max(best_val_f1, val_metrics['macro_f1'])
        profile = {
            'epoch': epoch,
            'seconds': time.perf_counter() - started,
            'process_peak_rss_mib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            / (1024**2 if platform.system() == 'Darwin' else 1024),
            'gpu_peak_mib': torch.cuda.max_memory_allocated() / 1024**2 if device.type == 'cuda' else None,
            'validation': val_metrics,
        }
        state = {
            'architecture': 'torchvision.r3d_18',
            'model_state_dict': model.state_dict(),
            'labels': labels,
            'num_frames': NUM_FRAMES,
            'frame_size': FRAME_SIZE,
            'mean': MEAN.flatten().tolist(),
            'std': STD.flatten().tolist(),
            'epoch': epoch,
            'best_validation_macro_f1': best_val_f1,
            'run': run,
            'profile': profile,
        }
        if improved:
            save_checkpoint(checkpoint_path, state)
        save_checkpoint(latest, dict(state, optimizer=optimizer.state_dict(), stale=stale))
        write_json(args.output_dir / f'epoch-{epoch:04d}.json', dict(run=run, **profile))
        if stale >= args.patience:
            print(f'Early stopping after {stale} epochs without improvement.')
            break


if __name__ == '__main__':
    main()
