import argparse
import time
from pathlib import Path

import numpy as np


def load_yolo_with_fallback(model_path: str, fallback: str = "yolo11n.pt"):
    from ultralytics import YOLO

    try:
        return YOLO(model_path), model_path
    except Exception as exc:
        if model_path != fallback:
            print(f"[WARN] Could not load {model_path} ({exc}); falling back to {fallback}")
            return YOLO(fallback), fallback
        raise


def benchmark_model(model_path: str, n_frames: int = 100, imgsz: int = 640):
    model, resolved = load_yolo_with_fallback(model_path)
    dummy = np.zeros((imgsz, imgsz, 3), dtype=np.uint8)

    for _ in range(5):
        model(dummy, verbose=False)

    start = time.perf_counter()
    for _ in range(n_frames):
        model(dummy, verbose=False)
    elapsed = time.perf_counter() - start

    fps = n_frames / elapsed
    avg_ms = (elapsed / n_frames) * 1000
    return fps, avg_ms, resolved


def main():
    parser = argparse.ArgumentParser(description="YOLO Export & Benchmark")
    parser.add_argument("--model", default="best5.pt")
    parser.add_argument("--ncnn", action="store_true")
    parser.add_argument("--openvino", action="store_true")
    parser.add_argument("--frames", type=int, default=100)
    args = parser.parse_args()

    print(f"\nBenchmarking model: {args.model}\n")

    print("[1/3] Running PyTorch (.pt) benchmark...")
    fps_pt, ms_pt, resolved_model = benchmark_model(args.model, n_frames=args.frames)
    print(f"  {resolved_model}: {fps_pt:.1f} FPS | {ms_pt:.2f} ms/frame\n")

    model, _ = load_yolo_with_fallback(resolved_model)
    onnx_path = str(Path(resolved_model).with_suffix(".onnx"))
    print("[2/3] Exporting to ONNX...")
    exported = model.export(format="onnx", dynamic=False, simplify=True)
    if exported:
        onnx_path = str(exported)
    print(f"  Saved: {onnx_path}\n")

    print("[3/3] Running ONNX benchmark...")
    fps_onnx, ms_onnx, _ = benchmark_model(onnx_path, n_frames=args.frames)
    print(f"  .onnx: {fps_onnx:.1f} FPS | {ms_onnx:.2f} ms/frame\n")

    if args.ncnn:
        print("Exporting to NCNN...")
        model.export(format="ncnn")

    if args.openvino:
        print("Exporting to OpenVINO...")
        model.export(format="openvino")

    speedup = fps_onnx / max(fps_pt, 1e-6)
    print("Summary:")
    print(f"  PyTorch (.pt) : {fps_pt:7.1f} FPS | {ms_pt:7.2f} ms")
    print(f"  ONNX (.onnx)  : {fps_onnx:7.1f} FPS | {ms_onnx:7.2f} ms")
    print(f"  Speedup       : {speedup:.2f}x\n")


if __name__ == "__main__":
    main()
