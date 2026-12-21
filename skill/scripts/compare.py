#!/usr/bin/env python3
"""Write a page showing a model's render beside the image it was made from (SKILL.md step 4).

Usage: compare.py models/<name>/spec.yaml exports/<name>/<name>_<view>.png [--out FILE]

Reads `image`, `image_kind`, `image_view`, `scale_from` and `sources` from the spec, and writes
one self-contained HTML file (images embedded) with the image and the render side by side at
the same height, followed by every spec value and where it came from. Default output:
exports/<name>/compare.html next to the render. Exit 2 if the spec has no image.
"""
import argparse
import base64
import html
import mimetypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_spec import load_spec, spec_values  # noqa: E402
from portable import utf8_output  # noqa: E402

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>
  body {{ font: 15px/1.45 -apple-system, system-ui, sans-serif; margin: 24px; color: #222; }}
  .pair {{ display: flex; gap: 16px; align-items: flex-start; flex-wrap: wrap; }}
  figure {{ margin: 0; }}
  figure img {{ height: 420px; max-width: 46vw; object-fit: contain; background: #f4f5f7;
               border: 1px solid #ddd; }}
  figcaption {{ color: #555; margin-top: 4px; }}
  table {{ border-collapse: collapse; margin-top: 20px; }}
  th, td {{ text-align: left; padding: 3px 14px 3px 0; border-bottom: 1px solid #eee; }}
  td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .given {{ color: #1a7f37; }} .derived {{ color: #1a7f37; font-style: italic; }}
  .image {{ color: #0550ae; }} .assumed {{ color: #9a6700; }}
  .missing {{ color: #cf222e; }}
</style></head><body>
<h1>{title}</h1>
<div class="pair">
  <figure><img src="{image}" alt="source image"><figcaption>{image_caption}</figcaption></figure>
  <figure><img src="{render}" alt="render"><figcaption>{render_caption}</figcaption></figure>
</div>
<table><tr><th>Value</th><th>mm</th><th>Source</th><th>±</th></tr>
{rows}
</table>
<p>given: you said it, or it's written on the image. derived: worked out from given values.
image: measured off the image, scaled from {scale}, ± its uncertainty.
assumed: a guess, to confirm or correct.</p>
</body></html>
"""


def data_uri(path):
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def page(spec, spec_dir, render):
    esc = html.escape
    image = Path(spec_dir) / str(spec["image"])
    sources = spec.get("sources") or {}
    unc = spec.get("uncertainty") or {}
    rows = "\n".join(
        f'<tr><td>{esc(key)}</td><td class="num">{val:g}</td>'
        f'<td class="{esc(str(sources.get(key, "missing")))}">{esc(str(sources.get(key, "missing")))}</td>'
        f'<td class="num">{f"{unc[key]:g} %" if key in unc else ""}</td></tr>'
        for key, val in spec_values(spec).items())
    return PAGE.format(
        title=esc(f"{spec.get('name')}: render vs {spec.get('image_kind', 'image')}"),
        image=data_uri(image), render=data_uri(Path(render)), rows=rows,
        image_caption=esc(f"{image.name} ({spec.get('image_kind')})"),
        render_caption=esc(f"Render, {spec.get('image_view')} view (orthographic)"),
        scale=esc(str(spec.get("scale_from") or "nothing (no scale set)")))


def main(argv=None):
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("render", type=Path)
    ap.add_argument("--out", type=Path, help="default: compare.html next to the render")
    args = ap.parse_args(argv)
    try:
        spec = load_spec(args.spec)
    except (OSError, ValueError) as e:
        print(f"ERROR spec: {e}")
        return 2
    if not spec.get("image"):
        print("ERROR spec: no image: field, nothing to compare against")
        return 2
    for path in (args.spec.parent / str(spec["image"]), args.render):
        if not path.is_file():
            print(f"ERROR: {path} not found")
            return 2
    out = args.out or args.render.parent / "compare.html"
    out.write_text(page(spec, args.spec.parent, args.render), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
