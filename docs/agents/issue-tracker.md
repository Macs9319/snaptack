# Issue tracker: GitHub

Snaptack's issues and specs are GitHub issues on `Macs9319/snaptack`. Work with
them through `gh` from inside the clone. The repository is public, so keep
private details out of issues.

| Task | Command |
| --- | --- |
| Create | `gh issue create --title "..." --body-file -` (body on stdin) |
| Read | `gh issue view <n> --json number,title,body,labels,comments` |
| List | `gh issue list --state open --json number,title,labels`, plus `--label` to filter |
| Comment | `gh issue comment <n> --body "..."` |
| Label | `gh issue edit <n> --add-label "..."` or `--remove-label "..."` |
| Close | `gh issue close <n> --comment "..."` |

- **"Publish to the issue tracker"** means create a GitHub issue.
- **"Fetch the relevant ticket"** means read the issue with its comments.

## Database ids

Sub-issues and blockers are linked by database id, not by issue number:

    gh api repos/Macs9319/snaptack/issues/<n> --jq .id

## Sub-issues

`gh` gained sub-issue flags in 2.94. With older versions, use the API:

    gh api --method POST repos/Macs9319/snaptack/issues/<parent>/sub_issues -F sub_issue_id=<child-id>

If that is unavailable, start the child's body with `Part of #<parent>`.

## Pull requests

**PRs as a request surface: no.**

`/triage` reads this flag. Change it to `yes` to triage outside contributors'
pull requests with the same labels as issues, using the `gh pr` versions of the
commands above. Issues and pull requests share one number sequence, so check
which kind `#<n>` is before acting on it.

## Wayfinding operations

For `/wayfinder`, which plans with one map issue and a child issue per ticket.

- **Map**: an issue labelled `wayfinder:map` with the sections Notes,
  Decisions so far and Fog.
- **Child ticket**: a sub-issue of the map, labelled `wayfinder:research`,
  `wayfinder:prototype`, `wayfinder:grilling` or `wayfinder:task`. Without
  sub-issues, also list it as a task in the map's body.
- **Create a label** with `gh label create` the first time it is needed.
- **Blocking**: record it as a native dependency:

      gh api --method POST repos/Macs9319/snaptack/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-id>

  If that is unavailable, start the child's body with `Blocked by: #<n>`. A
  ticket is unblocked once every blocker is closed.
- **Next ticket**: the first open child, in map order, with no open blocker and
  no assignee.
- **Claim**: `gh issue edit <n> --add-assignee @me`, before any other change.
- **Resolve**: comment with the answer, close the ticket, then add a one-line
  summary with a link under the map's Decisions so far.
