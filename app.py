#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Batch Watermark + 720p Encoder (FFmpeg)
---------------------------------------
- Rekursif cari semua video dalam folder input
- Letak watermark.png di tengah video (ambil kira alpha)
- Scale & pad ke 1280x720 (jaga aspect ratio; letterbox jika perlu)
- Encode H.264 + AAC -> .mp4

Contoh:
  python batch_watermark_720.py \
      --input "D:/videos_in" \
      --output "D:/videos_out" \
      --watermark "D:/watermark.png"

Opsyen:
  --gpu                  # Guna h264_nvenc jika tersedia (NVIDIA NVENC)
  --crf 20               # Kualiti (libx264) / cq (NVENC)
  --bitrate-audio 160k   # Bitrate audio AAC
  --ext ".mp4,.mov,.mkv" # Extension yang diproses
  --overwrite            # Replace jika fail output dah wujud
  --dry-run              # Tunjuk command saja (tidak menjalankan)
"""

import argparse
import os
import sys
import subprocess
from pathlib import Path

VIDEO_EXTS_DEFAULT = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm"}

def which(cmd: str) -> bool:
    try:
        subprocess.run([cmd, "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return True
    except Exception:
        return False

def is_video(path: Path, allowed_exts):
    return path.suffix.lower() in allowed_exts

def rel_to_out(in_file: Path, in_root: Path, out_root: Path) -> Path:
    rel = in_file.relative_to(in_root)
    out = out_root / rel
    return out.with_suffix(".mp4")

def probe_is_readable(p: Path) -> bool:
    return p.exists() and p.is_file()

def build_ffmpeg_cmd(
    in_path: Path, out_path: Path, watermark: Path,
    use_gpu: bool, crf: int, abr: str, overwrite: bool
):
    """
    Filter graph:
      [0:v] scale->pad -> [bg]
      [bg][1:v] overlay (center) -> [vout]
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)

    filter_complex = (
        "[0:v]scale=854:-2:force_original_aspect_ratio=decrease,"
        "pad=854:480:(ow-iw)/2:(oh-ih)/2:color=black[bg];"
        "[bg][1:v]overlay=(main_w-overlay_w)/2:(main_h-overlay_h)/2[vout]"
    )

    vcodec = "h264_nvenc" if use_gpu else "libx264"
    if use_gpu:
        # NVENC: guna VBR dengan target kualiti (cq)
        vopts = ["-rc", "vbr", "-cq", str(crf), "-b:v", "0"]
    else:
        vopts = ["-crf", str(crf), "-preset", "medium"]

    cmd = [
        "ffmpeg",
        "-y" if overwrite else "-n",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(in_path),
        "-i", str(watermark),
        "-filter_complex", filter_complex,
        "-map", "[vout]",      # ✅ ambil video hasil overlay
        "-map", "0:a?",        # ambil audio kalau ada
        "-c:v", vcodec,
        *vopts,
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", abr,
        "-movflags", "+faststart",
        str(out_path)
    ]
    return cmd

def main():
    parser = argparse.ArgumentParser(description="Batch watermark videos to 720p.")
    parser.add_argument("--input", "-i", required=True, type=Path, help="Folder input (rekursif).")
    parser.add_argument("--output", "-o", required=True, type=Path, help="Folder output.")
    parser.add_argument("--watermark", "-w", required=True, type=Path, help="Path ke watermark.png")
    parser.add_argument("--gpu", action="store_true", help="Guna h264_nvenc jika ada.")
    parser.add_argument("--crf", type=int, default=20, help="Kualiti (libx264) / cq (NVENC). Default 20.")
    parser.add_argument("--bitrate-audio", default="160k", help="Bitrate audio AAC. Default 160k.")
    parser.add_argument("--ext", default=",".join(sorted(VIDEO_EXTS_DEFAULT)), help="Senarai ext video, contoh: .mp4,.mov,.mkv")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite output jika wujud.")
    parser.add_argument("--dry-run", action="store_true", help="Print command sahaja tanpa run.")
    args = parser.parse_args()

    if not which("ffmpeg"):
        print("ERROR: ffmpeg tak jumpa dalam PATH. Sila pasang FFmpeg dulu.", file=sys.stderr)
        sys.exit(1)

    if not probe_is_readable(args.watermark):
        print(f"ERROR: Watermark tak wujud: {args.watermark}", file=sys.stderr)
        sys.exit(1)

    allowed_exts = {
        (e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower())
        for e in args.ext.split(",") if e.strip()
    }

    processed, skipped, failed = 0, 0, 0

    for src in args.input.rglob("*"):
        if not src.is_file():
            continue
        if not is_video(src, allowed_exts):
            continue

        out_path = rel_to_out(src, args.input, args.output)
        if out_path.exists() and not args.overwrite:
            print(f"[SKIP] Output dah wujud: {out_path}")
            skipped += 1
            continue

        cmd = build_ffmpeg_cmd(
            in_path=src,
            out_path=out_path,
            watermark=args.watermark,
            use_gpu=args.gpu,
            crf=args.crf,
            abr=args.bitrate_audio,
            overwrite=args.overwrite
        )

        print(f"[RUN] {src} -> {out_path}")
        if args.dry_run:
            # Papar command dengan quoting minimal
            pretty = " ".join(f"\"{c}\"" if (" " in c and not c.startswith("-")) else c for c in cmd)
            print(pretty)
            continue

        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(cmd, check=True)
            processed += 1
        except subprocess.CalledProcessError as e:
            print(f"[FAIL] {src} -> {out_path} | {e}", file=sys.stderr)
            failed += 1

    print("\n=== RUMUSAN ===")
    print(f"Berjaya : {processed}")
    print(f"Skip    : {skipped}")
    print(f"Gagal   : {failed}")

if __name__ == "__main__":
    main()
