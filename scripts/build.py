#!/usr/bin/env python3
"""Build optimized 64px and 256px transparent PNG icons and logos from raw assets.

Raw assets may be SVG or raster images (PNG, JPG, WebP, ICO, ...); every one is
converted to PNGs with the same file name stem.

Icons are also collected from icons/raw/auto/, merged with icons/raw/ as if they
were one folder. When both contain the same stem, the file in icons/raw/ wins.

Tracks SHA-256 hashes of raw files in scripts/hashes.json so unchanged files
are skipped on subsequent runs. Uses pngquant for lossy PNG compression when
available, keeping whichever output (pngquant or Pillow-optimized) is smaller.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import resvg_py
from PIL import Image, ImageOps

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = Path("scripts/hashes.json")
SIZES = (64, 256)
# SVGs are rasterized at this height, then downscaled like any other raw image.
SVG_RENDER_HEIGHT = 1024
SUPPORTED_EXTENSIONS = {
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".gif",
    ".tif",
    ".tiff",
    ".ico",
}


@dataclass(frozen=True)
class AssetGroup:
    raw_rel: str
    out_base_rel: str
    mode: Literal["square", "height"]
    # Subfolders of raw_rel merged into it; files directly in raw_rel win on stem clashes.
    overlay_dirs: tuple[str, ...] = ()


ASSET_GROUPS: tuple[AssetGroup, ...] = (
    AssetGroup(
        raw_rel="icons/raw", out_base_rel="icons/png", mode="square", overlay_dirs=("auto",)
    ),
    AssetGroup(raw_rel="logos/raw", out_base_rel="logos/png", mode="height"),
)


def sha256_file(path: Path) -> str:
    """Return lowercase hex SHA-256 digest of a file.

    SVG line endings are normalized to LF, so git autocrlf checkouts on Windows
    produce the same hash as CI.
    """
    if path.suffix.lower() == ".svg":
        return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: Path) -> dict[str, dict[str, str]]:
    """Load the hash manifest JSON, ensuring all asset group trees exist."""
    data: dict[str, dict[str, str]]
    if path.is_file():
        with path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise ValueError(f"Manifest {path} must contain a JSON object at top level.")
        data = {}
        for key, value in raw.items():
            if not isinstance(key, str) or not isinstance(value, dict):
                raise ValueError(f"Manifest {path} entry {key!r} must map to a JSON object.")
            cleaned: dict[str, str] = {}
            for fname, fhash in value.items():
                if not isinstance(fname, str) or not isinstance(fhash, str):
                    raise ValueError(
                        f"Manifest {path} entry {key!r}[{fname!r}] must be string -> string."
                    )
                cleaned[fname] = fhash
            data[key] = cleaned
    else:
        data = {}

    for group in ASSET_GROUPS:
        data.setdefault(group.raw_rel, {})
    return data


def save_manifest(path: Path, data: dict[str, dict[str, str]]) -> bool:
    """Write manifest JSON only if content changed. Return True if written."""
    serialized = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if path.is_file():
        existing = path.read_text(encoding="utf-8")
        if existing == serialized:
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(serialized, encoding="utf-8", newline="\n")
    return True


@dataclass(frozen=True)
class PngquantInfo:
    binary: str
    supports_output: bool
    supports_strip: bool


def resolve_pngquant(cli_path: str | None) -> PngquantInfo | None:
    """Locate pngquant binary and detect supported CLI flags."""
    candidate = cli_path or os.environ.get("PNGQUANT_PATH") or shutil.which("pngquant")
    if not candidate:
        return None

    resolved = shutil.which(candidate) if not Path(candidate).is_file() else candidate
    if not resolved:
        return None

    res = subprocess.run(
        [resolved, "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    help_text = (res.stdout or "") + "\n" + (res.stderr or "")
    return PngquantInfo(
        binary=str(Path(resolved)),
        supports_output="--output" in help_text,
        supports_strip="--strip" in help_text,
    )


def open_raw_image(path: Path) -> Image.Image:
    """Open a raw asset as a Pillow image, rasterizing it first if it is an SVG."""
    if path.suffix.lower() != ".svg":
        return Image.open(path)
    try:
        png = resvg_py.svg_to_bytes(
            svg_path=str(path),
            height=SVG_RENDER_HEIGHT,
            resources_dir=str(path.parent),
        )
    except ValueError as exc:
        raise ValueError(f"Could not render SVG {path}: {exc}") from exc
    return Image.open(io.BytesIO(png))


def resize_image(im: Image.Image, size: int, mode: Literal["square", "height"]) -> Image.Image:
    """Resize image preserving aspect ratio and transparency as RGBA."""
    rgba = ImageOps.exif_transpose(im).convert("RGBA")
    w, h = rgba.size
    if w <= 0 or h <= 0:
        raise ValueError(f"Invalid image dimensions: {w}x{h}")

    if mode == "square":
        scale = min(size / w, size / h)
        new_w = max(1, round(w * scale))
        new_h = max(1, round(h * scale))
        resized = rgba.resize((new_w, new_h), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        offset = ((size - new_w) // 2, (size - new_h) // 2)
        canvas.paste(resized, offset)
        return canvas

    new_h = size
    new_w = max(1, round(w * (size / h)))
    return rgba.resize((new_w, new_h), Image.Resampling.LANCZOS)


def _create_temp_png(directory: Path) -> Path:
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".png", dir=directory)
    os.close(fd)
    return Path(tmp_name)


def save_optimized_png(
    img: Image.Image,
    dst: Path,
    pngquant_info: PngquantInfo | None,
    quality: str,
    speed: int,
) -> tuple[int, bool]:
    """Save image as optimized PNG using Pillow and optionally pngquant.

    Returns (final_byte_size, used_pngquant).
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_pillow = _create_temp_png(dst.parent)
    tmp_quant: Path | None = None

    try:
        img.save(tmp_pillow, format="PNG", optimize=True, compress_level=9)
        pillow_size = tmp_pillow.stat().st_size
        winner = tmp_pillow
        used_pngquant = False

        if pngquant_info is not None:
            cmd = [
                pngquant_info.binary,
                f"--quality={quality}",
                f"--speed={speed}",
                "--force",
            ]
            if pngquant_info.supports_output:
                tmp_quant = _create_temp_png(dst.parent)
                cmd.extend(["--output", str(tmp_quant)])
            else:
                ext = ".quant.png"
                tmp_quant = tmp_pillow.with_name(tmp_pillow.stem + ext)
                cmd.append(f"--ext={ext}")
            if pngquant_info.supports_strip:
                cmd.extend(["--strip", "--"])
            cmd.append(str(tmp_pillow))

            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if res.returncode == 0 and tmp_quant.is_file():
                quant_size = tmp_quant.stat().st_size
                if quant_size > 0 and quant_size < pillow_size:
                    winner = tmp_quant
                    used_pngquant = True
            elif res.returncode in (98, 99):
                # 98: output larger than input; 99: quality below minimum threshold
                used_pngquant = False
            else:
                detail = (res.stderr or res.stdout or "").strip()
                raise RuntimeError(
                    f"pngquant failed (exit {res.returncode}) for {dst}: {detail}"
                )

        os.replace(winner, dst)
        return dst.stat().st_size, used_pngquant
    finally:
        for tmp in (tmp_pillow, tmp_quant):
            if tmp is not None and tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass


def scan_dir(directory: Path) -> list[Path]:
    """Return sorted list of supported non-hidden files directly in directory."""
    if not directory.is_dir():
        return []
    files: list[Path] = []
    seen_stems: dict[str, Path] = {}
    for entry in sorted(directory.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_file() or entry.name.startswith("."):
            continue
        if entry.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        if entry.stem in seen_stems:
            raise ValueError(
                f"Duplicate stem {entry.stem!r} in {directory}: "
                f"{seen_stems[entry.stem].name} and {entry.name}"
            )
        seen_stems[entry.stem] = entry
        files.append(entry)
    return files


def collect_raw_files(
    raw_dir: Path, overlay_dirs: tuple[str, ...] = ()
) -> tuple[list[tuple[str, Path]], list[tuple[Path, Path]]]:
    """Collect raw files from raw_dir merged with its overlay subfolders.

    Returns (files, shadowed). files is a list of (manifest_key, path) pairs,
    where manifest_key is the path relative to raw_dir in POSIX form. Files
    directly in raw_dir take precedence over overlay files with the same stem;
    each skipped overlay file is reported in shadowed as (skipped, winner).
    """
    chosen: dict[str, tuple[str, Path]] = {}
    shadowed: list[tuple[Path, Path]] = []
    for sub in ("", *overlay_dirs):
        for path in scan_dir(raw_dir / sub):
            if path.stem in chosen:
                shadowed.append((path, chosen[path.stem][1]))
                continue
            chosen[path.stem] = (path.relative_to(raw_dir).as_posix(), path)
    files = sorted(chosen.values(), key=lambda item: item[1].stem.lower())
    return files, shadowed


def print_missing_pngquant_error() -> None:
    print(
        "Error: pngquant binary not found.\n"
        "Install pngquant or specify its path:\n"
        "  - Ubuntu/Debian: sudo apt-get install -y pngquant\n"
        "  - macOS:         brew install pngquant\n"
        "  - Windows:       winget install pngquant  (or choco install pngquant)\n"
        "  - Custom path:   --pngquant /path/to/pngquant  or  PNGQUANT_PATH env var\n"
        "  - Fallback:      --no-pngquant (uses Pillow optimization only)",
        file=sys.stderr,
    )


def build_assets(
    repo_root: Path,
    manifest_path: Path,
    *,
    force: bool = False,
    seed: bool = False,
    dry_run: bool = False,
    no_prune: bool = False,
    pngquant_path: str | None = None,
    no_pngquant: bool = False,
    quality: str = "65-95",
    speed: int = 1,
) -> int:
    manifest = load_manifest(manifest_path)

    pngquant_info: PngquantInfo | None = None
    pngquant_checked = False

    converted = 0
    skipped = 0
    pruned = 0
    seeded = 0

    for group in ASSET_GROUPS:
        raw_dir = repo_root / group.raw_rel
        out_base = repo_root / group.out_base_rel
        manifest_tree = manifest.setdefault(group.raw_rel, {})

        raw_files, shadowed = collect_raw_files(raw_dir, group.overlay_dirs)
        active_keys = {key for key, _ in raw_files}
        active_stems = {p.stem for _, p in raw_files}

        for skipped_path, winner_path in shadowed:
            print(
                f"[SHADOW] {skipped_path.relative_to(repo_root).as_posix()} "
                f"(using {winner_path.relative_to(repo_root).as_posix()})"
            )

        for key, raw_path in raw_files:
            rel_raw = f"{group.raw_rel}/{key}"
            current_hash = sha256_file(raw_path)
            out_paths = [out_base / str(size) / f"{raw_path.stem}.png" for size in SIZES]

            if seed:
                if all(p.is_file() for p in out_paths):
                    manifest_tree[key] = current_hash
                    seeded += 1
                    print(f"[SEED]  {rel_raw} ({current_hash[:12]})")
                else:
                    missing = [str(p.relative_to(repo_root)) for p in out_paths if not p.is_file()]
                    print(f"[WARN]  {rel_raw}: missing outputs {', '.join(missing)}; not seeded")
                continue

            if (
                not force
                and manifest_tree.get(key) == current_hash
                and all(p.is_file() for p in out_paths)
            ):
                skipped += 1
                print(f"[SKIP]  {rel_raw}")
                continue

            if dry_run:
                converted += 1
                print(f"[DRY]   Would build {rel_raw}")
                continue

            if not no_pngquant and not pngquant_checked:
                pngquant_info = resolve_pngquant(pngquant_path)
                pngquant_checked = True
                if pngquant_info is None:
                    print_missing_pngquant_error()
                    return 1

            size_reports: list[str] = []
            with open_raw_image(raw_path) as im:
                for size, dst in zip(SIZES, out_paths):
                    resized = resize_image(im, size, group.mode)
                    out_bytes, used_pq = save_optimized_png(
                        resized,
                        dst,
                        pngquant_info=None if no_pngquant else pngquant_info,
                        quality=quality,
                        speed=speed,
                    )
                    tag = "pq" if used_pq else "pil"
                    size_reports.append(
                        f"{size}:{resized.width}x{resized.height}={out_bytes}B({tag})"
                    )

            manifest_tree[key] = current_hash
            converted += 1
            print(f"[BUILD] {rel_raw} -> {', '.join(size_reports)}")

        if not seed:
            stale_names = sorted(name for name in manifest_tree if name not in active_keys)
            for stale_name in stale_names:
                stale_stem = Path(stale_name).stem
                rel_stale = f"{group.raw_rel}/{stale_name}"
                if dry_run:
                    pruned += 1
                    print(f"[DRY]   Would prune {rel_stale}")
                    continue

                del manifest_tree[stale_name]
                if not no_prune and stale_stem not in active_stems:
                    for size in SIZES:
                        orphan = out_base / str(size) / f"{stale_stem}.png"
                        if orphan.is_file():
                            orphan.unlink()
                            print(f"[PRUNE] Removed {orphan.relative_to(repo_root)}")
                pruned += 1
                print(f"[PRUNE] Untracked {rel_stale}")

    if not dry_run:
        changed = save_manifest(manifest_path, manifest)
        manifest_state = "updated" if changed else "unchanged"
    else:
        manifest_state = "dry-run"

    if seed:
        print(f"Seeded: {seeded} (manifest {manifest_state})")
    else:
        print(
            f"Converted: {converted}, Skipped: {skipped}, Pruned: {pruned} "
            f"(manifest {manifest_state})"
        )
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert raw exchange icons/logos (SVG or raster) into optimized 64px and 256px PNGs."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory (default: parent of scripts/).",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Path to hash manifest JSON (default: <repo-root>/scripts/hashes.json).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Rebuild all assets even if their raw hash matches the manifest.",
    )
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Populate hashes.json for already-converted assets without overwriting outputs.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be built or pruned without modifying files.",
    )
    parser.add_argument(
        "--no-prune",
        action="store_true",
        help="Remove stale entries from hashes.json without deleting orphaned output PNGs.",
    )
    parser.add_argument(
        "--pngquant",
        dest="pngquant_path",
        default=None,
        help="Path to pngquant binary (default: PNGQUANT_PATH env var or PATH lookup).",
    )
    parser.add_argument(
        "--no-pngquant",
        action="store_true",
        help="Disable pngquant and use Pillow PNG optimization only.",
    )
    parser.add_argument(
        "--quality",
        default="65-95",
        help="pngquant --quality range (default: 65-95).",
    )
    parser.add_argument(
        "--speed",
        type=int,
        default=1,
        help="pngquant --speed level 1-11 (default: 1).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.seed and args.force:
        print("Error: --seed and --force cannot be used together.", file=sys.stderr)
        return 2
    repo_root = args.repo_root.resolve()
    manifest_path = (
        args.manifest.resolve()
        if args.manifest is not None
        else repo_root / DEFAULT_MANIFEST
    )
    return build_assets(
        repo_root=repo_root,
        manifest_path=manifest_path,
        force=args.force,
        seed=args.seed,
        dry_run=args.dry_run,
        no_prune=args.no_prune,
        pngquant_path=args.pngquant_path,
        no_pngquant=args.no_pngquant,
        quality=args.quality,
        speed=args.speed,
    )


if __name__ == "__main__":
    raise SystemExit(main())
