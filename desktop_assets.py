"""Create the EXE icon and gather installed dependency notices on the build runner."""
from importlib.metadata import distributions
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageDraw


def build_assets():
    icon = Image.new("RGBA", (256, 256))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((0, 0, 255, 255), radius=68, fill="#176551")
    draw.polygon([(50, 58), (206, 58), (206, 172), (126, 172),
                  (80, 209), (80, 172), (50, 172)], fill="white")
    for y, end in [(95, 167), (127, 144)]:
        draw.line((88, y, end, y), fill="#176551", width=16)
    icon.save("BalloonTranslator.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])

    notices = Path("notices")
    license_file = Path(sys.base_prefix) / "LICENSE.txt"
    if license_file.is_file():
        shutil.copyfile(license_file, notices / "Python.txt")
    for dist in distributions():
        for item in dist.files or []:
            if not item.name.lower().startswith(("license", "notice", "copying")):
                continue
            if ".dist-info/" not in item.as_posix():
                continue
            dest = notices / dist.metadata["Name"] / item.name
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(dist.locate_file(item), dest)


if __name__ == "__main__":
    build_assets()
