#!/usr/bin/env python3
"""
Jarvis Display — Lightweight Native Desktop Application (GTK3 + WebKit2GTK)
Replaces heavy multi-process Firefox ESR (~1 GB RAM) with a single hardware-composited
native kiosk window (~100-180 MB RAM) connecting to the AAMPS Clock & Command Room server.
Includes clean --app / pywebview fallback for Windows and macOS.
"""

import argparse
import os
import platform
import shutil
import subprocess
import sys


def run_gtk_webkit(url: str, fullscreen: bool = True) -> None:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2

    win = Gtk.Window(title="AAMPS | Jarvis Display")
    win.set_default_size(1280, 720)
    win.set_position(Gtk.WindowPosition.CENTER)

    # Set dark background immediately to avoid any white flash on startup
    rgba = Gdk.RGBA()
    rgba.parse("#050505")
    win.override_background_color(Gtk.StateFlags.NORMAL, rgba)

    # Lean document-viewer cache model to minimize WebKit RAM usage on 8GB hosts
    try:
        WebKit2.WebContext.get_default().set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
    except Exception:
        pass

    webview = WebKit2.WebView()
    webview.set_background_color(rgba)
    settings = webview.get_settings()
    settings.set_enable_javascript(True)
    settings.set_enable_smooth_scrolling(True)
    settings.set_javascript_can_access_clipboard(False)
    settings.set_media_playback_requires_user_gesture(False)

    # Suppress right-click browser menu in kiosk display mode
    webview.connect("context-menu", lambda *args: True)

    def on_load_failed(_view, _event, _failing_uri, _error):
        # Retry automatically if clock-server is still booting
        GLib.timeout_add_seconds(2, lambda: (webview.load_uri(url), False)[1])
        return True

    webview.connect("load-failed", on_load_failed)
    webview.load_uri(url)

    state = {"fullscreen": fullscreen}
    if fullscreen:
        win.fullscreen()

    def on_key_press(_widget, event):
        keyval = event.keyval
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if keyval == Gdk.KEY_F11:
            if state["fullscreen"]:
                win.unfullscreen()
                state["fullscreen"] = False
            else:
                win.fullscreen()
                state["fullscreen"] = True
            return True
        if keyval == Gdk.KEY_F5 or (ctrl and keyval in (Gdk.KEY_r, Gdk.KEY_R)):
            webview.reload_bypass_cache()
            return True
        if ctrl and keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            Gtk.main_quit()
            return True
        return False

    win.connect("key-press-event", on_key_press)
    win.connect("destroy", Gtk.main_quit)
    win.add(webview)
    win.show_all()
    Gtk.main()


def run_portable_fallback(url: str, fullscreen: bool = True) -> None:
    try:
        import webview  # type: ignore

        webview.create_window("AAMPS | Jarvis Display", url, fullscreen=fullscreen, background_color="#050505")
        webview.start()
        return
    except ImportError:
        pass

    sys_name = platform.system()
    if sys_name == "Windows":
        for exe in (
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ):
            if os.path.exists(exe):
                flags = [exe, f"--app={url}"]
                if fullscreen:
                    flags.append("--start-fullscreen")
                subprocess.Popen(flags)
                return
    elif sys_name == "Darwin":
        subprocess.Popen(["open", "-a", "Google Chrome", "--args", f"--app={url}"])
        return

    for candidate in ("chromium", "chromium-browser", "google-chrome"):
        exe = shutil.which(candidate)
        if exe:
            flags = [exe, f"--app={url}"]
            if fullscreen:
                flags.append("--kiosk")
            subprocess.Popen(flags)
            return

    raise RuntimeError("No supported WebKit2/pywebview/Chromium runtime found.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Jarvis Lightweight Native Display App")
    parser.add_argument("--url", default=os.environ.get("JARVIS_DISPLAY_URL", "http://127.0.0.1:8088"))
    parser.add_argument("--windowed", action="store_true", help="Launch in windowed mode instead of fullscreen")
    args = parser.parse_args()

    fullscreen = not args.windowed
    if platform.system() == "Linux":
        try:
            run_gtk_webkit(args.url, fullscreen=fullscreen)
            return
        except Exception as e:
            print(f"[jarvis_display_app] GTK WebKit2 fallback ({e}), trying portable fallback...", file=sys.stderr)
    run_portable_fallback(args.url, fullscreen=fullscreen)


if __name__ == "__main__":
    main()
