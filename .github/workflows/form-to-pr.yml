# Turns a submitted issue form (label "submission") into a pull request for a moderator to review.
# Editing the issue updates the same pull request.
name: Form to pull request
on:
  issues:
    types: [opened, edited]

permissions:
  contents: write
  pull-requests: write
  issues: write

concurrency:
  group: form-${{ github.event.issue.number }}

jobs:
  convert:
    if: contains(github.event.issue.labels.*.name, 'submission') && github.event.issue.state == 'open'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - name: Convert form to files
        id: convert
        # The issue text is read from the event file by the script, never pasted into a shell command.
        run: python scripts/form_to_file.py
      - name: Open or update the pull request
        id: pr
        if: steps.convert.outputs.ok == 'true'
        uses: peter-evans/create-pull-request@v7
        with:
          branch: submission/issue-${{ github.event.issue.number }}
          title: ${{ steps.convert.outputs.title }}
          body: ${{ steps.convert.outputs.body }}
          commit-message: ${{ steps.convert.outputs.title }}
          labels: submission
      - name: Comment with the pull request link
        if: steps.convert.outputs.ok == 'true' && steps.pr.outputs.pull-request-operation == 'created'
        env:
          GH_TOKEN: ${{ github.token }}
          PR_URL: ${{ steps.pr.outputs.pull-request-url }}
          ISSUE: ${{ github.event.issue.number }}
        run: gh issue comment "$ISSUE" --repo "$GITHUB_REPOSITORY" --body "Thanks! This is now pull request $PR_URL. A moderator will review it; editing this issue updates the pull request."
      - name: Explain what went wrong
        if: steps.convert.outputs.ok == 'false'
        env:
          GH_TOKEN: ${{ github.token }}
          ERR: ${{ steps.convert.outputs.error }}
          ISSUE: ${{ github.event.issue.number }}
        run: |
          printf 'This form could not be turned into a pull request:\n\n> %s\n\nPlease edit the issue to fix it (that re-runs the conversion), or a moderator will help.\n' "$ERR" > comment.md
          gh issue comment "$ISSUE" --repo "$GITHUB_REPOSITORY" --body-file comment.md
