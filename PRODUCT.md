# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack
Server written in [Blood](https://github.com/anomalyco/blood) . Web interface: SolidJS and Vite, built to static files that are embedded in the binary (decided on 2026-12-27). The landing page and design system in `ui/` stay static HTML, CSS and JavaScript without a build step.

## Users
One person or a small team who run their own server and want their Git repositories on it, in place of something like Forgejo. They install it, administer it and use it themselves.

Their coding agents are users too: they search, read, push, open pull requests and look into failed runs, by API, command line and MCP.

## Product Purpose
Blood Source is a self-hosted Git forge in the manner of Gitea and Forgejo: repositories, issues, pull requests and CI on your own machine. Success for its landing page: a self-hoster understands what it is and goes on to install it.

## Positioning
A full replacement for Forgejo, for people who build with AI: "Forgejo for the new world. AI accelerated."

The occasion: in July 2026 the members of Codeberg voted 358 to 144 to bar projects that consist mostly of AI-generated code. Blood Source takes the other side: such work is welcome. In copy, keep to the facts: this is a rule of Codeberg, the hosting service, about what it hosts. It is not a rule of Forgejo, the software, which anyone can run for any project.

"AI accelerated" means two things. Agents are full users who find the forge very easy to work with, above all to search all repositories the way Zoekt does; see [docs/AGENT-ACCESS.md](docs/AGENT-ACCESS.md). And the project itself is built with AI, "100%", and says so. AI features inside the forge, such as a model that reviews pull requests, are not planned.

It is written in Blood, the systems language by Anomalyco that compiles to one native binary. What may be said about size, memory and speed is in [docs/BENCHMARK.md](docs/BENCHMARK.md), and nothing beyond it.

**The main difference from Forgejo and Gitea is that agents are users in their own right**: accounts that belong to a person, tokens limited to certain rights, repositories and days. It leads the README. Speed and low use of resources come second.

## Capabilities and Constraints
- The design system, the landing page and the server exist. It has accounts, agents, organisations and repositories, serves Git over HTTP and SSH, shows source, history and diffs in the browser, and makes and restores backups. It installs as a container built from source; the script and the release workflow are ready, but nothing is released. Issues, merge requests and CI do not exist yet. [docs/PLAN.md](docs/PLAN.md) says what comes next.
- Blood code is highlighted from the first release: in files, diffs, blame and search results. Use the grammar that the language maintains itself (MIT; TextMate and tree-sitter, in `editors/` of anomalyco/blood), so that new syntax arrives with it. On 2026-12-26 GitHub did not colour `.blood` files; its support was an open pull request, github-linguist/linguist#8427. Check that before repeating it.
- Issues, pull requests and CI are part of the product. So are wikis and mirrors. Federation and packages are undecided, and the order of building is in [docs/PLAN.md](docs/PLAN.md).
- CI resembles GitHub Actions and is functionally compatible with Forgejo Actions, with a runner of its own. Existing workflow files run unchanged.
- The API is compatible with the Gitea and Forgejo command lines, so that T3 Code works with it without an integration of its own. [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) says what that takes.
- Terminology is that of Git and Gitea: repository, branch, commit, merge, tag, diff, clone, issue, workflow, run, job, runner. One exception, decided on 2026-12-27: a pull request is called a **merge request**. The compatible API, `fj`, `gt` and web addresses keep `pulls`.
- Blood is early pre-alpha, with no backward compatibility before 1.0, and its cryptography and TLS are unaudited. Its own README says not to use them in production. Copy must not promise more.

## Brand Commitments
- Name: "Blood Source" in titles and wherever it is read as a name; `blood-source` for the binary, the repository and commands.
- Obviously red, and artistic with everything that has to do with blood: red cells, white cells, flowing blood.
- The look: "Donor poster". The icon: a round red cell with a branching vein. Both decided on 2026-12-26.

## Evidence on Hand
- Pictures of the real program with example repositories, in `docs/screenshots/`. `design/readme/pictures.py` makes them again.
- A benchmark against Forgejo and Gitea, with raw data: [docs/BENCHMARK.md](docs/BENCHMARK.md).
- No users and no testimonials. Do not invent them. Demonstration repositories in artwork are labelled as examples.

## Product Principles
1. Git first: whoever knows Git finds what they expect, under the name they expect.
2. Small enough for one person to run.
3. Say only what has been built and measured.
4. Moving over from Forgejo costs nothing: same workflows, same commands, same addresses.
5. Work made with AI is welcome here, and is judged like any other work.

## Accessibility & Inclusion
Reading is easy on the eyes. Colours are chosen to work with protanopia, deuteranopia and tritanopia, and never carry meaning alone. Proposed beyond that: WCAG 2.2 AA, full keyboard use, `prefers-reduced-motion`.
