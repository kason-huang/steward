"""Convert the composed RobotAgentBench host_guests Episode 1 USD into a Steward scene bundle."""

from __future__ import annotations

import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
import struct

import numpy as np
from PIL import Image
from pxr import Sdf, Usd, UsdGeom, UsdPhysics, UsdShade

from steward.math3d import quat_from_matrix, quat_from_yaw
from steward.scene.schema import Entity, Joint, Link, RigidTree, SceneState, exact, pose, primitive


ROOM = "/World/Background/TThreeZones33"
ASSETS = "/World/Assets"
EPISODE = "/World/RoomEpisode"
FIXTURES = {
    "Sofa": ("sofa", "sofa"),
    "CoffeeTable": ("coffee-table", "table"),
    "SmallCoffeeTable": ("side-table", "side_table"),
    "Shelf": ("snack-shelf", "shelf"),
    "WoodenTray": ("wooden-tray", "tray"),
}
PRODUCTS = {
    "sprite_c1": ("sprite", "sprite", 0.355),
    "oreo_gf": ("oreo", "oreo", 0.08),
    "book_red": ("book", "book", 0.24),
    "grapefruit_can": ("grapefruit-can", "grapefruit_can", 0.355),
}
CUBE_CORNERS = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
CUBE_QUADS = np.array([[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1],
                       [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]])


def slug(value: str) -> str:
    """Map USD identifiers to stable Steward entity names."""
    return re.sub(r"_+", "-", value).lower()


class Conversion:
    """Collect authored visual geometry and convert collision surfaces into MuJoCo geoms."""

    def __init__(self, stage: Usd.Stage, source: Path, output: Path):
        self.stage = stage
        self.source = source
        self.output = output
        self.transforms = UsdGeom.XformCache()
        self.bounds = UsdGeom.BBoxCache(0, ["default", "render", "proxy"])
        self.entities: list[Entity] = []
        self.visual_count = 0

    @lru_cache(maxsize=None)
    def appearance(self, material_path: str) -> tuple[tuple[float, ...], str | None]:
        """Recover the bound diffuse image or colour from a PreviewSurface or MDL material."""
        rgba = (0.68, 0.65, 0.61, 1.0)
        texture = None
        if material_path:
            material = self.stage.GetPrimAtPath(material_path)
            colors = ("inputs:diffuseColor", "inputs:diffuse_color_constant", "inputs:base_color_constant",
                      "inputs:base_color", "inputs:albedo")
            texture_keys = {"inputs:file", "inputs:diffuse_texture", "inputs:base_color_texture",
                            "inputs:base_color_map", "inputs:albedo_texture"}
            for shader in Usd.PrimRange(material):
                if not shader.IsA(UsdShade.Shader):
                    continue
                for key in colors:
                    value = shader.GetAttribute(key).Get()
                    if isinstance(value, (tuple, list)) or hasattr(value, "GetLength"):
                        if len(value) == 3:
                            rgba = tuple(max(0.0, min(1.0, float(c))) for c in value) + (1.0,)
                            break
                for attr in shader.GetAttributes():
                    if attr.GetName() not in texture_keys or attr.GetTypeName() != Sdf.ValueTypeNames.Asset:
                        continue
                    value = attr.Get()
                    if not value or not value.path:
                        continue
                    image_path = Path(value.resolvedPath or value.path)
                    if not image_path.is_absolute() or not image_path.is_file():
                        image_path = self.source.parent / "textures" / Path(value.path).name
                    if image_path.is_file():
                        texture = self.copy_texture(image_path)
                        break
                if texture:
                    break
        return rgba, texture

    @lru_cache(maxsize=None)
    def copy_texture(self, source: Path) -> str:
        """Write a bounded-size PNG that MuJoCo and its Web Viewer can load."""
        with source.open("rb") as data:
            name = hashlib.file_digest(data, "sha256").hexdigest() + ".png"
        target = self.output / "textures" / name
        with Image.open(source) as image:
            image.thumbnail((1024, 1024))
            image.convert("RGB").save(target)
        return f"textures/{name}"

    def box_bounds(self, prim: Usd.Prim) -> tuple[np.ndarray, np.ndarray]:
        bounds = self.bounds.ComputeWorldBound(prim).ComputeAlignedRange()
        return np.array(bounds.GetMin()), np.array(bounds.GetMax())

    def visuals(self, prim: Usd.Prim, origin: np.ndarray) -> list[dict]:
        """Export visible USD faces in the entity frame, keeping material subsets and UV seams."""
        groups: dict[tuple[tuple[float, ...], str | None], list[np.ndarray]] = defaultdict(list)
        primitives = []
        for part in Usd.PrimRange(prim, Usd.TraverseInstanceProxies()):
            if not part.IsA(UsdGeom.Gprim):
                continue
            imageable = UsdGeom.Imageable(part)
            if imageable.ComputeVisibility() == UsdGeom.Tokens.invisible or imageable.ComputePurpose() in ("proxy", "guide"):
                continue
            matrix = np.asarray(self.transforms.GetLocalToWorldTransform(part))
            if part.IsA(UsdGeom.Cylinder) or part.IsA(UsdGeom.Sphere):
                scale = np.linalg.norm(matrix[:3, :3], axis=1)
                rotation = (matrix[:3, :3] / scale[:, None]).T
                at = pose((matrix[3, :3] - origin).tolist(), quat_from_matrix(rotation))
                material = UsdShade.MaterialBindingAPI(part).ComputeBoundMaterial()[0]
                rgba, _ = self.appearance(str(material.GetPath()))
                if part.IsA(UsdGeom.Cylinder):
                    cylinder = UsdGeom.Cylinder(part)
                    axis = ("X", "Y", "Z").index(cylinder.GetAxisAttr().Get())
                    if axis != 2:
                        order = [(axis + step) % 3 for step in (1, 2, 0)]
                        at["q"] = quat_from_matrix(rotation[:, order])
                    radius = cylinder.GetRadiusAttr().Get() * max(np.delete(scale, axis))
                    geom = primitive("cylinder", [radius, cylinder.GetHeightAttr().Get() * scale[axis]], at)
                else:
                    radius = UsdGeom.Sphere(part).GetRadiusAttr().Get()
                    geom = primitive("ellipsoid", (2 * radius * scale).tolist(), at)
                primitives.append({**geom, "rgba": list(rgba)})
                continue
            if part.IsA(UsdGeom.Cube):
                vertices = CUBE_CORNERS * (UsdGeom.Cube(part).GetSizeAttr().Get() / 2)
                faces = CUBE_QUADS.reshape(-1)
                counts = np.full(6, 4)
                uv = None
            elif part.IsA(UsdGeom.Mesh):
                mesh = UsdGeom.Mesh(part)
                vertices = np.asarray(mesh.GetPointsAttr().Get())
                faces = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
                counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get())
                uv = self.usd_uv(part, faces, counts)
            else:
                continue
            if not vertices.size or not faces.size:
                continue
            xyz = vertices @ matrix[:3, :3] + matrix[3, :3] - origin
            binding = UsdShade.MaterialBindingAPI(part)
            face_material = [str(binding.ComputeBoundMaterial()[0].GetPath())] * len(counts)
            for subset in binding.GetMaterialBindSubsets():
                material = str(UsdShade.MaterialBindingAPI(subset.GetPrim()).ComputeBoundMaterial()[0].GetPath())
                for index in subset.GetIndicesAttr().Get():
                    if 0 <= index < len(face_material):
                        face_material[index] = material
            left_handed = part.GetAttribute("orientation").Get() == "leftHanded"
            flip = (np.linalg.det(matrix[:3, :3]) < 0) != left_handed
            corners: dict[str, list[list[int]]] = defaultdict(list)
            start = 0
            for n, material in zip(counts, face_material, strict=True):
                for index in range(start + 1, start + n - 1):
                    corners[material].append([start, index + int(flip), index + int(not flip)])
                start += n
            for material, triangles in corners.items():
                indices = np.asarray(triangles).reshape(-1)
                rgba, texture = self.appearance(material)
                values = xyz[faces[indices]]
                if uv is not None and texture:
                    values = np.column_stack((values, uv[indices]))
                else:
                    texture = None
                groups[(rgba, texture)].append(values.astype("<f4"))
        return primitives + [geom for (rgba, texture), meshes in groups.items()
                if (geom := self.write_mesh(np.concatenate(meshes), rgba, texture)) is not None]

    @staticmethod
    def usd_uv(part: Usd.Prim, faces: np.ndarray, counts: np.ndarray) -> np.ndarray | None:
        """Expand USD vertex or face-varying texture coordinates to face corners."""
        primvars = UsdGeom.PrimvarsAPI(part)
        for name in ("st", "uv", "st0"):
            coord = primvars.GetPrimvar(name)
            if not coord or not coord.HasValue():
                continue
            uv = np.asarray(coord.ComputeFlattened())
            mode = coord.GetInterpolation()
            if mode == "faceVarying" and len(uv) == len(faces):
                return uv[:, :2]
            if mode in ("vertex", "varying") and faces.size and len(uv) > int(faces.max()):
                return uv[faces, :2]
            if mode == "uniform" and len(uv) == len(counts):
                return np.repeat(uv[:, :2], counts, axis=0)
        return None

    def write_mesh(self, triangles: np.ndarray, rgba: tuple[float, ...], texture: str | None) -> dict | None:
        """Write UV-aware MuJoCo binary meshes with content-hashed paths."""
        xyz = triangles[:, :3].reshape(-1, 3, 3)
        area = np.linalg.norm(np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0]), axis=1)
        keep = np.repeat(area > 1e-10, 3)
        if not keep.any():
            return None
        vertices, inverse = np.unique(triangles[keep], return_inverse=True, axis=0)
        if len(vertices) < 4:
            return None
        tex_count = len(vertices) if texture else 0
        content = (struct.pack("<4i", len(vertices), 0, tex_count, len(inverse) // 3)
                   + np.ascontiguousarray(vertices[:, :3], dtype="<f4").tobytes()
                   + (np.ascontiguousarray(vertices[:, 3:], dtype="<f4").tobytes() if texture else b"")
                   + inverse.astype("<i4").tobytes())
        name = hashlib.sha256(content).hexdigest() + ".msh"
        (self.output / "meshes" / name).write_bytes(content)
        self.visual_count += 1
        geom = {"kind": "mesh", "ref": f"meshes/{name}", "pose": pose(), "rgba": list(rgba),
                "surfaceMesh": True}
        if texture:
            geom["textureRef"] = texture
        return geom

    @staticmethod
    def collider(lo: np.ndarray, hi: np.ndarray, origin: np.ndarray) -> dict:
        return primitive("box", np.maximum(hi - lo, 0.002).tolist(), pose(((lo + hi) / 2 - origin).tolist()))

    def room(self, manifest: dict) -> None:
        """Build a contiguous collision floor and retain individually hideable source walls."""
        house = self.stage.GetPrimAtPath(ROOM)
        floor = house.GetChild("Floor")
        origin = np.zeros(3)
        poly = np.asarray(manifest["overview"]["floors"][0])
        x0, y0 = poly.min(axis=0)
        x1, y1 = poly.max(axis=0)
        kitchen_left, joint_y = poly[1]
        kitchen_right = poly[3, 0]
        floor_pieces = [(np.array([x0, y0, -0.08]), np.array([x1, joint_y, 0])),
                        (np.array([kitchen_left, joint_y, -0.08]), np.array([kitchen_right, y1, 0]))]
        links = [Link("floor", "floor", geometry={"visual": self.visuals(floor, origin),
                                                  "collision": [self.collider(*box, origin) for box in floor_pieces]})]
        joints = []
        for part in house.GetChildren():
            if part == floor:
                continue
            lo, hi = self.box_bounds(part)
            if np.any(hi < lo):
                continue
            mid = (lo + hi) / 2
            at = np.array([mid[0], mid[1], 0])
            name = slug(part.GetName())
            if "wall" not in name:
                links[0].geometry["visual"].extend(self.visuals(part, origin))
                continue
            links.append(Link(name, name, geometry={"visual": self.visuals(part, at),
                                                   "collision": [self.collider(lo, hi, at)]}))
            joints.append(Joint(f"{name}-mount", "floor", name, exact("fixed"), exact(pose(at.tolist())),
                                exact([]), exact([])))
        self.entities.append(Entity("w:room", "environment", exact("building"), exact(pose()),
                                    RigidTree(exact("fixed"), links, joints)))

    def entity(self, prim: Usd.Prim, entity_id: str, category: str, mass: float | None,
               collision_boxes: list[tuple[np.ndarray, np.ndarray]] | None = None) -> None:
        """Preserve the USD world placement and construct task-appropriate contact surfaces."""
        lo, hi = self.box_bounds(prim)
        if not np.isfinite(lo).all() or np.any(hi <= lo):
            return
        origin = np.array([*(lo[:2] + hi[:2]) / 2, lo[2]])
        collision = [self.collider(a, b, origin) for a, b in (collision_boxes if collision_boxes is not None else [(lo, hi)])]
        if category == "tray":
            # The USD tray mesh is concave. Use a floor and four narrow rims at original extents.
            rim = 0.012
            top = hi.copy()
            top[2] = lo[2] + 0.005
            collision = [self.collider(lo, top, origin)]
            for axis in (0, 1):
                near, far = hi.copy(), lo.copy()
                near[axis], far[axis] = lo[axis] + rim, hi[axis] - rim
                collision.extend((self.collider(lo, near, origin), self.collider(far, hi, origin)))
        thin = not collision
        visual = self.visuals(prim, origin)
        if not (visual or collision):
            return
        link = Link("body", category, geometry={"visual": visual, "collision": collision},
                    inertial=exact({"mass": mass}) if mass is not None else None,
                    material=exact({"friction": 1.0}),
                    affordances=[exact("graspable")] if mass is not None else
                    ([exact("support-surface")] if category in ("side_table", "table", "sofa", "shelf") else []))
        root = "free" if mass is not None and not thin else "fixed"
        self.entities.append(Entity(f"w:{entity_id}", "object", exact(category), exact(pose(origin.tolist())),
                                    RigidTree(exact(root), [link], [])))

    def build(self, manifest: dict) -> dict:
        self.room(manifest)
        episode_objects = {o["path"]: o for o in manifest["objects"]}
        furniture = {v["path"] for v in manifest["overview"]["furniture"]}
        for group in (ASSETS, EPISODE, "/World/Background/Shell", "/World/Background/Lights"):
            for prim in self.stage.GetPrimAtPath(group).GetChildren():
                if prim.IsA(UsdShade.Material):
                    continue
                name = prim.GetName()
                if name == "ConstructorKitchen":
                    # A single box encloses the walkway inside the L-shaped kitchen.
                    for cabinet in prim.GetChild("MetricScale").GetChildren():
                        boxes = [self.box_bounds(p) for p in Usd.PrimRange(cabinet)
                                 if p.IsA(UsdGeom.Mesh) and p.HasAPI(UsdPhysics.CollisionAPI)
                                 and p.GetName() in ("Body", "Worktop")]
                        self.entity(cabinet, f"kitchen-{slug(cabinet.GetName())}", "cabinet", None, boxes)
                    continue
                item = episode_objects.get(str(prim.GetPath()), {})
                entity_id, category = FIXTURES.get(name, (slug(name), item.get("id", slug(name))))
                mass = None
                if item.get("id") in PRODUCTS:
                    entity_id, category, mass = PRODUCTS[item["id"]]
                elif name == "WoodenTray":
                    mass = 0.45
                elif name.startswith(("Selected_", "Shelf_tier")):
                    mass = 0.12
                collision = None
                if name == "Shelf":
                    collision = [self.box_bounds(p) for p in Usd.PrimRange(prim)
                                 if p.IsA(UsdGeom.Cube) and p.HasAPI(UsdPhysics.CollisionAPI)]
                elif name == "Sofa":
                    lo, hi = self.box_bounds(prim)
                    seat_high = hi.copy()
                    seat_high[2] = 0.462
                    back_low, back_high = lo.copy(), hi.copy()
                    back_high[1] = lo[1] + 0.18
                    collision = [(lo, seat_high), (back_low, back_high)]
                elif name == "Tablecloth" or group.endswith("/Lights"):
                    collision = []
                elif name == "CoatRack":
                    collision = [self.box_bounds(prim.GetChild("MainTrunk"))]
                elif group == ASSETS and str(prim.GetPath()) not in furniture and name not in (
                    "GrandPianoAndBench17", "CoatRack", "PantrySlidingDoor", "HouseEntryDoor",
                ):
                    collision = []
                self.entity(prim, entity_id, category, mass, collision)
        root = np.asarray(self.transforms.GetLocalToWorldTransform(self.stage.GetPrimAtPath("/World/Robot")))
        yaw = math.atan2(root[0, 1], root[0, 0])
        with self.source.open("rb") as data:
            usd_sha = hashlib.file_digest(data, "sha256").hexdigest()
        return {"scene": SceneState(mode="world", entities=self.entities).to_dict(),
                "provenance": {"episode": manifest["episode_id"], "layoutId": manifest["layout_id"],
                               "usdSha256": usd_sha,
                               "spawn": pose(root[3, :3].tolist(), quat_from_yaw(yaw)),
                               "visualMeshes": self.visual_count}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="restored USD file with adjacent manifest.json, or its composed export directory")
    parser.add_argument("output", type=Path, help="new output directory for the MuJoCo scene bundle")
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    if source.is_dir():
        source /= "room.usdc"
    manifest = json.loads(source.with_name("manifest.json").read_text(encoding="utf-8"))
    if manifest.get("episode_id") != "host_guests_seed001" or manifest.get("layout_id") != 43:
        parser.error("expected the restored host_guests Episode 1, layout 43")
    stage = Usd.Stage.Open(str(source))
    if not stage or not stage.GetPrimAtPath(ROOM):
        parser.error("the composed USD is missing the original room")
    output.mkdir(parents=True)
    (output / "meshes").mkdir()
    (output / "textures").mkdir()
    result = Conversion(stage, source, output).build(manifest)
    (output / "scene.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["provenance"], ensure_ascii=False))


if __name__ == "__main__":
    main()
