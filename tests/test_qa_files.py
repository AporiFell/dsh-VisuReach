import base64
from hashlib import sha256
import unittest
from unittest.mock import patch

from benchmark.client import Failure
from benchmark.file_images import Images
from benchmark.session import invoke


class FileImages(unittest.TestCase):
    @patch('benchmark.file_images.request')
    def test_exact_bytes_receipts_and_cleanup(self, request):
        png = b'\x89PNG\r\n\x1a\nabc'
        request.side_effect = [dict(id='file-api-abc', bytes=len(png)),
                               dict(id='file-api-abc', deleted=True)]
        row = dict(tools=['delivery_request'], calls=[], tool_errors=0, returned_frames=0)
        uploads = Images(row)

        def rpc(*args, **kwargs):
            return dict(content=[dict(type='text', text='1. 0s pts=0 source_frame=0 evidence_id=ev-1'),
                                 dict(type='image', data=base64.b64encode(png).decode())])

        for _ in range(2):
            call = dict(function=dict(name='delivery_request', arguments='{}'))
            _, blocks = invoke(rpc, call, row, uploads)
            self.assertEqual(blocks, [dict(type='file', file_id='file-api-abc')])
        uploads.close()
        self.assertEqual(request.call_count, 2)
        body = request.call_args_list[0].kwargs['body']
        self.assertIn(png, body)
        self.assertIn(b'expires_after[seconds]"\r\n\r\n3600', body)
        request.assert_called_with('DELETE', '/file-api-abc')
        self.assertEqual(row['returned_frames'], 2)
        self.assertEqual(row['calls'][0]['frames'][0]['png_sha256'], sha256(png).hexdigest())
        self.assertEqual(row['files']['deleted'], 1)

    @patch('benchmark.file_images.request')
    def test_failed_size_check_and_expiry(self, request):
        request.side_effect = [dict(id='file-api-abc', bytes=1), TimeoutError()]
        row = {}
        uploads = Images(row)
        with self.assertRaisesRegex(Failure, 'upload_size'):
            uploads.block(b'123', 'sha')
        uploads.close()
        self.assertEqual(row['files']['uploaded'], 1)
        self.assertEqual(row['files']['deleted'], 0)
