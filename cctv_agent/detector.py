import os
import psutil as _det_psutil

# setdefault — worker.py sets this first in subprocess context.
# If detector.py is imported standalone (tests, scripts), this fallback fires.
# Formula: half of physical cores, minimum 1.
_det_threads = max(1, (_det_psutil.cpu_count(logical=False) or 2) // 2)
os.environ.setdefault("OMP_NUM_THREADS",      str(_det_threads))
os.environ.setdefault("OPENVINO_NUM_THREADS", str(_det_threads))
del _det_psutil, _det_threads

import shutil
import logging
from pathlib import Path
import numpy as np
from ultralytics import YOLO
from .config import get_config


class Detector:
    """YOLO11 + OpenVINO inference wrapper. Reads all settings from config."""

    def __init__(self, model_path: str = None):
        log = logging.getLogger("detector")
        cfg = get_config()

        if model_path is None:
            default_model = (
                Path(__file__).resolve().parent.parent
                / "src" / "models" / "yolo11n_openvino_model"
            )
            model_path = cfg.get("model.path", str(default_model)) if cfg else str(default_model)

        model_path = Path(model_path).expanduser()
        if not model_path.is_absolute():
            # Config paths are project-relative, independent of the launch directory.
            model_path = Path(__file__).resolve().parent.parent / model_path
        model_path = str(model_path.resolve())

        self._imgsz        = cfg.get("model.imgsz",        320)  if cfg else 320
        self._confidence   = cfg.get("model.confidence",   0.25) if cfg else 0.25
        self._warmup_iters = cfg.get("model.warmup_iters", 3)    if cfg else 3

        if model_path.endswith(".pt"):
            ov_path = model_path[:-3] + "_openvino_model"
        else:
            ov_path = model_path

        if not os.path.exists(ov_path):
            log.info(f"Exporting {model_path} to OpenVINO FP16...")
            print(f"[Detector] Exporting {model_path} to OpenVINO FP16...")
            base_model = YOLO(model_path)
            base_model.export(format="openvino", half=True, imgsz=self._imgsz)
            raw = model_path.replace(".pt", "_openvino_model")
            if os.path.exists(raw) and raw != ov_path:
                if os.path.exists(ov_path):
                    shutil.rmtree(ov_path)
                shutil.move(raw, ov_path)
            log.info(f"Export complete → {ov_path}")
            print(f"[Detector] Export complete -> {ov_path}")
        else:
            log.info(f"Using existing model at {ov_path}")
            print(f"[Detector] Using existing model at {ov_path}")

        log.info(f"Loading {ov_path} (imgsz={self._imgsz}, conf={self._confidence})")
        print(f"[Detector] Loading {ov_path}...")
        self.model = YOLO(ov_path, task="detect")

    def warmup(self, num_iters: int = None):
        log = logging.getLogger("detector")
        if num_iters is None:
            num_iters = self._warmup_iters
        dummy = np.zeros((self._imgsz, self._imgsz, 3), dtype=np.uint8)
        log.info(f"Warming up ({num_iters} passes)...")
        print(f"[Detector] Warming up ({num_iters} passes)...")
        for i in range(num_iters):
            try:
                _ = self.model.predict(dummy, imgsz=self._imgsz, verbose=False, device="cpu")
            except Exception as e:
                log.warning(f"Warmup pass {i+1} failed (non-fatal): {e}")
                print(f"[Detector] Warmup pass {i+1} failed (non-fatal): {e}")
        log.info("Warm-up complete.")
        print("[Detector] Warm-up complete.")

    def detect_raw(self, frames):
        """
        Single frame or list of frames.
        Per-frame loop — OpenVINO batch=1 model does not support list input.
        """
        single = not isinstance(frames, list)
        if single:
            frames = [frames]
        results = []
        for frame in frames:
            res = self.model.predict(
                frame, imgsz=self._imgsz,
                conf=self._confidence,
                verbose=False, device="cpu",
            )
            results.append(res[0])
        return results[0] if single else results
