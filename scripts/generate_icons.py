#!/usr/bin/env python3
"""Validate the embedded artwork in assets/logo.svg and copy it into Resources."""
import argparse
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
NAME = "logo.svg"
DRAWING = frozenset({"path", "rect", "circle", "ellipse", "line", "polyline",
                     "polygon", "text", "image", "use"})
URL = re.compile(r"url\(\s*['\"]?([^'\")\s]+)")


def local(tag):
    return tag.rsplit("}", 1)[-1]


def embedded(reference):
    return reference.startswith("data:") or reference.startswith("#")


def validate_svg(svg):
    """Require a self-contained SVG: intrinsic size, embedded artwork, no external references."""
    root = ET.fromstring(svg)
    if local(root.tag) != "svg":
        raise ValueError("logo.svg is not an SVG document")
    if "viewBox" not in root.attrib and not (root.attrib.get("width") and root.attrib.get("height")):
        raise ValueError("logo.svg needs a viewBox or width and height")
    artwork = False
    for element in root.iter():
        if local(element.tag) in DRAWING:
            artwork = True
        for key, value in element.attrib.items():
            if local(key) in {"href", "src"} and not embedded(value):
                raise ValueError("logo.svg must embed its artwork; external reference: " + value[:80])
            for match in URL.findall(value):
                if not embedded(match):
                    raise ValueError("logo.svg must embed its artwork; external reference: " + match[:80])
    if not artwork:
        raise ValueError("logo.svg contains no drawing or embedded image")


def generate(root, check=False):
    root = Path(root)
    config = json.loads((root / "template.json").read_text())
    source = root / "assets" / NAME
    directory = root / "component" / config["repository"] / "Resources"
    svg = source.read_bytes()
    validate_svg(svg)
    path = directory / NAME
    if path.is_symlink():
        raise ValueError("icon destination must not be a symlink: " + str(path))
    if check:
        if not path.is_file() or path.read_bytes() != svg:
            raise ValueError("icon is missing or stale: " + str(path))
    else:
        directory.mkdir(parents=True, exist_ok=True)
        path.write_bytes(svg)
    return directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--check", action="store_true", help="verify Resources match assets without writing")
    args = parser.parse_args()
    try:
        generate(args.root, args.check)
    except (ValueError, OSError, ET.ParseError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
