from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.append(os.path.abspath("."))

from app.services.demo_asset_builder import build_demo_asset_pack


def main():
    output_dir = Path("docs/product/demo_assets/generated")
    manifest = build_demo_asset_pack(output_dir)
    print(f"Generated {manifest['asset_count']} demo assets in {output_dir}")


if __name__ == "__main__":
    main()
