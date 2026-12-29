"""Run Church View in the default browser when native Windows windows cannot open."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import threading
import webbrowser

from .web import Application, Handler, ROOT


def main():
    bundled = ROOT / 'models' / 'indicconformer-ta'
    model = bundled if bundled.is_dir() else Path.home() / '.church-view/models/indicconformer-ta'
    app = Application('auto', tamil_model=model)
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, app=app)) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        url = f'http://127.0.0.1:{server.server_port}/'
        print(f'Church View is running at {url}', flush=True)
        print('Choose a verse and click Go live to open the projector window.', flush=True)
        print('Keep this window open. Press Enter here when finished.', flush=True)
        try:
            webbrowser.open(url)
            input()
        except (EOFError, KeyboardInterrupt):
            pass
        finally:
            app.stop.set()
            server.shutdown()
            worker.join(timeout=3)
            if app.worker:
                app.worker.join(timeout=3)


if __name__ == '__main__':
    main()
