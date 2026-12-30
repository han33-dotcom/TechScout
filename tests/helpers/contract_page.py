"""The marked tables of docs/design/tools.md."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]

DOC = ROOT / 'docs' / 'design' / 'tools.md'


def section(name: str) -> str:
    text = DOC.read_text(encoding='utf-8')
    start = text.index(f'<!-- {name} -->') + len(f'<!-- {name} -->')
    return text[start:text.index('<!-- /', start)]
