#!/usr/bin/env python3
"""
Telegram Bulk Sticker Downloader, Archiver & gThumb Catalog Builder
-------------------------------------------------------------------
Downloads all your active and archived Telegram sticker packs (.webp, .webm,
and .tgs) into organized local folders with associated emojis in the filenames,
static `.webp` previews for animated/video stickers, and a `metadata.json`
manifest inside every pack directory.

Also includes an offline gThumb `.catalog` generator so you can browse tens of
thousands of stickers in a single flat, high-resolution grid without slow
recursive folder scans or duplicate video/preview entries.

Requirements:
    pip install telethon

First-Time Setup:
    1. Obtain your `api_id` and `api_hash` from https://telegram.org
       (under "API development tools").
    2. Run the script once; it will prompt for your credentials via a hidden
       TTY prompt and optionally save them to `~/.config/tg_sticker_dl/config.json`
       with strict `0600` permissions.
    3. On first connection, Telethon will prompt for your phone number and
       Telegram login code, saving an encrypted session to
       `~/.config/tg_sticker_dl/sticker_session.session` (mode `0600`).

Usage Examples:
    python3 tgsdl.py
        Dry-run mode: scans active and archived packs, prints total file count
        and download size, and writes nothing to disk.

    python3 tgsdl.py --download
        Downloads all missing stickers, static previews, and `metadata.json`
        files to `~/Pictures/Telegram_Stickers_Full` (safe to interrupt and resume).

    python3 tgsdl.py --download --make-catalog
        Downloads stickers and automatically builds a gThumb `.catalog` XML file
        at `~/.local/share/gthumb/catalogs/Telegram_Stickers.catalog`.

    python3 tgsdl.py --make-catalog
        Offline catalog mode: builds/updates the gThumb `.catalog` file from
        existing local `metadata.json` manifests without connecting to Telegram.

    python3 tgsdl.py --download -o ~/Stickers --catalog-name My_Stickers
        Customizes the output directory and gThumb catalog name.

Viewing in gThumb:
    1. Open gThumb and expand "Catalogs" in the left sidebar.
    2. Click "Telegram_Stickers" to view all packs in one flat grid.
    3. Use the bottom-right thumbnail slider (or Ctrl + Plus) to scale previews
       up to 512x512, and drag-and-drop any sticker directly into Telegram.

Security:
    Credentials and session files are stored in `~/.config/tg_sticker_dl/` with
    strict `0700` directory and `0600` file permissions (invisible to `ps` and
    `/proc` cmdline/environ inspection).
"""

import argparse
import asyncio
import getpass
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl.functions.messages import (
    GetAllStickersRequest,
    GetArchivedStickersRequest,
    GetStickerSetRequest,
)
from telethon.tl.types import (
    DocumentAttributeImageSize,
    DocumentAttributeVideo,
    InputStickerSetID,
    PhotoStrippedSize,
)

CONFIG_DIR = Path.home() / ".config/tg_sticker_dl"
CONFIG_FILE = CONFIG_DIR / "config.json"
DEFAULT_SESSION = str(CONFIG_DIR / "sticker_session")
GTHUMB_CATALOG_DIR = Path.home() / ".local/share/gthumb/catalogs"


@dataclass
class RunConfig:
    """Immutable runtime configuration for a download session."""

    output_dir: Path
    dry_run: bool
    total_sets: int = 0
    start_time: float = field(default_factory=time.time)


@dataclass
class ProgressStats:
    """Mutable counters tracked across sticker sets."""

    current_set: int = 0
    count: int = 0
    total_bytes: int = 0
    tgs_count: int = 0
    downloaded: int = 0
    already_existed: int = 0


def ensure_private_dir(directory: Path) -> None:
    """Create directory if missing and enforce 0700 permissions."""
    old_umask = os.umask(0o077)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        os.chmod(directory, 0o700)
    finally:
        os.umask(old_umask)


def secure_file(filepath: Path) -> None:
    """Enforce 0600 permissions on an existing file."""
    if filepath.exists():
        os.chmod(filepath, 0o600)


def load_or_prompt_credentials() -> tuple[int, str]:
    """Load API credentials from a 0600 config file or prompt securely."""
    ensure_private_dir(CONFIG_DIR)

    if CONFIG_FILE.exists():
        secure_file(CONFIG_FILE)
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return int(data["api_id"]), str(data["api_hash"])

    print(
        "No config found. Enter your Telegram API credentials (from my.telegram.org):"
    )
    api_id = int(input("API ID: ").strip())
    api_hash = getpass.getpass("API Hash (hidden): ").strip()

    prompt_msg = f"Save credentials to {CONFIG_FILE} (mode 0600)? [Y/n]: "
    save = input(prompt_msg).strip().lower()
    if save in ("", "y", "yes"):
        old_umask = os.umask(0o077)
        try:
            CONFIG_FILE.write_text(
                json.dumps({"api_id": api_id, "api_hash": api_hash}, indent=2),
                encoding="utf-8",
            )
            secure_file(CONFIG_FILE)
        finally:
            os.umask(old_umask)
        print(f"Saved securely to {CONFIG_FILE}\n")

    return api_id, api_hash


def sanitize_filename(name: str) -> str:
    """Replace filesystem-unsafe characters with underscores."""
    return re.sub(r'[\\/*?:"<>|]', "_", name).strip()


def print_progress(
    pack_title: str,
    item_progress: tuple[int, int],
    config: RunConfig,
    stats: ProgressStats,
) -> None:
    """Render a single-line terminal progress bar with transfer stats."""
    current_item, total_items = item_progress
    elapsed = max(time.time() - config.start_time, 0.1)
    mb_done = stats.total_bytes / (1024 * 1024)
    speed = mb_done / elapsed

    pct = (stats.current_set / config.total_sets) * 100 if config.total_sets else 0
    bar_len = 24
    filled = (
        int(bar_len * stats.current_set // config.total_sets)
        if config.total_sets
        else 0
    )
    progress_bar = "█" * filled + "░" * (bar_len - filled)

    short_title = (
        (pack_title[:25] + "…") if len(pack_title) > 26 else pack_title.ljust(26)
    )
    status = (
        f"\r[{progress_bar}] {pct:5.1f}% ({stats.current_set}/{config.total_sets}) | "
        f"{short_title} [{current_item:02d}/{total_items:02d}] | "
        f"{mb_done:6.1f} MB ({speed:4.2f} MB/s)"
    )
    sys.stdout.write(status)
    sys.stdout.flush()


async def safe_call(coro_fn, *args, **kwargs):
    """Execute a Telethon API call and automatically wait out FloodWaitError."""
    while True:
        try:
            return await coro_fn(*args, **kwargs)
        except FloodWaitError as err:
            sys.stdout.write(f"\nRate limited by Telegram. Pausing {err.seconds}s...\n")
            sys.stdout.flush()
            await asyncio.sleep(err.seconds + 1)


def get_extension(mime_type: str) -> str:
    """Map Telegram sticker MIME types to standard file extensions."""
    if mime_type == "video/webm":
        return ".webm"
    if mime_type == "application/x-tgsticker":
        return ".tgs"
    return ".webp"


def get_downloadable_thumb(doc):
    """Return the largest downloadable server thumbnail if available."""
    thumbs = [
        t
        for t in (getattr(doc, "thumbs", None) or [])
        if not isinstance(t, PhotoStrippedSize)
    ]
    return thumbs[-1] if thumbs else None


def extract_doc_metadata(
    doc, idx: int, filenames: tuple[str, str | None], emojis: list[str]
) -> dict[str, object]:
    """Extract dimensions, duration, and identifiers from a sticker document."""
    filename, preview_filename = filenames
    width = None
    height = None
    duration = None

    for attr in getattr(doc, "attributes", []):
        if isinstance(attr, DocumentAttributeImageSize):
            width, height = attr.w, attr.h
        elif isinstance(attr, DocumentAttributeVideo):
            width, height, duration = attr.w, attr.h, attr.duration

    return {
        "index": idx,
        "filename": filename,
        "preview_filename": preview_filename,
        "document_id": doc.id,
        "mime_type": doc.mime_type,
        "size_bytes": doc.size,
        "emojis": emojis,
        "width": width,
        "height": height,
        "duration": duration,
    }


async def save_media_file(
    client: TelegramClient, doc, filepath: Path, stats: ProgressStats, thumb=None
) -> None:
    """Download a sticker or its thumbnail if it does not already exist on disk."""
    filepath.parent.mkdir(parents=True, exist_ok=True)
    if not filepath.exists():
        await safe_call(client.download_media, doc, file=str(filepath), thumb=thumb)
        stats.downloaded += 1
    else:
        stats.already_existed += 1


def _build_emoji_map(packs) -> dict[int, list[str]]:
    """Map each sticker document ID to its associated emoticons."""
    emoji_map: dict[int, list[str]] = {}
    for pack in packs:
        for doc_id in pack.documents:
            emoji_map.setdefault(doc_id, []).append(pack.emoticon)
    return emoji_map


async def _process_single_sticker(
    client: TelegramClient,
    sticker_info: tuple[int, object, list[str]],
    set_dir: Path,
    run_ctx: tuple[RunConfig, ProgressStats],
) -> dict[str, object]:
    """Download one sticker + optional preview and return its metadata dict."""
    idx, doc, emojis = sticker_info
    config, stats = run_ctx

    ext = get_extension(doc.mime_type)
    if ext == ".tgs":
        stats.tgs_count += 1

    stats.count += 1
    stats.total_bytes += doc.size

    base_name = f"{idx:03d}_{''.join(emojis)}"
    filename = f"{base_name}{ext}"

    thumb = get_downloadable_thumb(doc) if ext != ".webp" else None
    preview_filename = f"{base_name}_preview.webp" if thumb else None

    if not config.dry_run:
        await save_media_file(client, doc, set_dir / filename, stats)
        if thumb and preview_filename:
            await save_media_file(
                client, doc, set_dir / preview_filename, stats, thumb=thumb
            )

    return extract_doc_metadata(doc, idx, (filename, preview_filename), emojis)


async def process_set(
    client: TelegramClient,
    sticker_set,
    folder_prefix: str,
    config: RunConfig,
    stats: ProgressStats,
) -> None:
    """Fetch all stickers in a set, save files + previews, and write metadata.json."""
    full_set = await safe_call(
        client,
        GetStickerSetRequest(
            stickerset=InputStickerSetID(
                id=sticker_set.id, access_hash=sticker_set.access_hash
            ),
            hash=0,
        ),
    )

    emoji_map = _build_emoji_map(full_set.packs)
    set_dir = config.output_dir / sanitize_filename(
        f"{folder_prefix}{sticker_set.title} ({sticker_set.short_name})"
    )

    stickers_meta: list[dict[str, object]] = []
    total_docs = len(full_set.documents)

    for idx, doc in enumerate(full_set.documents, start=1):
        print_progress(sticker_set.title, (idx, total_docs), config, stats)
        meta = await _process_single_sticker(
            client,
            (idx, doc, emoji_map.get(doc.id, [])),
            set_dir,
            (config, stats),
        )
        stickers_meta.append(meta)

    if not config.dry_run:
        set_dir.mkdir(parents=True, exist_ok=True)
        pack_meta = {
            "id": sticker_set.id,
            "access_hash": sticker_set.access_hash,
            "title": sticker_set.title,
            "short_name": sticker_set.short_name,
            "url": f"https://t.me/addstickers/{sticker_set.short_name}",
            "status": folder_prefix.rstrip(" -").lower(),
            "count": sticker_set.count,
            "animated": bool(getattr(sticker_set, "animated", False)),
            "videos": bool(getattr(sticker_set, "videos", False)),
            "stickers": stickers_meta,
        }
        meta_path = set_dir / "metadata.json"
        meta_path.write_text(
            json.dumps(pack_meta, indent=2, ensure_ascii=False), encoding="utf-8"
        )


def generate_gthumb_catalog(output_dir: Path, catalog_name: str) -> Path:
    """Build a gThumb XML .catalog from local metadata.json manifests."""
    GTHUMB_CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(catalog_name) or "Telegram_Stickers"
    catalog_path = GTHUMB_CATALOG_DIR / f"{safe_name}.catalog"

    uris: list[str] = []
    for meta_file in sorted(output_dir.rglob("metadata.json")):
        pack_dir = meta_file.parent
        data = json.loads(meta_file.read_text(encoding="utf-8"))

        for sticker in data.get("stickers", []):
            is_tgs = sticker.get("mime_type") == "application/x-tgsticker"
            target_name = (
                sticker["preview_filename"]
                if is_tgs and sticker.get("preview_filename")
                else sticker["filename"]
            )
            file_path = (pack_dir / target_name).resolve()
            if file_path.exists():
                uris.append(escape(file_path.as_uri()))

    lt, gt = chr(60), chr(62)
    lines = [
        f'{lt}?xml version="1.0" encoding="UTF-8"?{gt}',
        f'{lt}catalog version="1.0"{gt}',
        f"  {lt}files{gt}",
        *[f'    {lt}file uri="{uri}"/{gt}' for uri in uris],
        f"  {lt}/files{gt}",
        f"{lt}/catalog{gt}",
    ]
    catalog_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Generated gThumb catalog with {len(uris)} stickers at: {catalog_path}")
    return catalog_path


async def collect_all_packs(client: TelegramClient) -> list[tuple[str, object]]:
    """Retrieve metadata for all active and archived sticker packs."""
    print("Fetching list of active and archived packs...")
    active = await safe_call(client, GetAllStickersRequest(hash=0))
    all_packs = [("Active - ", s) for s in active.sets]

    offset_id = 0
    while True:
        archived = await safe_call(
            client,
            GetArchivedStickersRequest(
                offset_id=offset_id, limit=100, masks=False, emojis=False
            ),
        )
        if not archived.sets:
            break
        for covered in archived.sets:
            all_packs.append(("Archived - ", covered.set))
        offset_id = archived.sets[-1].set.id

    archived_count = len(all_packs) - len(active.sets)
    print(
        f"Found {len(active.sets)} active + {archived_count} archived = "
        f"{len(all_packs)} total packs.\n"
    )
    return all_packs


def print_summary(config: RunConfig, stats: ProgressStats) -> None:
    """Print final dry-run or download statistics."""
    total_mb = stats.total_bytes / (1024 * 1024)
    elapsed = time.time() - config.start_time
    mode_label = "DRY RUN SUMMARY" if config.dry_run else "DOWNLOAD COMPLETE"
    print(f"\n\n--- {mode_label} ({elapsed:.1f}s) ---")
    print(f"Total sticker sets: {config.total_sets}")
    print(
        f"Total stickers: {stats.count} (including {stats.tgs_count} animated .tgs) "
        f"({total_mb:.2f} MB / {total_mb / 1024:.2f} GB)"
    )
    if not config.dry_run:
        print(
            f"Newly downloaded files: {stats.downloaded} | "
            f"Already on disk: {stats.already_existed}"
        )
        print(f"Saved to: {config.output_dir}")
    else:
        print("Run with --download to save files, previews, and metadata.json to disk.")


async def run(args: argparse.Namespace) -> None:
    """Execute offline catalog build or connect to Telegram to scan/download."""
    output_dir = Path(args.output).expanduser().resolve()

    if args.make_catalog and not args.download:
        generate_gthumb_catalog(output_dir, args.catalog_name)
        return

    config = RunConfig(output_dir=output_dir, dry_run=not args.download)
    stats = ProgressStats()
    session_prefix = str(Path(args.session).expanduser().resolve())
    session_file = Path(f"{session_prefix}.session")
    api_id, api_hash = load_or_prompt_credentials()

    old_umask = os.umask(0o077)
    try:
        client = TelegramClient(session_prefix, api_id, api_hash)
    finally:
        os.umask(old_umask)
    secure_file(session_file)

    async with client:
        secure_file(session_file)
        all_packs = await collect_all_packs(client)
        config.total_sets = len(all_packs)

        for idx, (prefix, sticker_set) in enumerate(all_packs, start=1):
            stats.current_set = idx
            await process_set(client, sticker_set, prefix, config, stats)
            await asyncio.sleep(0.3)

    print_summary(config, stats)

    if args.make_catalog:
        generate_gthumb_catalog(config.output_dir, args.catalog_name)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Download all active and archived Telegram stickers."
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download stickers, previews, and metadata.json to disk.",
    )
    parser.add_argument(
        "--make-catalog",
        action="store_true",
        help="Build a gThumb .catalog file (runs offline if --download is omitted).",
    )
    parser.add_argument(
        "--catalog-name",
        default="Telegram_Stickers",
        help="Name of the gThumb catalog (default: Telegram_Stickers).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="~/Pictures/Telegram_Stickers_Full",
        help="Output directory (default: ~/Pictures/Telegram_Stickers_Full).",
    )
    parser.add_argument(
        "--session",
        default=DEFAULT_SESSION,
        help=f"Path/prefix for the Telethon session file (default: {DEFAULT_SESSION}).",
    )
    return parser.parse_args()


def main() -> None:
    """Entry point for CLI execution."""
    asyncio.run(run(parse_args()))


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
