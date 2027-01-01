# 2026 wards: review of the release copy and build

1 January 2027. A fresh reviewer who wrote none of the copy checked every quoted number, the terms, the built pages and the deploy steps.

**First verdict: NO-GO for that build, on one false sentence.** The data files had no fault, and no leak or licence breach was found.

| ID | Finding | State |
|---|---|---|
| B1 | The method page said 121 of 127 municipalities is one more than N8 needs. It is the lowest count that passes | Fixed, and in the progress log |
| S1 | "For planning services" and "not for allocating services" sat on one page with nothing to say which figures each covers | Reworded: the figures can help with planning, read beside official figures, and do not decide an allocation on their own. Ubayd confirms this line before publishing (W24) |
| S2 | The Downloads page said the release files hold every estimate on the site | Fixed |
| S3 | The download README named CC BY-NC without saying whom to credit | Fixed |
| S4 | The launch check passed a build that had lost its range warnings | Fixed: it compares those fields with the release, and looks for the new text on four pages |
| S5 | The deploy steps did not say to merge first, or to deploy only the reviewed folder | Fixed |
| Nits | Wards with no range, number style, one sentence on the model, terms for ward codes | Fixed |

## Second verdict

**GO** for the rebuilt folder, tree hash `1bf555f79ce73c6aa8517538ee610c1bb6765b2e993aa34096cc350246bda748`, with no blockers. The launch check refused every copy the reviewer damaged on purpose. Four small points were left, all fixed afterwards: the ward card still had the old use line, two of the page checks were weak, the 2026 section did not point to the "Not for" list, and one unclear word in the licence file.

Those fixes mean the folder to publish is a later build. Its hash is in `docs/progress-log.md` or in the hand-over to Ubayd, and only that folder may be deployed.

## Not checked by the reviewer

The pages in a browser (the builder opened them at 375 and 1280 px), a build without the flag (the test suite makes one), external links, and the current text of the Stats SA and MDB terms.
