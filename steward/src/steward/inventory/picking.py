"""Shared collision geometry for Isaac Sim and the Steward perception model (meters)."""

BASKET = "/World/Factory/order_basket"
TABLES = {"/World/Factory/basket_table": -1.26, "/World/Factory/delivery_table": 1.26}


def parts():
    """Root position, display color, and (local center, full size) boxes."""
    for path, x in TABLES.items():
        color = (.62, .56, .40) if x < 0 else (.04, .28, .75)
        legs = [((u, v, .35), (.05, .05, .70)) for u in (-.29, .29) for v in (-.24, .24)]
        yield path, (x, -.75, 0), color, [((0, 0, .72), (.68, .58, .04)), *legs]
    yield BASKET, (-1.26, -.75, .833), (1., .22, .015), [
        ((0, 0, -.082), (.46, .38, .016)),
        *(((x, 0, .008), (.016, .38, .164)) for x in (-.222, .222)),
        *(((0, y, .008), (.428, .016, .164)) for y in (-.182, .182)),
    ]


def add_usd(stage):
    from pxr import Gf, UsdGeom, UsdPhysics

    for path, position, color, boxes in parts():
        root = UsdGeom.Xform.Define(stage, path)
        root.AddTranslateOp().Set(Gf.Vec3d(*position))
        if path == BASKET:
            UsdPhysics.RigidBodyAPI.Apply(root.GetPrim())
            UsdPhysics.MassAPI.Apply(root.GetPrim()).CreateMassAttr(.45)
        for i, (center, size) in enumerate(boxes):
            cube = UsdGeom.Cube.Define(stage, f"{path}/part_{i}")
            cube.CreateSizeAttr(1.)
            cube.AddTranslateOp().Set(Gf.Vec3d(*center))
            cube.AddScaleOp().Set(Gf.Vec3f(*size))
            cube.CreateDisplayColorAttr([Gf.Vec3f(*color)])
            UsdPhysics.CollisionAPI.Apply(cube.GetPrim())


def add_mjcf(world):
    from xml.etree.ElementTree import SubElement

    def vec(values):
        return " ".join(map(str, values))

    for path, position, color, boxes in parts():
        parent = world
        if path == BASKET:
            parent = SubElement(world, "body", name=path, pos=vec(position))
            SubElement(parent, "joint", type="free", name=path + "::free")
        for i, (center, size) in enumerate(boxes):
            if path != BASKET:
                center = [x + y for x, y in zip(position, center)]
            SubElement(parent, "geom", type="box", name=f"{path}/part_{i}", pos=vec(center),
                       size=vec(x / 2 for x in size), rgba=vec((*color, 1)))
