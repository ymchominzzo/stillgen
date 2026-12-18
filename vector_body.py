#!/usr/bin/env python3
"""vector_body — vector-sum body deformation for stillgen.

Human-body deformation generation needs more than joint dots: a pose
is a chain of bone offset vectors, a squash/stretch is a weighted
sum of deformation field vectors, and a body surface patch is a
face spanned by two vectors. All three are the same operation —
vector sum — under the conventions choreo ``steel_parallel``
established (FK level batches, weighted field deformation,
``face_from_vectors`` u/v span with cross-product normal/area).
This module reuses those conventions inside stillgen; it does not
import choreo (separate repo, separate install).

What it connects to:

- ``to_skeleton(decl)`` turns a vector declaration into the plain
  skeleton dict ``stillgen.validate_skeleton`` /
  ``compile_request`` already consume (normalised joints, edges,
  contacts, bone ratios, strength). The vector layer is the
  producer; the skeleton condition stays the consumer.
- ``validate_vector_body(decl)`` judges the declaration itself
  (verdict/1): chain resolution, joints in frame after FK and
  deformation, declared bone ratios vs geometry, contact-pair
  distances, degenerate surface faces, deformation magnitude.
- ``compile_vector_fragments(decl)`` translates proportions,
  deformation and contacts into visual wording for the prompt,
  recording every quantisation in ``unsupported`` (same loss
  concept as ``stillgen.compile_request``).

Declaration shape::

    {
      "root": [x, y],                       # normalised frame, y up
      "joints": {name: {"parent": name|None,
                        "offset": [dx, dy]}},   # bone vector
      "deform_fields": [{"center": [x, y], "vector": [dx, dy],
                         "radius": r, "falloff": 1.0,
                         "label": "squash"}],
      "faces": [{"name": "torso", "origin_joint": "hip",
                 "u_joint": "shoulder_l", "v_joint": "shoulder_r"}
                | {"name": ..., "origin": [x, y],
                   "u": [dx, dy], "v": [dx, dy]}],
      "contacts": [["wrist", "blade_mid"], ...],   # pairs that meet
      "bone_ratios": {"upperarm": 0.8},   # vs longest bone, scale-free
      "strength": 0.8,
    }

Limits, stated plainly: this judges and translates a declaration.
It does not render, does not call a model, and does not claim a
generation tool honours the skeleton condition, the deformation
field, or the surface patch. Thresholds below are assumed values,
labelled wherever they surface. 2D normalised frame space only —
depth, occlusion and true 3D proportion are outside this layer.
"""

import math

SCHEMA = "stillgen-vector/1"
# Assumed defaults, labelled as such wherever they surface.
CONTACT_TOLERANCE = 0.03     # normalised frame units, assumed
MAX_DEFORM = 0.15            # normalised frame units, assumed
BONE_RATIO_TOLERANCE = 0.25  # relative, assumed (same as stillgen)


# ---------------------------------------------------------------- vectors
# Same conventions as choreo steel_parallel: tuples, vsum is the one
# operation skeleton, deformation and faces share.

def vadd(a, b):
    return tuple(x + y for x, y in zip(a, b))


def vsub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def vscale(a, s):
    return tuple(x * s for x in a)


def vdot(a, b):
    return sum(x * y for x, y in zip(a, b))


def vcross_z(a, b):
    """2D cross product (z component): signed area of the u/v span."""
    return a[0] * b[1] - a[1] * b[0]


def vnorm(a):
    return math.sqrt(vdot(a, a))


def vsum(vectors):
    out = (0.0, 0.0)
    for v in vectors:
        out = vadd(out, v)
    return out


# ---------------------------------------------------------------- verdict

def _lint(rule, ok, severity, detail):
    return {"rule": rule, "ok": bool(ok), "severity": severity,
            "detail": detail}


def _verdict(lint, extra=None):
    errors = [i for i in lint if not i["ok"] and i["severity"] == "error"]
    warnings = [i for i in lint
                if not i["ok"] and i["severity"] == "warning"]
    out = {"schema": "verdict/1", "tool": "stillgen",
           "passed": not errors, "lint": lint,
           "errors": errors, "warnings": warnings}
    if extra:
        out.update(extra)
    return out


# ------------------------------------------------------- skeleton (FK levels)

def level_batches(joints):
    """Group joint names by tree depth (steel_parallel convention).
    Same-depth joints share ancestors only, so one depth is one
    parallel level. Raises ValueError on unknown parent or cycle."""
    depth = {}

    def depth_of(name, seen):
        if name in depth:
            return depth[name]
        if name in seen:
            raise ValueError("joint cycle at %s" % name)
        parent = joints[name].get("parent")
        if parent is None:
            depth[name] = 0
        elif parent not in joints:
            raise ValueError("joint %s unknown parent %s" % (name, parent))
        else:
            depth[name] = depth_of(parent, seen | {name}) + 1
        return depth[name]

    for name in joints:
        depth_of(name, set())
    levels = {}
    for name in joints:  # declaration order inside a level
        levels.setdefault(depth[name], []).append(name)
    return [levels[d] for d in sorted(levels)]


def forward_kinematics(joints, root=(0.0, 0.0)):
    """Joint position = root + sum of bone offset vectors along its
    chain, computed level by level. Returns (positions, levels)."""
    levels = level_batches(joints)
    positions = {}
    for level in levels:
        for name in level:
            parent = joints[name].get("parent")
            base = tuple(root) if parent is None else positions[parent]
            positions[name] = vadd(base, tuple(joints[name]["offset"]))
    return positions, levels


def chain_vector_sum(joints, name, root=(0.0, 0.0)):
    """Reference form: walk one chain and sum its bone vectors.
    forward_kinematics must agree with this for every joint."""
    offsets, cur = [], name
    while cur is not None:
        offsets.append(tuple(joints[cur]["offset"]))
        cur = joints[cur].get("parent")
    return vadd(tuple(root), vsum(offsets))


def bone_vectors(joints):
    """{joint: bone vector from its parent} — the declared offsets,
    root joints excluded. Bone length is vnorm of the vector."""
    return {n: tuple(j["offset"]) for n, j in joints.items()
            if j.get("parent") is not None}


# ------------------------------------------------------------ deformation

def deform_points(points, fields):
    """Displacement = weighted sum of field vectors (steel_parallel
    convention): weight max(0, 1 - dist/radius) ** falloff.
    Squash, stretch and bend differ only in declared vectors.
    Returns (deformed_points, displacements)."""
    deformed, displacements = [], []
    for p in points:
        terms = []
        for f in fields:
            radius = float(f["radius"])
            if radius <= 0:
                raise ValueError("deformation field radius must be > 0")
            d = vnorm(vsub(p, tuple(f["center"])))
            w = max(0.0, 1.0 - d / radius) ** float(f.get("falloff", 1.0))
            if w > 0:
                terms.append(vscale(tuple(f["vector"]), w))
        disp = vsum(terms)
        displacements.append(disp)
        deformed.append(vadd(p, disp))
    return deformed, displacements


# ------------------------------------------------------------------- faces

def face_from_vectors(origin, u, v):
    """Quad face spanned by vectors u and v from origin. Signed area
    from the 2D cross product; degenerate (parallel u, v) faces are
    reported, not hidden."""
    origin, u, v = tuple(origin), tuple(u), tuple(v)
    signed_area = vcross_z(u, v)
    return {
        "corners": [origin, vadd(origin, u), vadd(origin, vadd(u, v)),
                    vadd(origin, v)],
        "u": u, "v": v,
        "signed_area": signed_area,
        "area": abs(signed_area),
        "degenerate": abs(signed_area) < 1e-12,
    }


def _resolve_face(face, positions):
    """Face declaration -> face dict, or None if it does not resolve.
    Joint-anchored form derives u/v as joint-to-joint vectors, so a
    torso patch follows the skeleton instead of floating free."""
    if "origin_joint" in face:
        names = (face.get("origin_joint"), face.get("u_joint"),
                 face.get("v_joint"))
        if any(n not in positions for n in names):
            return None
        origin = positions[names[0]]
        return face_from_vectors(
            origin, vsub(positions[names[1]], origin),
            vsub(positions[names[2]], origin))
    if all(k in face for k in ("origin", "u", "v")):
        return face_from_vectors(face["origin"], face["u"], face["v"])
    return None


# ------------------------------------------------------------- declaration

def _positions(decl):
    """FK positions, then deformation applied on top. Returns
    (positions, displacements, levels)."""
    joints = decl.get("joints") or {}
    root = tuple(decl.get("root") or (0.0, 0.0))
    positions, levels = forward_kinematics(joints, root)
    fields = decl.get("deform_fields") or []
    displacements = {n: (0.0, 0.0) for n in positions}
    if fields:
        names = list(positions)
        deformed, disps = deform_points([positions[n] for n in names],
                                        fields)
        positions = dict(zip(names, deformed))
        displacements = dict(zip(names, disps))
    return positions, displacements, levels


def to_skeleton(decl):
    """Vector declaration -> stillgen skeleton dict.

    Joints are FK + deformation positions in normalised frame
    space; edges are parent-child bones; contacts flatten the
    declared contact pairs; bone_ratios pass through. This is the
    producer side of stillgen's skeleton condition.
    """
    joints = decl.get("joints") or {}
    positions, _, _ = _positions(decl)
    edges = [[j["parent"], n] for n, j in joints.items()
             if j.get("parent") is not None]
    contacts = []
    for pair in decl.get("contacts") or []:
        for n in pair:
            if n not in contacts:
                contacts.append(n)
    skeleton = {"joints": {n: [round(p[0], 6), round(p[1], 6)]
                           for n, p in positions.items()},
                "edges": edges, "contacts": contacts}
    if decl.get("bone_ratios"):
        # stillgen keys ratios "parent-joint"; the vector declaration
        # keys them by the joint that owns the bone vector.
        skeleton["bone_ratios"] = {
            "%s-%s" % (joints[name]["parent"], name): ratio
            for name, ratio in decl["bone_ratios"].items()
            if name in joints and joints[name].get("parent")}
    if "strength" in decl:
        skeleton["strength"] = decl["strength"]
    return skeleton


def validate_vector_body(decl):
    """Judge a vector-body declaration. verdict/1.

    Checks chain resolution, frame bounds after FK + deformation,
    declared bone ratios against geometry, contact-pair meeting
    distance, surface-face degeneracy, and deformation magnitude.
    Thresholds are assumed values and say so in the detail text.
    """
    lint = []
    if not isinstance(decl, dict):
        return _verdict([_lint("vector_body", False, "error",
                               "declaration must be a dict")])
    joints = decl.get("joints") or {}
    lint.append(_lint("joints_present", bool(joints), "error",
                      "%d joint(s) in the chain" % len(joints) if joints
                      else "no joints declared"))
    if not joints:
        return _verdict(lint)
    try:
        positions, displacements, levels = _positions(decl)
    except (ValueError, KeyError, TypeError) as exc:
        lint.append(_lint("chain_resolves", False, "error", str(exc)))
        return _verdict(lint)
    lint.append(_lint("chain_resolves", True, "error",
                      "chain resolves in %d FK level(s)" % len(levels)))
    outside = [n for n, p in positions.items()
               if not (0.0 <= p[0] <= 1.0 and 0.0 <= p[1] <= 1.0)]
    lint.append(_lint("joints_in_frame", not outside, "error",
                      "all joints inside the frame after FK+deformation"
                      if not outside else
                      "joints outside normalised frame after "
                      "FK+deformation: %s" % outside))
    bones = bone_vectors(joints)
    zero = [n for n, v in bones.items() if vnorm(v) == 0]
    lint.append(_lint("bones_nonzero", not zero, "warning",
                      "no zero-length bone vectors" if not zero else
                      "zero-length bone vectors: %s" % zero))
    longest = max((vnorm(v) for v in bones.values()), default=0)
    for name, ratio in sorted((decl.get("bone_ratios") or {}).items()):
        if name not in bones or not ratio or not longest:
            lint.append(_lint("bone_ratio", False, "error",
                              "bone_ratios[%s] does not resolve to a "
                              "declared bone" % name))
            continue
        actual = vnorm(bones[name]) / longest
        ok = abs(actual - ratio) <= BONE_RATIO_TOLERANCE * max(ratio, 1e-9)
        lint.append(_lint("bone_ratio", ok, "warning",
                          "%s declared ratio %.3f vs bone-vector "
                          "geometry %.3f (tolerance %.0f%%, assumed)"
                          % (name, ratio, actual,
                             BONE_RATIO_TOLERANCE * 100)))
    for pair in decl.get("contacts") or []:
        if len(pair) != 2 or any(n not in positions for n in pair):
            lint.append(_lint("contact_meets", False, "error",
                              "contact pair does not resolve: %s" % (pair,)))
            continue
        dist = vnorm(vsub(positions[pair[0]], positions[pair[1]]))
        lint.append(_lint(
            "contact_meets", dist <= CONTACT_TOLERANCE, "warning",
            "%s-%s distance %.3f vs contact tolerance %.3f (assumed)"
            % (pair[0], pair[1], dist, CONTACT_TOLERANCE)))
    for face in decl.get("faces") or []:
        resolved = _resolve_face(face, positions)
        name = face.get("name", "?")
        if resolved is None:
            lint.append(_lint("face_resolves", False, "error",
                              "face %s does not resolve to joints or "
                              "origin/u/v vectors" % name))
        else:
            lint.append(_lint("face_nondegenerate",
                              not resolved["degenerate"], "warning",
                              "face %s area %.4f" % (name, resolved["area"])
                              if not resolved["degenerate"] else
                              "face %s is degenerate (u parallel v): "
                              "the surface patch has no area" % name))
    worst = max((vnorm(d) for d in displacements.values()), default=0)
    lint.append(_lint("deform_magnitude", worst <= MAX_DEFORM, "warning",
                      "max deformation displacement %.3f vs assumed "
                      "bound %.3f" % (worst, MAX_DEFORM)))
    return _verdict(lint, {"joints": len(joints),
                           "levels": len(levels),
                           "max_displacement": round(worst, 6)})


# ------------------------------------------------------------------ compile

def _ratio_band(ratio):
    if ratio >= 0.9:
        return "가장 긴 뼈와 비슷한 길이의"
    if ratio >= 0.6:
        return "긴 편인"
    if ratio >= 0.35:
        return "중간 길이의"
    return "짧은 편인"


def compile_vector_fragments(decl):
    """Vector declaration -> (prompt fragments, unsupported losses).

    Proportions, deformation direction and contacts become visual
    wording; exact vectors travel as the skeleton condition
    structure (to_skeleton), not as prompt text. Every quantisation
    is recorded, same loss concept as stillgen.compile_request.
    """
    fragments, losses = [], []
    joints = decl.get("joints") or {}
    bones = bone_vectors(joints)
    longest = max((vnorm(v) for v in bones.values()), default=0)
    for name, ratio in sorted((decl.get("bone_ratios") or {}).items()):
        fragments.append("%s은(는) %s 비율" % (name, _ratio_band(ratio)))
        losses.append({"source": "vector.bone_ratio." + name,
                       "value": ratio,
                       "reason": "bone ratio %.3f quantised to a "
                                 "wording band; exact proportion "
                                 "travels in the skeleton condition"
                                 % ratio,
                       "loss": "quantized"})
    if longest:
        for name in sorted(bones):
            actual = vnorm(bones[name]) / longest
            if name not in (decl.get("bone_ratios") or {}):
                losses.append({"source": "vector.bone." + name,
                               "value": round(actual, 3),
                               "reason": "undeclared bone ratio not "
                                         "worded; geometry only in "
                                         "the skeleton condition",
                               "loss": "partial"})
    for field in decl.get("deform_fields") or []:
        vec = tuple(field["vector"])
        label = field.get("label") or "변형"
        direction = ("아래로 눌리는" if vec[1] < -abs(vec[0]) else
                     "위로 늘어나는" if vec[1] > abs(vec[0]) else
                     "옆으로 밀리는")
        fragments.append("%s: %s 변형" % (label, direction))
        losses.append({"source": "vector.deform." + str(label),
                       "value": list(vec),
                       "reason": "deformation field vector quantised "
                                 "to a direction phrase; magnitude "
                                 "and falloff need the condition "
                                 "structure",
                       "loss": "quantized"})
    for pair in decl.get("contacts") or []:
        if len(pair) == 2:
            fragments.append("%s와(과) %s이(가) 맞닿음"
                             % (pair[0], pair[1]))
    for face in decl.get("faces") or []:
        losses.append({"source": "vector.face." + str(face.get("name")),
                       "value": face.get("name"),
                       "reason": "surface face (u/v span) has no "
                                 "prompt wording; it constrains "
                                 "proportion via the skeleton only",
                       "loss": "partial"})
    return fragments, losses
