"""Convert the RobotAgentBench guest-visit objects using Steward's USD environment."""

from __future__ import annotations

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdUtils

from steward.assets.usd import import_usd


def prepare(source: Path, output: Path, *, package_mesh: bool = False) -> None:
    """Import a task object, optionally giving the source package mesh a rigid collision box."""
    _, _, unresolved = UsdUtils.ComputeAllDependencies(str(source))
    missing_geometry = [path for path in unresolved if Path(path).suffix.lower() not in {".jpg", ".png"}]
    if missing_geometry:
        raise ValueError(f"{source} has unresolved geometry or composition dependencies: {missing_geometry}")
    stage = Usd.Stage.Open(str(source))
    if not stage:
        raise ValueError(f"Cannot open USD stage {source}")
    stage = Usd.Stage.Open(stage.Flatten())
    for prim in stage.Traverse():
        texture = prim.GetAttribute("inputs:file")
        if texture and texture.GetTypeName() == Sdf.ValueTypeNames.Asset:
            value = texture.Get()
            if value and value.path and not value.resolvedPath:
                print(f"{source.name}: omitted unavailable renderer texture {value.path}", flush=True)
                texture.Block()
    if package_mesh:
        body = stage.GetDefaultPrim()
        UsdPhysics.RigidBodyAPI.Apply(body)
        mass = UsdPhysics.MassAPI.Apply(body)
        weight = 0.08
        width, depth, height = 0.205, 0.056, 0.135
        mass.CreateMassAttr(weight)
        mass.CreateCenterOfMassAttr(Gf.Vec3f(0, 0, height / 2))
        mass.CreateDiagonalInertiaAttr(Gf.Vec3f(
            weight * (depth**2 + height**2) / 12,
            weight * (width**2 + height**2) / 12,
            weight * (width**2 + depth**2) / 12,
        ))
        collision = UsdGeom.Cube.Define(stage, body.GetPath().AppendChild("collisionBox"))
        collision.CreateSizeAttr(1)
        collision.AddTranslateOp().Set(Gf.Vec3d(0, 0, height / 2))
        collision.AddScaleOp().Set(Gf.Vec3f(width, depth, height))
        collision.CreateVisibilityAttr(UsdGeom.Tokens.invisible)
        UsdPhysics.CollisionAPI.Apply(collision.GetPrim())
    with TemporaryDirectory(prefix="steward-host-guests-usd-") as work:
        normalized = Path(work) / "asset.usda"
        stage.GetRootLayer().Export(str(normalized))
        import_usd(normalized, output, bound_mass=0.005, bound_inertia=1e-7)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path, help="RobotAgentBench libraries/current_assets/all_assets")
    parser.add_argument("output", type=Path, help="directory for the four converted assets")
    parser.add_argument("--oreo-pack", type=Path, help="optional alternate oreo_gf_pack/asset.usda")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output directory")
    for name in ("sprite_c1", "oreo_gf", "book_red", "grapefruit_can"):
        alternate = name == "oreo_gf" and args.oreo_pack is not None
        source = args.oreo_pack if alternate else args.assets / name / "asset.usda"
        prepare(source.resolve(), args.output / name, package_mesh=alternate)


if __name__ == "__main__":
    main()
