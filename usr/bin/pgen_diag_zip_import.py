#!/usr/bin/python3
"""Import diagnostic pattern videos and images from a ZIP archive safely.

Runs as the unprivileged pgenerator user against the configured video and image
directories. Written for Python 3.5+ compatibility (no f-strings, no post-3.5
stdlib APIs).
"""

from __future__ import print_function

import argparse
import json
import os
import posixpath
import re
import shutil
import stat
import sys
import zipfile
import zlib


VIDEO_EXTS = frozenset((
    ".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi",
    ".hevc", ".h265", ".h264", ".ts", ".m2ts",
))
IMAGE_EXTS = frozenset((
    ".png", ".jpg", ".jpeg", ".bmp", ".ppm", ".gif",
))

MAX_VIDEO_BYTES = 512 * 1024 * 1024
MAX_IMAGE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_EXTRACTED_BYTES = 2 * 1024 * 1024 * 1024
MAX_IMPORT_FILES = 500
MIN_FREE_DISK_BYTES = 64 * 1024 * 1024
COPY_CHUNK_BYTES = 256 * 1024


def sequence_key(name):
    key = re.sub(r"[^a-z0-9_]+", "_", name.lower())
    key = re.sub(r"_+", "_", key).strip("_")
    return key if key else "asset"


def detect_kind(filename):
    _, ext = os.path.splitext(filename)
    ext = ext.lower()
    if ext in VIDEO_EXTS:
        return "video", ext
    if ext in IMAGE_EXTS:
        return "image", ext
    return "", ext


def safe_filename(raw_name, kind):
    name = (raw_name or "").replace("\\", "/")
    name = posixpath.basename(name)
    _, ext = os.path.splitext(name)
    ext = ext.lower()
    allowed = VIDEO_EXTS if kind == "video" else IMAGE_EXTS
    if ext not in allowed:
        return ""
    base = name[:-len(ext)] if ext else name
    base = re.sub(r"[^a-zA-Z0-9._\- ]", "", base)
    base = base.strip(".")
    base = re.sub(r"\s+", "_", base)
    base = re.sub(r"\.{2,}", "_", base)
    base = re.sub(r"_+", "_", base)
    base = base.strip(".")
    if len(base) > 80:
        base = base[:80].rstrip(".")
    if not base:
        base = "custom_video" if kind == "video" else "custom_image"
    return base + ext


def free_disk_bytes(path):
    try:
        st = os.statvfs(path)
        return int(st.f_bavail) * int(st.f_frsize)
    except OSError:
        return -1


def pick_unique_name(dest_dir, filename, batch_seen):
    base, ext = os.path.splitext(filename)
    for idx in range(2, 1000):
        suffix = "_" + str(idx)
        max_base = max(1, 80 - len(suffix))
        cand = base[:max_base] + suffix + ext
        if cand not in batch_seen and not os.path.exists(os.path.join(dest_dir, cand)):
            return cand
    return ""


def remove_video_sequence(video_dir, filename):
    seq_root = os.path.join(video_dir, ".diagseq")
    seq_dir = os.path.join(seq_root, sequence_key(filename))
    real_root = os.path.realpath(seq_root)
    real_seq = os.path.realpath(seq_dir)
    if real_seq != real_root and real_seq.startswith(real_root + os.sep) and os.path.isdir(real_seq):
        try:
            shutil.rmtree(real_seq)
        except OSError:
            pass


def is_ignored_member(raw_path):
    norm = (raw_path or "").replace("\\", "/").strip("/")
    if not norm:
        return True, "Empty entry"
    parts = [p for p in norm.split("/") if p and p != "."]
    if not parts:
        return True, "Empty entry"
    if "__MACOSX" in parts:
        return True, "macOS metadata"
    for part in parts:
        if part.startswith(".") or part == "..":
            return True, "Hidden or invalid path"
    leaf = parts[-1].lower()
    if leaf in ("thumbs.db", "desktop.ini"):
        return True, "System metadata"
    return False, ""


def is_symlink_info(info):
    mode = (info.external_attr >> 16) & 0o170000
    return stat.S_ISLNK(mode)


def import_zip(zip_path, video_dir, image_dir, target_kind, conflict, min_free_bytes):
    if not os.path.isfile(zip_path):
        return {"status": "error", "message": "ZIP archive not found"}, 1

    if target_kind not in ("auto", "video", "image"):
        return {"status": "error", "message": "Invalid target kind"}, 1
    if conflict not in ("overwrite", "skip", "rename"):
        return {"status": "error", "message": "Invalid conflict policy"}, 1

    try:
        zf = zipfile.ZipFile(zip_path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        return {"status": "error", "message": "Invalid ZIP archive: " + str(exc)}, 1

    imported = []
    skipped = []
    errors = []
    video_count = 0
    image_count = 0
    total_extracted = 0
    batch_seen = {"video": set(), "image": set()}
    pid = os.getpid()

    try:
        members = zf.infolist()
        for idx, info in enumerate(members):
            raw_name = info.filename or ""
            if raw_name.endswith("/"):
                continue
            if is_symlink_info(info):
                skipped.append({"source": raw_name, "reason": "Symlink ignored"})
                continue
            ignored, reason = is_ignored_member(raw_name)
            if ignored:
                # Quietly ignore OS clutter unless needed; keep summary clean
                continue

            leaf = posixpath.basename(raw_name.replace("\\", "/"))
            detected_kind, _ = detect_kind(leaf)
            if not detected_kind:
                skipped.append({"source": raw_name, "reason": "Unsupported file type"})
                continue
            if target_kind != "auto" and detected_kind != target_kind:
                skipped.append({
                    "source": raw_name,
                    "reason": "Skipped (" + detected_kind + " not selected)",
                })
                continue

            if len(imported) >= MAX_IMPORT_FILES:
                errors.append({
                    "source": raw_name,
                    "message": "ZIP file limit reached (" + str(MAX_IMPORT_FILES) + " files max)",
                })
                break

            max_file_bytes = MAX_VIDEO_BYTES if detected_kind == "video" else MAX_IMAGE_BYTES
            dest_dir = video_dir if detected_kind == "video" else image_dir
            if not os.path.isdir(dest_dir):
                try:
                    os.makedirs(dest_dir)
                except OSError as exc:
                    errors.append({"source": raw_name, "message": "Storage unavailable: " + str(exc)})
                    continue

            safe_name = safe_filename(leaf, detected_kind)
            if not safe_name:
                skipped.append({"source": raw_name, "reason": "Invalid filename"})
                continue

            dest_path = os.path.join(dest_dir, safe_name)
            seen_in_batch = safe_name in batch_seen[detected_kind]
            exists_on_disk = os.path.exists(dest_path)

            if seen_in_batch:
                if conflict == "skip":
                    skipped.append({
                        "source": raw_name,
                        "filename": safe_name,
                        "kind": detected_kind,
                        "reason": "Duplicate name in ZIP, skipped",
                    })
                    continue
                unique = pick_unique_name(dest_dir, safe_name, batch_seen[detected_kind])
                if not unique:
                    errors.append({"source": raw_name, "message": "Could not assign unique filename"})
                    continue
                safe_name = unique
                dest_path = os.path.join(dest_dir, safe_name)
            elif exists_on_disk:
                if conflict == "skip":
                    skipped.append({
                        "source": raw_name,
                        "filename": safe_name,
                        "kind": detected_kind,
                        "reason": "Already exists, skipped",
                    })
                    continue
                if conflict == "rename":
                    unique = pick_unique_name(dest_dir, safe_name, batch_seen[detected_kind])
                    if not unique:
                        errors.append({"source": raw_name, "message": "Could not assign unique filename"})
                        continue
                    safe_name = unique
                    dest_path = os.path.join(dest_dir, safe_name)

            # Pre-check declared size & free space (actual bytes are also checked during streaming)
            if info.file_size > max_file_bytes:
                errors.append({"source": raw_name, "message": "File exceeds size limit"})
                continue
            if total_extracted + info.file_size > MAX_TOTAL_EXTRACTED_BYTES:
                errors.append({"source": raw_name, "message": "Archive exceeds total extraction size limit"})
                break

            avail = free_disk_bytes(dest_dir)
            if avail >= 0 and (avail - info.file_size) < min_free_bytes:
                errors.append({"source": raw_name, "message": "Not enough free disk space on the Pi"})
                break

            tmp_path = os.path.join(
                dest_dir,
                ".WEBUI_DIAG_zip_item_" + str(pid) + "_" + str(idx) + ".part",
            )
            written = 0
            failed_msg = ""
            try:
                with zf.open(info, "r") as src_fh, open(tmp_path, "wb") as dst_fh:
                    while True:
                        chunk = src_fh.read(COPY_CHUNK_BYTES)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > max_file_bytes:
                            failed_msg = "File exceeds size limit"
                            break
                        if total_extracted + written > MAX_TOTAL_EXTRACTED_BYTES:
                            failed_msg = "Archive exceeds total extraction size limit"
                            break
                        dst_fh.write(chunk)
            except RuntimeError as exc:
                failed_msg = "Could not extract entry (" + str(exc) + ")"
            except (zipfile.BadZipFile, zlib.error, OSError) as exc:
                failed_msg = "Extraction failed: " + str(exc)

            if failed_msg:
                try:
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
                except OSError:
                    pass
                errors.append({"source": raw_name, "message": failed_msg})
                if "total extraction size limit" in failed_msg:
                    break
                continue

            if written == 0:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                skipped.append({"source": raw_name, "reason": "Empty file"})
                continue

            avail_after = free_disk_bytes(dest_dir)
            if avail_after >= 0 and avail_after < min_free_bytes:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                errors.append({"source": raw_name, "message": "Not enough free disk space on the Pi"})
                break

            try:
                os.replace(tmp_path, dest_path)
            except OSError as exc:
                try:
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
                except OSError:
                    pass
                errors.append({"source": raw_name, "message": "Failed to save file: " + str(exc)})
                continue

            if detected_kind == "video":
                remove_video_sequence(video_dir, safe_name)
                video_count += 1
            else:
                image_count += 1

            total_extracted += written
            batch_seen[detected_kind].add(safe_name)
            imported.append({
                "kind": detected_kind,
                "filename": safe_name,
                "size": written,
                "source": raw_name,
            })
    finally:
        try:
            zf.close()
        except OSError:
            pass

    return {
        "status": "ok",
        "imported": imported,
        "skipped": skipped,
        "errors": errors,
        "counts": {
            "videos": video_count,
            "images": image_count,
            "total": video_count + image_count,
            "skipped": len(skipped),
            "errors": len(errors),
        },
        "total_bytes": total_extracted,
    }, 0


def main():
    parser = argparse.ArgumentParser(description="Import diagnostic patterns from ZIP archive")
    parser.add_argument("--zip", required=True, dest="zip_path")
    parser.add_argument("--video-dir", required=True)
    parser.add_argument("--image-dir", required=True)
    parser.add_argument("--target-kind", default="auto", choices=("auto", "video", "image"))
    parser.add_argument("--conflict", default="overwrite", choices=("overwrite", "skip", "rename"))
    parser.add_argument("--min-free-bytes", type=int, default=MIN_FREE_DISK_BYTES)
    args = parser.parse_args()

    result, code = import_zip(
        args.zip_path,
        args.video_dir,
        args.image_dir,
        args.target_kind,
        args.conflict,
        max(0, int(args.min_free_bytes)),
    )
    sys.stdout.write(json.dumps(result) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
