# Design tokens

Copied by hand from the SA Data Hub repo (`ubayd-hattas/SA_DataHub`), read-only.

- Source files: `tailwind.config.ts` (colours, type scale) and `src/app/globals.css` (the
  `:root` editorial variables, light theme only).
- Source commit: `b9e12b88835a707577d96e52daf76eb056c37f91`, the last commit that changed
  either file. The repo head when copied was `abce5ce20bb8c2519d273f5149375738daaeffa2`.
- Copied: `paper`, `subtle`, `ink`, `muted`, `rule`, `accent`, `good`, `bad`, the `brand` and
  `gold` scales, the named type scale (`caption` to `figure`), and the focus-ring rule.
- Changed: font families are system stacks. SA Data Hub loads Inter, Source Serif 4 and DM
  Mono from Google at build time, and this site makes no outside request. The dark theme and
  the animations were left out because the pilot site has no theme switch and no motion.

To update, copy the same blocks again and replace the hashes above.
