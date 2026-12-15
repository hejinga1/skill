"""Read-only parsing of local HyperMesh help pages into a versioned API index.

Only the ``<article>`` fragment of each ``hm_*.htm`` page is parsed. Page
scripts are never executed, no network access is performed, and the index keeps
only command name/metadata/signature plus source provenance instead of copying
full help text.
"""
from __future__ import annotations

import hashlib
import json
import os
from html.parser import HTMLParser
from pathlib import Path

INDEX_FORMAT = 1
_SECTION_KEYS = {'syntax', 'type'}
_IGNORED_TAGS = {'script', 'style', 'noscript'}


def _clean(value):
    return ' '.join(str(value).split())


class _ArticleParser(HTMLParser):
    """Collect title/shortdesc/syntax/type from one article fragment."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ''
        self.shortdesc = ''
        self.cmdname = ''
        self.sections = {key: '' for key in _SECTION_KEYS}
        self._stack = []
        self._ignore = 0
        self._section = None
        self.saw_syntax = False

    def handle_starttag(self, tag, attrs):
        if tag in _IGNORED_TAGS:
            self._ignore += 1
            return
        parts = (dict(attrs).get('class') or '').split()
        if tag == 'h1':
            self._push('title', tag)
        elif tag == 'span' and 'cmdname' in parts:
            self._push('cmdname', tag)
        elif tag == 'p' and 'shortdesc' in parts:
            self._push('shortdesc', tag)
        elif tag == 'h2' and 'sectiontitle' in parts:
            self._push('h2', tag)

    def handle_endtag(self, tag):
        if tag in _IGNORED_TAGS:
            if self._ignore:
                self._ignore -= 1
            return
        if self._stack and self._stack[-1][1] == tag:
            kind, _, buffer = self._stack.pop()
            text = _clean(''.join(buffer))
            if kind == 'h2':
                self._section = text.lower()
                if self._section == 'syntax':
                    self.saw_syntax = True
            elif kind == 'title':
                self.title = text
            elif kind == 'cmdname':
                if self._section == 'syntax' and not self.cmdname:
                    self.cmdname = text
            elif kind == 'shortdesc':
                self.shortdesc = text

    def handle_data(self, data):
        if self._ignore:
            return
        if self._stack:
            self._stack[-1][2].append(data)
        elif self._section in _SECTION_KEYS:
            self.sections[self._section] += data

    def _push(self, kind, tag):
        self._stack.append([kind, tag, []])


def _article_fragment(text):
    lowered = text.lower()
    start = lowered.find('<article')
    if start < 0:
        return None
    end = lowered.find('</article>', start)
    if end < 0:
        return None
    return text[start:end + len('</article>')]


def _full_syntax(name, arguments):
    if not name:
        return arguments
    low, needle = arguments.lower(), name.lower()
    if low == needle or low.startswith(needle + ' '):
        return arguments
    return _clean(name + ' ' + arguments)


def parse_page(text, source, declared_version, source_sha256=None):
    """Return a command entry, or ``None`` when the page has no command syntax."""
    fragment = _article_fragment(text)
    if fragment is None:
        return None
    parser = _ArticleParser()
    parser.feed(fragment)
    parser.close()
    name = _clean(parser.cmdname or parser.title)
    if not name:
        return None
    arguments = _clean(parser.sections['syntax'])
    if not arguments and not parser.saw_syntax:
        return None
    return {
        'name': name,
        'title': _clean(parser.title),
        'shortdesc': _clean(parser.shortdesc),
        'syntax': _full_syntax(name, arguments) if arguments else name,
        'type': _clean(parser.sections['type']),
        'source': source,
        'source_sha256': source_sha256,
        'hypermesh_version': declared_version,
    }


def build_index(help_dir, declared_version, glob='hm_*.htm'):
    """Build an in-memory index; ``error`` is set when help cannot be located."""
    index = {
        'index_format': INDEX_FORMAT,
        'hypermesh_version': declared_version,
        'source_root': str(help_dir) if help_dir is not None else None,
        'pages_scanned': 0,
        'command_pages': 0,
        'other_pages': 0,
        'entries': [],
    }
    if help_dir is None:
        index['error'] = 'software.help_reference_dir is not configured'
        return index
    root = Path(help_dir)
    if not root.is_dir():
        index['error'] = 'help reference directory does not exist'
        return index
    entries = []
    for path in sorted(root.glob(glob)):
        raw = path.read_bytes()
        index['pages_scanned'] += 1
        entry = parse_page(raw.decode('utf-8', 'replace'), path.name, declared_version,
                           hashlib.sha256(raw).hexdigest())
        if entry is None:
            index['other_pages'] += 1
        else:
            entries.append(entry)
    index['entries'] = sorted(entries, key=lambda item: item['name'].lower())
    index['command_pages'] = len(entries)
    return index


def write_index(index, path):
    """Write the index atomically; creates the private parent directory."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + '.tmp')
    temp.write_text(json.dumps(index, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temp, target)
    return target


def load_index(path):
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or data.get('index_format') != INDEX_FORMAT:
        raise ValueError('unsupported API index format')
    if not isinstance(data.get('entries'), list):
        raise ValueError('API index has no entry list')
    return data


def _rank(entry, query):
    name = (entry.get('name') or '').lower()
    if name == query:
        return 0
    if name.startswith(query):
        return 1
    if query in name:
        return 2
    return 3


def search_entries(index, query):
    query = _clean(query).lower()
    if not query:
        return []
    matches = []
    for entry in index.get('entries', []):
        haystack = ' '.join(str(entry.get(key) or '')
                            for key in ('name', 'title', 'shortdesc', 'syntax', 'type')).lower()
        if query in haystack:
            matches.append(entry)
    return sorted(matches, key=lambda item: (_rank(item, query), (item.get('name') or '').lower()))


def find_entry(index, name):
    wanted = _clean(name).lower()
    for entry in index.get('entries', []):
        if (entry.get('name') or '').lower() == wanted:
            return entry
    return None
