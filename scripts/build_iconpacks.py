#!/usr/bin/env python3
"""Reproducible builder for PoundControl curated .pciconpack archives and iconpacks.json."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import unicodedata
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

USER_AGENT = "PoundControl-IconPack-Builder/1.0"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

# Pinned upstream sources
LUCIDE_VERSION = "1.86.0"
LUCIDE_TARBALL = f"https://github.com/lucide-icons/lucide/archive/refs/tags/{LUCIDE_VERSION}.tar.gz"

TABLER_VERSION = "3.55.0"
TABLER_TARBALL = f"https://registry.npmjs.org/@tabler/icons/-/icons-{TABLER_VERSION}.tgz"

PHOSPHOR_VERSION = "2.0.8"
PHOSPHOR_TARBALL = f"https://github.com/phosphor-icons/core/archive/refs/tags/v{PHOSPHOR_VERSION}.tar.gz"

SIMPLE_ICONS_VERSION = "16.39.0"
SIMPLE_ICONS_TARBALL = f"https://github.com/simple-icons/simple-icons/archive/refs/tags/{SIMPLE_ICONS_VERSION}.tar.gz"

MATERIAL_VERSION = "0.49.0"
MATERIAL_TARBALL = f"https://registry.npmjs.org/@material-symbols/svg-400/-/svg-400-{MATERIAL_VERSION}.tgz"
MATERIAL_METADATA_URL = "https://fonts.google.com/metadata/icons?key=material_symbols&incomplete=true"

BOOTSTRAP_VERSION = "1.13.2"
BOOTSTRAP_TARBALL = f"https://github.com/twbs/icons/archive/refs/tags/v{BOOTSTRAP_VERSION}.tar.gz"

GAME_ICONS_SHA = "82d948812bfe3f269ef8f731dcdb07b08160edc4"
GAME_ICONS_VERSION = "2026.01"
GAME_ICONS_TARBALL = f"https://github.com/game-icons/icons/archive/{GAME_ICONS_SHA}.tar.gz"

FLUENT_EMOJI_SHA = "1ffb34c752ecf5d402f04cfb4b392c77f57c54bc"
FLUENT_EMOJI_VERSION = "2026.01"
FLUENT_EMOJI_REPO = "https://github.com/microsoft/fluentui-emoji.git"


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def download_cached(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    log(f"Downloading {url} -> {dest}")
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out)
    tmp.replace(dest)
    return dest


def read_tar_members(tar_path: Path) -> dict[str, bytes]:
    """Read regular files from a .tar.gz/.tgz archive keyed by path with top-level dir stripped."""
    files: dict[str, bytes] = {}
    with tarfile.open(tar_path, "r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts
            if len(parts) < 2:
                continue
            rel = "/".join(parts[1:])
            f = tf.extractfile(member)
            if f is not None:
                files[rel] = f.read()
    return files


def slugify(raw: str) -> str:
    s = raw.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s or "icon"


def unique_slug(base: str, seen: set[str], fallback_suffix: str = "") -> str:
    cand = slugify(base)
    if cand not in seen:
        seen.add(cand)
        return cand
    if fallback_suffix:
        alt = slugify(f"{cand}-{fallback_suffix}")
        if alt not in seen:
            seen.add(alt)
            return alt
    idx = 2
    while f"{cand}-{idx}" in seen:
        idx += 1
    out = f"{cand}-{idx}"
    seen.add(out)
    return out


def title_from_slug(slug: str) -> str:
    words = [w for w in re.split(r"[-_\s]+", slug.strip()) if w]
    if not words:
        return slug
    return " ".join(w.capitalize() if not w.isupper() else w for w in words)


def normalize_tags(raw_tags: list[str], icon_id: str, extra_words: list[str] | None = None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()

    def add_one(val: str) -> None:
        cleaned = re.sub(r"\s+", " ", val.strip().lower())
        if not cleaned or cleaned in ("*new*", "/", "-", "_"):
            return
        if cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)

    for t in raw_tags:
        if isinstance(t, str):
            add_one(t)
    if extra_words:
        for t in extra_words:
            if isinstance(t, str):
                add_one(t)
    for part in re.split(r"[-_\s]+", icon_id.lower()):
        add_one(part)
    return out


def inject_svg_fill_current_color(svg_text: str) -> str:
    m = re.search(r"<svg\b[^>]*>", svg_text, flags=re.IGNORECASE | re.DOTALL)
    if not m:
        return svg_text
    tag = m.group(0)
    if re.search(r"\bfill\s*=", tag, flags=re.IGNORECASE):
        return svg_text
    if tag.endswith("/>"):
        new_tag = tag[:-2] + ' fill="currentColor"/>'
    else:
        new_tag = tag[:-1] + ' fill="currentColor">'
    return svg_text[: m.start()] + new_tag + svg_text[m.end() :]


def write_deterministic_zip(out_path: Path, entries: dict[str, bytes]) -> tuple[int, str]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name in sorted(entries.keys()):
            zi = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, entries[name])
    tmp.replace(out_path)
    data = out_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    return len(data), digest


def build_pack_archive(
    out_dir: Path,
    pack_id: str,
    manifest: dict[str, Any],
    extra_files: dict[str, bytes],
) -> dict[str, Any]:
    zip_entries: dict[str, bytes] = dict(extra_files)
    if "LICENSE" not in zip_entries:
        raise ValueError(f"pack {pack_id} is missing required LICENSE file")
    pack_json_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    zip_entries["pack.json"] = pack_json_bytes

    out_path = out_dir / f"{pack_id}.pciconpack"
    size_bytes, sha256 = write_deterministic_zip(out_path, zip_entries)
    log(f"Built {out_path.name}: {len(manifest['icons'])} icons, {size_bytes:,} bytes, sha256={sha256[:12]}...")
    return {
        "filename": out_path.name,
        "sizeBytes": size_bytes,
        "sha256": sha256,
        "iconCount": len(manifest["icons"]),
    }


def build_lucide(cache_dir: Path, out_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    tar_path = download_cached(LUCIDE_TARBALL, cache_dir / f"lucide-{LUCIDE_VERSION}.tar.gz")
    files = read_tar_members(tar_path)

    license_bytes = files.get("LICENSE")
    if not license_bytes:
        raise RuntimeError("Lucide LICENSE missing")

    groups_meta: dict[str, list[str]] = {}
    icons_meta: dict[str, dict[str, Any]] = {}
    svg_files: dict[str, bytes] = {}

    for path, raw in files.items():
        if path.startswith("groups/") and path.endswith(".json"):
            gname = Path(path).stem
            try:
                gdata = json.loads(raw.decode("utf-8"))
                groups_meta[gname] = [str(t) for t in gdata.get("tags", []) if isinstance(t, str)]
            except Exception:
                pass
        elif path.startswith("icons/") and "/" not in path[len("icons/") :]:
            if path.endswith(".json"):
                iname = Path(path).stem
                try:
                    icons_meta[iname] = json.loads(raw.decode("utf-8"))
                except Exception:
                    pass
            elif path.endswith(".svg"):
                iname = Path(path).stem
                svg_files[iname] = raw

    def resolve_lucide_tags(name: str, visiting: set[str]) -> list[str]:
        if name in visiting:
            return []
        visiting.add(name)
        meta = icons_meta.get(name, {})
        out: list[str] = []
        for t in meta.get("tags", []):
            if not isinstance(t, str):
                continue
            if t.startswith("$extends:"):
                parent = t.split(":", 1)[1].strip()
                out.extend(resolve_lucide_tags(parent, visiting))
            elif t.startswith("$group:"):
                grp = t.split(":", 1)[1].strip()
                out.extend(groups_meta.get(grp, []))
            else:
                out.append(t)
        visiting.remove(name)
        return out

    def resolve_lucide_categories(name: str, visiting: set[str]) -> list[str]:
        if name in visiting:
            return []
        visiting.add(name)
        meta = icons_meta.get(name, {})
        out: list[str] = []
        for c in meta.get("categories", []):
            if not isinstance(c, str):
                continue
            if c.startswith("$extends:"):
                parent = c.split(":", 1)[1].strip()
                out.extend(resolve_lucide_categories(parent, visiting))
            else:
                out.append(c)
        visiting.remove(name)
        return out

    seen_ids: set[str] = set()
    icon_entries: list[dict[str, Any]] = []
    extra_files: dict[str, bytes] = {"LICENSE": license_bytes}

    for stem in sorted(svg_files.keys()):
        icon_id = unique_slug(stem, seen_ids)
        rel_file = f"icons/{icon_id}.svg"
        extra_files[rel_file] = svg_files[stem]

        cats = resolve_lucide_categories(stem, set())
        raw_tags = resolve_lucide_tags(stem, set())
        category = title_from_slug(cats[0]) if cats else "General"
        tags = normalize_tags(raw_tags + cats, icon_id)

        icon_entries.append(
            {
                "id": icon_id,
                "name": title_from_slug(stem),
                "file": rel_file,
                "category": category,
                "tags": tags,
                "tintable": True,
            }
        )

    attribution = "Lucide Contributors (ISC License) — https://lucide.dev"
    manifest = {
        "schemaVersion": 1,
        "id": "lucide",
        "name": "Lucide Icons",
        "version": LUCIDE_VERSION,
        "author": "Lucide Contributors",
        "license": "ISC",
        "homepage": "https://lucide.dev",
        "attribution": attribution,
        "tintable": True,
        "icons": icon_entries,
    }
    stats = build_pack_archive(out_dir, "lucide", manifest, extra_files)
    catalog_meta = {
        "id": "lucide",
        "name": "Lucide Icons",
        "version": LUCIDE_VERSION,
        "author": "Lucide Contributors",
        "license": "ISC",
        "attribution": attribution,
        "category": "UI & General",
        "description": "Crisp, consistent stroke-based UI icons with rich audio, media, and control coverage.",
        "homepage": "https://lucide.dev",
        "icon": f"https://raw.githubusercontent.com/lucide-icons/lucide/{LUCIDE_VERSION}/icons/sparkles.svg",
        "tintable": True,
        "featured": True,
    }
    return stats, catalog_meta


def parse_tabler_comment(svg_text: str) -> tuple[str, list[str]]:
    m = re.match(r"^\s*<!--(.*?)-->", svg_text, flags=re.DOTALL)
    if not m:
        return "", []
    block = m.group(1)
    cat = ""
    tags: list[str] = []
    cm = re.search(r"^\s*category\s*:\s*(.+)$", block, flags=re.MULTILINE)
    if cm:
        cat = cm.group(1).strip().strip('"\'')
    tm = re.search(r"^\s*tags\s*:\s*\[([^\]]*)\]", block, flags=re.MULTILINE)
    if tm:
        for part in tm.group(1).split(","):
            t = part.strip().strip('"\'')
            if t:
                tags.append(t)
    return cat, tags


def build_tabler(cache_dir: Path, out_dir: Path, variant: str) -> tuple[dict[str, Any], dict[str, Any]]:
    tar_path = download_cached(TABLER_TARBALL, cache_dir / f"tabler-icons-{TABLER_VERSION}.tgz")
    files = read_tar_members(tar_path)

    license_bytes = files.get("LICENSE")
    if not license_bytes:
        raise RuntimeError("Tabler LICENSE missing")

    meta_by_name: dict[str, tuple[str, list[str]]] = {}
    if "icons.json" in files:
        try:
            raw_json = json.loads(files["icons.json"].decode("utf-8"))
            if isinstance(raw_json, dict):
                for k, v in raw_json.items():
                    if isinstance(v, dict):
                        meta_by_name[k] = (
                            str(v.get("category") or ""),
                            [str(t) for t in v.get("tags", []) if isinstance(t, str)],
                        )
            elif isinstance(raw_json, list):
                for v in raw_json:
                    if isinstance(v, dict) and v.get("name"):
                        meta_by_name[str(v["name"])] = (
                            str(v.get("category") or ""),
                            [str(t) for t in v.get("tags", []) if isinstance(t, str)],
                        )
        except Exception:
            pass

    # Fallback/supplement from outline SVG comment headers
    for path, raw in files.items():
        if path.startswith("icons/outline/") and path.endswith(".svg"):
            stem = Path(path).stem
            cat, tags = parse_tabler_comment(raw.decode("utf-8", errors="replace"))
            if stem not in meta_by_name and (cat or tags):
                meta_by_name[stem] = (cat, tags)
            elif stem in meta_by_name:
                old_cat, old_tags = meta_by_name[stem]
                meta_by_name[stem] = (old_cat or cat, old_tags or tags)

    prefix = f"icons/{variant}/"
    svg_files = {
        Path(p).stem: raw
        for p, raw in files.items()
        if p.startswith(prefix) and p.endswith(".svg") and "/" not in p[len(prefix) :]
    }

    pack_id = f"tabler-{variant}"
    pack_name = f"Tabler Icons ({variant.capitalize()})"
    seen_ids: set[str] = set()
    icon_entries: list[dict[str, Any]] = []
    extra_files: dict[str, bytes] = {"LICENSE": license_bytes}

    for stem in sorted(svg_files.keys()):
        icon_id = unique_slug(stem, seen_ids)
        rel_file = f"icons/{icon_id}.svg"
        raw = svg_files[stem]
        extra_files[rel_file] = raw

        svg_cat, svg_tags = parse_tabler_comment(raw.decode("utf-8", errors="replace"))
        meta_cat, meta_tags = meta_by_name.get(stem, ("", []))
        category = (svg_cat or meta_cat or "General").strip()
        if category:
            category = title_from_slug(category) if "-" in category else category
        tags = normalize_tags(svg_tags + meta_tags + ([category] if category else []), icon_id)

        icon_entries.append(
            {
                "id": icon_id,
                "name": title_from_slug(stem),
                "file": rel_file,
                "category": category or "General",
                "tags": tags,
                "tintable": True,
            }
        )

    attribution = "Tabler Icons by Paweł Kuna & contributors (MIT License) — https://tabler.io/icons"
    manifest = {
        "schemaVersion": 1,
        "id": pack_id,
        "name": pack_name,
        "version": TABLER_VERSION,
        "author": "Paweł Kuna & Tabler Contributors",
        "license": "MIT",
        "homepage": "https://tabler.io/icons",
        "attribution": attribution,
        "tintable": True,
        "icons": icon_entries,
    }
    stats = build_pack_archive(out_dir, pack_id, manifest, extra_files)
    desc = (
        "Over 4,900 pixel-perfect outline UI, media, and device icons on a uniform 24px grid."
        if variant == "outline"
        else "Solid filled variants of Tabler Icons for high-contrast stream deck tiles."
    )
    catalog_meta = {
        "id": pack_id,
        "name": pack_name,
        "version": TABLER_VERSION,
        "author": "Paweł Kuna & Tabler Contributors",
        "license": "MIT",
        "attribution": attribution,
        "category": "UI & General",
        "description": desc,
        "homepage": "https://tabler.io/icons",
        "icon": f"https://raw.githubusercontent.com/tabler/tabler-icons/v{TABLER_VERSION}/icons/{variant}/layout-grid.svg",
        "tintable": True,
        "featured": variant == "outline",
    }
    return stats, catalog_meta


def parse_phosphor_icons_ts(src: str) -> dict[str, tuple[list[str], list[str]]]:
    result: dict[str, tuple[list[str], list[str]]] = {}
    # Match each object literal in src/icons.ts
    for block in re.findall(r"\{[^{}]*\}", src, flags=re.DOTALL):
        nm = re.search(r'\bname\s*:\s*"([^"]+)"', block)
        if not nm:
            continue
        name = nm.group(1).strip()
        cats: list[str] = []
        cm = re.search(r"\bcategories\s*:\s*\[([^\]]*)\]", block, flags=re.DOTALL)
        if cm:
            for item in re.findall(r"IconCategory\.([A-Z0-9_]+)", cm.group(1)):
                cats.append(title_from_slug(item.lower().replace("_", "-")))
        tags: list[str] = []
        tm = re.search(r"\btags\s*:\s*\[([^\]]*)\]", block, flags=re.DOTALL)
        if tm:
            for item in re.findall(r'"([^"]*)"', tm.group(1)):
                tags.append(item)
        result[name] = (cats, tags)
    return result


def build_phosphor(cache_dir: Path, out_dir: Path, weight: str) -> tuple[dict[str, Any], dict[str, Any]]:
    tar_path = download_cached(PHOSPHOR_TARBALL, cache_dir / f"phosphor-core-{PHOSPHOR_VERSION}.tar.gz")
    files = read_tar_members(tar_path)

    license_bytes = files.get("LICENSE")
    if not license_bytes:
        raise RuntimeError("Phosphor LICENSE missing")

    icons_ts = files.get("src/icons.ts", b"").decode("utf-8", errors="replace")
    meta_map = parse_phosphor_icons_ts(icons_ts)

    prefix = f"assets/{weight}/"
    svg_files = {
        Path(p).stem: raw
        for p, raw in files.items()
        if p.startswith(prefix) and p.endswith(".svg") and "/" not in p[len(prefix) :]
    }

    pack_id = f"phosphor-{weight}"
    pack_name = f"Phosphor Icons ({weight.capitalize()})"
    seen_ids: set[str] = set()
    icon_entries: list[dict[str, Any]] = []
    extra_files: dict[str, bytes] = {"LICENSE": license_bytes}

    for stem in sorted(svg_files.keys()):
        base_name = stem
        if weight != "regular" and base_name.endswith(f"-{weight}"):
            base_name = base_name[: -len(f"-{weight}")]
        icon_id = unique_slug(base_name, seen_ids)
        rel_file = f"icons/{icon_id}.svg"
        extra_files[rel_file] = svg_files[stem]

        cats, raw_tags = meta_map.get(base_name, ([], []))
        category = cats[0] if cats else "General"
        tags = normalize_tags(raw_tags + cats, icon_id)

        icon_entries.append(
            {
                "id": icon_id,
                "name": title_from_slug(base_name),
                "file": rel_file,
                "category": category,
                "tags": tags,
                "tintable": True,
            }
        )

    attribution = "Phosphor Icons by Helena Zhang & Tobias Fried (MIT License) — https://phosphoricons.com"
    manifest = {
        "schemaVersion": 1,
        "id": pack_id,
        "name": pack_name,
        "version": PHOSPHOR_VERSION,
        "author": "Helena Zhang & Tobias Fried",
        "license": "MIT",
        "homepage": "https://phosphoricons.com",
        "attribution": attribution,
        "tintable": True,
        "icons": icon_entries,
    }
    stats = build_pack_archive(out_dir, pack_id, manifest, extra_files)
    icon_suffix = "" if weight == "regular" else f"-{weight}"
    desc = (
        "Clean, expressive regular-weight UI icons from the Phosphor family."
        if weight == "regular"
        else "Two-tone layered icons from Phosphor — great for toggle states and active indicators."
    )
    catalog_meta = {
        "id": pack_id,
        "name": pack_name,
        "version": PHOSPHOR_VERSION,
        "author": "Helena Zhang & Tobias Fried",
        "license": "MIT",
        "attribution": attribution,
        "category": "UI & General",
        "description": desc,
        "homepage": "https://phosphoricons.com",
        "icon": f"https://raw.githubusercontent.com/phosphor-icons/core/v{PHOSPHOR_VERSION}/assets/{weight}/lightning{icon_suffix}.svg",
        "tintable": True,
        "featured": weight == "regular",
    }
    return stats, catalog_meta


SIMPLE_ICONS_CHAR_MAP = {
    "+": "plus",
    ".": "dot",
    "&": "and",
    "đ": "d",
    "ħ": "h",
    "ı": "i",
    "ĸ": "k",
    "ŀ": "l",
    "ł": "l",
    "ß": "ss",
    "ŧ": "t",
    "ø": "o",
}


def simple_icon_title_to_slug(title: str) -> str:
    s = title.lower()
    for src, dst in SIMPLE_ICONS_CHAR_MAP.items():
        s = s.replace(src, dst)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9]", "", s)
    return s


def extract_simple_icons_aliases(aliases: Any) -> list[str]:
    out: list[str] = []
    if not isinstance(aliases, dict):
        return out
    for key in ("aka", "old"):
        vals = aliases.get(key)
        if isinstance(vals, list):
            for v in vals:
                if isinstance(v, str):
                    out.append(v)
    for key in ("dup", "loc"):
        val = aliases.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict) and item.get("title"):
                    out.append(str(item["title"]))
                elif isinstance(item, str):
                    out.append(item)
        elif isinstance(val, dict):
            for v in val.values():
                if isinstance(v, str):
                    out.append(v)
    return out


def build_simple_icons(cache_dir: Path, out_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    tar_path = download_cached(SIMPLE_ICONS_TARBALL, cache_dir / f"simple-icons-{SIMPLE_ICONS_VERSION}.tar.gz")
    files = read_tar_members(tar_path)

    license_bytes = files.get("LICENSE.md")
    if not license_bytes:
        raise RuntimeError("Simple Icons LICENSE.md missing")
    disclaimer_bytes = files.get("DISCLAIMER.md")

    raw_data = json.loads(files["data/simple-icons.json"].decode("utf-8"))
    entries_list = raw_data.get("icons", []) if isinstance(raw_data, dict) else raw_data

    meta_by_slug: dict[str, dict[str, Any]] = {}
    for entry in entries_list:
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title") or "").strip()
        slug = str(entry.get("slug") or "").strip() or simple_icon_title_to_slug(title)
        if slug:
            meta_by_slug[slug] = entry

    svg_files = {
        Path(p).stem: raw
        for p, raw in files.items()
        if p.startswith("icons/") and p.endswith(".svg") and "/" not in p[len("icons/") :]
    }

    seen_ids: set[str] = set()
    icon_entries: list[dict[str, Any]] = []
    extra_files: dict[str, bytes] = {"LICENSE": license_bytes}
    if disclaimer_bytes:
        extra_files["NOTICE"] = disclaimer_bytes

    for stem in sorted(svg_files.keys()):
        icon_id = unique_slug(stem, seen_ids)
        rel_file = f"icons/{icon_id}.svg"
        svg_text = inject_svg_fill_current_color(svg_files[stem].decode("utf-8", errors="replace"))
        extra_files[rel_file] = svg_text.encode("utf-8")

        meta = meta_by_slug.get(stem, {})
        display_name = str(meta.get("title") or "").strip() or title_from_slug(stem)
        hex_raw = str(meta.get("hex") or "").strip().lstrip("#").upper()
        default_color = f"#{hex_raw}" if re.fullmatch(r"[0-9A-F]{6}", hex_raw) else ""

        alias_tags = extract_simple_icons_aliases(meta.get("aliases"))
        raw_tags = [display_name, stem, "brand", "logo"] + alias_tags
        tags = normalize_tags(raw_tags, icon_id)

        item: dict[str, Any] = {
            "id": icon_id,
            "name": display_name,
            "file": rel_file,
            "category": "Brands",
            "tags": tags,
            "tintable": True,
        }
        if default_color:
            item["defaultColor"] = default_color
        icon_entries.append(item)

    attribution = (
        "Simple Icons Contributors (CC0 1.0 Universal; brand logos remain trademarks of their respective owners) "
        "— https://simpleicons.org"
    )
    manifest = {
        "schemaVersion": 1,
        "id": "simple-icons",
        "name": "Simple Icons",
        "version": SIMPLE_ICONS_VERSION,
        "author": "Simple Icons Contributors",
        "license": "CC0-1.0",
        "homepage": "https://simpleicons.org",
        "attribution": attribution,
        "tintable": True,
        "icons": icon_entries,
    }
    stats = build_pack_archive(out_dir, "simple-icons", manifest, extra_files)
    catalog_meta = {
        "id": "simple-icons",
        "name": "Simple Icons",
        "version": SIMPLE_ICONS_VERSION,
        "author": "Simple Icons Contributors",
        "license": "CC0-1.0",
        "attribution": attribution,
        "category": "Apps & Brands",
        "description": "Over 3,300 monochrome brand & software logos (OBS, Twitch, Discord, Spotify, etc.) with official brand colors.",
        "homepage": "https://simpleicons.org",
        "icon": f"https://raw.githubusercontent.com/simple-icons/simple-icons/{SIMPLE_ICONS_VERSION}/icons/twitch.svg",
        "tintable": True,
        "featured": True,
    }
    return stats, catalog_meta


def load_material_metadata(cache_dir: Path) -> dict[str, tuple[str, list[str]]]:
    meta_path = cache_dir / "material-symbols-metadata.json"
    if not meta_path.exists():
        try:
            req = urllib.request.Request(MATERIAL_METADATA_URL, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8")
            if raw.startswith(")]}'"):
                raw = raw.split("\n", 1)[1] if "\n" in raw else raw[4:]
            meta_path.parent.mkdir(parents=True, exist_ok=True)
            meta_path.write_text(raw, encoding="utf-8")
        except Exception as exc:
            log(f"Warning: failed to download Material Symbols metadata ({exc}); falling back to filename tags.")
            return {}
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        out: dict[str, tuple[str, list[str]]] = {}
        for icon in data.get("icons", []):
            name = str(icon.get("name") or "").strip()
            if not name:
                continue
            cats = [str(c).strip() for c in icon.get("categories", []) if isinstance(c, str) and str(c).strip()]
            tags = [str(t).strip() for t in icon.get("tags", []) if isinstance(t, str) and str(t).strip()]
            out[name] = (cats[0] if cats else "General", tags + cats)
        return out
    except Exception as exc:
        log(f"Warning: failed to parse Material Symbols metadata ({exc})")
        return {}


def build_material_symbols(cache_dir: Path, out_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    tar_path = download_cached(MATERIAL_TARBALL, cache_dir / f"material-symbols-svg-400-{MATERIAL_VERSION}.tgz")
    files = read_tar_members(tar_path)

    license_bytes = files.get("LICENSE")
    if not license_bytes:
        raise RuntimeError("Material Symbols LICENSE missing")

    meta_map = load_material_metadata(cache_dir)

    svg_files = {
        Path(p).stem: raw
        for p, raw in files.items()
        if p.startswith("outlined/")
        and p.endswith(".svg")
        and not p.endswith("-fill.svg")
        and "/" not in p[len("outlined/") :]
    }

    seen_ids: set[str] = set()
    icon_entries: list[dict[str, Any]] = []
    extra_files: dict[str, bytes] = {"LICENSE": license_bytes}

    for stem in sorted(svg_files.keys()):
        icon_id = unique_slug(stem, seen_ids)
        rel_file = f"icons/{icon_id}.svg"
        svg_text = inject_svg_fill_current_color(svg_files[stem].decode("utf-8", errors="replace"))
        extra_files[rel_file] = svg_text.encode("utf-8")

        category, raw_tags = meta_map.get(stem, ("General", []))
        tags = normalize_tags(raw_tags, icon_id)

        icon_entries.append(
            {
                "id": icon_id,
                "name": title_from_slug(stem),
                "file": rel_file,
                "category": category or "General",
                "tags": tags,
                "tintable": True,
            }
        )

    attribution = "Google Material Symbols (Apache License 2.0) — https://fonts.google.com/icons"
    manifest = {
        "schemaVersion": 1,
        "id": "material-symbols",
        "name": "Material Symbols (Outlined)",
        "version": MATERIAL_VERSION,
        "author": "Google",
        "license": "Apache-2.0",
        "homepage": "https://fonts.google.com/icons",
        "attribution": attribution,
        "tintable": True,
        "icons": icon_entries,
    }
    stats = build_pack_archive(out_dir, "material-symbols", manifest, extra_files)
    catalog_meta = {
        "id": "material-symbols",
        "name": "Material Symbols (Outlined)",
        "version": MATERIAL_VERSION,
        "author": "Google",
        "license": "Apache-2.0",
        "attribution": attribution,
        "category": "UI & General",
        "description": "Google's Material Symbols outlined icon library with 3,800+ single-path vector icons.",
        "homepage": "https://fonts.google.com/icons",
        "icon": f"https://raw.githubusercontent.com/marella/material-symbols/v{MATERIAL_VERSION}/svg/400/outlined/tune.svg",
        "tintable": True,
        "featured": False,
    }
    return stats, catalog_meta


def parse_simple_frontmatter(md_text: str) -> tuple[str, list[str], list[str]]:
    m = re.match(r"^\s*---\s*\r?\n(.*?)\r?\n---", md_text, flags=re.DOTALL)
    if not m:
        return "", [], []
    block = m.group(1)
    title = ""
    cats: list[str] = []
    tags: list[str] = []
    cur_list: list[str] | None = None
    for line in block.splitlines():
        if line.startswith("title:"):
            title = line.split(":", 1)[1].strip().strip('"\'')
            cur_list = None
        elif line.startswith("categories:"):
            cur_list = cats
        elif line.startswith("tags:"):
            cur_list = tags
        elif re.match(r"^\s*-\s+", line) and cur_list is not None:
            val = re.sub(r"^\s*-\s+", "", line).strip().strip('"\'')
            if val:
                cur_list.append(val)
        elif line.strip() and not line.startswith(" "):
            cur_list = None
    return title, cats, tags


def build_bootstrap_icons(cache_dir: Path, out_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    tar_path = download_cached(BOOTSTRAP_TARBALL, cache_dir / f"bootstrap-icons-{BOOTSTRAP_VERSION}.tar.gz")
    files = read_tar_members(tar_path)

    license_bytes = files.get("LICENSE")
    if not license_bytes:
        raise RuntimeError("Bootstrap Icons LICENSE missing")

    docs_meta: dict[str, tuple[str, list[str], list[str]]] = {}
    for path, raw in files.items():
        if path.startswith("docs/content/icons/") and path.endswith(".md"):
            stem = Path(path).stem
            docs_meta[stem] = parse_simple_frontmatter(raw.decode("utf-8", errors="replace"))

    svg_files = {
        Path(p).stem: raw
        for p, raw in files.items()
        if p.startswith("icons/") and p.endswith(".svg") and "/" not in p[len("icons/") :]
    }

    seen_ids: set[str] = set()
    icon_entries: list[dict[str, Any]] = []
    extra_files: dict[str, bytes] = {"LICENSE": license_bytes}

    for stem in sorted(svg_files.keys()):
        icon_id = unique_slug(stem, seen_ids)
        rel_file = f"icons/{icon_id}.svg"
        extra_files[rel_file] = svg_files[stem]

        title, cats, raw_tags = docs_meta.get(stem, ("", [], []))
        category = cats[0] if cats else "General"
        tags = normalize_tags(raw_tags + cats, icon_id)

        icon_entries.append(
            {
                "id": icon_id,
                "name": title or title_from_slug(stem),
                "file": rel_file,
                "category": category,
                "tags": tags,
                "tintable": True,
            }
        )

    attribution = "The Bootstrap Authors (MIT License) — https://icons.getbootstrap.com"
    manifest = {
        "schemaVersion": 1,
        "id": "bootstrap-icons",
        "name": "Bootstrap Icons",
        "version": BOOTSTRAP_VERSION,
        "author": "The Bootstrap Authors",
        "license": "MIT",
        "homepage": "https://icons.getbootstrap.com",
        "attribution": attribution,
        "tintable": True,
        "icons": icon_entries,
    }
    stats = build_pack_archive(out_dir, "bootstrap-icons", manifest, extra_files)
    catalog_meta = {
        "id": "bootstrap-icons",
        "name": "Bootstrap Icons",
        "version": BOOTSTRAP_VERSION,
        "author": "The Bootstrap Authors",
        "license": "MIT",
        "attribution": attribution,
        "category": "UI & General",
        "description": "Over 2,000 crisp solid and outline glyphs covering media controls, devices, and UI.",
        "homepage": "https://icons.getbootstrap.com",
        "icon": f"https://raw.githubusercontent.com/twbs/icons/v{BOOTSTRAP_VERSION}/icons/grid-3x3-gap.svg",
        "tintable": True,
        "featured": False,
    }
    return stats, catalog_meta


GAME_ICON_BG_PATH_RE = re.compile(
    r'<path\b[^>]*\bd=["\']M0 0h512v512H0z["\'][^>]*/?>',
    flags=re.IGNORECASE,
)
GAME_ICON_WHITE_FILL_RE = re.compile(r'fill=(["\'])#(?:fff|ffffff)\1', flags=re.IGNORECASE)


def parse_game_icons_contributors(license_text: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in license_text.splitlines():
        line = line.strip()
        if not line.startswith("- "):
            continue
        body = line[2:].split(",", 1)[0].split(" - ", 1)[0].strip()
        if body:
            slug = re.sub(r"[^a-z0-9]", "", body.lower())
            mapping[slug] = body
    return mapping


def normalize_game_icon_svg(svg_text: str) -> str:
    def strip_bg(match: re.Match[str]) -> str:
        tag = match.group(0)
        fm = re.search(r'\bfill\s*=\s*(["\'])(.*?)\1', tag, flags=re.IGNORECASE)
        if fm is None:
            return ""
        fill_val = fm.group(2).strip().lower()
        if fill_val in ("", "#000", "#000000", "black"):
            return ""
        return tag

    cleaned = GAME_ICON_BG_PATH_RE.sub(strip_bg, svg_text)
    cleaned = GAME_ICON_WHITE_FILL_RE.sub('fill="currentColor"', cleaned)
    return cleaned


def build_game_icons(cache_dir: Path, out_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    tar_path = download_cached(GAME_ICONS_TARBALL, cache_dir / f"game-icons-{GAME_ICONS_SHA[:12]}.tar.gz")
    files = read_tar_members(tar_path)

    license_bytes = files.get("license.txt")
    if not license_bytes:
        raise RuntimeError("Game-Icons license.txt missing")
    license_text = license_bytes.decode("utf-8", errors="replace")
    contrib_map = parse_game_icons_contributors(license_text)

    svg_items: list[tuple[str, str, bytes]] = []
    for path, raw in files.items():
        if not path.endswith(".svg"):
            continue
        parts = path.split("/")
        if len(parts) != 2:
            continue
        author_dir, fname = parts
        if author_dir == "badges":
            continue
        svg_items.append((author_dir, Path(fname).stem, raw))

    # Sort deterministically by stem then author_dir so primary icons keep clean slugs
    svg_items.sort(key=lambda x: (x[1], x[0]))

    seen_ids: set[str] = set()
    icon_entries: list[dict[str, Any]] = []
    extra_files: dict[str, bytes] = {"LICENSE": license_bytes}
    contributors_used: set[str] = set()

    for author_dir, stem, raw in svg_items:
        author_slug_key = re.sub(r"[^a-z0-9]", "", author_dir.lower())
        author_name = contrib_map.get(author_slug_key) or title_from_slug(author_dir)
        contributors_used.add(author_name)

        icon_id = unique_slug(stem, seen_ids, fallback_suffix=author_dir)
        rel_file = f"icons/{icon_id}.svg"
        normalized_svg = normalize_game_icon_svg(raw.decode("utf-8", errors="replace"))
        extra_files[rel_file] = normalized_svg.encode("utf-8")

        tags = normalize_tags(["gaming", author_name], icon_id)
        icon_entries.append(
            {
                "id": icon_id,
                "name": title_from_slug(stem),
                "file": rel_file,
                "category": "Gaming",
                "tags": tags,
                "author": author_name,
                "tintable": True,
            }
        )

    attrib_lines = [
        "Game-Icons.net Attribution Notice",
        "==================================",
        "",
        "Icons in this pack are provided by Game-Icons.net contributors under",
        "Creative Commons Attribution 3.0 Unported (CC BY 3.0) or CC0 where noted in LICENSE:",
        "https://creativecommons.org/licenses/by/3.0/",
        "",
        "Contributors:",
    ]
    for name in sorted(contributors_used, key=str.lower):
        attrib_lines.append(f"- {name}")
    attrib_lines.append("")
    attrib_lines.append("Source: https://game-icons.net")
    extra_files["ATTRIBUTION.txt"] = ("\n".join(attrib_lines) + "\n").encode("utf-8")

    attribution = (
        "Game-Icons.net contributors (Lorc, Delapouite, sbed, Skoll, et al.) — "
        "CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/) — https://game-icons.net"
    )
    manifest = {
        "schemaVersion": 1,
        "id": "game-icons",
        "name": "Game-Icons.net",
        "version": GAME_ICONS_VERSION,
        "author": "Game-Icons.net Contributors",
        "license": "CC-BY-3.0",
        "homepage": "https://game-icons.net",
        "attribution": attribution,
        "tintable": True,
        "icons": icon_entries,
    }
    stats = build_pack_archive(out_dir, "game-icons", manifest, extra_files)
    catalog_meta = {
        "id": "game-icons",
        "name": "Game-Icons.net",
        "version": GAME_ICONS_VERSION,
        "author": "Game-Icons.net Contributors",
        "license": "CC-BY-3.0",
        "attribution": attribution,
        "category": "Gaming & Streaming",
        "description": "Over 4,100 stylized gaming, soundboard, RPG, and alert silhouettes with transparent backgrounds.",
        "homepage": "https://game-icons.net",
        "icon": f"https://raw.githubusercontent.com/game-icons/icons/{GAME_ICONS_SHA}/lorc/crossed-swords.svg",
        "tintable": True,
        "featured": True,
    }
    return stats, catalog_meta


def ensure_fluent_emoji_checkout(cache_dir: Path) -> Path:
    repo_dir = cache_dir / "fluentui-emoji"
    head_file = repo_dir / ".pinned_sha"
    if repo_dir.exists() and head_file.exists() and head_file.read_text(encoding="utf-8").strip() == FLUENT_EMOJI_SHA:
        return repo_dir

    if repo_dir.exists():
        shutil.rmtree(repo_dir)
    repo_dir.mkdir(parents=True, exist_ok=True)
    log(f"Sparse-checking out microsoft/fluentui-emoji @ {FLUENT_EMOJI_SHA[:12]}...")

    def run_git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=repo_dir, check=True)

    run_git("init", "-q")
    run_git("remote", "add", "origin", FLUENT_EMOJI_REPO)
    run_git("config", "core.longpaths", "true")
    run_git("sparse-checkout", "init", "--no-cone")
    run_git(
        "sparse-checkout",
        "set",
        "/LICENSE",
        "/assets/*/metadata.json",
        "/assets/*/Flat/*.svg",
        "/assets/*/Default/Flat/*.svg",
    )
    run_git("fetch", "--depth", "1", "--filter=blob:none", "origin", FLUENT_EMOJI_SHA)
    run_git("checkout", "-q", "FETCH_HEAD")
    head_file.write_text(FLUENT_EMOJI_SHA + "\n", encoding="utf-8")
    return repo_dir


def build_fluent_emoji(cache_dir: Path, out_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    repo_dir = ensure_fluent_emoji_checkout(cache_dir)
    license_path = repo_dir / "LICENSE"
    if not license_path.exists():
        raise RuntimeError("Fluent UI Emoji LICENSE missing")
    license_bytes = license_path.read_bytes()

    assets_dir = repo_dir / "assets"
    seen_ids: set[str] = set()
    icon_entries: list[dict[str, Any]] = []
    extra_files: dict[str, bytes] = {"LICENSE": license_bytes}

    for emoji_dir in sorted(assets_dir.iterdir(), key=lambda p: p.name.lower()):
        if not emoji_dir.is_dir():
            continue
        flat_svgs = sorted((emoji_dir / "Flat").glob("*.svg"))
        if not flat_svgs:
            flat_svgs = sorted((emoji_dir / "Default" / "Flat").glob("*.svg"))
        if not flat_svgs:
            continue
        svg_path = flat_svgs[0]

        meta: dict[str, Any] = {}
        meta_file = emoji_dir / "metadata.json"
        if meta_file.exists():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                meta = {}

        cldr = str(meta.get("cldr") or "").strip()
        display_name = title_from_slug(cldr) if cldr else emoji_dir.name
        group = str(meta.get("group") or "Emoji").strip() or "Emoji"
        keywords = [str(k) for k in meta.get("keywords", []) if isinstance(k, str)]
        raw_stem = re.sub(r"_flat$", "", svg_path.stem.lower())
        icon_id = unique_slug(cldr or raw_stem or emoji_dir.name, seen_ids)
        rel_file = f"icons/{icon_id}.svg"
        extra_files[rel_file] = svg_path.read_bytes()

        tags = normalize_tags(keywords + [cldr, group, emoji_dir.name], icon_id)
        icon_entries.append(
            {
                "id": icon_id,
                "name": display_name,
                "file": rel_file,
                "category": group,
                "tags": tags,
                "tintable": False,
            }
        )

    attribution = "Microsoft Fluent UI Emoji (MIT License) — https://github.com/microsoft/fluentui-emoji"
    manifest = {
        "schemaVersion": 1,
        "id": "fluent-emoji-flat",
        "name": "Fluent UI Emoji (Flat)",
        "version": FLUENT_EMOJI_VERSION,
        "author": "Microsoft",
        "license": "MIT",
        "homepage": "https://github.com/microsoft/fluentui-emoji",
        "attribution": attribution,
        "tintable": False,
        "icons": icon_entries,
    }
    stats = build_pack_archive(out_dir, "fluent-emoji-flat", manifest, extra_files)
    catalog_meta = {
        "id": "fluent-emoji-flat",
        "name": "Fluent UI Emoji (Flat)",
        "version": FLUENT_EMOJI_VERSION,
        "author": "Microsoft",
        "license": "MIT",
        "attribution": attribution,
        "category": "Emoji & Reactions",
        "description": "Colorful flat-vector Microsoft Fluent UI emoji set — great for soundboards and chat macros.",
        "homepage": "https://github.com/microsoft/fluentui-emoji",
        "icon": f"https://raw.githubusercontent.com/microsoft/fluentui-emoji/{FLUENT_EMOJI_SHA}/assets/Sparkles/Flat/sparkles_flat.svg",
        "tintable": False,
        "featured": True,
    }
    return stats, catalog_meta


PACK_BUILDERS = {
    "lucide": lambda c, o: build_lucide(c, o),
    "tabler-outline": lambda c, o: build_tabler(c, o, "outline"),
    "tabler-filled": lambda c, o: build_tabler(c, o, "filled"),
    "phosphor-regular": lambda c, o: build_phosphor(c, o, "regular"),
    "phosphor-duotone": lambda c, o: build_phosphor(c, o, "duotone"),
    "simple-icons": lambda c, o: build_simple_icons(c, o),
    "material-symbols": lambda c, o: build_material_symbols(c, o),
    "bootstrap-icons": lambda c, o: build_bootstrap_icons(c, o),
    "game-icons": lambda c, o: build_game_icons(c, o),
    "fluent-emoji-flat": lambda c, o: build_fluent_emoji(c, o),
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build curated PoundControl .pciconpack archives.")
    parser.add_argument("--out-dir", default="dist", help="Output directory for .pciconpack files and checksums.txt")
    parser.add_argument("--cache-dir", default=".cache", help="Cache directory for downloaded upstream archives")
    parser.add_argument("--release-tag", default="iconpacks-v1", help="GitHub Release tag used in download_url")
    parser.add_argument("--repo", default="mrpoundsign/PoundControl-Plugins", help="GitHub owner/repo for download_url")
    parser.add_argument("--packs", default="", help="Optional comma-separated list of pack IDs to build")
    parser.add_argument("--write-catalog", default="", help="Optional path to write iconpacks.json")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    cache_dir = Path(args.cache_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    selected = list(PACK_BUILDERS.keys())
    if args.packs.strip():
        selected = [p.strip() for p in args.packs.split(",") if p.strip()]
        unknown = [p for p in selected if p not in PACK_BUILDERS]
        if unknown:
            print(f"Unknown pack(s): {', '.join(unknown)}", file=sys.stderr)
            return 2

    checksum_lines: list[tuple[str, str]] = []
    catalog_packs: list[dict[str, Any]] = []

    for pack_id in selected:
        stats, meta = PACK_BUILDERS[pack_id](cache_dir, out_dir)
        checksum_lines.append((stats["filename"], stats["sha256"]))
        entry = dict(meta)
        entry["iconCount"] = stats["iconCount"]
        entry["sizeBytes"] = stats["sizeBytes"]
        entry["download_url"] = (
            f"https://github.com/{args.repo}/releases/download/{args.release_tag}/{stats['filename']}"
        )
        entry["sha256"] = stats["sha256"]
        catalog_packs.append(entry)

    checksum_lines.sort(key=lambda item: item[0])
    checksum_body = "".join(f"{digest}  {fname}\n" for fname, digest in checksum_lines)
    for sum_name in ("checksums.txt", "SHA256SUMS.txt"):
        checksums_path = out_dir / sum_name
        checksums_path.write_text(checksum_body, encoding="utf-8")
        log(f"Wrote {checksums_path}")

    if args.write_catalog.strip():
        catalog_path = Path(args.write_catalog).resolve()
        catalog = {"version": 1, "packs": catalog_packs}
        catalog_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        log(f"Wrote {catalog_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
