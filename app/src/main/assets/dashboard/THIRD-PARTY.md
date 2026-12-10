# Dashboard assets

- D3 7.9.0: https://github.com/d3/d3/releases/tag/v7.9.0
  - Distribution: https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js
  - ISC license retained in `d3-LICENSE.txt` and the distribution header.
- Province geometry: Alibaba Cloud DataV GeoAtlas
  - https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json
  - Retrieved 2026-12-10. Original coordinates retained in `china.json`.
  - D3 spherical ring orientation is normalized at render time, without changing the source file.
- Editorial statistics: supplied BioRadar Excel workbooks, named and SHA-256 hashed in `data.json`.

All assets are packaged locally. The dashboard makes no third-party network requests at runtime.
