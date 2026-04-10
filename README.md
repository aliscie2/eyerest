# EyeRest

All-in-one eye care for developers. Three features, one lightweight app.

**Zero polling. GPU-accelerated. Near-zero CPU.**

## Features

### 1. Auto Dim — smart screen dimming
Dims when you're waiting for AI responses. Brightens when the response arrives.
- Type a message → stop typing → screen dims
- AI responds (screen pixels change) → brightness restored
- Reading/scrolling → stays bright

### 2. Blue Light Filter — automatic warmth
Controls macOS Night Shift based on time of day. No config needed.

| Time | Strength |
|------|----------|
| 6am–6pm | Off (daylight) |
| 6pm–8pm | 30% warm |
| 8pm–10pm | 60% warm |
| 10pm–6am | 85% warm |

### 3. Break Reminders — 20-20-20 rule
Every 20 minutes: "Look at something 20 feet away for 20 seconds."
Every 3rd break: 5-minute long break (screen dims, stand up and stretch).

## Install

Requires Python 3.9+ and macOS.

```bash
pip install pynput pyobjc-framework-Quartz pyobjc-framework-CoreBrightness
```

Grant Accessibility permission:
**System Settings → Privacy & Security → Accessibility → enable your terminal**

## Usage

```bash
python3.11 eyerest.py          # all features
python3.11 eyerest.py --no-breaks    # no break reminders
python3.11 eyerest.py --no-blue      # no blue light filter
python3.11 eyerest.py --no-dim       # no auto dim
```

### All options

| Flag | Default | Description |
|------|---------|-------------|
| `--idle` | `1` | Seconds after typing stops to dim |
| `--dim` | `0.10` | Dim brightness level |
| `--mid` | `0.20` | Brightness if waiting too long |
| `--too-long` | `60` | Seconds before raising to mid |
| `--grace` | `3` | Grace period to ignore cursor blinks |
| `--blue-strength` | auto | Fixed blue light 0.0–1.0 (default: auto by time) |
| `--break-interval` | `1200` | Seconds between micro breaks (20 min) |
| `--break-duration` | `20` | Micro break length in seconds |
| `--long-every` | `3` | Long break every N micro breaks |
| `--long-duration` | `300` | Long break length (5 min) |
| `--no-dim` | | Disable auto dim |
| `--no-blue` | | Disable blue light |
| `--no-breaks` | | Disable break reminders |

## How it works

```
READING → mouse/scroll active → stays bright
TYPING  → composing a message → stays bright
WAITING → stopped typing      → dims (close your eyes)
         → screen changes     → bright (response arrived!)
```

- **Screen monitoring**: `CGDisplayStream` (GPU-accelerated, event-driven)
- **Input tracking**: `pynput` (keyboard + mouse)
- **Blue light**: macOS `CBBlueLightClient` private API
- **Notifications**: native macOS notifications via `osascript`

## Works with

Any app — browser (ChatGPT, Claude.ai), terminal (Claude Code), IDE. Watches screen pixels, not specific apps.

## License

MIT
