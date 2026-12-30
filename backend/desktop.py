"""Native operator/projector windows with an owned local backend."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import argparse
import time
from urllib.parse import quote_plus, urlsplit
import re
import webbrowser


def extend_windows_display():
    if sys.platform != 'win32':
        return False
    import ctypes
    # Ask Windows for its saved Extend layout only when there is no second desktop.
    flags = 0x80 | 0x04 | 0x400  # SDC_APPLY | SDC_TOPOLOGY_EXTEND | SDC_ALLOW_CHANGES
    try:
        return ctypes.windll.user32.SetDisplayConfig(0, None, 0, None, flags) == 0
    except (AttributeError, OSError):
        return False


def read_windows_clipboard():
    """Read CF_UNICODETEXT without Tk, which the portable runtime lacks."""
    import ctypes
    from ctypes import wintypes

    user = ctypes.windll.user32
    kernel = ctypes.windll.kernel32
    user.OpenClipboard.argtypes = [wintypes.HWND]
    user.GetClipboardData.argtypes = [wintypes.UINT]
    user.GetClipboardData.restype = wintypes.HANDLE
    kernel.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel.GlobalLock.restype = ctypes.c_void_p
    kernel.GlobalUnlock.argtypes = [wintypes.HGLOBAL]

    for attempt in range(5):
        if user.OpenClipboard(None):
            break
        if attempt < 4:
            time.sleep(0.025)
    else:
        raise ValueError('The clipboard is busy. Try the clipboard button again.')

    try:
        handle = user.GetClipboardData(13)  # CF_UNICODETEXT
        if not handle:
            return ''
        address = kernel.GlobalLock(handle)
        if not address:
            raise ValueError('Could not read the system clipboard.')
        try:
            return ctypes.wstring_at(address)
        finally:
            kernel.GlobalUnlock(handle)
    finally:
        user.CloseClipboard()


class WindowAPI:
    def __init__(self, shell, role):
        self._shell = shell
        self._role = role

    def fullscreen(self):
        window = self._shell.operator if self._role == 'operator' else self._shell.projector
        if window:
            window.toggle_fullscreen()

    def mobile_pair_url(self):
        if self._role == 'operator':
            return getattr(self._shell.app, 'mobile_pair_url', None)

    def open_projector(self):
        if self._role == 'operator':
            return self._shell.open_projector()

    def close_projector(self):
        if self._role == 'operator':
            self._shell.close_projector()

    def open_song_browser(self, target):
        if self._role == 'operator': return self._shell.open_song_browser(target)

    def song_browser_action(self, action, value=None):
        if self._role == 'operator': return self._shell.song_browser_action(action,value)

    def open_song_external(self, url):
        if self._role == 'operator':
            from .song_import import validate_url
            return webbrowser.open(validate_url(str(url or '')))

    def read_clipboard(self):
        if self._role != 'operator':
            raise ValueError('Clipboard is available from the operator window.')
        if sys.platform == 'win32':
            return read_windows_clipboard()
        try:
            from AppKit import NSPasteboard, NSPasteboardTypeString
            value = NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)
            return str(value or '')
        except ImportError:
            pass
        try:
            import tkinter
            root = tkinter.Tk(); root.withdraw()
            value = root.clipboard_get(); root.destroy()
            return str(value or '')
        except Exception as exc:
            raise ValueError('Could not read the system clipboard.') from exc


class Desktop:
    def __init__(self, webview, url, app):
        self.webview, self.url, self.app = webview, url, app
        self.projector = None
        self.song_browser = None
        self.operator = webview.create_window(
            'Bethel View', url + '/', js_api=WindowAPI(self, 'operator'),
            width=1280, height=800, min_size=(640, 480), background_color='#061410')
        self.operator.events.closed += self.close

    def projector_screen(self):
        screens = list(self.webview.screens)
        if len(screens) < 2:
            return None

        def contains(screen, x, y):
            return screen.x <= x < screen.x + screen.width and screen.y <= y < screen.y + screen.height

        try:
            x, y = self.operator.get_position()
            width, height = self.operator.get_size()
            operator = next((screen for screen in screens
                             if contains(screen, x + width / 2, y + height / 2)), None)
        except (AttributeError, TypeError, ValueError):
            operator = None
        if operator is None:
            operator = next((screen for screen in screens if contains(screen, 0, 0)), screens[0])
        return next(screen for screen in screens if screen is not operator)

    def open_projector(self):
        target = self.projector_screen()
        if target is None and extend_windows_display():
            deadline = time.monotonic() + 5
            while target is None and time.monotonic() < deadline:
                time.sleep(.2)
                target = self.projector_screen()
        if self.projector:
            self.projector.restore()
            return target is not None
        self.projector = self.webview.create_window(
            'Bethel View · Projector', self.url + '/projector.html',
            js_api=WindowAPI(self, 'projector'), screen=target,
            width=960, height=600, fullscreen=target is not None,
            background_color='#000000')
        self.projector.events.closed += self.projector_closed
        self.app.projector_open = True
        self.app.update()
        return target is not None

    def projector_closed(self):
        self.projector = None
        self.app.projector_open = False
        self.app.blank()

    def close_projector(self):
        if self.projector:
            self.projector.destroy()
            self.projector = None
        self.app.projector_open = False
        self.app.blank()

    def close(self):
        self.app.stop.set()
        if self.projector:
            self.projector.destroy()
        if self.song_browser:
            self.song_browser.destroy()

    def open_song_browser(self, target):
        target=str(target or '').strip()
        if not target or len(target)>2048: raise ValueError('Enter a song title, lyric phrase or URL.')
        parsed=urlsplit(target)
        domain=bool(re.fullmatch(r'[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/\S*)?',target))
        if parsed.scheme or target.startswith('www.') or domain:
            from .song_import import validate_url
            url=validate_url('https://'+target if target.startswith('www.') or domain else target)
        else:
            url='https://www.google.com/search?q='+quote_plus(target+' Christian song lyrics')
        if self.song_browser:
            self.song_browser.load_url(url)
            self.song_browser.restore()
        else:
            # The external page receives no Bethel View Python bridge.
            self.song_browser=self.webview.create_window('Bethel View · Song Browser',url,
                width=1050,height=760,min_size=(640,480),text_select=True)
            self.song_browser.events.closed += self.song_browser_closed
        return {'url':url,'embedded':True}

    def song_browser_closed(self):
        self.song_browser=None

    def song_browser_action(self, action, value=None):
        window=self.song_browser
        if action=='close':
            if window: window.destroy();self.song_browser=None
            return {'closed':True}
        if not window: raise ValueError('Open the song browser first.')
        if action=='back': window.run_js('history.back()')
        elif action=='forward': window.run_js('history.forward()')
        elif action=='refresh': window.load_url(window.get_current_url())
        elif action=='navigate':
            from .song_import import validate_url
            window.load_url(validate_url(str(value or '')))
        elif action=='selection':
            text=window.evaluate_js('window.getSelection().toString()')
            return {'text':str(text or '')[:1_000_000],'url':window.get_current_url() or ''}
        else: raise ValueError('Unknown browser action.')
        return {'url':window.get_current_url() or ''}


def main():
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('BethelView.Desktop')
    import webview
    from .web import Application, Handler, ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tamil-ctc-model', type=Path,
                        help='Optional Hugging Face Tamil CTC checkpoint for testing')
    args = parser.parse_args()
    bundled = ROOT / 'models' / 'indicconformer-ta'
    model = bundled if bundled.is_dir() else Path.home() / '.church-view/models/indicconformer-ta'
    app = Application('auto', tamil_model=args.tamil_ctc_model or model)
    from .mobile_bridge import start_mobile_server
    mobile_server, app.mobile_pair_url = start_mobile_server(app)
    if mobile_server:
        mobile_thread = threading.Thread(target=mobile_server.serve_forever, daemon=True)
        mobile_thread.start()
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, app=app)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            Desktop(webview, f'http://127.0.0.1:{server.server_port}', app)
            webview.start(gui='edgechromium' if sys.platform == 'win32' else None,
                          icon=str(ROOT / 'bethel-view.ico') if sys.platform == 'win32' else None)
        finally:
            app.stop.set()
            if mobile_server:
                mobile_server.shutdown()
                mobile_thread.join(timeout=3)
                mobile_server.server_close()
            server.shutdown()
            thread.join(timeout=3)
            if app.worker:
                app.worker.join(timeout=3)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        if sys.platform != 'win32':
            raise
        import ctypes
        if 'Python.Runtime.Loader.Initialize' in str(exc):
            help_text = ('Windows may have blocked a DLL from the downloaded ZIP. '
                         'Right-click the original ZIP, choose Properties > Unblock if available, '
                         'then extract it again. You can also use Open Church View in Browser.cmd.')
        else:
            help_text = ('The desktop window needs Microsoft WebView2 Runtime and .NET Framework. '
                         'You can also use Open Church View in Browser.cmd.')
        ctypes.windll.user32.MessageBoxW(
            None, str(exc) + '\n\n' + help_text,
            'Bethel View could not start', 0x10)
        sys.exit(1)
