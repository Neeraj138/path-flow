from PIL import Image, ImageDraw, ImageFont


def color(t):
    # Blue through yellow to red.
    a, b = ((20, 78, 210), (255, 221, 70)) if t <= .5 else ((255, 221, 70), (202, 24, 43))
    f = 2 * t if t <= .5 else 2 * t - 1
    return tuple(round(i + (j-i)*f) for i, j in zip(a, b))


def save_overlays(thumb, dimensions, records, out):
    w, h = thumb.size
    sx, sy = w / dimensions[0], h / dimensions[1]
    boxes = thumb.copy()
    heat = thumb.copy()
    outlines = ImageDraw.Draw(boxes)
    tint = ImageDraw.Draw(heat, "RGBA")
    low, high = min(r["attention"] for r in records), max(r["attention"] for r in records)
    for r in records:
        x, y = r["x"], r["y"]
        rect = (round(x*sx), round(y*sy), round((x+r["width"])*sx)-1,
                round((y+r["height"])*sy)-1)
        outlines.rectangle(rect, outline=(0, 158, 65), width=2)
        t = (r["attention"] - low) / (high - low) if high > low else .5
        tint.rectangle(rect, fill=(*color(t), 125))
    boxes.save(out / "tissue_tiles_overlay.png")
    panel = Image.new("RGB", (w, h+70), "white")
    panel.paste(heat)
    draw = ImageDraw.Draw(panel)
    font = ImageFont.load_default(size=16)
    for i in range(w):
        draw.line((i, h+5, i, h+17), fill=color(i/max(1, w-1) if high > low else .5))
    draw.text((12, h+26), f"{low:.5f}", fill="black", font=font)
    draw.text((w//2, h+26), "Demo attention weight", anchor="mt", fill="black", font=font)
    draw.text((w-12, h+26), f"{high:.5f}", anchor="rt", fill="black", font=font)
    panel.save(out / "attention_heatmap.png")
