# Cómo publicar este sitio

Tu usuario de GitHub es **`EmilioRecartZapata`**.
El repo local ya está iniciado y con el primer commit hecho. Faltan los pasos
que necesitan tu cuenta.

---

## El detalle que decide la URL: el nombre del repo

GitHub trata distinto dos tipos de repositorio:

| Nombre del repo | URL que te da | Tipo |
|---|---|---|
| **`EmilioRecartZapata.github.io`** | `https://emiliorecartzapata.github.io` | **sitio de usuario** ← este quieres |
| cualquier otro nombre | `https://emiliorecartzapata.github.io/<nombre>/` | sitio de proyecto |

Tu sitio viejo quedó como sitio de *proyecto*: el repo se llamaba
`emiliorecart.github.io`, así que vivía en la URL anidada
`emiliorecartzapata.github.io/emiliorecart.github.io`. Fea y fácil de romper.

**El repo nuevo tiene que llamarse exactamente `EmilioRecartZapata.github.io`.**
Solo puedes tener uno así por cuenta, y te da la URL limpia.

> El `site-url` de `_quarto.yml` ya apunta ahí. Si usas otro nombre, hay que
> cambiarlo o los enlaces absolutos y el sitemap saldrán mal.

---

## 1. Autenticarte

```bash
gh auth login
```

Elige **GitHub.com** → **HTTPS** → **Login with a web browser**. Te da un código
de 8 caracteres, lo pegas en el navegador y listo. Se hace una sola vez.

¿No tienes `gh`? `sudo apt install gh` (o <https://cli.github.com>).

## 2. Crear el repo y subir

Desde la carpeta del sitio, un solo comando hace las tres cosas —crear, enlazar
y empujar:

```bash
gh repo create EmilioRecartZapata.github.io --public --source=. --remote=origin --push
```

Tiene que ser **`--public`**: GitHub Pages gratuito no publica repos privados.

## 3. Encender Pages en modo Actions

Este es **el paso que se olvida** y por el que la gente cree que no funciona.

GitHub → tu repo → **Settings** → **Pages** → en **Source** elige
**GitHub Actions** (no "Deploy from a branch").

Tu `.github/workflows/publish.yml` ya hace el resto: instala Quarto 1.11.9,
renderiza y publica `_site/`.

## 4. Mirar cómo se construye

Pestaña **Actions** del repo. El primer build tarda 2–3 minutos.
Cuando el check esté verde, abre:

**<https://emiliorecartzapata.github.io>**

---

## De aquí en adelante

Cada vez que cambies algo:

```bash
quarto render          # opcional, para verlo local antes
git add -A && git commit -m "lo que cambiaste" && git push
```

El push dispara el workflow y el sitio se actualiza solo en un par de minutos.
Para verlo en tu computador mientras escribes: `quarto preview`.

---

## Cuando tengas el servidor JATOS

En `assets/gate.js`, línea 25, cambia:

```js
jatosBase: 'https://TU-SERVIDOR-JATOS',   →   jatosBase: 'https://jatos.mindprobe.eu',
```

y haces push. Hasta entonces la página Participate muestra *"This study is not
open yet"* en vez de romperse: es a propósito.

---

## Si algo falla

| Síntoma | Causa casi siempre |
|---|---|
| 404 en la URL | Falta el paso 3, o el repo no se llama exactamente `EmilioRecartZapata.github.io` |
| El sitio sale sin estilos | Pages quedó en "Deploy from a branch" en vez de "GitHub Actions" |
| El workflow falla en `quarto render` | Mira el log en Actions; suele ser un `.qmd` con YAML mal cerrado |
| Subiste y no pasa nada | El workflow solo corre en la rama `main`. Verifica con `git branch` |
| `Permission denied` al empujar | `gh auth login` otra vez, o `gh auth status` para ver qué pasa |

## Dominio propio (opcional, más adelante)

Si algún día compras `emiliorecart.cl`: creas un archivo `CNAME` en la raíz con
el dominio dentro (una línea, sin `https://`), lo pones en Settings → Pages →
Custom domain, y apuntas el DNS a GitHub.
