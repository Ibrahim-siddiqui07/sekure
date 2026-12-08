# Port the master into the project's stack

Do this only after `sekure ui check` passes, or after the user accepts what is still open. The master stays the source of truth: the port is measured against the master, not against the reference.

## 1. Tokens and fonts
`sekure ui port <project> --run <run>`
- It reads `package.json`, the framework config and the CSS entry, then prints the stack. It understands Next.js or Vite, with Tailwind v4, Tailwind v3 or plain CSS.
- Exit 2 means the stack is unknown. Stop and tell the user; do not guess.
- It writes into `<app dir or src>/sekure/`:
  - `theme.css`. This has the master's tokens as `:root` variables, so `var(--color-1)` works unchanged. On Tailwind v4 it also has an `@theme inline` block whose utility names cannot collide: `bg-c1`, `text-t2`, `p-s3`, `rounded-r1`, `leading-l1`, `font-f1`, `shadow-sh1`.
  - `tailwind.theme.cjs` (Tailwind v3). Spread it into `theme.extend`.
  - `fonts/`: the free font files fetched by `sekure ui tokens`, with their licence next to them.
  - `fonts.ts` (Next). This is `next/font/local` with a CSS variable per font. Put `sekureFonts` in the `className` of `<html>` in the root layout. `--font-N` is defined on `:root`, so it can only read the variable there.
- If a file there already exists with other content (edited by hand, or from another run), port lists it, writes nothing and exits 2. Ask the user before rerunning with `--force`.
- Without fetched fonts, `--font-N` falls back to the family name and generic family. Run `sekure ui tokens <run>` first if you want the files.

## 2. Wire the theme
- Import `sekure/theme.css` from the CSS entry, after `@import "tailwindcss"`.
- The preview route must not inherit page styles the master does not have, such as a dark-mode body, another font on `body`, `antialiased` font smoothing, or a max-width wrapper. Give its background the master's page colour.

## 3. Write the components
- Reuse the project's components first: look in `components/` and `ui/`, and follow their props and naming. Write new ones where the project keeps them.
- Every region keeps its `data-ref`. Components accept it as a prop and put it on their outer element. The section root is `data-ref="root"`.
- Use tokens only: the utilities above, or `var(--…)` in a CSS module. Copy the master's structure and placeholder copy. Clean-room rules still apply: nothing from the reference.
- Add a preview route (default `/sekure-preview`) that renders only the section. Tell the user to delete it, or keep it dev-only, before shipping.

## 4. Check
`sekure ui port-check <project> --run <run> --master <master dir>/master.html --run-project [--route /sekure-preview]`
- **Ask the user before the first `--run-project` in a project.** The build and server run the project's own code: its framework config, plugins and every dependency in `node_modules`. Without the flag, port-check stops (exit 2) and says what would run.
- Environment variables whose names look like secrets (token, secret, key, password, credential, auth, private, session, cookie) are withheld from the build and server; the report gives their count. Use `--keep-env` only when the build needs one and the user agrees.
- It builds the project and serves it on 127.0.0.1 with the project's own CLI (`next build` + `next start`, or `vite build` + `vite preview`). The server's whole process group is stopped when the check ends, on errors, and on SIGTERM.
- A production build can take minutes (the build limit is 600 s). Run port-check in the background or with a long command timeout, so a harness timeout does not cut the round short.
- It renders the master and the port at each width, then checks:
  - **pixels**: at most 1% of the root's pixels may differ from the master, at each width. A size mismatch is a finding.
  - **regions**: the % of red diff pixels inside each `data-ref` box shows where the difference is.
  - **boxes**: every `data-ref` within 1 px on x, y, width and height.
  - **precision**: thickness and region style, with the master as the reference. A port font that did not load (`no web font matched in the port`) fails.
  - **text elements**: each text element pairs one to one with the master's, in reading order within its region. Each must match on size, weight, italic, measured thickness, letter-spacing and colour, within 1 px of position. A single label one weight too heavy fails here, even when its pixels are under 1%.
  - **gates**: checked on the rendered port, so it cannot drop accessibility the master had: a `<main>` landmark, alt text, form labels, a `:focus-visible` style when anything is focusable, a visible change in computed style when each element is focused, `prefers-reduced-motion` when a rule used on the page animates, overflow and contrast. Token discipline and HTML parse read files, so they ran on the master.
- Exit 1 if any check fails, or exit 2 if the build or server fails (read `server.log` in the round folder).

## 5. Fix
- View `port-diff-<width>.png` for each failing width. Red means the pixel differs from the master. Start with the region with the most red.
- Common causes:
  - Tailwind preflight: margins on `h1`/`p`, `img` as block, button font inheritance, border-style;
  - a different default `line-height`;
  - the font not loading;
  - a missing `letter-spacing`;
  - a wrapper that adds padding.
- Fix one cause per round. Stop when port-check passes at every width, or after round 5.

## 6. Report
- For each round: the diff % per width, the failing regions, and what you changed.
- The final `port-diff-1440.png` and `port-diff-390.png` paths.
- The files written into the project.
- The preview route to remove.
