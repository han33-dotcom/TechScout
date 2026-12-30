"""The marked tables of docs/tool-contracts.md."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]

DOC = ROOT / 'docs' / 'tool-contracts.md'


def section(name: str) -> str:
    text = DOC.read_text(encoding='utf-8')
    start = text.index(f'<!-- {name} -->') + len(f'<!-- {name} -->')
    return text[start:text.index('<!-- /', start)]
