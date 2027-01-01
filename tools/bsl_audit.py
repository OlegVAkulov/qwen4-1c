"""Offline BSL identifier audit. Never emit source text or absolute paths."""
import argparse
import json
from pathlib import Path
import re

TOKEN = re.compile(r'//[^\n]*|"(?:[^"]|"")*"|[a-zA-Z_А-Яа-яЁё]\w*')
RUS = re.compile('[а-яА-ЯёЁ]')
LAT = re.compile('[a-zA-Z]')


def identifiers(text):
    for match in TOKEN.finditer(text):
        word = match.group()
        if word[0] not in '/"':
            yield word, match.start()


def audit(text, known):
    issues = []
    for word, offset in identifiers(text):
        if not (RUS.search(word) and LAT.search(word)):
            continue
        if word.casefold() in known:
            continue
        issues.append(dict(line=text.count('\n', 0, offset) + 1,
                           column=offset - text.rfind('\n', 0, offset)))
    return issues


def files(root):
    if root.is_symlink():
        raise ValueError('Symlink inputs are unsupported')
    if root.is_file() and root.suffix.lower() == '.bsl':
        return [root]
    if not root.is_dir():
        raise ValueError('Expected a BSL file or directory')
    paths = sorted(p for p in root.rglob('*.bsl') if p.is_file()
                   and not p.is_symlink() and p.resolve().is_relative_to(root.resolve()))
    if not paths:
        raise ValueError('No BSL files')
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--reference', type=Path, help='trusted original BSL')
    args = parser.parse_args()
    known = set()
    if args.reference:
        for path in files(args.reference):
            known.update(w.casefold() for w, _ in identifiers(path.read_text('utf-8-sig')))
    report = []
    for index, path in enumerate(files(args.candidate), 1):
        issues = audit(path.read_text('utf-8-sig'), known)
        report.append(dict(file=index, issues=issues))
    count = sum(len(r['issues']) for r in report)
    print(json.dumps(dict(files=report, suspicious=count)))
    return int(count > 0)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError):
        raise SystemExit(2)
