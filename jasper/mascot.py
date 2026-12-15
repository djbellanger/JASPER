"""JASPER's mascot: the A of JASPER as a square A with smooth, continuous corners, wearing a collar and tie.
No face. Cyan A, amber tie. Drawn in a 120 x 132 box.

    shapes()   -> {"a": [outline, window], "collar": [...], "knot": [...], "tie": [...]}, each a list of points
    svg()      -> the SVG markup. The phone's intro.html carries a copy: run `python3 -m jasper.mascot` to print it.
"""
import math

BOX = (120, 132)
COLORS = {"a": "#4FD1FF", "collar": "#E6F1FF", "tie": "#FFC857", "knot": "#E0A93C"}
TIE_PIVOT = (60, 89)       # the knot: the tie swings from here


def smooth(pts, radii, n=4.2, steps=12, reach=1.35):
    """The polygon with each corner replaced by a superellipse curve, which eases into the straight edges
    (a continuous-curvature corner) instead of meeting them like a circle does. reach stretches the curve
    along each edge."""
    out = []
    k = len(pts)
    for i in range(k):
        p0, v, p1 = pts[i - 1], pts[i], pts[(i + 1) % k]
        d0 = (v[0] - p0[0], v[1] - p0[1])
        l0 = math.hypot(*d0)
        d0 = (d0[0] / l0, d0[1] / l0)
        d1 = (p1[0] - v[0], p1[1] - v[1])
        l1 = math.hypot(*d1)
        d1 = (d1[0] / l1, d1[1] / l1)
        r = min(radii[i] * reach, l0 / 2, l1 / 2)
        for s in range(steps + 1):
            th = s / steps * math.pi / 2
            u = 1 - math.sin(th) ** (2 / n)       # from the incoming edge (u=1) ...
            w = 1 - math.cos(th) ** (2 / n)       # ... to the outgoing edge (w=1)
            out.append((v[0] - d0[0] * r * u + d1[0] * r * w, v[1] - d0[1] * r * u + d1[1] * r * w))
    return out


def shapes():
    outline = smooth([(14, 8), (106, 8), (106, 124), (82, 124), (82, 92), (38, 92), (38, 124), (14, 124)],
                     [24, 24, 6, 6, 7, 7, 6, 6])
    window = smooth([(38, 30), (38, 70), (82, 70), (82, 30)], [9, 9, 9, 9])
    collar = [smooth([(45, 81), (60, 81), (60, 87), (52, 92)], [1.2, 0.5, 0.5, 1.2]),
              smooth([(60, 81), (75, 81), (68, 92), (60, 87)], [0.5, 1.2, 1.2, 0.5])]
    knot = smooth([(54, 85), (66, 85), (64, 94), (56, 94)], [1.6, 1.6, 1.2, 1.2])
    tie = smooth([(56.5, 93), (63.5, 93), (68.5, 107), (60, 115), (51.5, 107)], [0.8, 0.8, 2.2, 2.0, 2.2])
    return {"a": [outline, window], "collar": collar, "knot": [knot], "tie": [tie]}


def _d(pts):
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"


def svg():
    s = shapes()
    return (f'<svg class="mascot" viewBox="0 0 {BOX[0]} {BOX[1]}" aria-hidden="true">'
            f'<path fill="{COLORS["a"]}" fill-rule="evenodd" d="{"".join(_d(p) for p in s["a"])}"/>'
            f'<path fill="{COLORS["collar"]}" d="{"".join(_d(p) for p in s["collar"])}"/>'
            f'<g class="tie"><path fill="{COLORS["tie"]}" d="{_d(s["tie"][0])}"/>'
            f'<path fill="{COLORS["knot"]}" d="{_d(s["knot"][0])}"/></g></svg>')


if __name__ == "__main__":
    print(svg())
