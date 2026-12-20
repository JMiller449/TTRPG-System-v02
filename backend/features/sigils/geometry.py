"""Derive sigil arrays by strict containment and measure each sigil separately."""
from math import radians, acos, atan2, cos, fsum, hypot, isclose, isfinite, sin, tau
from backend.state.models.sigil import SigilNode


def _within(distance: float, limit: float) -> bool:
    # Decimal grid coordinates can differ by a few ulps after subtraction.
    return distance <= limit or isclose(distance, limit, rel_tol=1e-14)


def discs(node: SigilNode) -> list[SigilNode]:
    """Use polar coordinates so dragging the owner cannot detach a rim."""
    result = [SigilNode("0", node.name, node.diameter, x=node.x, y=node.y)]
    for index, rim in enumerate(node.rim, 1):
        angle = radians(rim.angle % 360)
        result.append(SigilNode(str(index), node.name, rim.diameter,
                                x=node.x + node.diameter / 2 * cos(angle),
                                y=node.y + node.diameter / 2 * sin(angle)))
    return result


def _separate(a: SigilNode, b: SigilNode) -> bool:
    return not _within(hypot(a.x - b.x, a.y - b.y), (a.diameter + b.diameter) / 2)


def _encloses(core: SigilNode, shape: list[SigilNode]) -> bool:
    return all(not _within(core.diameter / 2,
                           hypot(core.x - d.x, core.y - d.y) + d.diameter / 2)
               for d in shape)


def validate_drawing(nodes: list[SigilNode]) -> list[list[SigilNode]]:
    """Only satellites may intersect their own core. Every other rim needs clearance."""
    if not nodes or len({n.id for n in nodes}) != len(nodes):
        raise ValueError("Each sigil requires a unique ID.")
    shapes = [discs(n) for n in nodes]
    for i, (node, shape) in enumerate(zip(nodes, shapes)):
        angles = sorted(r.angle % 360 for r in node.rim)
        for j, angle in enumerate(angles):
            if not isclose((angles[(j + 1) % len(angles)] - angle) % 360,
                           (360 / len(angles)) % 360, abs_tol=1e-8):
                raise ValueError(f"{node.name}: distribute satellites evenly around the core.")
        for j, satellite in enumerate(shape[1:], 1):
            if satellite.diameter >= node.diameter:
                raise ValueError(f"{node.name}: each satellite must be smaller than its core.")
            if any(not _separate(satellite, other) for other in shape[1:j]):
                raise ValueError(f"{node.name}: leave a gap between satellites.")
        for other in shapes[:i]:
            if _encloses(shape[0], other):
                left, right = shape[1:], other
            elif _encloses(other[0], shape):
                left, right = other[1:], shape
            else:
                left, right = shape, other
            if any(not _separate(a, b) for a in left for b in right):
                raise ValueError(f"Leave a gap between {node.name} and {other[0].name}. "
                                 "Only satellites may intersect their own core.")
    return shapes


def arrange(nodes: list[SigilNode]) -> None:
    shapes = validate_drawing(nodes)
    for node, shape in zip(nodes, shapes):
        node.area = _union(shape)
        node.multiplier = (node.diameter if not node.rim else
                           node.area * fsum(d.diameter for d in shape))
        if not isfinite(node.area) or not isfinite(node.multiplier) or node.multiplier <= 0:
            raise ValueError("Sigil power is outside the supported numeric range.")
        parents = [other for other in nodes if other.diameter > node.diameter
                   and _encloses(other, shape)]
        node.parent_id = min(parents, key=lambda n: n.diameter).id if parents else None

    # The first member remains the stable Action key even if a child was drawn first.
    roots: dict[str, str] = {}
    for n in sorted(nodes, key=lambda n: -n.diameter):
        roots[n.id] = roots[n.parent_id] if n.parent_id else n.id
    keys: dict[str, str] = {}
    for n in nodes:
        n.group_id = keys.setdefault(roots[n.id], n.id)


def layout(nodes: list[SigilNode]) -> None:
    """Recover pre-v61 contact groups only when migrating an old drawing."""
    if not nodes or len({n.id for n in nodes}) != len(nodes):
        raise ValueError("Each circle requires a unique ID.")
    roots = list(range(len(nodes)))

    def root(i: int) -> int:
        while roots[i] != i:
            roots[i] = roots[roots[i]]
            i = roots[i]
        return i

    for i, a in enumerate(nodes):
        a.parent_id = None
        diameter = float("inf")
        for j, b in enumerate(nodes):
            if i == j:
                continue
            distance = hypot(a.x - b.x, a.y - b.y)
            if _within(distance, (a.diameter + b.diameter) / 2):
                u, v = root(i), root(j)
                roots[max(u, v)] = min(u, v)
            if a.diameter < b.diameter < diameter and _within(distance, (b.diameter - a.diameter) / 2):
                a.parent_id, diameter = b.id, b.diameter

    groups: dict[int, list[SigilNode]] = {}
    for i, node in enumerate(nodes):
        groups.setdefault(root(i), []).append(node)
    for group in groups.values():
        area = _union(group)
        if not isfinite(area) or area <= 0:
            raise ValueError("Circle area is outside the supported numeric range.")
        for node in group:
            node.group_id = group[0].id
            node.area = area
            node.multiplier = node.diameter * (area if len(group) > 1 else 1)
            if not isfinite(node.multiplier):
                raise ValueError("Sigil power is outside the supported numeric range.")


def _union(group: list[SigilNode]) -> float:
    # Green's theorem on the uncovered arcs. Translate to a nearby origin
    # before integration and count identical boundaries only once.
    contributions: list[float] = []
    for i, a in enumerate(group):
        if a.parent_id:
            continue
        r = a.diameter / 2
        x, y = a.x - group[0].x, a.y - group[0].y
        covered: list[tuple[float, float]] = []
        for j, b in enumerate(group):
            if i == j or b.parent_id:
                continue
            dx, dy = b.x - a.x, b.y - a.y
            d, s = hypot(dx, dy), b.diameter / 2
            if d == 0 and r == s and j < i:
                covered = [(0, tau)]
                break
            if d >= r + s or d <= abs(r - s):
                continue
            angle = atan2(dy, dx)
            span = acos(max(-1, min(1, (d*d + r*r - s*s) / (2*d*r))))
            start, end = (angle - span) % tau, (angle + span) % tau
            covered.extend([(start, end)] if start <= end else [(0, end), (start, tau)])
        left = 0.0
        for right, end in sorted(covered) + [(tau, tau)]:
            if right > left:
                contributions.append(r / 2 * (
                    r * (right - left) + x * (sin(right) - sin(left))
                    + y * (cos(left) - cos(right))))
            left = max(left, end)
    return fsum(contributions)
