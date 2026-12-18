#!/usr/bin/env python3
"""skeleton_extract tests. No external dependencies."""
import skeleton_extract as se
import stillgen as sg
import vector_body as vb

# Relay-runner style record: side view, transit phase, one occluded
# wrist that must be excluded, never invented.
RECORD = {
    "record_id": "biped_side_transit_runner",
    "morphology_group": "biped_human",
    "view_family": "side",
    "pose_phase": "transit_or_flight",
    "phase_evidence": "visual_observation",
    "contact_support": "none",
    "support_joints": [],
    "confidence": "medium",
    "rights_note": "source media and annotation rights separate",
    "landmarks": {
        "pelvis": {"at": [0.45, 0.55], "visibility": "visible"},
        "chest": {"at": [0.50, 0.72], "visibility": "visible"},
        "neck": {"at": [0.52, 0.80], "visibility": "visible"},
        "head": {"at": [0.54, 0.88], "visibility": "visible"},
        "shoulder_l": {"at": [0.48, 0.78], "visibility": "visible"},
        "elbow_l": {"at": [0.38, 0.66], "visibility": "visible"},
        "wrist_l": {"at": [0.44, 0.56], "visibility": "estimated"},
        "shoulder_r": {"at": [0.52, 0.78], "visibility": "visible"},
        "elbow_r": {"at": [0.62, 0.68], "visibility": "visible"},
        "wrist_r": {"visibility": "occluded"},
        "hip_l": {"at": [0.43, 0.53], "visibility": "visible"},
        "knee_l": {"at": [0.60, 0.38], "visibility": "visible"},
        "ankle_l": {"at": [0.52, 0.22], "visibility": "visible"},
        "hip_r": {"at": [0.47, 0.53], "visibility": "visible"},
        "knee_r": {"at": [0.34, 0.40], "visibility": "visible"},
        "ankle_r": {"at": [0.26, 0.30], "visibility": "visible"},
    },
}

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL", name)


v = se.validate_extraction(RECORD)
check("extraction verdict/1", v["schema"] == "verdict/1")
check("extraction passes", v["passed"])
check("cell id", v["cell_id"]
      == "biped_human__side__transit_or_flight")
bad = dict(RECORD, landmarks=dict(
    RECORD["landmarks"],
    wrist_r={"at": [0.7, 0.6], "visibility": "occluded",
             "evidence": "visual_observation"}))
check("invented occluded joint fails",
      not se.validate_extraction(bad)["passed"])
check("unknown morphology fails",
      not se.validate_extraction(
          dict(RECORD, morphology_group="dragon"))["passed"])

skeleton, losses = se.extract_skeleton(RECORD)
check("occluded joint excluded", "wrist_r" not in skeleton["joints"])
check("estimated joint kept with loss",
      "wrist_l" in skeleton["joints"]
      and any(u["source"] == "extract.wrist_l" for u in losses))
check("dangling schema bone dropped with record",
      ["elbow_r", "wrist_r"] not in skeleton["edges"]
      and any(u["source"] == "extract.edges" for u in losses))
check("extracted skeleton passes stillgen judgement",
      sg.validate_skeleton(skeleton)["passed"])

layers = se.condition_map_layers(RECORD, skeleton)
check("layer order silhouette-core-support",
      [l["layer"] for l in layers]
      == ["silhouette", "core_joints", "support_contact"])
check("centerline present",
      layers[1]["centerline"] == ["pelvis", "chest", "neck", "head"])

mirrored, m_losses = se.rearrange(skeleton, {"mirror": True})
check("mirror swaps laterality",
      "wrist_r" in mirrored["joints"]
      and "wrist_l" not in mirrored["joints"]
      and mirrored["mirrored"] is True)
check("mirror x flipped",
      abs(mirrored["joints"]["pelvis"][0] - 0.55) < 1e-9)

placed, _ = se.rearrange(skeleton,
                         {"place": {"box": [0.1, 0.1, 0.9, 0.9]}})
xs = [p[0] for p in placed["joints"].values()]
ys = [p[1] for p in placed["joints"].values()]
check("place fits box", min(xs) >= 0.1 and max(xs) <= 0.9
      and min(ys) >= 0.1 and max(ys) <= 0.9)

retargeted, r_losses = se.rearrange(skeleton,
                                    {"retarget": {"knee_l": 1.2}})
check("retarget moves joint", retargeted["joints"]["knee_l"]
      != skeleton["joints"]["knee_l"])
check("retarget loss recorded",
      any(u["source"] == "rearrange.retarget.knee_l"
          for u in r_losses))

faceted = se.facet_overlay(RECORD, {
    "activity_domain": "locomotion", "tradition": None,
    "source_term": "relay runner", "pose_action_mode": "action"})
check("facet overlay keeps body structure",
      faceted["facets"]["body_structure"] == "biped_human"
      and faceted["facets"]["source_term"] == "relay runner")

decl, d_losses = se.to_vector_body(RECORD, skeleton)
positions, _ = vb.forward_kinematics(decl["joints"], decl["root"])
check("vector FK reproduces extracted joints",
      all(abs(positions[n][i] - skeleton["joints"][n][i]) < 1e-6
          for n in skeleton["joints"] for i in (0, 1)))
check("vector body judgement passes",
      vb.validate_vector_body(decl)["passed"])

frags, f_losses = se.compile_extraction_fragments(RECORD)
check("phase fragment", any("공중기" in f for f in frags))
check("view fragment", any("측면" in f for f in frags))

spec = sg.parse_spec(open("examples/example.sf").read())
req = sg.compile_request(spec, extraction=RECORD,
                         rearrange_ops={"mirror": True},
                         trace_id="beat:run>shot:side>dsl:runner-v1")
check("compile exports extracted skeleton condition",
      req["conditions"][0]["kind"] == "skeleton"
      and "wrist_r" in req["conditions"][0]["joints"])
check("compile carries extraction fragments",
      any("공중기" in f for f in req["prompt_fragments"]))
whole = sg.validate_request(spec, extraction=RECORD,
                            trace_id=req["trace_id"],
                            skill_packs={"stillgen": "d" * 40})
check("whole request with extraction passes", whole["passed"])

print("\n%d/%d passed" % (passed, passed + failed))
print("ALL PASS" if failed == 0 else "FAILURES: %d" % failed)
raise SystemExit(0 if failed == 0 else 1)
