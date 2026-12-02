import unittest

from affiliate.models import Product
from affiliate.scoring import score_product


def make(**kwargs) -> Product:
    base = dict(
        product_id="P",
        name="Sản phẩm",
        affiliate_url="https://s.shopee.vn/fixture",
        description="mô tả " * 20,
    )
    base.update(kwargs)
    return Product(**base)


class ScoringTests(unittest.TestCase):
    def test_better_data_scores_higher(self):
        strong = make(commission_rate=12, rating=4.9, sold_count=20000, price=150000)
        weak = make(commission_rate=1, rating=3.6, sold_count=5, price=3_000_000)
        self.assertGreater(score_product(strong).score, score_product(weak).score)

    def test_missing_data_is_not_invented(self):
        result = score_product(make())
        self.assertIsNone(result.parts["commission"])
        self.assertIsNone(result.parts["rating"])
        self.assertLess(result.completeness, 0.2)

    def test_missing_data_ranks_below_complete_equal_quality(self):
        full = make(commission_rate=10, rating=4.5, sold_count=1000, price=120000)
        partial = make(commission_rate=10)
        self.assertGreater(score_product(full).score, score_product(partial).score)

    def test_score_bounds(self):
        best = make(commission_rate=50, rating=5, sold_count=10**7, price=100000)
        worst = make(description="", commission_rate=0, rating=3.5, sold_count=0, price=5_000_000)
        for product in (best, worst):
            self.assertTrue(0 <= score_product(product).score <= 100)


if __name__ == "__main__":
    unittest.main()
