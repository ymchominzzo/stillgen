#!/usr/bin/env python3
"""skeleton_extract — skeleton-based extraction & rearrangement.

The image-wiki library's core method (pose-calendar + BioMotion +
human-expression-spec, backup 2026-12-18) is not "declare a pose":
it is **extract** a skeleton from a reference record, then
**rearrange** it onto a new subject/frame. stillgen had the
skeleton *condition* and the vector producer, but not this
extraction/rearrangement layer. This module is that layer.

Extraction (wiki record template):
  morphology_group x view_family x pose_phase is the calendar cell;
  landmarks carry per-joint visibility (visible / estimated /
  occluded / not_observed — occluded joints are recorded, never
  invented); contact/support, occlusion, laterality, confidence,
  evidence and rights are separate fields, not merged into the
  coordinates. Original media, annotation and generated control
  map are three separate layers with separate rights.

Rearrangement:
  mirror (subject laterality preserved, mirrored=true recorded),
  place (translate/scale into a new frame box), retarget
  (per-bone proportion scaling onto another body), layer select
  (silhouette -> core joints/centerline -> support/contact, the
  wiki's minimal-condition order), facet overlay (body structure +
  activity + tradition/school + components, human-expression-spec
  layering). Every operation records what it dropped.

Chain into the rest of stillgen:
  extraction record -> extract_skeleton -> skeleton condition
                    -> to_vector_body -> vector_body declaration
                       (bone-vector FK producer)
                    -> compile fragments (phase/view/contact
                       wording + unsupported losses)

Limits: extraction here consumes an annotation record; it does not
run pose estimation on pixels, and a keypoint schema existing does
not mean a generation model understands it (BioMotion's three
separate stages: estimation, condition map, model support).
Morphology schemas below are design proposals from the wiki, not
validated standards. Rights fields are carried, not adjudicated.
"""

import copy
import math

SCHEMA = "stillgen-skeleton-extract/1"

MORPHOLOGY_GROUPS = (
    "hindlimb_dominant", "long_limb_quadruped", "avian", "fish",
    "biped_human", "long_arm_primate")
VIEW_FAMILIES = ("side", "front", "rear", "three_quarter",
                 "top_or_below", "oblique_unknown")
POSE_PHASES = ("prepare", "propulsion", "transit_or_flight",
               "landing_or_support", "recovery", "static_or_unknown")
VISIBILITY = ("visible", "estimated", "occluded", "not_observed")
CONTACT_SUPPORT = ("none", "ground", "wall", "perch", "water",
                   "body_contact", "unknown")
EVIDENCE = ("source_label", "visual_observation", "curator_inference",
            "unknown")
CONFIDENCE = ("high", "medium", "low")

# Morphology core schemas (wiki design proposals, not standards):
# core joints, bone edges, centerline joints in order.
MORPHOLOGY_SCHEMAS = {
    "biped_human": {
        "core": ["pelvis", "chest", "neck", "head",
                 "shoulder_l", "elbow_l", "wrist_l",
                 "shoulder_r", "elbow_r", "wrist_r",
                 "hip_l", "knee_l", "ankle_l",
                 "hip_r", "knee_r", "ankle_r"],
        "edges": [["pelvis", "chest"], ["chest", "neck"],
                  ["neck", "head"],
                  ["chest", "shoulder_l"], ["shoulder_l", "elbow_l"],
                  ["elbow_l", "wrist_l"],
                  ["chest", "shoulder_r"], ["shoulder_r", "elbow_r"],
                  ["elbow_r", "wrist_r"],
                  ["pelvis", "hip_l"], ["hip_l", "knee_l"],
                  ["knee_l", "ankle_l"],
                  ["pelvis", "hip_r"], ["hip_r", "knee_r"],
                  ["knee_r", "ankle_r"]],
        "centerline": ["pelvis", "chest", "neck", "head"],
        "root": "pelvis"},
    "long_limb_quadruped": {
        "core": ["pelvis", "chest", "neck", "head", "tail_base",
                 "shoulder_l", "elbow_l", "forefoot_l",
                 "shoulder_r", "elbow_r", "forefoot_r",
                 "hip_l", "knee_l", "hindfoot_l",
                 "hip_r", "knee_r", "hindfoot_r"],
        "edges": [["pelvis", "chest"], ["chest", "neck"],
                  ["neck", "head"], ["pelvis", "tail_base"],
                  ["chest", "shoulder_l"], ["shoulder_l", "elbow_l"],
                  ["elbow_l", "forefoot_l"],
                  ["chest", "shoulder_r"], ["shoulder_r", "elbow_r"],
                  ["elbow_r", "forefoot_r"],
                  ["pelvis", "hip_l"], ["hip_l", "knee_l"],
                  ["knee_l", "hindfoot_l"],
                  ["pelvis", "hip_r"], ["hip_r", "knee_r"],
                  ["knee_r", "hindfoot_r"]],
        "centerline": ["tail_base", "pelvis", "chest", "neck", "head"],
        "root": "pelvis"},
    "avian": {
        "core": ["body", "neck", "head", "beak", "tail",
                 "wing_shoulder_l", "wing_elbow_l", "wing_wrist_l",
                 "wing_tip_l",
                 "wing_shoulder_r", "wing_elbow_r", "wing_wrist_r",
                 "wing_tip_r", "foot_l", "foot_r"],
        "edges": [["body", "neck"], ["neck", "head"], ["head", "beak"],
                  ["body", "tail"],
                  ["body", "wing_shoulder_l"],
                  ["wing_shoulder_l", "wing_elbow_l"],
                  ["wing_elbow_l", "wing_wrist_l"],
                  ["wing_wrist_l", "wing_tip_l"],
                  ["body", "wing_shoulder_r"],
                  ["wing_shoulder_r", "wing_elbow_r"],
                  ["wing_elbow_r", "wing_wrist_r"],
                  ["wing_wrist_r", "wing_tip_r"],
                  ["body", "foot_l"], ["body", "foot_r"]],
        "centerline": ["tail", "body", "neck", "head", "beak"],
        "root": "body"},
    "fish": {
        "core": ["head", "eye", "body_mid", "tail_base", "tail_tip",
                 "dorsal_fin", "pectoral_fin"],
        "edges": [["head", "body_mid"], ["body_mid", "tail_base"],
                  ["tail_base", "tail_tip"], ["head", "eye"],
                  ["body_mid", "dorsal_fin"],
                  ["body_mid", "pectoral_fin"]],
        "centerline": ["head", "body_mid", "tail_base", "tail_tip"],
        "root": "head"},
    "hindlimb_dominant": {
        "core": ["pelvis", "chest", "head",
                 "hip_l", "knee_l", "ankle_l", "toe_l",
                 "hip_r", "knee_r", "ankle_r", "toe_r",
                 "forelimb_l", "forelimb_r"],
        "edges": [["pelvis", "chest"], ["chest", "head"],
                  ["pelvis", "hip_l"], ["hip_l", "knee_l"],
                  ["knee_l", "ankle_l"], ["ankle_l", "toe_l"],
                  ["pelvis", "hip_r"], ["hip_r", "knee_r"],
                  ["knee_r", "ankle_r"], ["ankle_r", "toe_r"],
                  ["chest", "forelimb_l"], ["chest", "forelimb_r"]],
        "centerline": ["pelvis", "chest", "head"],
        "root": "pelvis"},
    "long_arm_primate": {
        "core": ["pelvis", "chest", "neck", "head",
                 "shoulder_l", "elbow_l", "wrist_l",
                 "shoulder_r", "elbow_r", "wrist_r",
                 "hip_l", "knee_l", "ankle_l",
                 "hip_r", "knee_r", "ankle_r"],
        "edges": [["pelvis", "chest"], ["chest", "neck"],
                  ["neck", "head"],
                  ["chest", "shoulder_l"], ["shoulder_l", "elbow_l"],
                  ["elbow_l", "wrist_l"],
                  ["chest", "shoulder_r"], ["shoulder_r", "elbow_r"],
                  ["elbow_r", "wrist_r"],
                  ["pelvis", "hip_l"], ["hip_l", "knee_l"],
                  ["knee_l", "ankle_l"],
                  ["pelvis", "hip_r"], ["hip_r", "knee_r"],
                  ["knee_r", "ankle_r"]],
        "centerline": ["pelvis", "chest", "neck", "head"],
        "root": "pelvis"},
}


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


# --------------------------------------------------------------- extraction

def validate_extraction(record):
    """Judge an extraction record (wiki template). verdict/1.

    The calendar cell (morphology x view x phase) must be declared;
    landmarks need visibility states; occluded joints must not carry
    invented coordinates presented as observed; evidence, confidence
    and rights stay separate fields.
    """
    lint = []
    if not isinstance(record, dict):
        return _verdict([_lint("extraction", False, "error",
                               "record must be a dict")])
    group = record.get("morphology_group")
    lint.append(_lint("morphology_group", group in MORPHOLOGY_GROUPS,
                      "error", "morphology_group=%s" % group
                      if group in MORPHOLOGY_GROUPS else
                      "morphology_group missing/unknown: %r (one of %s)"
                      % (group, list(MORPHOLOGY_GROUPS))))
    view = record.get("view_family")
    lint.append(_lint("view_family", view in VIEW_FAMILIES, "error",
                      "view_family=%s" % view if view in VIEW_FAMILIES
                      else "view_family missing/unknown: %r" % (view,)))
    phase = record.get("pose_phase")
    lint.append(_lint("pose_phase", phase in POSE_PHASES, "error",
                      "pose_phase=%s" % phase if phase in POSE_PHASES
                      else "pose_phase missing/unknown: %r; unlabelled "
                           "stills are static_or_unknown" % (phase,)))
    landmarks = record.get("landmarks") or {}
    lint.append(_lint("landmarks_present", bool(landmarks), "error",
                      "%d landmark(s)" % len(landmarks) if landmarks
                      else "no landmarks: nothing was extracted"))
    bad_vis, invented, outside = [], [], []
    for name, lm in landmarks.items():
        vis = lm.get("visibility")
        if vis not in VISIBILITY:
            bad_vis.append(name)
        if vis in ("occluded", "not_observed") and lm.get("at") \
                and lm.get("evidence") == "visual_observation":
            invented.append(name)
        at = lm.get("at")
        if at and not (len(at) == 2 and 0.0 <= at[0] <= 1.0
                       and 0.0 <= at[1] <= 1.0):
            outside.append(name)
    lint.append(_lint("landmark_visibility", not bad_vis, "error",
                      "every landmark carries a visibility state"
                      if not bad_vis else
                      "landmarks without valid visibility %s: %s"
                      % (list(VISIBILITY), bad_vis)))
    lint.append(_lint("occluded_not_invented", not invented, "error",
                      "occluded joints are recorded, not invented"
                      if not invented else
                      "occluded/not_observed joints presented as "
                      "observed coordinates: %s" % invented))
    lint.append(_lint("landmarks_in_frame", not outside, "error",
                      "landmarks inside normalised frame" if not outside
                      else "landmarks outside frame/malformed: %s"
                      % outside))
    schema = MORPHOLOGY_SCHEMAS.get(group) or {}
    core = schema.get("core") or []
    missing_core = [n for n in core if n not in landmarks]
    lint.append(_lint("core_coverage", not missing_core, "warning",
                      "morphology core fully annotated"
                      if not missing_core else
                      "core joints not annotated (recorded gap, "
                      "not filled): %s" % missing_core))
    lint.append(_lint("contact_support",
                      record.get("contact_support") in CONTACT_SUPPORT,
                      "warning",
                      "contact_support=%s" % record.get("contact_support")
                      if record.get("contact_support") in CONTACT_SUPPORT
                      else "contact_support undeclared; contact is "
                           "unknown, not none"))
    lint.append(_lint("evidence_separated",
                      record.get("phase_evidence") in EVIDENCE
                      or record.get("evidence") in EVIDENCE, "warning",
                      "phase/observation evidence recorded separately"
                      if (record.get("phase_evidence") in EVIDENCE
                          or record.get("evidence") in EVIDENCE) else
                      "no evidence field: source label vs curator "
                      "inference cannot be told apart"))
    lint.append(_lint("rights_recorded", bool(record.get("rights_note")),
                      "warning",
                      "rights recorded (media/annotation/control-map "
                      "separately)" if record.get("rights_note") else
                      "rights_note missing: control-map reuse rights "
                      "unconfirmed"))
    lint.append(_lint("confidence",
                      record.get("confidence") in CONFIDENCE, "warning",
                      "confidence=%s" % record.get("confidence")
                      if record.get("confidence") in CONFIDENCE else
                      "confidence undeclared"))
    cell = "%s__%s__%s" % (group, view, phase)
    return _verdict(lint, {"cell_id": cell,
                           "landmarks": len(landmarks)})


def extract_skeleton(record):
    """Extraction record -> stillgen skeleton dict + losses.

    Only visible/estimated landmarks become joints; occluded and
    not_observed joints are excluded and recorded — never invented.
    Edges come from the morphology schema, kept only where both
    ends were extracted. Contact joints come from the record's
    declared support joints.
    """
    group = record.get("morphology_group")
    schema = MORPHOLOGY_SCHEMAS.get(group) or {"edges": []}
    joints, losses = {}, []
    for name, lm in (record.get("landmarks") or {}).items():
        vis = lm.get("visibility")
        if vis in ("visible", "estimated") and lm.get("at"):
            joints[name] = [float(lm["at"][0]), float(lm["at"][1])]
            if vis == "estimated":
                losses.append({"source": "extract." + name,
                               "value": lm["at"],
                               "reason": "estimated joint used as "
                                         "condition; not an "
                                         "observation",
                               "loss": "partial"})
        else:
            losses.append({"source": "extract." + name,
                           "value": vis,
                           "reason": "joint %s: excluded from the "
                                     "skeleton, not invented" % vis,
                           "loss": "dropped"})
    edges = [list(e) for e in schema["edges"]
             if e[0] in joints and e[1] in joints]
    dropped_edges = [list(e) for e in schema["edges"]
                     if not (e[0] in joints and e[1] in joints)]
    if dropped_edges:
        losses.append({"source": "extract.edges",
                       "value": dropped_edges,
                       "reason": "schema bones with an unextracted "
                                 "end are dropped, not bridged",
                       "loss": "dropped"})
    contacts = [n for n in (record.get("support_joints") or [])
                if n in joints]
    skeleton = {"joints": joints, "edges": edges, "contacts": contacts}
    if "strength" in record:
        skeleton["strength"] = record["strength"]
    return skeleton, losses


def condition_map_layers(record, skeleton):
    """Minimal condition layers in the wiki's order:
    silhouette -> core joints/centerline -> support/contact.
    Each layer is a declared structure for a condition tool; this
    does not render a map image."""
    joints = skeleton["joints"]
    layers = []
    if joints:
        xs = [p[0] for p in joints.values()]
        ys = [p[1] for p in joints.values()]
        layers.append({"layer": "silhouette",
                       "bbox": [min(xs), min(ys), max(xs), max(ys)]})
    schema = MORPHOLOGY_SCHEMAS.get(record.get("morphology_group")) or {}
    centerline = [n for n in schema.get("centerline", []) if n in joints]
    layers.append({"layer": "core_joints",
                   "joints": sorted(joints),
                   "edges": skeleton["edges"],
                   "centerline": centerline})
    layers.append({"layer": "support_contact",
                   "contact_support": record.get("contact_support",
                                                 "unknown"),
                   "support_joints": skeleton["contacts"]})
    return layers


# ------------------------------------------------------------- rearrangement

def _swap_side(name):
    if name.endswith("_l"):
        return name[:-2] + "_r"
    if name.endswith("_r"):
        return name[:-2] + "_l"
    return name


def rearrange(skeleton, ops):
    """Rearrange an extracted skeleton. Returns (skeleton, losses).

    ops: {mirror: bool, place: {box: [x0, y0, x1, y1]},
          retarget: {joint: scale}, layers: [names]}
    Mirror keeps subject laterality by swapping _l/_r names and
    records mirrored=true on the result. Place fits the joint bbox
    into the target box (uniform scale, aspect preserved). Retarget
    scales each named joint's offset from its parent edge neighbour
    — proportion change onto another body, recorded per joint.
    """
    out = copy.deepcopy(skeleton)
    losses = []
    joints = out["joints"]
    if ops.get("mirror"):
        joints = {_swap_side(n): [round(1.0 - p[0], 6), p[1]]
                  for n, p in joints.items()}
        out["joints"] = joints
        out["edges"] = [[_swap_side(a), _swap_side(b)]
                        for a, b in out["edges"]]
        out["contacts"] = [_swap_side(n) for n in out["contacts"]]
        out["mirrored"] = True
        losses.append({"source": "rearrange.mirror", "value": True,
                       "reason": "laterality swapped to subject "
                                 "terms; original direction is in "
                                 "the extraction record",
                       "loss": "partial"})
    place = ops.get("place") or {}
    if place.get("box") and joints:
        x0, y0, x1, y1 = place["box"]
        xs = [p[0] for p in joints.values()]
        ys = [p[1] for p in joints.values()]
        w = max(max(xs) - min(xs), 1e-9)
        h = max(max(ys) - min(ys), 1e-9)
        scale = min((x1 - x0) / w, (y1 - y0) / h)
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        tx, ty = (x0 + x1) / 2, (y0 + y1) / 2
        out["joints"] = {
            n: [round(tx + (p[0] - cx) * scale, 6),
                round(ty + (p[1] - cy) * scale, 6)]
            for n, p in joints.items()}
        joints = out["joints"]
        losses.append({"source": "rearrange.place",
                       "value": place["box"],
                       "reason": "uniform scale %.3f into target "
                                 "box; original frame placement "
                                 "discarded" % scale,
                       "loss": "quantized"})
    retarget = ops.get("retarget") or {}
    if retarget:
        parent = {}
        for a, b in out["edges"]:
            parent.setdefault(b, a)
        for name, scale in sorted(retarget.items()):
            if name not in joints or name not in parent:
                losses.append({"source": "rearrange.retarget." + name,
                               "value": scale,
                               "reason": "joint or parent edge not "
                                         "in skeleton; not applied",
                               "loss": "dropped"})
                continue
            base = joints[parent[name]]
            joints[name] = [round(base[0] + (joints[name][0] - base[0])
                                  * scale, 6),
                            round(base[1] + (joints[name][1] - base[1])
                                  * scale, 6)]
            losses.append({"source": "rearrange.retarget." + name,
                           "value": scale,
                           "reason": "bone proportion scaled x%.2f "
                                     "onto target body; extracted "
                                     "proportion discarded" % scale,
                           "loss": "partial"})
    return out, losses


def facet_overlay(record, facets):
    """Layer human-expression facets onto an extraction record:
    body structure (morphology) + activity + tradition/school +
    components. Returns a new record; source terms are preserved
    verbatim and never merged across schools."""
    out = copy.deepcopy(record)
    out["facets"] = {
        "body_structure": record.get("morphology_group"),
        "activity_domain": facets.get("activity_domain"),
        "tradition": facets.get("tradition"),
        "style_system": facets.get("style_system"),
        "source_term": facets.get("source_term"),
        "pose_action_mode": facets.get("pose_action_mode"),
        "components": dict(facets.get("components") or {}),
    }
    return out


# ------------------------------------------------------------------ bridges

def to_vector_body(record, skeleton):
    """Extracted skeleton -> vector_body declaration.

    Parent tree is BFS over schema edges from the morphology root;
    each bone offset is the joint-minus-parent vector, so FK in
    vector_body reproduces the extracted positions. Joints not
    reachable from the root are recorded, not attached by guess.
    """
    schema = MORPHOLOGY_SCHEMAS.get(record.get("morphology_group")) or {}
    root = schema.get("root")
    joints = skeleton["joints"]
    if root not in joints:
        root = sorted(joints)[0] if joints else None
    adjacency = {}
    for a, b in skeleton["edges"]:
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    parent, order = {root: None}, [root]
    for name in order:
        for nb in adjacency.get(name, []):
            if nb not in parent:
                parent[nb] = name
                order.append(nb)
    losses = [{"source": "to_vector_body." + n, "value": n,
               "reason": "joint unreachable from root %s; not "
                         "attached by guess" % root,
               "loss": "dropped"}
              for n in sorted(set(joints) - set(parent))]
    decl_joints = {}
    for name in order:
        p = parent[name]
        offset = ([0.0, 0.0] if p is None else
                  [round(joints[name][0] - joints[p][0], 6),
                   round(joints[name][1] - joints[p][1], 6)])
        decl_joints[name] = {"parent": p, "offset": offset}
    decl = {"root": list(joints[root]) if root else [0.0, 0.0],
            "joints": decl_joints,
            "contacts": [[n, n] for n in skeleton["contacts"]]}
    if "strength" in skeleton:
        decl["strength"] = skeleton["strength"]
    return decl, losses


_PHASE_WORDING = {
    "prepare": "동작 직전 준비 자세",
    "propulsion": "지면/물을 밀어내는 추진 순간",
    "transit_or_flight": "이동·비행·공중기의 한 순간",
    "landing_or_support": "착지·지지 전환 순간",
    "recovery": "착지 뒤 회복 자세",
    "static_or_unknown": "정지 자세",
}
_VIEW_WORDING = {
    "side": "측면 시점", "front": "정면 시점", "rear": "후면 시점",
    "three_quarter": "3/4 시점", "top_or_below": "위/아래 시점",
    "oblique_unknown": "시점 미확정",
}


def compile_extraction_fragments(record):
    """Extraction record -> (prompt fragments, unsupported losses).
    Phase/view/contact become wording; the skeleton itself travels
    as the condition structure, not as prompt text."""
    fragments, losses = [], []
    phase = record.get("pose_phase")
    if phase in _PHASE_WORDING:
        fragments.append(_PHASE_WORDING[phase])
    view = record.get("view_family")
    if view in _VIEW_WORDING:
        fragments.append(_VIEW_WORDING[view])
    contact = record.get("contact_support")
    if contact and contact != "unknown":
        fragments.append("접촉·지지: %s" % contact)
    else:
        losses.append({"source": "extract.contact_support",
                       "value": contact,
                       "reason": "contact unknown; not worded as "
                                 "none",
                       "loss": "dropped"})
    facets = record.get("facets") or {}
    if facets.get("source_term"):
        fragments.append("%s (%s)" % (facets["source_term"],
                                      facets.get("tradition")
                                      or "tradition undeclared"))
    losses.append({"source": "extract.landmarks",
                   "value": "%d landmarks"
                   % len(record.get("landmarks") or {}),
                   "reason": "joint coordinates travel as the "
                             "skeleton condition structure; tools "
                             "without condition support drop them",
                   "loss": "partial"})
    return fragments, losses
