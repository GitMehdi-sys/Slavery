from ultralytics import YOLO
import shutil
import os
from pathlib import Path

models_dir = Path(__file__).resolve().parent.parent / "src" / "models"
pt_path = models_dir / "yolo11n.pt"
target_ov_dir = models_dir / "yolo11n_openvino_model"

print(f"Loading {pt_path} for OpenVINO FP16 export...")
model = YOLO(str(pt_path))

# FP16 export — no nncf, works with any openvino version
model.export(format='openvino', half=True, imgsz=320)

# Move exported directory to src/models/ if generated in working directory
exported_dir = Path("yolo11n_openvino_model")
if exported_dir.exists():
    if target_ov_dir.exists():
        shutil.rmtree(target_ov_dir)
    shutil.move(str(exported_dir), str(target_ov_dir))

print(f"✅ Export complete -> {target_ov_dir}")
