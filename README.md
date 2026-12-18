# tgsdl — Telegram Bulk Sticker Downloader & gThumb Catalog Builder

A lightweight, security-conscious Python CLI tool that downloads all of your **active and archived Telegram sticker packs** (`.webp`, `.webm`, and `.tgs`) into organized local folders, saves structured `metadata.json` manifests, and builds an offline **gThumb `.catalog`** so you can browse tens of thousands of stickers in a single high-resolution grid.

```shell
💲 ./tgsdl.py --download
Fetching list of active and archived packs...
Found 188 active + 192 archived = 380 total packs.

[▇▇▇▇░░░░░░░░░░░░░░░░░░░░]  18.9%  (72/380) | Maned Derp                 [57/120] |  134.0 MB (0.12 MB/s)Server closed the connection: 0 bytes read on a total of 8 expected bytes
[▇▇▇▇▇▇▇▇▇▇░░░░░░░░░░░░░░]  43.4% (165/380) | Snow Leopard (round 2!)    [45/120] |  291.5 MB (0.13 MB/s)Server closed the connection: 0 bytes read on a total of 8 expected bytes
[▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇░░░]  87.9% (334/380) | Raccoon - By Simkaye        [55/88] |  598.8 MB (0.13 MB/s)Server closed the connection: 0 bytes read on a total of 8 expected bytes
[▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇] 100.0% (380/380) | Ferloos                     [23/23] |  668.2 MB (0.13 MB/s)s)

--- DOWNLOAD COMPLETE (5573.6s) ---
Total sticker sets: 380
Total stickers: 19582 (including 321 animated .tgs) (675.23 MB / 0.66 GB)
Newly downloaded: 20127 | Already on disk: 0
Saved to: /home/scar/Pictures/Telegram_Stickers_Full
```

## Why?

Telegram Desktop locks its sticker drawer to a tiny fixed grid, making it painful to browse large collections of hundreds of packs. `tgsdl` lets you archive your entire collection locally—complete with associated emojis in filenames and static `.webp` previews for animated/video stickers—so you can scroll through them smoothly at up to 512×512 resolution in **gThumb** (or **qimgv**, **Loupe**, **XnView MP**) and drag-and-drop stickers straight into your chats.

## Features

- **Active + Archived Packs:** Automatically fetches every installed and archived sticker set on your account via Telegram's official MTProto API (`Telethon`).
- **Complete Archival:** Saves original `.webp`, `.webm`, and `.tgs` files alongside `_preview.webp` thumbnails and a `metadata.json` manifest in every pack directory.
- **Resumable & Rate-Limit Safe:** Skips already-downloaded files on re-runs and automatically handles Telegram `FloodWaitError` pauses.
- **Offline gThumb Catalog Generator:** Builds a native XML `.catalog` file (`~/.local/share/gthumb/catalogs/Telegram_Stickers.catalog`) without duplicate video/preview pairs or slow recursive folder scans.
- **Locked-Down Credentials:** Stores API keys and session databases in `~/.config/tg_sticker_dl/` with strict `0700` directory and `0600` file permissions (never exposed via `ps` arguments or shell history).

## Requirements

- Python 3.10+
- `telethon`

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## First-Time Setup

1. Log in to [my.telegram.org](https://telegram.org) and create an app under **API development tools** to get your `api_id` and `api_hash`.
2. Run `python3 tgsdl.py` once:
   - Enter your `api_id` and `api_hash` at the hidden prompt (optionally saving them to `~/.config/tg_sticker_dl/config.json` with mode `0600`).
   - Enter your phone number and Telegram login code to create `~/.config/tg_sticker_dl/sticker_session.session` (mode `0600`).

## Usage

### Preview sticker count and download size (Dry Run)
```bash
python3 tgsdl.py
```

### Download all stickers, previews, and `metadata.json`
```bash
python3 tgsdl.py --download
```

### Download and build a gThumb catalog
```bash
python3 tgsdl.py --download --make-catalog
```

### Rebuild the gThumb catalog offline (no Telegram connection)
```bash
python3 tgsdl.py --make-catalog
```

### Custom output folder and catalog name
```bash
python3 tgsdl.py --download --make-catalog -o ~/Stickers --catalog-name My_Stickers
```

## Browsing in gThumb

1. Launch **gThumb** and expand **Catalogs** in the left sidebar.
2. Click **Telegram_Stickers** to load all packs in a single flat view.
3. Use the bottom-right thumbnail slider (or **Ctrl + Plus**) to scale thumbnails up to **512×512**.
4. Press **Ctrl + F** to filter by emoji (e.g., `😂`) or pack name, then drag any sticker directly into Telegram Desktop to send it.

## License

GPL
