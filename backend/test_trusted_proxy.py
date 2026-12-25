import asyncio
import unittest

from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from run_server import proxy_options


class TrustedProxyTests(unittest.TestCase):

    def test_default_disabled(self):
        options = proxy_options({})

        self.assertFalse(options["proxy_headers"])
        self.assertEqual(options["forwarded_allow_ips"], "")

    def test_explicit_proxy(self):
        options = proxy_options({
            "CROPADVISOR_TRUSTED_PROXIES": "127.0.0.1"
        })

        self.assertTrue(options["proxy_headers"])
        self.assertEqual(
            options["forwarded_allow_ips"], "127.0.0.1"
        )

    def test_unsafe_configuration_rejected(self):
        for value in (
            "*", "invalid-proxy", "0.0.0.0",
            "::", "0.0.0.0/0"
        ):
            with self.subTest(value=value):
                with self.assertRaises(RuntimeError):
                    proxy_options({
                        "CROPADVISOR_TRUSTED_PROXIES": value
                    })

    def forwarded_client(self, peer):
        result = {}

        async def app(scope, receive, send):
            result.update(scope)

        middleware = ProxyHeadersMiddleware(
            app,
            trusted_hosts="127.0.0.1"
        )

        scope = {
            "type": "http",
            "scheme": "http",
            "client": (peer, 12345),
            "headers": [
                (b"x-forwarded-for", b"203.0.113.9"),
                (b"x-forwarded-proto", b"https")
            ]
        }

        async def receive():
            return {"type": "http.request"}

        async def send(message):
            pass

        asyncio.run(
            middleware(scope, receive, send)
        )

        return result

    def test_untrusted_forwarded_header_ignored(self):
        result = self.forwarded_client("198.51.100.5")

        self.assertEqual(
            result["client"][0], "198.51.100.5"
        )
        self.assertEqual(result["scheme"], "http")

    def test_trusted_proxy_forwarding(self):
        result = self.forwarded_client("127.0.0.1")

        self.assertEqual(
            result["client"][0], "203.0.113.9"
        )
        self.assertEqual(result["scheme"], "https")


if __name__ == "__main__":
    unittest.main(verbosity=2)
