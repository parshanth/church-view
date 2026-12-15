"""Native operator/projector windows with an owned local backend."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import threading


class WindowAPI:
    def __init__(self, shell, role):
        self._shell = shell
        self._role = role

    def fullscreen(self):
        window = self._shell.operator if self._role == 'operator' else self._shell.projector
        if window:
            window.toggle_fullscreen()

    def open_projector(self):
        if self._role == 'operator':
            return self._shell.open_projector()


class Desktop:
    def __init__(self, webview, url, app):
        self.webview, self.url, self.app = webview, url, app
        self.projector = None
        self.operator = webview.create_window(
            'Church View', url + '/', js_api=WindowAPI(self, 'operator'),
            width=1280, height=800, min_size=(640, 480), background_color='#080808')
        self.operator.events.closed += self.close

    def open_projector(self):
        if self.projector:
            self.projector.restore()
            return True
        screens = self.webview.screens
        target = next((s for s in screens if s != self.operator.screen), None)
        self.projector = self.webview.create_window(
            'Church View · Projector', self.url + '/projector.html',
            js_api=WindowAPI(self, 'projector'), screen=target,
            width=960, height=600, fullscreen=target is not None,
            background_color='#000000')
        self.projector.events.closed += self.projector_closed
        return target is not None

    def projector_closed(self):
        self.projector = None

    def close(self):
        self.app.stop.set()
        if self.projector:
            self.projector.destroy()


def main():
    import webview
    from .web import Application, Handler, ROOT
    bundled = ROOT / 'models' / 'indicconformer-ta'
    model = bundled if bundled.is_dir() else Path.home() / '.church-view/models/indicconformer-ta'
    app = Application('ta', tamil_model=model)
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, app=app)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            Desktop(webview, f'http://127.0.0.1:{server.server_port}', app)
            webview.start(gui='edgechromium' if sys.platform == 'win32' else None)
        finally:
            app.stop.set()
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
        ctypes.windll.user32.MessageBoxW(
            None, str(exc) + '\n\nChurch View requires Microsoft WebView2 Runtime on Windows.',
            'Church View could not start', 0x10)
        sys.exit(1)
