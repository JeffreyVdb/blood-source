# Web interface

SolidJS 2 and Vite. Tokens, styles, fonts and icons come from [`ui/`](../ui), the design system. The build is packed into the server.

```sh
npm ci
npm run dev      # on http://localhost:5173, with /api and /user/oauth2 from the server at BLOOD_SOURCE_URL
npm run check    # types, lint, format
npm test
npm run build    # writes dist/, and fails when the first page is over its budget
```

`BLOOD_SOURCE_URL` is `http://127.0.0.1:3000` unless you set it.

To put a build in the binary, run `scripts/pack-web` and build the server again. Without a build, `scripts/pack-web --empty` packs a page that says so. One of the two has to run before `blood build` or `blood test`.

## Where things are

| Path            | What                                                                            |
| --------------- | ------------------------------------------------------------------------------- |
| `src/app/`      | Routes, the frame around every page, the error page                             |
| `src/api/`      | One file for each part of the API, on `client.ts`                               |
| `src/design/`   | The way in to `ui/`, and icons                                                  |
| `src/features/` | One directory for each subject, with its pages, loaded when somebody opens them |
| `build/`        | Vite plugins: files with a fixed name, and the budget                           |

## Rules

- The server's content policy forbids inline scripts, inline styles and other hosts. Don't write `style` attributes in markup. Setting a CSS property from a script is fine.
- A page starts with `<Page title="...">`. It sets the heading and the title. After a navigation, focus goes to that heading.
- `getJson` asks once. If it fails, show that, and let people try again.
