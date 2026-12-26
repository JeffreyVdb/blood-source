# Blood Source

A self-hosted Git forge written in [Blood](https://github.com/anomalyco/blood), to replace Forgejo. Built with AI, all of it.

**There is no server yet.** This repository holds the design system and the landing page.

```sh
python3 -m http.server --directory ui
```

Then open <http://localhost:8000> for the landing page, or <http://localhost:8000/system.html> for every component.

| | |
|---|---|
| `ui/` | What ships: tokens, components, fonts, icons, mark, commit graph, pages. No build step. |
| `design/` | What makes it: scripts for the mark, artery and code colours, the colour check, original art |
| [PRODUCT.md](PRODUCT.md) | What it is and for whom |
| [DESIGN.md](DESIGN.md) | How it looks, and why |
| [docs/](docs/) | Plans for compatibility with Forgejo and for access by agents |

After changing a colour: `design/check-colors.py`. After changing the example code: `npm install --no-save shiki && node design/highlight.mjs`.

The fonts are under the SIL Open Font License (`ui/fonts/`). The Blood grammar in `design/syntax/` is MIT, by Anomaly.
