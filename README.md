<div align="center">

# Universal Video Downloader

**Version 1.0.0**

**A desktop media downloader for videos, playlists, audio, images, and video frames.**

Built with Python, Kivy, KivyMD, Pillow, and yt-dlp.

[![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![yt-dlp](https://img.shields.io/badge/Powered%20by-yt--dlp-111111)](https://github.com/yt-dlp/yt-dlp)
[![Platform](https://img.shields.io/badge/Platform-Desktop-lightgrey)](#)

</div>

---

## Overview

Universal Video Downloader is a desktop application for saving media from popular social and video platforms through one interface. Paste a supported link, inspect the available media information, choose a format or quality, and download it to your preferred folder.

The application includes a download queue, live progress feedback, an activity log, optional time-range clipping, and a separate frame-capture mode.

## Download (Windows)

Grab the latest build from the [Releases](../../releases) page:

- **UniversalVideoDownloader-Setup.exe** – installer (recommended).
- **UniversalVideoDownloader-Windows.zip** – portable version; unzip and run `Universal Video Downloader.exe`.

FFmpeg is bundled, so nothing else needs to be installed. To build it yourself, push a tag such as `v1.0.0` (or run the **Build Windows app** workflow manually from the Actions tab).

## Features

### Media downloads

- **Video:** Download in the best available quality or choose a resolution from 144p to 2160p (4K), when the source provides it.
- **Audio:** Extract audio as MP3 or WAV on supported sources.
- **Playlists:** Download supported playlists.
- **Pinterest:** Download video pins and image pins.
- **Others:** Paste a link from any other website and download the video, audio, image or file behind it.
- **Frame capture:** Save one or more frames from a video as JPG or PNG images.

### Supported platform tabs

| Platform | Supported content |
|---|---|
| YouTube | Videos and playlists |
| Instagram | Supported posts and reels |
| Facebook | Supported videos |
| X (Twitter) | Supported video posts |
| Pinterest | Video and image pins |
| Others | Any other site: videos and audio (via yt-dlp), direct image / audio / video / document links, and images found on web pages |
| Capture | Video frames from yt-dlp-supported sources |

> Availability depends on the source, yt-dlp extractor support, access restrictions, and the media provided by the website. Some links may require authentication or may not be downloadable.

### Workflow and convenience

- Preview media information before downloading.
- Optional start/end time range for clipping supported downloads.
- Queue multiple links and process them in sequence.
- Import a queue from a `.txt` file (one link per line); blank lines and lines beginning with `#` are ignored.
- Duplicate links are detected in the active queue.
- Live download progress and activity log.
- Completion dialog with an option to open the destination folder.
- Configurable default download directory.
- Optional completion sound and thumbnail embedding.
- Reset controls to clear the current download state and queue.

## Interface

The application uses a dark interface with a three-part layout:

- **Sidebar:** Switch between platform tabs, Capture, About, and Settings.
- **Downloader panel:** Paste a link, select the download mode and quality, choose a destination, and start the download.
- **Activity Log:** View download information, progress messages, and the media thumbnail when available.

## Requirements

### 1. Required software

| Software | Purpose | Required? |
|---|---|---|
| **Python 3** | Runs the application | Yes |
| **FFmpeg** | Merges separate audio/video streams and handles audio conversion and media processing | Strongly recommended; required for some features |
| **Git** | Clones the project from GitHub | Only if cloning with Git |

### 2. Third-party Python packages

These are the external Python libraries used by the application:

| Package | Import name | Purpose |
|---|---|---|
| [Kivy](https://kivy.org/) | `kivy` | Desktop application and UI framework |
| [KivyMD](https://kivymd.readthedocs.io/) | `kivymd` | Material Design UI components |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | `yt_dlp` | Extracts and downloads media |
| [Pillow](https://python-pillow.org/) | `PIL` | Image handling and thumbnail processing |

Install them with:

```bash
python -m pip install kivy==2.3.0 kivymd==1.2.0 yt-dlp Pillow
```

### 3. Python standard-library modules

The application also uses modules included with Python. **Do not install these separately with pip.**

`threading`, `os`, `subprocess`, `re`, `json`, `urllib`, `sys`, `math`, `wave`, `tempfile`, `shutil`, `array`, `html`, `concurrent.futures`, and `io`.

Additional platform details:

- **`tkinter`** is used for folder selection dialogs. It is usually included with Python. On some Linux distributions, install the separate OS package (for example, `python3-tk`) if it is missing.
- **`winsound`** is used for the completion sound on Windows. It is included with Windows Python and does not need a pip installation.
- **Kivy `SoundLoader`** is used for audio playback through Kivy.

### 4. FFmpeg

Install FFmpeg for your operating system and make sure the `ffmpeg` executable is available on your system `PATH`.

Verify the installation:

```bash
ffmpeg -version
```

Installation instructions are available on the [FFmpeg website](https://ffmpeg.org/download.html).

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/sahinhaque07/Universal-Video-Downloader.git
cd Universal-Video-Downloader
```

Alternatively, download the repository as a ZIP file from GitHub and extract it.

### 2. Create and activate a virtual environment (recommended)

**Windows — Command Prompt**

```bat
python -m venv .venv
.venv\Scripts\activate
```

**Windows — PowerShell**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Python dependencies

```bash
python -m pip install --upgrade pip
python -m pip install kivy==2.3.0 kivymd==1.2.0 yt-dlp Pillow
```

If Kivy installation fails, check the [official Kivy installation guide](https://kivy.org/doc/stable/gettingstarted/installation.html) for instructions matching your operating system and Python version.

### 4. Install FFmpeg

Follow the instructions in the [FFmpeg section](#4-ffmpeg) above. Make sure `ffmpeg` is available from your terminal.

### 5. Run the application

```bash
python main_10.py
```

## How to use

1. Open the application.
2. Select the appropriate platform from the sidebar.
3. Paste a video, post, pin, or playlist URL.
4. Select **Video** or **Audio** where the selected platform supports the mode.
5. Choose the available quality or format.
6. Select a download folder.
7. Press **Get Info** if you want to inspect the media before downloading.
8. Press the download button and follow the progress in the Activity Log.

### Downloading multiple links

1. Enable **Add To Queue Button** in Settings.
2. Paste a supported link and select **Add To Queue**.
3. Repeat for additional links.
4. Start the queue with the main download button.

You can also drop a `.txt` file into the application window. Put one URL on each line. Lines starting with `#` and blank lines are skipped.

### Using the OTHERS tab

1. Select **OTHERS** in the sidebar (below Pinterest).
2. Paste any link that does not belong to the YouTube, Instagram, Facebook, X or Pinterest tabs.
3. Press **Get Info**. The app detects what the link is:
   - **A video or audio page / stream** (any site yt-dlp supports): choose **Video** or **Audio**, a quality or format, and an optional time range.
   - **A direct file link** (image, audio, video, PDF, ZIP, ...): it is saved exactly as it is, in original quality.
   - **A web page with a picture or media but no extractor**: the page is scanned and the main video, audio or image is saved.
4. Choose a folder and press the download button. **Add To Queue** and `.txt` drag-and-drop also work in this tab.

Links from the five main platforms are redirected to their own tab with a message.

### Capturing video frames

1. Open the **Capture** tab.
2. Paste a video URL supported by yt-dlp.
3. Choose JPG or PNG.
4. Enter the timestamp or timestamps for the frames you want to save.
5. Start the capture.

## Built with

| Technology | Purpose |
|---|---|
| [Python](https://www.python.org/) | Application logic |
| [Kivy](https://kivy.org/) | Desktop UI framework |
| [KivyMD](https://kivymd.readthedocs.io/) | Material Design UI components |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Media extraction and downloading |
| [Pillow](https://python-pillow.org/) | Image processing |
| [FFmpeg](https://ffmpeg.org/) | Media processing, merging, and conversion |

## Responsible use

Use this application only for content you own, content you have permission to download, or content that is otherwise legally available for download. Respect copyright, website terms of service, privacy, and applicable laws. This project does not encourage bypassing access controls or downloading restricted content.