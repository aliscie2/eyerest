# EyeRest

Dims your screen when you're waiting for AI responses. Brightens automatically when the response arrives.

**Zero polling. GPU-accelerated screen monitoring. Near-zero CPU usage.**

## How it works

1. You type a message and hit Enter
2. Screen dims to 10% after 1 second of no typing
3. Close your eyes and relax
4. AI responds → screen pixels change → brightness restored automatically
5. You read the response (mouse/scroll keeps it bright)
6. Repeat

Uses macOS `CGDisplayStream` (GPU-accelerated) to detect screen changes — no screenshots, no file I/O.

## Install

Requires Python 3.9+ and macOS.

```bash
pip install pynput pyobjc-framework-Quartz
```

Grant Accessibility permission to your terminal:
**System Settings → Privacy & Security → Accessibility → enable Terminal/iTerm**

## Usage

```bash
python3 eyerest.py
```

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `--idle` | `1` | Seconds after typing stops to dim |
| `--dim` | `0.10` | Dim brightness (0.0–1.0) |
| `--mid` | `0.20` | Brightness if waiting too long |
| `--too-long` | `60` | Seconds before raising to mid |
| `--grace` | `3` | Ignore screen changes for first N seconds (filters cursor blinks) |

```bash
# Dim faster, darker
python3 eyerest.py --idle 0.5 --dim 0.05

# More grace period for noisy screens
python3 eyerest.py --grace 5
```

## States

```
READING → you're reading, moving mouse → stays bright
TYPING  → you're composing a message → stays bright  
WAITING → you stopped typing → dims (close your eyes)
         → screen changes → back to bright (response arrived!)
```

## Works with

Any app — browser (ChatGPT, Claude.ai), terminal (Claude Code), IDE, anything. It watches screen pixels, not specific apps.

## License

MIT
