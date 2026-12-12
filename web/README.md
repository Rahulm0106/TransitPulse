# TransitPulse web app

Next.js site that reads a static snapshot of the TransitPulse pipeline results from `public/data/`.

```bash
npm install
npm run dev      # http://localhost:3000
npm run build    # production build
```

Regenerate the data from the repo root with `python -m export.export_snapshot --out web/public/data`.

`public/maplibre/` holds the map library's worker files. They are copied from `node_modules/maplibre-gl/dist`
and must be served from this folder, otherwise the map background does not draw.
