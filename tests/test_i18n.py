import copy
import unittest

from i18n import localize, localized_url


class LocalizationTests(unittest.TestCase):
    def test_switch_preserves_query_and_anchor_without_touching_downloads(self):
        target = '/publications/?q=Fan%20Tang#accepted'
        chinese = '/zh/publications/?q=Fan%20Tang#accepted'
        self.assertEqual(localized_url(target, 'zh'), chinese)
        self.assertEqual(localized_url(chinese, 'en'), target)
        for fixed in ('/files/papers/FT001.pdf', '/images/avatar.jpg', 'https://example.com/cv/'):
            self.assertEqual(localized_url(fixed, 'zh'), fixed)

    def test_localization_preserves_canonical_names_and_shared_data(self):
        row = {'name': 'Fan Tang', 'name_zh': '唐帆', 'title': 'Professor', 'title_zh': '教授',
               'details': ['Original'], 'details_zh': ['中文'], 'badge': '1.2M RMB',
               'date': '2026.09 – Present', 'id': 'fan-tang'}
        original = copy.deepcopy(row)
        chinese = localize(row, 'zh')
        self.assertEqual(chinese['name'], 'Fan Tang')
        self.assertEqual(chinese['title'], '教授')
        self.assertEqual(chinese['details'], ['中文'])
        self.assertEqual(chinese['badge'], '120 万元')
        self.assertEqual(chinese['date'], '2026.09 – 至今')
        self.assertEqual(chinese['id'], 'fan-tang')
        self.assertEqual(row, original)
        self.assertEqual(localize(row, 'en'), row)


if __name__ == '__main__':
    unittest.main()
