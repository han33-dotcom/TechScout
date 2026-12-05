"""The Agentic engine's section of docs/grading/tool-contracts.md checked against the code, so it cannot drift.

The section marks its tables like the rest of the page (``<!-- agentic-tools -->``, ``<!-- agentic-fields:pick -->``,
``<!-- agentic-limits -->`` ... ``<!-- /... -->``). ``drift`` compares the tool table with the tool definitions the
model is given (``experiments.agentic.agent.FUNCTIONS``): every tool, its required parameters and its optional ones.
It is also run on deliberately broken copies of the table, to show that it reports a broken contract. Offline: no
model, shop, LebTech server, ledger or catalogue is used.
"""
from __future__ import annotations

from decimal import Decimal
import inspect
import re
import unittest

from experiments.agentic import agent, verify
from app.scout import agentic_turns

from tests.test_tool_contracts import DOC, section


def tool_rows(text: str) -> dict[str, dict[str, set[str]]]:
    """The tool table: {tool: {'required': names, 'optional': names}} from its first three columns."""
    out = {}
    for line in text.splitlines():
        if not line.startswith('|') or set(line) <= set('|- '):
            continue
        cells = line.split('|')[1:-1]
        names = re.findall(r'`([^`]+)`', cells[0])
        if len(names) != 1:
            continue      # the header
        out[names[0]] = dict(required=set(re.findall(r'`([^`]+)`', cells[1])),
                             optional=set(re.findall(r'`([^`]+)`', cells[2])))
    return out


def code_tools(functions=None) -> dict[str, dict[str, set[str]]]:
    out = {}
    for f in functions if functions is not None else agent.FUNCTIONS:
        params = f['parameters']
        required = set(params.get('required') or [])
        out[f['name']] = dict(required=required, optional=set(params.get('properties') or {}) - required)
    return out


def drift(doc: dict, code: dict) -> list[str]:
    """Every difference between the documented tools and the code's, as plain sentences; empty when they agree."""
    problems = [f'tool {name!r} is in the code but not documented' for name in sorted(set(code) - set(doc))]
    problems += [f'tool {name!r} is documented but not in the code' for name in sorted(set(doc) - set(code))]
    for name in sorted(set(doc) & set(code)):
        for kind in ('required', 'optional'):
            for p in sorted(doc[name][kind] - code[name][kind]):
                problems.append(f'{name}: documented {kind} parameter {p!r} is not {kind} in the code')
            for p in sorted(code[name][kind] - doc[name][kind]):
                problems.append(f'{name}: {kind} parameter {p!r} in the code is not documented')
    return problems


class AgenticToolContractTests(unittest.TestCase):
    def test_the_documented_tools_match_the_tool_definitions(self):
        self.assertEqual(drift(tool_rows(section('agentic-tools')), code_tools()), [])

    def test_every_documented_tool_can_run(self):
        """The tools the model is given are the tools a turn runs: ``Box.run`` dispatches the rest of them,
        ``run_turn`` handles ``final_answer``, and anything else is answered "unknown tool"."""
        src = inspect.getsource(agent.Box.run)
        dispatched = set(re.findall(r"name == '(\w+)'", src))
        for group in re.findall(r'name in \(([^)]*)\)', src):
            dispatched |= set(re.findall(r"'(\w+)'", group))
        self.assertIn("c['function']['name'] == 'final_answer'", inspect.getsource(agent.run_turn))
        self.assertEqual(dispatched | {'final_answer'}, set(tool_rows(section('agentic-tools'))))
        box = agent.Box({'list': {}, 'turn': 1}, '', None, None)
        self.assertEqual(box.run(dict(id='c1', function=dict(name='buy', arguments='{}')), 10),
                         (dict(error='unknown tool'), Decimal(0)))

    def test_pick_fields_match(self):
        props = agent.FUNCTIONS[-1]['parameters']['properties']
        self.assertEqual(agent.FUNCTIONS[-1]['name'], 'final_answer')
        item = props['picks']['items']
        rows = {}
        for line in section('agentic-fields:pick').splitlines():
            cells = line.split('|')[1:-1]
            names = re.findall(r'`([^`]+)`', cells[0]) if cells else []
            if len(names) == 1:
                rows[names[0]] = cells[1].strip() == 'yes'
        self.assertEqual(set(rows), set(item['properties']))
        self.assertEqual({k for k, req in rows.items() if req}, set(item['required']))
        alt = props['alternatives']['items']
        self.assertEqual(set(alt['properties']) - set(item['properties']), {'why'})   # "An alternative also needs why"
        self.assertEqual(props['unverified']['items']['required'], ['url'])

    def test_limits_quoted_on_the_page_match_the_code(self):
        text = section('agentic-limits')
        for value, words in ((agent.TURN_SECONDS, '120 s a turn'), (agent.SOFT_SECONDS, 'answer at 75 s'),
                             (agent.MAX_TOOL_CALLS, '20 a turn'), (agent.MAX_WEB_SEARCHES, '2 a turn'),
                             (agent.MAX_LEBTECH, '6 a turn'), (agent.ROUNDS, '3 a turn'),
                             (agent.TURN_USD, 'USD 0.80 a turn'), (agent.MODEL_HOLD_USD, 'USD 0.40 per model call'),
                             (agent.SEARCH_HOLD_USD, 'USD 1 per web search'),
                             (agentic_turns.MIN_HOLD_USD, 'under USD 0.05 left'), (agent.MAX_OUTPUT, '8,000 tokens')):
            number = re.search(r'\d[\d,]*(?:\.\d+)?', words).group().replace(',', '')
            self.assertEqual(Decimal(number), Decimal(str(value)), words)
            self.assertIn(words, text)
        whole = DOC.read_text(encoding='utf-8')
        for value, words in ((agent.MAX_TOOL_CHARS, 'cut to 8,000 characters'),
                             (agent.MAX_PROMPT_CHARS, '150,000 characters of prompt'),
                             (agent.PAGE_CHARS, 'the first 5,000 characters'),
                             (agentic_turns.MAX_HISTORY_TURNS, 'the newest 8 turns'),
                             (agentic_turns.MAX_STATE_SHOWN, 'the newest 40')):
            number = re.search(r'\d[\d,]*', words).group().replace(',', '')
            self.assertEqual(int(number), value, words)
            self.assertIn(words, whole)
        open_pages = next(f for f in agent.FUNCTIONS if f['name'] == 'open_pages')
        self.assertEqual(open_pages['parameters']['properties']['urls']['maxItems'], 6)   # 'at most 6'
        self.assertEqual(set(verify.CONDITIONS), {'new', 'used', 'refurbished', 'open_box', 'not_stated'})
        self.assertEqual(set(verify.STOCKS), {'in_stock', 'not_stated'})


class BrokenContractTests(unittest.TestCase):
    """The checker reports a broken contract: these copies of the table are wrong on purpose."""

    def setUp(self):
        self.text = section('agentic-tools')

    def test_a_tool_missing_from_the_doc_is_reported(self):
        broken = '\n'.join(line for line in self.text.splitlines() if not line.startswith('| `price_history`'))
        self.assertEqual(drift(tool_rows(broken), code_tools()),
                         ["tool 'price_history' is in the code but not documented"])

    def test_a_doc_parameter_the_code_does_not_have_is_reported(self):
        broken = self.text.replace('| `open_page` | `url` |', '| `open_page` | `url`, `wait_seconds` |')
        self.assertNotEqual(broken, self.text)
        self.assertEqual(drift(tool_rows(broken), code_tools()),
                         ["open_page: documented required parameter 'wait_seconds' is not required in the code"])

    def test_a_tool_or_a_parameter_added_in_code_only_is_reported(self):
        functions = [dict(f) for f in agent.FUNCTIONS] + [dict(name='reserve', parameters=dict(
            type='object', properties=dict(url=dict(type='string')), required=['url']))]
        web = next(f for f in functions if f['name'] == 'web_search')
        web['parameters'] = dict(web['parameters'], properties=dict(web['parameters']['properties'],
                                                                      region=dict(type='string')))
        self.assertEqual(drift(tool_rows(self.text), code_tools(functions)),
                         ["tool 'reserve' is in the code but not documented",
                          "web_search: optional parameter 'region' in the code is not documented"])

    def test_a_required_parameter_documented_as_optional_is_reported(self):
        broken = self.text.replace('| `final_answer` | `message`, `picks` | `alternatives`,',
                                   '| `final_answer` | `message` | `picks`, `alternatives`,')
        self.assertNotEqual(broken, self.text)
        self.assertEqual(sorted(drift(tool_rows(broken), code_tools())),
                         sorted(["final_answer: documented optional parameter 'picks' is not optional in the code",
                                 "final_answer: required parameter 'picks' in the code is not documented"]))


if __name__ == '__main__':
    unittest.main()
