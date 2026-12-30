"""The shared provider client waits for a quiet provider until the call's deadline (#341).

Offline only: every exchange goes to a fake transport. No key, provider or paid call is used.
"""
from decimal import Decimal
import time
import unittest

import httpx2

from app.spending.provider_http import post_json, request_json

ENDPOINT = 'https://provider.example/v1/answer'
REPLY = b'{"answer": "ok", "cost": 0.0123}'


class Quiet(httpx2.BaseTransport):
    """Send nothing for `silence` seconds, then the whole reply, as a non-streamed provider does.

    Like a socket, it gives up with ReadTimeout when the client's read timeout is shorter than the
    silence. `sleep=False` checks that rule without spending the silence in real time.
    """
    def __init__(self, silence, *, sleep=True):
        self.silence, self.sleep, self.timeouts = silence, sleep, []

    def handle_request(self, request):
        timeout = request.extensions['timeout']
        self.timeouts.append(timeout)
        if timeout['read'] is not None and self.silence > timeout['read']:
            if self.sleep:
                time.sleep(timeout['read'])
            raise httpx2.ReadTimeout('no bytes before the read timeout', request=request)
        if self.sleep:
            time.sleep(self.silence)
        return httpx2.Response(200, headers={'content-type': 'application/json'}, content=REPLY)


class Trickle(httpx2.SyncByteStream):
    def __iter__(self):
        for _ in range(40):
            time.sleep(.05)
            yield b' '
        yield REPLY


class ProviderHttpTests(unittest.TestCase):
    def test_a_reply_quiet_for_longer_than_5_s_succeeds_within_its_deadline(self):
        transport = Quiet(8, sleep=False)  # the old 5 s read timeout failed this reply
        body = post_json(ENDPOINT, 'k-123', {}, transport=transport, seconds=30, parse_float=Decimal)
        self.assertEqual(body['cost'], Decimal('0.0123'))
        self.assertEqual(transport.timeouts[0]['read'], 30)
        self.assertEqual(transport.timeouts[0]['connect'], 5)  # connecting stays short

    def test_a_slow_to_start_reply_within_the_deadline_succeeds(self):
        start = time.monotonic()
        body = post_json(ENDPOINT, 'k-123', {}, transport=Quiet(.6), seconds=2)
        self.assertGreaterEqual(time.monotonic() - start, .55)  # Windows' clock ticks every 16 ms
        self.assertEqual(body['answer'], 'ok')

    def test_a_reply_past_the_deadline_fails_at_the_deadline(self):
        start = time.monotonic()
        with self.assertRaisesRegex(TimeoutError, 'Provider deadline exceeded'):
            post_json(ENDPOINT, 'k-123', {}, transport=Quiet(3), seconds=.5)
        self.assertLess(time.monotonic() - start, 1.5)

    def test_a_reply_trickling_past_the_deadline_fails(self):
        transport = httpx2.MockTransport(lambda _: httpx2.Response(
            200, headers={'content-type': 'application/json'}, stream=Trickle()))
        start = time.monotonic()
        with self.assertRaisesRegex(TimeoutError, 'Provider deadline exceeded'):
            post_json(ENDPOINT, 'k-123', {}, transport=transport, seconds=.5)
        self.assertLess(time.monotonic() - start, 1.5)  # the body alone takes 2 s

    def test_short_deadlines_bound_connecting_too(self):
        transport = Quiet(0, sleep=False)
        post_json(ENDPOINT, 'k-123', {}, transport=transport, seconds=2)
        self.assertEqual((transport.timeouts[0]['connect'], transport.timeouts[0]['read']), (2, 2))

    def test_size_encoding_and_status_bounds_still_hold(self):
        def handler(request):
            kind = request.url.params.get('kind')
            if kind == 'big':
                return httpx2.Response(200, headers={'content-type': 'application/json'},
                                       content=b'"' + b'x' * 2_000 + b'"')
            if kind == 'html':
                return httpx2.Response(200, headers={'content-type': 'text/html'}, content=b'<html>')
            return httpx2.Response(503, json={'error': 'unavailable'})
        transport = httpx2.MockTransport(handler)
        with self.assertRaisesRegex(ValueError, 'size bound'):
            request_json('GET', ENDPOINT, headers={}, params={'kind': 'big'}, transport=transport,
                         max_bytes=1_000)
        with self.assertRaisesRegex(ValueError, 'not JSON'):
            request_json('GET', ENDPOINT, headers={}, params={'kind': 'html'}, transport=transport)
        with self.assertRaises(httpx2.HTTPStatusError):
            request_json('GET', ENDPOINT, headers={}, transport=transport)


if __name__ == '__main__':
    unittest.main()
