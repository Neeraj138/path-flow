"""Level-0 tissue selection. Store rectangles, not the full slide's decoded images."""
from dataclasses import dataclass, field
from math import isfinite

import openslide
from PIL import Image

from .qc import tissue_mask


@dataclass(frozen=True)
class Region:
    x: int
    y: int
    width: int
    height: int
    side: int = 224

    def record(self, attention):
        return dict(x=self.x, y=self.y, width=self.width, height=self.height,
                    attention=float(attention))

    def read(self, slide):
        image = slide.read_region((self.x, self.y), 0, (self.width, self.height)).convert("RGB")
        # A slide smaller than one field gets white padding, never stretched tissue.
        side = self.side
        if image.size != (side, side):
            padded = Image.new("RGB", (side, side), "white")
            padded.paste(image)
            image = padded
        if side != 224:
            image = image.resize((224, 224), Image.Resampling.LANCZOS)
        return image



@dataclass(frozen=True)
class Tile(Region):
    image: Image.Image = field(kw_only=True)


def axis_starts(length, side):
    """Last window ends at the boundary. Exact multiples have no extra window."""
    last = max(0, length - side)
    return [*range(0, last, side), last]


def mpp(slide, key):
    try:
        value = float(slide.properties[key])
    except (KeyError, TypeError, ValueError):
        return None
    return value if isfinite(value) and value > 0 else None


def select_regions(slide, max_tiles=None, target_power=20):
    power = float(slide.properties.get(openslide.PROPERTY_NAME_OBJECTIVE_POWER, "nan"))
    if not isfinite(power) or not 0 < target_power <= power:
        raise ValueError("Need a known objective at least as high as the target")
    if max_tiles is not None and max_tiles < 1:
        raise ValueError("max_tiles must be positive")
    side = round(224 * power / target_power)
    w, h = slide.dimensions
    regular, flush, rescued = [], [], []
    for y in axis_starts(h, side):
        for x in axis_starts(w, side):
            region = Region(x, y, min(w, side), min(h, side), side)
            mask = tissue_mask(region.read(slide))
            if mask.mean() >= 0.10:
                # Preserve the original row-major bag before appending new margins.
                (flush if x % side or y % side else regular).append(region)
            elif x == 0 or y == 0 or x + side >= w or y + side >= h:
                # Keep the whole border field, including overlap. Its neighbor
                # can fail the threshold, leaving a sliver uncovered otherwise.
                if side != 224:
                    mask = tissue_mask(slide.read_region((x, y), 0, (region.width, region.height)))
                if mask.any():
                    rescued.append(region)
    candidates = regular + flush + rescued
    selected = candidates[:max_tiles]
    return selected, dict(
        tiler_version="5d.1", dimensions=slide.dimensions, total_candidate_tiles=len(candidates),
        selected_tiles=len(selected), coverage_complete=len(selected) == len(candidates),
        margin_rescue_tiles=len(rescued),
        mpp_x=mpp(slide, openslide.PROPERTY_NAME_MPP_X),
        mpp_y=mpp(slide, openslide.PROPERTY_NAME_MPP_Y),
    )


def extract_tiles(slide, max_tiles=None, target_power=20):
    """Convenience wrapper for the small synchronous benchmarks."""
    regions, _ = select_regions(slide, max_tiles, target_power)
    return [Tile(**vars(r), image=r.read(slide)) for r in regions]
