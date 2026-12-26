#!/usr/bin/env python3
"""Verify generated language routes, shared publications and local links."""
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from i18n import PAGE_PATHS, localized_url


def verify(root=ROOT / '_site'):
    pages = {}
    errors = []
    for locale in ('en', 'zh'):
        for route in PAGE_PATHS:
            path = localized_url(route, locale)
            file = root / path.lstrip('/') / 'index.html'
            if not file.is_file():
                errors.append(f'Missing page: {path}')
                continue
            soup = BeautifulSoup(file.read_text(encoding='utf-8'), 'html.parser')
            pages[(locale, route)] = soup
            for prose in soup.select('.intro, .prose, .cv-details, .news-text'):
                if '**' in prose.get_text():
                    errors.append(f'Unrendered Markdown emphasis: {path}')
            expected_lang = 'zh-CN' if locale == 'zh' else 'en'
            if soup.html.get('lang') != expected_lang:
                errors.append(f'Incorrect language: {path}')
            switch = soup.select_one('.language-switch')
            other = 'en' if locale == 'zh' else 'zh'
            if not switch or switch.get('href') != localized_url(route, other):
                errors.append(f'Incorrect language switch: {path}')
            canonical = soup.select_one('link[rel="canonical"]')
            if not canonical or urlsplit(canonical['href']).path != path:
                errors.append(f'Incorrect canonical: {path}')
            for language, alternate_locale in (('en', 'en'), ('zh-CN', 'zh')):
                alternate = soup.select_one(f'link[rel="alternate"][hreflang="{language}"]')
                if not alternate or urlsplit(alternate['href']).path != localized_url(route, alternate_locale):
                    errors.append(f'Incorrect alternate language: {path} {language}')
            for tag in soup.select('#site-nav a'):
                if locale == 'zh' and not tag['href'].startswith('/zh/'):
                    errors.append(f'Navigation leaves Chinese site: {path}')
            for tag in soup.select('a[href], img[src], script[src], link[href]'):
                value = tag.get('href') or tag.get('src')
                parsed = urlsplit(value)
                if parsed.scheme or parsed.netloc or not parsed.path:
                    continue
                target = (root / unquote(parsed.path.lstrip('/'))) if parsed.path.startswith('/') else file.parent / unquote(parsed.path)
                if target.is_dir():
                    target /= 'index.html'
                if not target.is_file():
                    errors.append(f'Broken link: {path} -> {value}')
                elif parsed.fragment and target.suffix == '.html':
                    linked = BeautifulSoup(target.read_text(encoding='utf-8'), 'html.parser')
                    if not linked.find(id=unquote(parsed.fragment)):
                        errors.append(f'Broken anchor: {path} -> {value}')
    en = pages.get(('en', '/publications/'))
    zh = pages.get(('zh', '/publications/'))
    if en and zh:
        a, b = en.select('article.pub'), zh.select('article.pub')
        if [p['id'] for p in a] != [p['id'] for p in b]:
            errors.append('Paper identifiers/order differ between languages')
        for left, right in zip(a, b):
            if left.select_one('.bibtex pre').get_text() != right.select_one('.bibtex pre').get_text():
                errors.append(f'BibTeX changed with language: {left["id"]}')
            if left.select_one('.btn-pdf')['href'] != right.select_one('.btn-pdf')['href']:
                errors.append(f'PDF changed with language: {left["id"]}')
        if [x.get_text() for x in en.select('.stat strong')] != [x.get_text() for x in zh.select('.stat strong')]:
            errors.append('Publication statistics differ between languages')
    for locale in ('en', 'zh'):
        cv = pages.get((locale, '/cv/'))
        if cv:
            text = cv.get_text(' ', strip=True)
            if not re.search(r'CVPR\s*2021', text) or not re.search(r'ICML\s*2026', text):
                errors.append(f'Reviewer award years missing: {locale}')
    if errors:
        raise RuntimeError('\n'.join(errors))
    print(f'Bilingual site verified: {len(pages)} pages, {len(en.select("article.pub"))} shared papers; local links, anchors, PDFs, BibTeX, statistics and reviewer years match.')


if __name__ == '__main__':
    verify()
