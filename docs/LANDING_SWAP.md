# Hush Landing Page v2 Swap Procedure

> [!NOTE]
> **Status — Swap Completed:** The v2 landing page has already been promoted to root `index.html` (`/src/v2/main.tsx`), with the original v1 landing page preserved at `v1.html` (`/src/main.tsx`) and the Control Panel added at `app.html` (`/src/app/main.tsx`). The steps below document the current multi-entry layout and rollback procedure.

---

## 1. Current Multi-Entry Layout (`vite.config.ts`)
- `index.html` -> v2 landing page (`src/v2/main.tsx`)
- `v1.html` -> preserved v1 landing showcase (`src/main.tsx`)
- `app.html` -> Control Panel UI (`src/app/main.tsx`; connects to local `agent/server` on `127.0.0.1:8765` or falls back to simulated `src/app/mock.ts` when statically hosted / `?demo=1`)

```typescript
export default defineConfig({
  base: './',
  build: {
    rollupOptions: {
      input: {
        main: path.resolve(import.meta.dirname, 'index.html'),
        v1: path.resolve(import.meta.dirname, 'v1.html'),
        app: path.resolve(import.meta.dirname, 'app.html'),
      },
    },
  },
  server: {
    proxy: { '/api': 'http://127.0.0.1:8765' },
  },
  // ...
});
```

---

## 2. Build & Pages Path Verification
1. Run local build and typecheck (pass `SITE_URL=http://localhost:4173` when previewing generated `/docs/` pages locally under `vite preview`; default `npm run build` omits `SITE_URL` and emits `<base href="/hush-agent/...">`):
   ```bash
   npm run build
   npx tsc --noEmit
   ```
2. Verify production build output in `dist/`:
   - `dist/index.html` (v2 landing page)
   - `dist/v1.html` (original v1 landing page)
   - `dist/app.html` (Control Panel UI)
   - `dist/assets/*`
3. Run local preview to test anchor links, replays, and video assets:
   ```bash
   npm run preview
   ```
   Open:
   - `http://localhost:4173/` -> renders v2
   - `http://localhost:4173/v1.html` -> renders v1
   - `http://localhost:4173/app.html` -> renders Control Panel (in simulated mode unless local server `/api` is proxied)

---

## 3. Rollback Strategy (Restore v1 as `index.html`)
If you ever need to restore v1 as the root `index.html` while keeping v2 available:
1. Archive current `index.html` to `v2.html` and move `v1.html` to `index.html` (updating canonical/Open Graph URLs and `vite.config.ts` `rollupOptions.input` accordingly).
2. Run `npm run build` and `npx tsc --noEmit` to verify `dist/index.html` and `dist/v2.html` build cleanly.
3. Or revert the swap commit cleanly with `git revert <commit> --no-edit` and rebuild (`npm run build`).
