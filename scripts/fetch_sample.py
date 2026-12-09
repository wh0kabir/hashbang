"""Download the coco128 sample dataset (128 COCO images, YOLO format) into
datasets/coco128 and write data.yaml. Run once per machine:

    python scripts/fetch_sample.py

Licensing note for README/THIRD_PARTY: coco128 is distributed by Ultralytics
(its README states GPL-3.0); the underlying COCO annotations are CC BY 4.0 and
images come from Flickr under their own terms. We do NOT commit the dataset to
this repo - the script downloads it.
"""
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.coco_names import COCO80  # noqa: E402

URL = "https://github.com/ultralytics/assets/releases/download/v0.0.0/coco128.zip"
DEST = Path("datasets")


def main() -> None:
    target = DEST / "coco128"
    if (target / "data.yaml").exists():
        print(f"already present: {target}")
        return
    DEST.mkdir(exist_ok=True)
    zip_path = DEST / "coco128.zip"
    print("downloading coco128 (~7 MB)...")
    urllib.request.urlretrieve(URL, zip_path)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(DEST)
    zip_path.unlink()
    names = "\n".join(f"  {i}: {n}" for i, n in enumerate(COCO80))
    (target / "data.yaml").write_text(
        f"path: .\ntrain: images/train2017\nval: images/train2017\nnames:\n{names}\n",
        encoding="utf-8",
    )
    n_img = len(list((target / "images" / "train2017").glob("*.jpg")))
    print(f"ready: {target}  ({n_img} images)")


if __name__ == "__main__":
    main()
