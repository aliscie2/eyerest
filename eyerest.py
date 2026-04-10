#!/usr/bin/env python3
"""
EyeRest — Dims after you send a message, undims when the response arrives.

Uses CGDisplayStream (GPU-accelerated) to detect screen changes — near zero CPU.
No screenshots, no file I/O, no hashing.

READING:  mouse/scroll keeps screen bright
WAITING:  typed then hands-off → dims. Close your eyes.
RESPONSE: screen pixels change → brightness restored. Open your eyes.

Usage:
    python3.11 eyerest.py
    python3.11 eyerest.py --idle 5 --dim 0.10 --mid 0.20 --too-long 60
"""

import ctypes
import ctypes.util
import time
import signal
import sys
import argparse
import threading

import Quartz
from Foundation import NSRunLoop, NSDate
from pynput import keyboard, mouse

# ─── DisplayServices brightness API ───
_cg_lib = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
_cg_lib.CGMainDisplayID.restype = ctypes.c_uint32
DISPLAY_ID = _cg_lib.CGMainDisplayID()

_ds = ctypes.CDLL("/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices")
_ds.DisplayServicesSetBrightness.restype = ctypes.c_int
_ds.DisplayServicesSetBrightness.argtypes = [ctypes.c_uint32, ctypes.c_float]


def set_brightness(level):
    _ds.DisplayServicesSetBrightness(DISPLAY_ID, ctypes.c_float(level))


# ─── Screen change detection (GPU-accelerated, near zero cost) ───
_screen_lock = threading.Lock()
_screen_changed_time = 0.0  # last time screen pixels changed
_monitoring = False


def _stream_callback(status, display_time, surface, update_ref):
    global _screen_changed_time
    with _screen_lock:
        if _monitoring:
            _screen_changed_time = time.time()


def start_display_stream():
    """Start GPU-accelerated screen monitoring in background thread."""
    stream = Quartz.CGDisplayStreamCreate(
        Quartz.CGMainDisplayID(),
        1, 1,  # 1x1 pixel — minimal cost
        int(Quartz.kCVPixelFormatType_32BGRA),
        None,
        _stream_callback
    )
    if not stream:
        print("⚠️  Could not create display stream")
        return None

    def run():
        rl = Quartz.CFRunLoopGetCurrent()
        src = Quartz.CGDisplayStreamGetRunLoopSource(stream)
        Quartz.CFRunLoopAddSource(rl, src, Quartz.kCFRunLoopDefaultMode)
        Quartz.CGDisplayStreamStart(stream)
        while True:
            NSRunLoop.currentRunLoop().runMode_beforeDate_(
                Quartz.kCFRunLoopDefaultMode,
                NSDate.dateWithTimeIntervalSinceNow_(1.0)
            )

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return stream


def set_monitoring(on):
    global _monitoring, _screen_changed_time
    with _screen_lock:
        _monitoring = on
        if on:
            _screen_changed_time = 0.0


def screen_changed_since_dim():
    """Check if screen content changed since monitoring started.
    Returns seconds since last change, or 0 if no change detected."""
    with _screen_lock:
        return _screen_changed_time


# ─── Input tracking ───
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


def main():
    parser = argparse.ArgumentParser(description="EyeRest — dim on send, undim on response")
    parser.add_argument("--idle", type=float, default=1, help="Seconds after typing stops to dim (default: 1)")
    parser.add_argument("--dim", type=float, default=0.10, help="Dim level (default: 0.10 = 10%%)")
    parser.add_argument("--mid", type=float, default=0.20, help="Raised level if too long (default: 0.20 = 20%%)")
    parser.add_argument("--too-long", type=float, default=60, help="Seconds before raising to mid (default: 60)")
    parser.add_argument("--grace", type=float, default=3, help="Ignore screen changes for first N seconds (default: 3)")
    args = parser.parse_args()

    # States:
    # "reading"  — bright, user is reading/scrolling. Mouse keeps it here.
    # "typing"   — bright, user is typing a message.
    # "waiting"  — dimmed, user sent message, waiting for response.
    # "mid"      — slightly brighter, been waiting too long.
    state = "reading"
    dim_start_time = 0

    def cleanup(sig=None, frame=None):
        if state in ("waiting", "mid"):
            set_brightness(1.0)
        print("\n✓ Brightness restored. EyeRest stopped.")
        sys.exit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    # Start display stream (GPU-accelerated screen monitoring)
    stream = start_display_stream()
    if not stream:
        print("Failed to start screen monitor")
        sys.exit(1)

    # Start input listeners
    kb = keyboard.Listener(on_press=on_key_press)
    kb.daemon = True
    kb.start()

    ms = mouse.Listener(
        on_move=on_mouse_move,
        on_click=on_mouse_click,
        on_scroll=on_mouse_scroll
    )
    ms.daemon = True
    ms.start()

    time.sleep(0.5)
    if not kb.is_alive() or not ms.is_alive():
        print("⚠️  Grant Accessibility permission:")
        print("   System Settings → Privacy & Security → Accessibility")
        print("   Enable your terminal app")
        sys.exit(1)

    print(f"👁  EyeRest running")
    print(f"")
    print(f"   You type a message        → tracking")
    print(f"   You stop typing {args.idle}s        → dims to {int(args.dim*100)}% (even if mouse moves)")
    print(f"   Screen changes            → back to 100% (response detected)")
    print(f"   You read (mouse/scroll)   → stays bright")
    print(f"   Too long ({int(args.too_long)}s)           → raises to {int(args.mid*100)}%")
    print(f"")
    print(f"   Press Ctrl+C to stop\n")

    while True:
        now = time.time()
        last_key, last_mouse_t, had_typing = get_input_state()
        kb_idle = now - last_key if last_key > 0 else 999
        mouse_idle = now - last_mouse_t if last_mouse_t > 0 else 999

        if state == "reading":
            # User starts typing → switch to typing state
            if had_typing and kb_idle < 2.0:
                state = "typing"

        elif state == "typing":
            # User stopped typing for --idle seconds → DIM
            # Mouse movement does NOT prevent this
            if kb_idle >= args.idle:
                set_brightness(args.dim)
                state = "waiting"
                dim_start_time = now
                set_monitoring(True)
                clear_typing()
                print(f"💤 Dimmed — close your eyes, watching for response...")

        elif state in ("waiting", "mid"):
            # UNDIM: user started typing (composing next message)
            if kb_idle < 1.0:
                set_monitoring(False)
                set_brightness(1.0)
                state = "typing"
                print(f"☀️  Back to 100% (typing)")

            # UNDIM: screen content changed (AI responded)
            elif now - dim_start_time > args.grace:
                change_time = screen_changed_since_dim()
                if change_time > dim_start_time + args.grace:
                    set_monitoring(False)
                    set_brightness(1.0)
                    state = "reading"  # go to reading, not typing
                    clear_typing()
                    print(f"☀️  Back to 100% (response detected!)")

            # Too long → raise brightness slightly
            if state == "waiting" and now - dim_start_time >= args.too_long:
                set_brightness(args.mid)
                state = "mid"
                print(f"⏳ Raised to {int(args.mid*100)}% (taking a while)")

        time.sleep(0.3)


if __name__ == "__main__":
    main()
