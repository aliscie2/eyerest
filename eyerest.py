#!/usr/bin/env python3
"""
EyeRest — All-in-one eye care for developers.

3 features in one lightweight app:
  1. Auto Dim    — dims when waiting for AI, brightens on response
  2. Blue Light  — warm screen filter, auto-adjusts by time of day
  3. Breaks      — 20-20-20 rule reminders (every 20 min, look away 20s)

Uses GPU-accelerated screen monitoring (CGDisplayStream). Near-zero CPU.

Usage:
    python3.11 eyerest.py                     # all features
    python3.11 eyerest.py --no-breaks         # skip break reminders
    python3.11 eyerest.py --no-blue           # skip blue light filter
    python3.11 eyerest.py --no-dim            # skip auto dim/undim
"""

import ctypes
import ctypes.util
import time
import signal
import sys
import argparse
import threading
import subprocess
import datetime
import objc

import Quartz
from Foundation import NSRunLoop, NSDate
from pynput import keyboard, mouse

# ═══════════════════════════════════════════════════════
# 1. BRIGHTNESS CONTROL
# ═══════════════════════════════════════════════════════
_cg_lib = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
_cg_lib.CGMainDisplayID.restype = ctypes.c_uint32
DISPLAY_ID = _cg_lib.CGMainDisplayID()

_ds = ctypes.CDLL("/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices")
_ds.DisplayServicesSetBrightness.restype = ctypes.c_int
_ds.DisplayServicesSetBrightness.argtypes = [ctypes.c_uint32, ctypes.c_float]


def set_brightness(level):
    _ds.DisplayServicesSetBrightness(DISPLAY_ID, ctypes.c_float(level))


# ═══════════════════════════════════════════════════════
# 2. BLUE LIGHT FILTER (Night Shift)
# ═══════════════════════════════════════════════════════
_cb_bundle = objc.loadBundle(
    "CoreBrightness",
    bundle_path="/System/Library/PrivateFrameworks/CoreBrightness.framework",
    module_globals=globals(),
)
_CBBlueLightClient = objc.lookUpClass("CBBlueLightClient")
_blue_client = _CBBlueLightClient.alloc().init()


def set_night_shift(enabled, strength=0.5):
    """Control Night Shift. strength: 0.0 (cool) to 1.0 (warmest)."""
    _blue_client.setEnabled_(enabled)
    if enabled:
        _blue_client.setStrength_commit_(strength, True)


def auto_blue_light():
    """Auto-adjust blue light by time of day. Returns (enabled, strength)."""
    hour = datetime.datetime.now().hour
    if 6 <= hour < 18:
        # Daytime: off
        return False, 0.0
    elif 18 <= hour < 20:
        # Evening: gentle warmth
        return True, 0.3
    elif 20 <= hour < 22:
        # Late evening: moderate
        return True, 0.6
    else:
        # Night (10pm-6am): strong
        return True, 0.85


# ═══════════════════════════════════════════════════════
# 3. SCREEN CHANGE DETECTION (GPU-accelerated)
# ═══════════════════════════════════════════════════════
_screen_lock = threading.Lock()
_screen_changed_time = 0.0
_monitoring = False


def _stream_callback(status, display_time, surface, update_ref):
    global _screen_changed_time
    with _screen_lock:
        if _monitoring:
            _screen_changed_time = time.time()


def start_display_stream():
    stream = Quartz.CGDisplayStreamCreate(
        Quartz.CGMainDisplayID(),
        1, 1,
        int(Quartz.kCVPixelFormatType_32BGRA),
        None,
        _stream_callback,
    )
    if not stream:
        return None

    def run():
        rl = Quartz.CFRunLoopGetCurrent()
        src = Quartz.CGDisplayStreamGetRunLoopSource(stream)
        Quartz.CFRunLoopAddSource(rl, src, Quartz.kCFRunLoopDefaultMode)
        Quartz.CGDisplayStreamStart(stream)
        while True:
            NSRunLoop.currentRunLoop().runMode_beforeDate_(
                Quartz.kCFRunLoopDefaultMode,
                NSDate.dateWithTimeIntervalSinceNow_(1.0),
            )

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return stream


def set_screen_monitoring(on):
    global _monitoring, _screen_changed_time
    with _screen_lock:
        _monitoring = on
        if on:
            _screen_changed_time = 0.0


def screen_changed_since_dim():
    with _screen_lock:
        return _screen_changed_time


# ═══════════════════════════════════════════════════════
# 4. INPUT TRACKING
# ═══════════════════════════════════════════════════════
_input_lock = threading.Lock()
_last_keypress = 0.0
_last_mouse = 0.0
_had_typing = False


def on_key_press(key):
    global _last_keypress, _had_typing
    with _input_lock:
        _last_keypress = time.time()
        _had_typing = True


def on_mouse_move(x, y):
    global _last_mouse
    with _input_lock:
        _last_mouse = time.time()


def on_mouse_click(x, y, button, pressed):
    global _last_mouse
    with _input_lock:
        _last_mouse = time.time()


def on_mouse_scroll(x, y, dx, dy):
    global _last_mouse
    with _input_lock:
        _last_mouse = time.time()


def get_input_state():
    with _input_lock:
        return _last_keypress, _last_mouse, _had_typing


def clear_typing():
    global _had_typing
    with _input_lock:
        _had_typing = False


# ═══════════════════════════════════════════════════════
# 5. BREAK REMINDERS
# ═══════════════════════════════════════════════════════
def send_notification(title, message, subtitle=""):
    """Send macOS notification."""
    script = f'display notification "{message}" with title "{title}"'
    if subtitle:
        script = f'display notification "{message}" with title "{title}" subtitle "{subtitle}"'
    subprocess.run(["osascript", "-e", script], capture_output=True)


def break_reminder_loop(micro_interval, micro_duration, long_interval, long_duration):
    """Run break reminders in background thread."""
    breaks_since_long = 0

    while True:
        # Wait for next break
        time.sleep(micro_interval)
        breaks_since_long += 1

        if breaks_since_long >= long_interval:
            # Long break
            send_notification(
                "EyeRest — Long Break",
                f"Stand up, stretch, walk around for {int(long_duration)}s",
                "Your eyes and body need this"
            )
            breaks_since_long = 0
            # Dim screen during long break
            set_brightness(0.15)
            time.sleep(long_duration)
            set_brightness(1.0)
            send_notification("EyeRest", "Break over — welcome back!")
        else:
            # Micro break (20-20-20)
            send_notification(
                "EyeRest — Eye Break",
                "Look at something 20 feet away for 20 seconds",
                f"Break {breaks_since_long}/{long_interval}"
            )
            time.sleep(micro_duration)
            send_notification("EyeRest", "Good job! Back to work.")


# ═══════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser(
        description="EyeRest — All-in-one eye care: auto-dim, blue light, break reminders"
    )

    # Dim settings
    parser.add_argument("--idle", type=float, default=1, help="Seconds after typing stops to dim (default: 1)")
    parser.add_argument("--dim", type=float, default=0.10, help="Dim level (default: 0.10)")
    parser.add_argument("--mid", type=float, default=0.20, help="Raised level if too long (default: 0.20)")
    parser.add_argument("--too-long", type=float, default=60, help="Seconds before raising to mid (default: 60)")
    parser.add_argument("--grace", type=float, default=3, help="Grace period for screen changes (default: 3)")

    # Blue light settings
    parser.add_argument("--blue-strength", type=float, default=None,
                        help="Fixed blue light strength 0.0-1.0 (default: auto by time)")

    # Break settings
    parser.add_argument("--break-interval", type=float, default=1200,
                        help="Seconds between micro breaks (default: 1200 = 20 min)")
    parser.add_argument("--break-duration", type=float, default=20,
                        help="Micro break duration in seconds (default: 20)")
    parser.add_argument("--long-every", type=int, default=3,
                        help="Long break every N micro breaks (default: 3)")
    parser.add_argument("--long-duration", type=float, default=300,
                        help="Long break duration in seconds (default: 300 = 5 min)")

    # Feature toggles
    parser.add_argument("--no-dim", action="store_true", help="Disable auto dim/undim")
    parser.add_argument("--no-blue", action="store_true", help="Disable blue light filter")
    parser.add_argument("--no-breaks", action="store_true", help="Disable break reminders")

    args = parser.parse_args()

    # ─── Feature: Blue Light ───
    if not args.no_blue:
        if args.blue_strength is not None:
            set_night_shift(True, args.blue_strength)
            print(f"🔵 Blue light filter: ON (strength: {args.blue_strength})")
        else:
            enabled, strength = auto_blue_light()
            set_night_shift(enabled, strength)
            hour = datetime.datetime.now().hour
            if enabled:
                print(f"🔵 Blue light filter: ON (auto, strength: {strength}, hour: {hour})")
            else:
                print(f"🔵 Blue light filter: OFF (daytime, will auto-enable at 6pm)")

    # ─── Feature: Break Reminders ───
    if not args.no_breaks:
        break_thread = threading.Thread(
            target=break_reminder_loop,
            args=(args.break_interval, args.break_duration, args.long_every, args.long_duration),
            daemon=True,
        )
        break_thread.start()
        print(f"⏰ Break reminders: every {int(args.break_interval/60)} min "
              f"(long break every {args.long_every})")

    # ─── Feature: Auto Dim ───
    if args.no_dim:
        print(f"💡 Auto dim: OFF")
        print(f"\n   Press Ctrl+C to stop\n")
        # Just keep running for blue light auto-adjust and breaks
        def cleanup(sig=None, frame=None):
            if not args.no_blue:
                set_night_shift(False)
            print("\n✓ EyeRest stopped.")
            sys.exit(0)
        signal.signal(signal.SIGINT, cleanup)
        signal.signal(signal.SIGTERM, cleanup)

        last_blue_check = 0
        while True:
            # Auto-adjust blue light every 5 minutes
            if not args.no_blue and args.blue_strength is None:
                now = time.time()
                if now - last_blue_check >= 300:
                    enabled, strength = auto_blue_light()
                    set_night_shift(enabled, strength)
                    last_blue_check = now
            time.sleep(1)
        return

    # Start display stream
    stream = start_display_stream()
    if not stream:
        print("⚠️  Failed to start screen monitor")
        sys.exit(1)

    # Start input listeners
    kb = keyboard.Listener(on_press=on_key_press)
    kb.daemon = True
    kb.start()

    ms = mouse.Listener(
        on_move=on_mouse_move,
        on_click=on_mouse_click,
        on_scroll=on_mouse_scroll,
    )
    ms.daemon = True
    ms.start()

    time.sleep(0.5)
    if not kb.is_alive() or not ms.is_alive():
        print("⚠️  Grant Accessibility permission:")
        print("   System Settings → Privacy & Security → Accessibility")
        sys.exit(1)

    state = "reading"
    dim_start_time = 0
    last_blue_check = time.time()

    def cleanup(sig=None, frame=None):
        if state in ("waiting", "mid"):
            set_brightness(1.0)
        if not args.no_blue:
            set_night_shift(False)
        print("\n✓ Brightness restored. EyeRest stopped.")
        sys.exit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    print(f"💤 Auto dim: ON (dim after {args.idle}s, grace {args.grace}s)")
    print(f"")
    print(f"   Type → stop typing → dims")
    print(f"   Screen changes     → brightens (response detected)")
    print(f"   Reading/scrolling  → stays bright")
    print(f"")
    print(f"   Press Ctrl+C to stop\n")

    while True:
        now = time.time()
        last_key, last_mouse_t, had_typing = get_input_state()
        kb_idle = now - last_key if last_key > 0 else 999
        mouse_idle = now - last_mouse_t if last_mouse_t > 0 else 999

        # Auto-adjust blue light every 5 minutes
        if not args.no_blue and args.blue_strength is None:
            if now - last_blue_check >= 300:
                enabled, strength = auto_blue_light()
                set_night_shift(enabled, strength)
                last_blue_check = now

        if state == "reading":
            if had_typing and kb_idle < 2.0:
                state = "typing"

        elif state == "typing":
            if kb_idle >= args.idle:
                set_brightness(args.dim)
                state = "waiting"
                dim_start_time = now
                set_screen_monitoring(True)
                clear_typing()
                print(f"💤 Dimmed — watching for response...")

        elif state in ("waiting", "mid"):
            if kb_idle < 1.0:
                set_screen_monitoring(False)
                set_brightness(1.0)
                state = "typing"
                print(f"☀️  Back to 100% (typing)")
            elif now - dim_start_time > args.grace:
                change_time = screen_changed_since_dim()
                if change_time > dim_start_time + args.grace:
                    set_screen_monitoring(False)
                    set_brightness(1.0)
                    state = "reading"
                    clear_typing()
                    print(f"☀️  Back to 100% (response detected!)")

            if state == "waiting" and now - dim_start_time >= args.too_long:
                set_brightness(args.mid)
                state = "mid"
                print(f"⏳ Raised to {int(args.mid*100)}%")

        time.sleep(0.3)


if __name__ == "__main__":
    main()
