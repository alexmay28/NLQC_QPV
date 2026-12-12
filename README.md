# QPV & NLQC results

A community website for results in quantum position verification (QPV) and non-local quantum
computation (NLQC). Each entry is a **result** or an **open question**. Attached to it are:

- **human writing**: the original papers and any expositions;
- **unedited AI outputs**, with the prompter, model and date;
- **checks** with a named person and date: correctness, Lean statement, Lean proof;
- **“working on this” notices**, so people can see who is doing what.

The site is generated from this repository and hosted free on GitHub Pages. Nothing else is needed:
no server, no database, no accounts beyond GitHub.

## How the pieces fit

| What | Where it lives | How it changes |
|---|---|---|
| Results and open questions | `results/R-001.md` … (metadata block + statement) | Pull request, usually made automatically from a form |
| Bibliography | `papers.yaml` | Pull request / "Add a paper" form |
| AI outputs | `ai-outputs/R-001/2026-12-01-name.md` | Pull request / "Attach an AI output" form |
| Topics | `tags.yaml` | Moderators |
| “Working on this” notices | GitHub issues labelled `working-on` | Anyone opens one with the form; never a file |
| Site settings | `site.yaml` | Moderators |
| Site builder | `site/` (Python + templates + CSS) | Rarely |
| Automation | `.github/workflows/` | Rarely |

Workflows:

- **deploy.yml** rebuilds and publishes the site on every merge, nightly, and whenever a notice changes.
- **form-to-pr.yml** turns a submitted form (issue labelled `submission`) into a pull request and
  comments with its link. Editing the issue updates the pull request.
- **validate.yml** checks every pull request: well-formed data, the site builds, and (as warnings) links.
- **stale-notices.yml** labels notices `inactive` after 90 days without activity. It never closes them;
  any comment renews a notice.

## Setting it up (about 15 minutes)

1. Create a new **public** repository on GitHub (an organisation account is best, so several
   moderators can have admin rights) and push the contents of this folder to its `main` branch.
2. In `site.yaml`, set `repo:` to `owner/name` and adjust the title and tagline. Commit.
3. **Settings → Pages**: set *Source* to **GitHub Actions**.
4. **Settings → Actions → General → Workflow permissions**: choose *Read and write permissions* and
   tick **Allow GitHub Actions to create and approve pull requests** (the form workflow needs this).
5. Create the labels the forms use (they must exist or GitHub drops them from new issues):
   `bash scripts/setup_labels.sh owner/name` (needs the `gh` command line tool), or create
   `working-on`, `inactive`, `submission`, `submission:result`, `submission:ai-output`,
   `submission:exposition`, `submission:paper`, `submission:status` by hand under *Issues → Labels*.
6. **Actions → Build and publish site → Run workflow** for the first build. The site appears at
   `https://owner.github.io/name/` (shown under Settings → Pages).
7. Optional: protect `main` (Settings → Branches) so changes go through reviewed pull requests, and
   add a custom domain under Settings → Pages.

## Previewing locally

```bash
pip install -r requirements.txt
python site/validate.py                 # check the data
python site/build.py --demo             # build into _site/ with example data and sample notices
python -m http.server -d _site 8000     # open http://localhost:8000
```

Leave out `--demo` to build only the real data (what the live site shows).

## For moderators

- A form pull request comes with a moderator checklist and any notes from the conversion (unknown
  topics, papers whose details could not be fetched). Check it is in scope, not already known in the
  literature (searching arXiv and asking around is the moderators' job, not the submitter's), described
  accurately, and that names and links are right. Moderators do not certify mathematics; the named “Checked” mark does.
- Two new results submitted at the same time can both get the next free ID. If the second pull
  request then conflicts, rename its file and `id:` to the next number before merging.
- Every result drafted during the import is marked `draft: true`. Remove that line once someone has
  read the page against the papers.
- Whether a peer-reviewed paper should count as “Checked for correctness” is a community decision.
  The prototype leaves those checks empty until someone records them.
- The `examples/` folder holds demo-only data (R-900 and sample notices). It is never on the live
  site; delete it once people know how the site works.

## Credits and licence

The bibliography was imported from the
[Awesome Position-Based Quantum Cryptography](https://github.com/rellaner/awesome-position-based-quantum-cryptography)
list (CC0 1.0) with `scripts/import_awesome_list.py`. KaTeX (MIT licence) is bundled in
`site/static/vendor/katex/`. Choose a licence for the site's own content (for example CC BY 4.0)
and add it as `LICENSE` before announcing the site.
