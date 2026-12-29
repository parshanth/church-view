import unittest
from unittest.mock import patch
from urllib.request import urlopen

from backend.browser_desktop import main


class BrowserDesktopTests(unittest.TestCase):
    def test_browser_fallback_serves_operator_page(self):
        opened = []

        def open_page(url):
            opened.append(url)
            with urlopen(url, timeout=3) as response:
                self.assertIn(b'Church View', response.read())
            with urlopen(url + 'api/books', timeout=3) as response:
                self.assertIn(b'Genesis', response.read())
            return True

        with patch('webbrowser.open', side_effect=open_page), patch('builtins.input', return_value=''):
            main()

        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].startswith('http://127.0.0.1:'))


if __name__ == '__main__':
    unittest.main()
