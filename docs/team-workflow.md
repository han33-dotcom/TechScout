# Team workflow

Find work on the [project board](https://github.com/users/han33-dotcom/projects/3). Each issue has one active writer: assign yourself when you start and record any blocker on the issue. Keep lasting decisions in the repository or on the issue.

Issue titles read `Area: end state`, for example `Scout: each product read once per run`. Area is one of Epic, Evaluation, Grading, Scout, Catalogue, Shops, Product or Engineering. Titles carry no codes: the board shows the owner (Assignees), the parent (Parent issue), the blockers ("blocked by" links) and what the issue is waiting on (the Waiting on field).

Work on a focused branch and open a PR into `main`, or into the declared base for stacked work. Each person reviews, approves and merges their own PRs once the `test` and `build` checks pass. Teammate review is welcome but optional. A PR into someone else's branch is merged by that branch's owner. After merging, record the result and evidence on the issue and close it.

Retired implementations are not developed further. To compare against or inspect them, use the `baseline/pre-scout` and `archive/<branch>` tags.
