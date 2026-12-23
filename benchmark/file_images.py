"""Optional DeepSeek Files transport for unchanged original PNGs."""
from http.client import HTTPException
import json
import os
import re
import urllib.request
import uuid

from .client import Failure, NoRedirect

ENDPOINT = 'https://api.deepseek.com/files'


def request(method, suffix='', body=None, content_type=None):
    headers = {'Authorization': 'Bearer ' + os.environ['DEEPSEEK_API_KEY']}
    if content_type:
        headers['Content-Type'] = content_type
    req = urllib.request.Request(ENDPOINT + suffix, body, headers, method=method)
    with urllib.request.build_opener(NoRedirect).open(req, timeout=60 if body else 10) as res:
        return json.load(res)


class Images:
    def __init__(self, row):
        self.ids = {}
        self.stats = row['files'] = dict(uploaded=0, deleted=0, expires_after_s=3600)

    def block(self, png, sha):
        if sha not in self.ids:
            boundary = uuid.uuid4().hex
            fields = {'purpose': 'user_data', 'expires_after[anchor]': 'created_at',
                      'expires_after[seconds]': '3600'}
            prefix = ''.join(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{val}\r\n'
                             for key, val in fields.items())
            prefix += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                       'filename="frame.png"\r\nContent-Type: image/png\r\n\r\n')
            body = prefix.encode() + png + f'\r\n--{boundary}--\r\n'.encode()
            result = request('POST', body=body, content_type=f'multipart/form-data; boundary={boundary}')
            key = result['id']
            if not re.fullmatch('file-api-[a-zA-Z0-9_-]+', key):
                raise Failure('invalid_upload_id')
            self.ids[sha] = key
            self.stats['uploaded'] += 1
            if result['bytes'] != len(png):
                raise Failure('upload_size')
        return dict(type='file', file_id=self.ids[sha])

    def close(self):
        for key in self.ids.values():
            try:
                result = request('DELETE', '/' + key)
                if result.get('deleted') and result.get('id') == key:
                    self.stats['deleted'] += 1
            except (HTTPException, OSError, ValueError):
                # The provider also expires each upload after one hour.
                continue
