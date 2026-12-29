import ctypes
import unittest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

from backend.desktop import Desktop, WindowAPI, extend_windows_display


class DesktopProjectorTests(unittest.TestCase):
    def test_windows_extend_uses_saved_display_topology(self):
        with patch('backend.desktop.sys.platform', 'win32'), patch('ctypes.windll', create=True) as windll:
            windll.user32.SetDisplayConfig.return_value = 0
            self.assertTrue(extend_windows_display())
            windll.user32.SetDisplayConfig.assert_called_once_with(0, None, 0, None, 0x484)

    def test_windows_clipboard_reads_unicode_and_releases_handles(self):
        copied = ctypes.create_unicode_buffer('தமிழ்\nSecond line')
        with patch('backend.desktop.sys.platform', 'win32'), patch('ctypes.windll', create=True) as windll:
            windll.user32.OpenClipboard.return_value = True
            windll.user32.GetClipboardData.return_value = 42
            windll.kernel32.GlobalLock.return_value = ctypes.addressof(copied)
            self.assertEqual(WindowAPI(None, 'operator').read_clipboard(), copied.value)
            windll.user32.GetClipboardData.assert_called_once_with(13)
            windll.kernel32.GlobalUnlock.assert_called_once_with(42)
            windll.user32.CloseClipboard.assert_called_once_with()

    def make_desktop(self, screens):
        webview = MagicMock()
        webview.screens = screens
        operator = MagicMock()
        operator.screen = None  # The default operator window has no assigned screen.
        operator.get_position.return_value = (100, 100)
        operator.get_size.return_value = (1000, 600)
        projector = MagicMock()
        webview.create_window.side_effect = [operator, projector]
        desktop = Desktop(webview, 'http://127.0.0.1:8765', MagicMock())
        return desktop, webview

    def test_extended_display_receives_projector(self):
        primary = SimpleNamespace(x=0, y=0, width=1920, height=1080)
        extended = SimpleNamespace(x=1920, y=0, width=1920, height=1080)
        desktop, webview = self.make_desktop([primary, extended])

        self.assertEqual(webview.create_window.call_args_list[0].args[0], 'Bethel View')
        self.assertTrue(desktop.open_projector())
        self.assertEqual(webview.create_window.call_args_list[1].args[0], 'Bethel View · Projector')
        options = webview.create_window.call_args_list[1].kwargs
        self.assertIs(options['screen'], extended)
        self.assertTrue(options['fullscreen'])

    def test_one_display_opens_movable_projector(self):
        desktop, webview = self.make_desktop([SimpleNamespace(x=0, y=0, width=1920, height=1080)])

        self.assertFalse(desktop.open_projector())
        options = webview.create_window.call_args_list[1].kwargs
        self.assertIsNone(options['screen'])
        self.assertFalse(options['fullscreen'])

    def test_close_projector_only_closes_second_window(self):
        desktop, webview = self.make_desktop([SimpleNamespace(x=0, y=0, width=1920, height=1080)])
        desktop.open_projector()
        second = desktop.projector
        desktop.close_projector()
        second.destroy.assert_called_once_with()
        desktop.operator.destroy.assert_not_called()
        desktop.app.blank.assert_called_once_with()
        self.assertFalse(desktop.app.projector_open)

    def test_secondary_display_is_found_when_screen_order_is_reversed(self):
        primary = SimpleNamespace(x=0, y=0, width=1920, height=1080)
        extended = SimpleNamespace(x=-1280, y=0, width=1280, height=720)
        desktop, webview = self.make_desktop([extended, primary])

        self.assertTrue(desktop.open_projector())
        self.assertIs(webview.create_window.call_args_list[1].kwargs['screen'], extended)

    def test_projector_uses_other_display_if_operator_was_moved(self):
        primary = SimpleNamespace(x=0, y=0, width=1920, height=1080)
        extended = SimpleNamespace(x=1920, y=0, width=1920, height=1080)
        desktop, webview = self.make_desktop([primary, extended])
        desktop.operator.get_position.return_value = (2000, 100)

        self.assertTrue(desktop.open_projector())
        self.assertIs(webview.create_window.call_args_list[1].kwargs['screen'], primary)

    def test_click_extends_windows_before_opening_projector(self):
        primary = SimpleNamespace(x=0, y=0, width=1920, height=1080)
        extended = SimpleNamespace(x=1920, y=0, width=1920, height=1080)
        desktop, webview = self.make_desktop([primary])

        def extend():
            webview.screens = [primary, extended]
            return True

        with patch('backend.desktop.extend_windows_display', side_effect=extend) as switch, \
                patch('backend.desktop.time.sleep'):
            self.assertTrue(desktop.open_projector())

        switch.assert_called_once_with()
        self.assertIs(webview.create_window.call_args_list[1].kwargs['screen'], extended)

    def test_song_browser_is_isolated_from_projector(self):
        desktop, webview = self.make_desktop([SimpleNamespace(x=0,y=0,width=1920,height=1080)])
        browser=MagicMock()
        webview.create_window.side_effect=[browser]
        browser.get_current_url.return_value='https://example.org/song'
        browser.evaluate_js.return_value='Selected hymn lyrics'
        result=desktop.open_song_browser('Ennai Marava Yesunatha')
        self.assertIn('Ennai+Marava+Yesunatha',result['url'])
        self.assertEqual(webview.create_window.call_args_list[1].args[0], 'Bethel View · Song Browser')
        self.assertNotIn('js_api',webview.create_window.call_args_list[1].kwargs)
        self.assertEqual(desktop.song_browser_action('selection')['text'],'Selected hymn lyrics')
        desktop.song_browser_action('back')
        browser.run_js.assert_called_with('history.back()')
        desktop.song_browser_action('close')
        browser.destroy.assert_called_once_with()
        desktop.app.blank.assert_not_called()

    def test_online_search_uses_tamil_english_and_romanized_queries(self):
        for query in ('Amazing Grace','என்னை மறவா','Ennai Marava Yesunatha'):
            desktop,webview=self.make_desktop([])
            webview.create_window.side_effect=[MagicMock()]
            with self.subTest(query=query):
                result=desktop.open_song_browser(query)
                from urllib.parse import parse_qs,urlsplit
                self.assertIn(query,parse_qs(urlsplit(result['url']).query)['q'][0])
                self.assertIsNone(desktop.projector)


if __name__ == '__main__':
    unittest.main()
