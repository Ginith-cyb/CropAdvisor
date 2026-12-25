import unittest

from concurrent.futures import ThreadPoolExecutor
from security_middleware import RateLimits


class RateLimitCapacityTests(unittest.TestCase):

    def setUp(self):
        self.now = 10.0
        self.limits = RateLimits(
            max_keys=1,
            clock=lambda: self.now
        )

        self.limits.take(
            ("peer", "existing", "general"), 8
        )

    def test_bounded_overflow(self):
        results = [
            self.limits.take(
                ("peer", str(i), "general"), 8
            )
            for i in range(20)
        ]

        self.assertEqual(results.count(0), 2)
        self.assertEqual(len(self.limits.buckets), 1)
        self.assertEqual(len(self.limits.overflow_buckets), 1)

    def test_existing_counter_preserved(self):
        for i in range(7):
            self.assertEqual(
                self.limits.take(
                    ("peer", "existing", "general"), 8
                ), 0
            )

        self.assertGreater(
            self.limits.take(
                ("peer", "existing", "general"), 8
            ), 0
        )

    def test_independent_request_groups(self):
        self.assertEqual(
            self.limits.take(
                ("peer", "new", "weather"), 8
            ), 0
        )

        self.assertEqual(
            self.limits.take(
                ("owner", "new", "general"), 8
            ), 0
        )

    def test_expiration_recovery(self):
        self.limits.take(
            ("peer", "overflow", "general"), 8
        )

        self.now += 61

        key = ("peer", "new", "general")

        self.assertEqual(self.limits.take(key, 8), 0)
        self.assertIn(key, self.limits.buckets)
        self.assertFalse(self.limits.overflow_buckets)

    def test_concurrent_overflow(self):
        def request(i):
            return self.limits.take(
                ("peer", str(i), "general"), 8
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(request, range(40)))

        self.assertEqual(results.count(0), 2)

    def test_unrecognized_key_rejected(self):
        self.assertGreater(
            self.limits.take("unknown", 8), 0
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
