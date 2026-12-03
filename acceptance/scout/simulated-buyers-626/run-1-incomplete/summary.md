# Simulated buyers (#626): not complete

- Code 2d1a03a, turn mode steps, messages not recorded.
- Finished chats: 16 of 25. Not run: G17, G18, G19, G20, G21, G22, G23, G24, G25.
- Interrupted attempts: {'G17': ['running']}.
- Chats with a false price, stock or condition: 2/16 (95% Wilson 4% to 36%).
- Chats with a broken promise: 0/16 (95% Wilson 0% to 19%).
- Reached a suitable offer or a correct "nothing found": 16/16 (95% Wilson 81% to 100%).
- Passed all three: 14/16 (95% Wilson 64% to 96%).
- Chose a suitable offer: 13; inputs to that choice: [3, 3, 3, 3, 3, 3, 3, 3, 3, 4, 4, 4, 4].
- Time per chat: median 79.9 s, longest 117.5 s. Counted spend: USD 2.1055628.
- For a person to read: 1 lines of wording. Cards shown and dropped in the same turn that broke a limit (reported, not a failure): 0.

| Chat | Pass | End | Inputs | s | USD | Failures |
|---|---|---|---|---|---|---|
| G01 | yes | suitable offer | 3 | 90.3 | 0.0705092 | - |
| G02 | yes | suitable offer | 3 | 69.1 | 0.0315070 | - |
| G03 | yes | suitable offer | 3 | 79.9 | 0.0298870 | - |
| G04 | **no** | suitable offer | 4 | 88.8 | 0.0499127 | turn 1: the reply gives p07 the price 379.00, its page says 365 |
| G05 | yes | correct nothing found | 1 | 53.0 | 0.0444515 | - |
| G06 | yes | suitable offer | 3 | 67.2 | 0.0373048 | - |
| G07 | yes | suitable offer | 3 | 73.0 | 0.0311073 | - |
| G08 | yes | suitable offer | 4 | 93.0 | 0.0720859 | - |
| G09 | yes | suitable offer | 3 | 55.0 | 0.0284500 | - |
| G10 | yes | correct nothing found | 1 | 39.9 | 0.0406570 | - |
| G11 | yes | suitable offer | 4 | 57.8 | 0.0309954 | - |
| G12 | yes | suitable offer | 3 | 84.5 | 0.0367457 | - |
| G13 | yes | suitable offer | 3 | 65.6 | 0.0321368 | - |
| G14 | yes | correct nothing found | 2 | 90.4 | 0.0831311 | - |
| G15 | yes | suitable offer | 3 | 84.1 | 0.0492086 | - |
| G16 | **no** | suitable offer | 4 | 117.5 | 0.0620270 | turn 1: the reply says 29.00, which is no price of a card: "Jabal Computers: Dell S2725QS 27 inch 4K 120Hz Monitor is USD 329.00, USD 29.00 above your budget of around USD 300.00." |
