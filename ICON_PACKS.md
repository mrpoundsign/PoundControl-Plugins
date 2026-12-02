# PoundControl Icon Pack Format (`.pciconpack`)

PoundControl supports open, redistributable icon packs packaged as `.pciconpack` (standard ZIP) archives. Packs can be installed from the curated online catalog (`iconpacks.json`), imported from local `.pciconpack` / `.zip` files, or built by the community.

---

## Archive Structure

A `.pciconpack` archive is a standard ZIP file with UTF-8 paths:

```text
<pack-id>.pciconpack
├── pack.json           # Required pack manifest and searchable icon index
├── LICENSE             # Required license text for the icons in this pack
├── NOTICE              # Optional trademark or legal notices
├── ATTRIBUTION.txt     # Optional contributor list (recommended for CC BY packs)
└── icons/              # SVG (preferred) or PNG icon files
    ├── mic-off.svg
    └── ...
```

### SVG Guidelines for Tile Rendering

- **Monochrome / tintable icons**: Use `currentColor` on `stroke` or `fill` (e.g., `stroke="currentColor"` with `fill="none"`, or `fill="currentColor"`). PoundControl's tile renderer substitutes `currentColor` with the user's chosen foreground tint color (defaulting to `#FFFFFF`).
- **Full-color icons**: Set `"tintable": false` at the pack or icon level so PoundControl preserves the SVG's original colors.
- **Avoid**: Embedded `<style>` CSS blocks, `<filter>`, external image references, or opaque full-canvas background rectangles. Keep SVGs clean with explicit `viewBox` attributes and standard vector primitives (`<path>`, `<circle>`, `<rect>`, `<line>`, `<polygon>`, `<polyline>`).

---

## `pack.json` Schema (`schemaVersion: 1`)

```json
{
  "schemaVersion": 1,
  "id": "lucide",
  "name": "Lucide Icons",
  "version": "1.86.0",
  "author": "Lucide Contributors",
  "license": "ISC",
  "homepage": "https://lucide.dev",
  "attribution": "Lucide Contributors (ISC License) — https://lucide.dev",
  "tintable": true,
  "icons": [
    {
      "id": "mic-off",
      "name": "Mic Off",
      "file": "icons/mic-off.svg",
      "category": "Multimedia",
      "tags": ["mic", "microphone", "mute", "audio", "off"],
      "author": "Lucide Contributors",
      "tintable": true,
      "defaultColor": "#FFFFFF"
    }
  ]
}
```

### Top-Level Fields

| Field | Required | Type | Description |
| :--- | :--- | :--- | :--- |
| `schemaVersion` | Yes | `integer` | Must be `1`. |
| `id` | Yes | `string` | Unique slug identifier (`[a-z0-9-]+`). |
| `name` | Yes | `string` | Human-readable pack display name. |
| `version` | Yes | `string` | Semantic or date-based version string. |
| `author` | Yes | `string` | Creator, maintainer, or contributor group. |
| `license` | Yes | `string` | SPDX identifier or clear license name (e.g., `CC0-1.0`, `MIT`, `ISC`, `Apache-2.0`, `CC-BY-3.0`, `CC-BY-4.0`). |
| `homepage` | No | `string` | HTTPS URL to the project homepage or repository. |
| `attribution` | Yes | `string` | Human-readable credit & license summary displayed in the Icon Picker. |
| `tintable` | No | `boolean` | Default tintability for icons in this pack (defaults to `true` when omitted). |
| `icons` | Yes | `array` | Ordered list of icon entries in the pack. |

### Icon Entry Fields (`icons[]`)

| Field | Required | Type | Description |
| :--- | :--- | :--- | :--- |
| `id` | Yes | `string` | Unique slug within the pack (`[a-z0-9-]+`). |
| `name` | Yes | `string` | Display label shown in search results and tooltips. |
| `file` | Yes | `string` | Relative path inside the archive (e.g., `icons/mic-off.svg`). |
| `category` | No | `string` | Primary category used for filtering (e.g., `"Media"`, `"Gaming"`, `"Brands"`). |
| `tags` | No | `string[]` | Lowercase search keywords/synonyms used by the Icon Picker search bar. |
| `author` | No | `string` | Per-icon author (used for multi-contributor CC BY packs like Game-Icons.net). |
| `tintable` | No | `boolean` | Overrides the pack-level `tintable` setting for this icon. |
| `defaultColor` | No | `string` | Optional suggested `#RRGGBB` hex tint (e.g., official brand color for Simple Icons). |

---

## Curated Catalog Schema (`iconpacks.json`)

The curated icon pack catalog at the root of `PoundControl-Plugins` follows:

```json
{
  "version": 1,
  "packs": [
    {
      "id": "lucide",
      "name": "Lucide Icons",
      "version": "1.86.0",
      "author": "Lucide Contributors",
      "license": "ISC",
      "attribution": "Lucide Contributors (ISC License) — https://lucide.dev",
      "category": "UI & General",
      "description": "Crisp, consistent stroke-based UI icons with rich audio, media, and control coverage.",
      "homepage": "https://lucide.dev",
      "icon": "https://raw.githubusercontent.com/lucide-icons/lucide/1.86.0/icons/sparkles.svg",
      "iconCount": 1500,
      "sizeBytes": 420000,
      "tintable": true,
      "featured": true,
      "download_url": "https://github.com/mrpoundsign/PoundControl-Plugins/releases/download/iconpacks-v1/lucide.pciconpack",
      "sha256": "<64-char-lowercase-sha256>"
    }
  ]
}
```

---

## License & Attribution Guidelines

PoundControl itself is licensed under **AGPL-3.0**, and official plugins may be **MIT** or **AGPL-3.0**. Curated packs must therefore be license-compatible and cleanly redistributable:

- **Preferred licenses:** `CC0-1.0` (Public Domain), `MIT`, `ISC`, `Apache-2.0`.
- **Attribution-only licenses:** `CC-BY-3.0`, `CC-BY-4.0` (supported when full author attribution and license notices are bundled and surfaced in the UI).
- **Avoid for curated packs:** Non-commercial (`CC-BY-NC`), No-Derivatives (`CC-BY-ND`), or ShareAlike (`CC-BY-SA`) licenses that conflict with permissive plugin reuse or tile customization.
- **Required bundle files:** Every `.pciconpack` must include the upstream `LICENSE` file in its root.
  - Packs with contributor-level attribution (such as **Game-Icons.net**) must include `ATTRIBUTION.txt` and per-icon `author` metadata.
  - Brand logo packs (such as **Simple Icons**) must include `NOTICE` / trademark disclaimers noting that logos remain trademarks of their respective owners.
