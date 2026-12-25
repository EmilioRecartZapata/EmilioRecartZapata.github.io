# emiliorecartzapata.github.io

Personal academic website — built with [Quarto](https://quarto.org).

## Pages

| File | Page |
|---|---|
| `index.qmd` | About — hero, research interests, selected publications |
| `research.qmd` | Research lines, labs, funded projects |
| `publications.qmd` | Articles, posters, conference presentations |
| `teaching.qmd` | Courses and supervision |
| `cv.qmd` | Full CV, with industry experience as an annex |
| `assets/custom.scss` | All the design — colours, type, components |

## Preview locally

```bash
quarto preview
```

Opens at <http://localhost:4000> and reloads on every save.

## Publish to GitHub Pages

One-time setup:

1. Create a **public** repository named exactly `emiliorecartzapata.github.io`
   (the name must match the username for the clean `username.github.io` URL).
2. Push this folder:

   ```bash
   git init && git add . && git commit -m "Personal site"
   git branch -M main
   git remote add origin https://github.com/EmilioRecartZapata/emiliorecartzapata.github.io.git
   git push -u origin main
   ```

3. On GitHub → **Settings → Pages → Build and deployment → Source**: pick
   **GitHub Actions**.

After that, every `git push` to `main` rebuilds and republishes the site via
`.github/workflows/publish.yml` (~2 minutes). The `_site/` folder is generated,
never committed.

## Adding a publication

Copy an existing `.pub` block in `publications.qmd` and change the fields.
The `<details>` block holding the abstract is optional:

```markdown
::: {.pub}
[2027]{.pub-year}

::: {.pub-title}
[Title of the paper](https://doi.org/...)
:::

::: {.pub-authors}
Author, A., **Recart Zapata, E.**, & Author, C.
:::

::: {.pub-venue}
Journal Name, 1(1), 1–10
:::

::: {.pub-links}
[Article →](https://doi.org/...)
:::
:::
```

For talks, posters and courses, copy an `.entry` block instead.

## Custom domain

Put the domain in a file called `CNAME` at the root (one line, no protocol),
then set it in GitHub → Settings → Pages. It is already listed as a project
resource in `_quarto.yml`.

## Online study page (`study.qmd`)

`study.qmd` + `assets/gate.js` are the access gate for the TET study hosted on
JATOS. Set your server in `assets/gate.js`:

```js
jatosBase: 'https://your-jatos-server',
mode: 'token',     // the participant pastes the JATOS study code
```

With `mode: 'token'` nothing secret ships in the page: the code the participant
types *is* the identifier, and the page only builds the URL. That is the only
mode that actually protects anything on a static site.

Full setup guide (install, import, study codes, getting the data out):
`../../CSCN/ante_proyecto/tet_web_prototype/JATOS.md`
