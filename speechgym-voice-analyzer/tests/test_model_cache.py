import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.model_cache import download_checkpoint


class ModelCacheTests(unittest.TestCase):
    def test_incomplete_download_does_not_poison_cache_and_can_be_retried(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'model.pth'
            response = io.BytesIO(b'partial')
            response.headers = {'Content-Length': '100'}
            with patch('app.model_cache.urlopen', return_value=response), self.assertRaises(OSError):
                download_checkpoint('https://model', path, 10)
            self.assertFalse(path.exists())
            self.assertEqual(list(Path(folder).iterdir()), [])
            response = io.BytesIO(b'complete')
            response.headers = {'Content-Length': '8'}
            with patch('app.model_cache.urlopen', return_value=response):
                download_checkpoint('https://model', path, 10)
            self.assertEqual(path.read_bytes(), b'complete')

    def test_stalled_network_has_a_socket_timeout_and_leaves_no_partial_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'model.pth'
            with patch('app.model_cache.urlopen', side_effect=TimeoutError) as network, self.assertRaises(TimeoutError):
                download_checkpoint('https://model', path, 90)
            self.assertLessEqual(network.call_args.kwargs['timeout'], 30)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_total_deadline_stops_a_slow_download(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'model.pth'
            response = io.BytesIO(b'data')
            response.headers = {}
            with patch('app.model_cache.urlopen', return_value=response), \
                    patch('app.model_cache.time.monotonic', side_effect=[0, 0, 95]), self.assertRaises(TimeoutError):
                download_checkpoint('https://model', path, 10)
            self.assertFalse(path.exists())

    def test_existing_checkpoint_does_not_require_network(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'model.pth'
            path.write_bytes(b'cached checkpoint')
            with patch('app.model_cache.urlopen') as network:
                download_checkpoint('https://model', path, 10)
            network.assert_not_called()
