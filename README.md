# Icons and Logos for popular cryptocurrency exchanges

This repository tries to provide the icons and logos for top crypto exchanges, by placing them on CDN, so developers can use them easily. The naming convention of exchanges is based on [CCXT](https://github.com/ccxt/ccxt), so the exchange-ids are same as in CCXT.

# CDN
Usage (in production): `https://cdn.jsdelivr.net/gh/trading-codes/cryptocurrency-exchange-logos-icons@latest/icons/png/64/binance.png`

For viewing (only in development) purposes, see: `https://raw.githubusercontent.com/trading-codes/cryptocurrency-exchange-logos-icons/refs/heads/main/icons/png/64/binance.png`


# formats
Available Formats:
- (PNG) icons: 64x64, 256x256 | logos by height size: 64, 256
- (SVG) icons and logos


# Compression
Compressed with pngquant


# Automation
Adding or updating files in `icons/raw/` or `logos/raw/` triggers the GitHub Actions workflow (`.github/workflows/build-assets.yml`), which generates optimized transparent PNGs in `64/` and `256/` and commits them back to `main`.

- **Icons** (`icons/raw/` -> `icons/png/64/`, `icons/png/256/`): fitted proportionally onto a transparent square `64x64` or `256x256` canvas.
- **Auto-collected icons** (`icons/raw/auto/`): treated as if they were in `icons/raw/` itself and written to the same `icons/png/64/` and `icons/png/256/` folders. If an exchange has a file in both places, the one in `icons/raw/` wins and the `auto/` file is skipped (logged as `[SHADOW]`).
- **Logos** (`logos/raw/` -> `logos/png/64/`, `logos/png/256/`): resized by height (`64px` or `256px`), preserving aspect ratio and transparency.
- **SVG or PNG sources**: raw files can be `.svg` or `.png`; both are converted to PNGs with the same file name (`icons/raw/binance.svg` -> `icons/png/64/binance.png`). Keep only one raw file per exchange: having both `binance.svg` and `binance.png` fails the build. Convert any SVG text to paths, because fonts may not be available during the build.
- **Skip unchanged assets**: The workflow only runs when raw assets or build files change (`paths:` filter), and `scripts/hashes.json` tracks SHA-256 hashes of every raw file so unchanged files are skipped (deleted raw files are pruned automatically).

## Local usage (Docker)
Local builds run inside Docker (`scripts/Dockerfile`) so your host OS needs no Python packages or `pngquant` installed. GitHub Actions runs `scripts/build.py` directly on native Ubuntu without Docker.

Windows (PowerShell):
```powershell
./scripts/build-local.ps1
```

Linux / macOS / WSL / Git Bash:
```bash
./scripts/build-local.sh
```

Forward any `scripts/build.py` flags directly to the wrapper:
- `--dry-run`: preview which files would be built or pruned without modifying anything.
- `--force`: rebuild all assets ignoring `scripts/hashes.json`.
- `--seed`: populate `scripts/hashes.json` for already-converted assets without overwriting outputs.
- `--no-pngquant`: fall back to Pillow PNG optimization only.

To run natively without Docker (e.g. in CI): `pip install -r scripts/requirements.txt && python scripts/build.py`.


# License
MIT