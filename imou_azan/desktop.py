"""Desktop helpers: start with the computer, keep it awake, launcher for the Windows app."""
import os
import socket
import sys
import threading
import webbrowser

IS_WIN = sys.platform.startswith("win")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "ImouAzan"


def supported():
    return IS_WIN


def _launch_command():
    if getattr(sys, "frozen", False):  # the packaged ImouAzan.exe
        return f'"{sys.executable}" --background'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return f'"{pyw if os.path.exists(pyw) else sys.executable}" -c "import sys; sys.path.insert(0, r\'{pkg_parent}\'); from imou_azan.desktop import launch; launch([\'--background\'])"'


def autostart_enabled():
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on):
    if not IS_WIN:
        raise RuntimeError("Only available on Windows")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except OSError:
                pass


def keep_awake(on):
    """Stop Windows from sleeping while the app runs (the screen can still turn off)."""
    if not IS_WIN:
        return False
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
    # must be called from a thread that stays alive: use a dedicated one
    def worker():
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
        if on:
            _awake_stop.wait()
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    global _awake_thread
    _awake_stop.set()
    if on:
        _awake_stop.clear()
        _awake_thread = threading.Thread(target=worker, daemon=True)
        _awake_thread.start()
    return True


_awake_stop = threading.Event()
_awake_thread = None


def _already_running(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.6):
            return True
    except OSError:
        return False


def launch(argv=None):
    """Entry point of ImouAzan.exe: start the service (once) and open the setup page."""
    argv = list(sys.argv[1:] if argv is None else argv)
    background = "--background" in argv
    port = 8080
    url = f"http://localhost:{port}"
    if _already_running(port):
        if not background:
            webbrowser.open(url)
        return
    if sys.stdout is None:  # windowed app has no console
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    # first time the Windows app is opened: start with Windows automatically (can be switched off on the page)
    if IS_WIN and getattr(sys, "frozen", False):
        from .engine import default_data_dir
        marker = os.path.join(default_data_dir(), "autostart-default-done")
        if not os.path.exists(marker):
            try:
                set_autostart(True)
                os.makedirs(os.path.dirname(marker), exist_ok=True)
                open(marker, "w").close()
            except OSError:
                pass
    if not background:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    from .__main__ import main
    main(["serve", "--port", str(port)])
