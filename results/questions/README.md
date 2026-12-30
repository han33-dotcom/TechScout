# The questions of tests 1 to 3

Real-sounding questions about phones, laptops, tablets, monitors and headphones, written for these tests.

| File | Questions | Used in |
| --- | --- | --- |
| [`eval-20.json`](eval-20.json) | 20 (E01 to E20) | [Test 1](../1-choosing-a-design/README.md), and again in test 2 for context |
| [`holdout-20.json`](holdout-20.json) | 20 new ones (H01 to H20) | [Test 2](../2-first-engine-test/README.md) |
| [`development.json`](development.json) | 8 (D01 to D08) | Building the engine, and the time limits in [test 3](../3-cost-and-speed/README.md) |
| [`probes.json`](probes.json) | 7 (P01 to P07) | Checking how budgets are read; never scored |

[`english.json`](english.json) has our English translations of the Arabic and Arabizi questions, written afterwards.

The files ending in `-expectations.json` say what a right answer needed. The engine never saw them. `holdout-20` was written
in two halves, `holdout-10` and `holdout-10b`.

The questions of [test 4](../4-against-chatgpt-and-claude/comparison-610.json) and
[test 5](../5-final-evaluation/answers/README.md) are in their own folders.

---

*The original working notes follow, as written at the time.*

> **Evidence index:** The request files of every set · status: **development** · [all evaluations](../README.md) · names: [glossary](../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

Requests: `development.json` (D01-D08), `eval-20.json` (E01-E20), `holdout-10.json` (H01-H10) and `holdout-10b.json`
(H11-H20), which `holdout-20.json` joins into holdout-20 and `probes.json` (P01-P07).
The expectations (pass rules) are kept separate in the `*-expectations.json` files. Runs read only the request
files; graders get the expectations after the scored runs. Which set is evidence of what: the [glossary](../../docs/glossary.md#request-sets).
