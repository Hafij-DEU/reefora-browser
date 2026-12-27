"""Makes every size of the Reefora Browser icon from branding/reefora.png.

The picture is the eight-colour star with coral growing at its base. Needs
python3-pil. Run by hand, never by the build.
"""
import base64
from pathlib import Path

from PIL import Image

project = Path(__file__).resolve().parent.parent
SIZES = (16, 22, 24, 32, 48, 64, 128, 256, 512)
COPIES = {"extension": (16, 32, 48, 128), "extension-start": (16, 48, 128), "extension-updates": (16, 48, 128)}

picture = Image.open(project / "branding/reefora.png")
for size in SIZES:
    picture.resize((size, size), Image.LANCZOS).save(project / f"branding/{size}.png", optimize=True)
for folder, sizes in COPIES.items():
    for size in sizes:
        (project / folder / f"icons/{size}.png").write_bytes((project / f"branding/{size}.png").read_bytes())
data = base64.b64encode((project / "branding/256.png").read_bytes()).decode()
(project / "extension/icons/astra.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">'
    f'<image width="256" height="256" href="data:image/png;base64,{data}"/></svg>\n'
)
