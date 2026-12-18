#!/usr/bin/env python3
"""vector_body tests. No external dependencies."""
import stillgen as sg
import vector_body as vb

# Knight arm chain + torso, normalised frame (y up).
BODY = {
    "root": [0.30, 0.40],
    "joints": {
        "hip": {"parent": None, "offset": [0.0, 0.0]},
        "shoulder": {"parent": "hip", "offset": [0.0, 0.30]},
        "elbow": {"parent": "shoulder", "offset": [0.10, -0.15]},
        "wrist": {"parent": "elbow", "offset": [0.10, 0.05]},
        "blade_mid": {"parent": "wrist", "offset": [0.02, 0.01]},
        "shoulder_l": {"parent": "shoulder", "offset": [-0.08, 0.0]},
        "shoulder_r": {"parent": "shoulder", "offset": [0.08, 0.0]},
    },
    "deform_fields": [
        {"center": [0.30, 0.55], "vector": [0.0, -0.04],
         "radius": 0.30, "label": "squash"},
    ],
    "faces": [
        {"name": "torso", "origin_joint": "hip",
         "u_joint": "shoulder_l", "v_joint": "shoulder_r"},
    ],
    "contacts": [["wrist", "blade_mid"]],
    "bone_ratios": {"elbow": 0.60, "wrist": 0.37},
    "strength": 0.8,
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


# FK = chain vector sum (steel_parallel convention)
positions, levels = vb.forward_kinematics(BODY["joints"], BODY["root"])
check("fk levels", levels[0] == ["hip"] and "wrist" in levels[3])
check("fk equals chain vector sum",
      all(abs(positions[n][i]
              - vb.chain_vector_sum(BODY["joints"], n,
                                    BODY["root"])[i]) < 1e-9
          for n in BODY["joints"] for i in (0, 1)))
check("wrist position", abs(positions["wrist"][0] - 0.50) < 1e-9
      and abs(positions["wrist"][1] - 0.60) < 1e-9)

# deformation = weighted field vector sum
deformed, disps = vb.deform_points([(0.30, 0.55), (0.95, 0.55)],
                                   BODY["deform_fields"])
check("deform at centre full vector",
      abs(disps[0][1] + 0.04) < 1e-9)
check("deform outside radius zero", disps[1] == (0.0, 0.0))

# faces from vectors
face = vb.face_from_vectors((0, 0), (1, 0), (0, 1))
check("face area", face["area"] == 1.0 and not face["degenerate"])
check("degenerate face reported",
      vb.face_from_vectors((0, 0), (1, 1), (2, 2))["degenerate"])

# declaration judgement
v = vb.validate_vector_body(BODY)
check("vector body verdict/1", v["schema"] == "verdict/1")
check("vector body passes", v["passed"])
cycle = {"joints": {"a": {"parent": "b", "offset": [0, 0]},
                    "b": {"parent": "a", "offset": [0, 0]}}}
check("cycle fails", not vb.validate_vector_body(cycle)["passed"])
far = dict(BODY, contacts=[["hip", "wrist"]])
check("unmet contact warns, not error",
      vb.validate_vector_body(far)["passed"]
      and any(not i["ok"] and i["rule"] == "contact_meets"
              for i in vb.validate_vector_body(far)["lint"]))

# producer -> skeleton condition consumer
skeleton = vb.to_skeleton(BODY)
check("derived skeleton joints", "wrist" in skeleton["joints"])
check("derived skeleton edges", ["shoulder", "elbow"]
      in skeleton["edges"])
check("derived skeleton contacts flattened",
      set(skeleton["contacts"]) == {"wrist", "blade_mid"})
check("derived skeleton passes stillgen judgement",
      sg.validate_skeleton(skeleton)["passed"])

# compile fragments + losses
frags, losses = vb.compile_vector_fragments(BODY)
check("contact fragment", any("맞닿음" in f for f in frags))
check("deform fragment", any("눌리는" in f for f in frags))
check("quantisation recorded",
      any(u["loss"] == "quantized" for u in losses))
check("face loss recorded",
      any(u["source"] == "vector.face.torso" for u in losses))

# stillgen integration: compile + whole-request verdict
spec = sg.parse_spec(open("examples/example.sf").read())
req = sg.compile_request(spec, vector_body=BODY,
                         trace_id="beat:duel>shot:contact>dsl:knight-v1")
check("compile exports derived skeleton condition",
      req["conditions"][0]["kind"] == "skeleton"
      and "wrist" in req["conditions"][0]["joints"])
check("compile carries vector fragments",
      any("맞닿음" in f for f in req["prompt_fragments"]))
whole = sg.validate_request(spec, vector_body=BODY,
                            trace_id=req["trace_id"],
                            skill_packs={"stillgen": "c" * 40})
check("whole request with vector body passes", whole["passed"])

print("\n%d/%d passed" % (passed, passed + failed))
print("ALL PASS" if failed == 0 else "FAILURES: %d" % failed)
raise SystemExit(0 if failed == 0 else 1)
