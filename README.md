# PoundControl-Plugins

The official curated plugin and icon pack catalog for [PoundControl](https://github.com/mrpoundsign/PoundControl).

- **Signed Plugin Catalog URL (Latest Release)**: `https://github.com/mrpoundsign/PoundControl-Plugins/releases/latest/download/catalog.json`
- **Signed Icon Pack Catalog URL (Latest Release)**: `https://github.com/mrpoundsign/PoundControl-Plugins/releases/latest/download/iconpacks.json`
- **Source Catalog Files (`main`)**: `catalog.json` and `iconpacks.json`

## Signed Catalog Approval Workflow

Changes to `catalog.json` and `iconpacks.json` on `main` are validated by CI (`Validate Catalog`), but do **not** take effect for PoundControl clients until explicitly approved and signed:

1. Trigger the **Publish signed catalog** (`publish.yml`) workflow on `main`.
2. Approve the `catalog-signing` GitHub Environment deployment (requires reviewer `mrpoundsign`).
3. GitHub Actions signs `catalog.json` and `iconpacks.json` using the environment's `CATALOG_SIGNING_KEY` Ed25519 key (verified against [`public.key`](public.key)) and publishes them as `{"payload":"<base64>","signature":"<base64>"}` on the `Latest` GitHub Release.

## Plugin Catalog Format (`catalog.json`)

The catalog root is a JSON object with `version` (`1`) and a `plugins` array.

### Entry Fields

| Field | Required | Description |
| :--- | :--- | :--- |
| `id` | Yes | Unique reverse-DNS plugin UUID matching the plugin manifest. |
| `name` | Yes | Display name in PoundControl Studio. |
| `kind` | Yes | `"wasm"` (sandboxed WebAssembly `.wasm` plugin) or `"sdplugin"` (Elgato/OpenAction `.sdPlugin` bundle). |
| `author` | No | Plugin author or organization name. |
| `category` | No | Catalog category (e.g. `"Streaming"`, `"Audio"`, `"Utilities"`). |
| `description` | No | Short summary shown in the Curated Plugins browser. |
| `repository` | Yes* | GitHub repository URL (`https://github.com/<owner>/<repo>`) hosting releases. |
| `assetName` | Yes for `wasm` | Exact release asset filename to download (e.g. `poundcontrol-twitch.wasm`). |
| `download_url` | Optional | Direct HTTPS download URL if not resolving via GitHub Releases. |
| `sha256` | Optional | Expected SHA-256 hex digest when using a direct `download_url`. |
| `icon` | No | HTTPS URL to a `.svg`, `.png`, or `.jpg` icon. |
| `allowedHosts` | Recommended for `wasm` | List of HTTP hosts declared in the Wasm plugin sandbox manifest, displayed to users before installation. |
| `featured` | No | When `true`, sorts the entry to the top of the curated catalog. |
| `minAppVersion` | No | Minimum recommended PoundControl version. |

## Plugin Release & Checksum Expectations

For GitHub Release-hosted plugins, PoundControl downloads release assets using `appinstaller/pkg/updater` and **requires** SHA-256 verification against a `checksums.txt` or `SHA256SUMS.txt` file attached to the release:

```text
<64-hex-sha256>  poundcontrol-twitch.wasm
```

Releases for `.sdPlugin` bundles may attach `.streamDeckPlugin` or `.zip` assets (with optional GitHub asset digest or `checksums.txt`).

---

## Curated Icon Packs (`iconpacks.json`)

PoundControl also ships a curated catalog of license-compatible SVG icon packs (`.pciconpack` archives) with search tags, categories, and bundled license/attribution files. See [ICON_PACKS.md](ICON_PACKS.md) for the full `.pciconpack` and `iconpacks.json` specification.

### Rebuilding Curated Icon Packs

Curated `.pciconpack` archives are built reproducibly from pinned upstream releases using Python 3 (stdlib only):

```bash
python scripts/build_iconpacks.py --out-dir dist --cache-dir .cache --release-tag iconpacks-v1 --write-catalog iconpacks.json
```

This downloads/caches the pinned upstream icon repositories/tarballs, generates deterministic `.pciconpack` archives in `dist/`, writes `dist/checksums.txt`, and updates `iconpacks.json` with exact `iconCount`, `sizeBytes`, and `sha256` digests.
