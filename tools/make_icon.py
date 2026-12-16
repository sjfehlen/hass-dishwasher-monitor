"""Draw the brand icon (brand/icon.png 256 px, icon@2x.png 512 px).

Same flat palette as the medication tracker and Wyze vacuum icons.
Run: python3 tools/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

TEAL = (27, 138, 156)
DARK = (20, 110, 125)
LIGHT = (42, 167, 187)
RED = (233, 74, 82)
WHITE = (255, 255, 255)

S = 1024  # draw large, then downsample for smooth edges
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# body
d.rounded_rectangle((200, 150, 824, 900), radius=90, fill=TEAL)
# control strip
d.rounded_rectangle((200, 150, 824, 330), radius=90, fill=DARK)
d.rectangle((200, 260, 824, 330), fill=DARK)
d.ellipse((268, 200, 348, 280), fill=RED)  # dial
for x in (640, 710):
    d.ellipse((x - 22, 218, x + 22, 262), fill=WHITE)
# door handle
d.rounded_rectangle((360, 372, 664, 412), radius=20, fill=WHITE)
# window
d.rounded_rectangle((290, 460, 734, 830), radius=70, fill=LIGHT)
# plates standing in the rack
for x in (400, 512, 624):
    d.ellipse((x - 46, 520, x + 46, 760), fill=WHITE)
    d.ellipse((x - 22, 590, x + 22, 690), fill=(225, 240, 243))
# bubbles
for cx, cy, r in ((330, 800, 18), (690, 520, 22), (700, 790, 14)):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=WHITE)

# check badge (as on the medication icon)
d.ellipse((690, 690, 960, 960), fill=WHITE)
d.ellipse((714, 714, 936, 936), fill=LIGHT)
d.line([(768, 826), (812, 870), (884, 778)], fill=WHITE, width=34, joint="curve")
for x, y in ((768, 826), (812, 870), (884, 778)):
    d.ellipse((x - 17, y - 17, x + 17, y + 17), fill=WHITE)

out = Path(__file__).parent.parent / "custom_components" / "dishwasher_monitor" / "brand"
out.mkdir(exist_ok=True)
img.resize((512, 512), Image.LANCZOS).save(out / "icon@2x.png")
img.resize((256, 256), Image.LANCZOS).save(out / "icon.png")
print("wrote", out)
