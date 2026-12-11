"""Register a genuinely top-down, low-profile turret head on an elevated-view base."""
import math
from dataclasses import dataclass

from PIL import Image, ImageEnhance


@dataclass(frozen=True)
class PlanarView:
    """Affine map from source artwork pixels to the registered game canvas (+Y down)."""
    a: float
    b: float
    c: float
    d: float
    tx: float
    ty: float

    def point(self, pixel):
        x, y = pixel
        return self.a*x + self.b*y + self.tx, self.c*x + self.d*y + self.ty

    def paint(self, art, canvas_size, thickness=0, brightness=1):
        """Rasterize with a downward material edge. The returned layer has transparency."""
        det = self.a*self.d - self.b*self.c
        xx, xy, yx, yy = self.d/det, -self.b/det, -self.c/det, self.a/det
        high = (canvas_size[0]*2, canvas_size[1]*2)
        inverse = (xx/2, xy/2, -xx*self.tx-xy*self.ty,
                   yx/2, yy/2, -yx*self.tx-yy*self.ty)
        surface = art.convert("RGBA").transform(high, Image.Transform.AFFINE, inverse,
                                                Image.Resampling.BICUBIC)
        if brightness != 1:
            surface = ImageEnhance.Brightness(surface).enhance(brightness)
        if thickness > 0:
            edge = ImageEnhance.Brightness(surface).enhance(.53)
            layer = Image.new("RGBA", high)
            for dy in range(round(thickness*2), 0, -1):
                layer.alpha_composite(edge, (0, dy))
            layer.alpha_composite(surface)
            surface = layer
        return surface.resize(canvas_size, Image.Resampling.LANCZOS)


def register_head(source_pivot, mount, screen_degrees, scale, depth_ratio, *,
                  travel=0, lift=0, length=1, span=1):
    """Point a top-down +X head at a *screen* sector by undoing camera foreshortening.

    scale is game pixels per artwork pixel. travel is measured along the head in
    unprojected game pixels; lift is measured upward on screen. Use the same view
    to paint the head and to map the position of loaded ammunition or an effect.
    """
    if not all(math.isfinite(v) for v in (*source_pivot, *mount, screen_degrees, scale,
                                          depth_ratio, travel, lift, length, span)):
        raise ValueError("Las coordenadas y la proyección deben ser finitas")
    if not (0 < depth_ratio <= 1 and scale > 0 and length > 0 and span > 0):
        raise ValueError("Revisá escala, profundidad y dimensiones del cabezal")
    screen = math.radians(screen_degrees)
    yaw = math.atan2(math.sin(screen)/depth_ratio, math.cos(screen))
    cos, sin = math.cos(yaw), math.sin(yaw)
    a, b = scale*length*cos, -scale*span*sin
    c, d = scale*length*sin*depth_ratio, scale*span*cos*depth_ratio
    px, py = source_pivot
    tx = mount[0] + travel*cos - a*px - b*py
    ty = mount[1] + travel*sin*depth_ratio - lift - c*px - d*py
    return PlanarView(a, b, c, d, tx, ty)
