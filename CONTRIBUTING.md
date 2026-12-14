# Contributing

The easiest way to contribute is through the forms under **Issues → New issue**. Each form becomes a
pull request automatically, and a moderator merges it. You need a free GitHub account. If you don't
have one, email a moderator (listed on the site's About page) and they will submit for you.

| I want to… | Form |
|---|---|
| Tell people I'm working on a result | **I'm working on this** |
| Add a result or an open question | **Add a result or open question** |
| Attach an AI output (to an existing or a new result) | **Attach an AI output** |
| Link human writing that covers a result | **Add an exposition** |
| Add a paper to the bibliography | **Add a paper** |
| Record that I formalised a result in Lean | **Record a Lean formalisation** |

Every result page also has buttons that open these forms with the result's ID filled in.

Please read the [norms](NORMS.md) before posting a notice.

## Editing files directly

Small fixes (a typo, a better statement, a missing link) can be made with GitHub's web editor: open
the file and click the pencil icon. That creates a pull request for you.

### A result file (`results/R-001.md`)

```markdown
---
id: R-001
title: "One line stating the result"
kind: result            # or open-question
# For an open question that has been settled (leave out while it is open):
# outcome: disproven      # or proven
# outcome_note: "Counterexample in [@somepaper2027]; see also [R-012](R-012)."
tags: [f-route, nlqc]   # topics from tags.yaml: key, label or alias; capitals don't matter
papers: [bluhm2022]     # keys from papers.yaml: the papers that establish it (for an open question: that settle it)
related: [asadi2024]    # optional: key follow-ups, partial progress, papers that raise the question
added: 2026-12-11
lean:                   # optional: Lean formalisations
  complete: false       # true once the result as stated on this page is formalised and proved
  items:
    - covers: "One or two lines on what this Lean result covers."
      url: "link to the Lean declaration"
      names: "theorem_name"   # optional
      proved: true            # false for a statement without proof
      by: "Name"
      date: 2026-12-11
expositions:
  - {title: "Lecture notes", authors: "A. Person", url: "https://…", date: 2026-12-01}
---
The statement in Markdown. Maths like $\Omega(n)$ works. Papers that make progress without settling
the result or question go under `related`, not `papers`. Cite papers as [@bluhm2022] and link
other results as [R-002](R-002).
```

### An AI output (`ai-outputs/R-001/2026-12-01-your-name.md`)

See `ai-outputs/_TEMPLATE.md`. Give either its Hexagon ID
(`hexagon: 2612.00223v1`) to link a write-up posted on [Hexagon](https://hexagonmath.org), the way papers link to arXiv,
or a `transcript_url` linking to the shared conversation. The output itself is not copied into the site.
Corrections belong in an exposition.

### A paper (`papers.yaml`)

Keys are first-author surname plus year (`bluhm2022`, then `bluhm2022b`…). Don't rename a key once
results use it.

Before opening a pull request, you can run `python site/validate.py` to catch mistakes. The same
check runs automatically on every pull request.
