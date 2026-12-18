#!/usr/bin/env python3
"""stillgen tests. No external dependencies."""
import stillgen as sg

DSL = """
frame(width=1024, height=576)
field subject: "a crowned knight" count=1 kind=living
field action: "blocking a diagonal cut" motion=dynamic
field setting: "a wooden bridge over misty peaks"
field style: "cinematic photographic"
field lighting: "cold rim light from the left"
object knight at(0.3, 0.5, 1.0) size=0.3 depth=front
object mecha at(0.75, 0.55, 1.2) size=0.6 depth=mid
light key at(0.2, 0.8) role=key
palette steel=#8A94A6:0.6 mist=#D8DEE6:0.3 ember=#C93A2E:0.1
intent exaggeration=declared means=form
"""

LOCK = {"character_id": "knight-1",
        "invariants": ["gold crown", "red glowing sword only"],
        "references": [{"role": "identity", "ref": "sheet-knight.png",
                        "priority": 1},
                       {"role": "style", "ref": "style-ref.png",
                        "priority": 2}],
        "forbidden_changes": ["extra fingers", "second glowing sword"]}

SKELETON = {"joints": {"shoulder": [0.3, 0.7], "elbow": [0.4, 0.55],
                       "wrist": [0.5, 0.6], "hip": [0.3, 0.4]},
            "edges": [["shoulder", "elbow"], ["elbow", "wrist"],
                      ["shoulder", "hip"]],
            "contacts": ["wrist"], "strength": 0.8}

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL", name)


spec = sg.parse_spec(DSL)
check("parse fields", set(spec["fields"]) == set(sg.FIELDS))
check("parse palette hex", spec["palette"][0]["hex"] == "#8A94A6")
check("parse no unsupported", spec["unsupported"] == [])

bad = sg.parse_spec(DSL + "\nweird line here\n")
check("unknown line unsupported", len(bad["unsupported"]) == 1)

# style extract / apply
pixels = [(200, 30, 30)] * 60 + [(30, 30, 200)] * 40
profile = sg.extract_style({"pixels": pixels,
                            "style_text": "woodcut print"})
check("measured palette share",
      abs(profile["palette"][0]["share"] - 0.6) < 1e-9)
check("palette evidence measured",
      profile["evidence"]["palette"] == "measured")
check("style evidence declared",
      profile["evidence"]["style_text"] == "declared")

filled = sg.apply_style(spec, profile, mode="fill")
check("fill keeps declared style",
      filled["fields"]["style"]["text"] == "cinematic photographic")
check("fill loss recorded",
      any(u["source"] == "style.style" for u in filled["unsupported"]))

replaced = sg.apply_style(spec, profile, mode="replace")
check("replace applies style",
      replaced["fields"]["style"]["text"] == "woodcut print")
check("replace records overwrite",
      any(u["loss"] == "partial" for u in replaced["unsupported"]))
check("input spec not mutated",
      spec["fields"]["style"]["text"] == "cinematic photographic")

# character lock
v = sg.validate_character_lock(LOCK)
check("lock verdict/1", v["schema"] == "verdict/1"
      and v["tool"] == "stillgen")
check("lock passes", v["passed"])
check("empty lock fails",
      not sg.validate_character_lock({"character_id": "x"})["passed"])
dup = dict(LOCK, references=[{"role": "identity", "ref": "a",
                              "priority": 1},
                             {"role": "pose", "ref": "b",
                              "priority": 1}])
check("duplicate priority fails",
      not sg.validate_character_lock(dup)["passed"])

# skeleton
check("skeleton passes", sg.validate_skeleton(SKELETON)["passed"])
out = dict(SKELETON, joints=dict(SKELETON["joints"],
                                 wrist=[1.4, 0.6]))
check("joint outside frame fails",
      not sg.validate_skeleton(out)["passed"])
dangle = dict(SKELETON, edges=[["shoulder", "toe"]])
check("dangling edge fails",
      not sg.validate_skeleton(dangle)["passed"])

# compile
req = sg.compile_request(spec, character_lock=LOCK, skeleton=SKELETON,
                         negative=["blurry"],
                         trace_id="beat:duel>shot:contact>dsl:knight-v1")
check("compile fragments", len(req["prompt_fragments"]) >= 7)
check("compile negative carries forbidden",
      "extra fingers" in req["negative"]
      and "blurry" in req["negative"])
check("compile condition exported",
      req["conditions"][0]["kind"] == "skeleton")
check("compile references ordered",
      [r["priority"] for r in req["references"]] == [1, 2])
check("compile losses recorded",
      any(u["loss"] == "quantized" for u in req["unsupported"]))
check("trace passthrough",
      req["trace_id"] == "beat:duel>shot:contact>dsl:knight-v1")

# exports
text = sg.to_canvaslint_text(spec, req, {
    "model": "example-model", "seed": 42, "sampler": "euler_a",
    "steps": 30, "guidance": 7.5,
    "skill_packs": {"stillgen": "a" * 40}})
check("canvaslint text fields", "subject: a crowned knight" in text)
check("canvaslint text trace", "trace_id: beat:duel" in text)
check("canvaslint text size from frame", "width: 1024" in text)

fc = sg.to_framecheck_spec(spec, trace_id=req["trace_id"])
check("framecheck palette canonical",
      fc["declared_palette"][0]["hex"] == "#8A94A6")
check("framecheck dimensions", fc["dimensions"]["height"] == 576)

name_only = sg.parse_spec(DSL.replace("steel=#8A94A6:0.6", "steel=0.6"))
fc2 = sg.to_framecheck_spec(name_only)
check("name-only palette dropped with record",
      len(fc2["declared_palette"]) == 2
      and len(fc2["unsupported"]) == 1)

# trace / hash / whole-request verdict
check("trace valid", sg.validate_trace_id("beat:a>shot:b>dsl:c"))
check("trace order enforced",
      not sg.validate_trace_id("shot:b>beat:a"))
check("append segment",
      sg.append_trace_segment("beat:a", "frame", "f1")
      == "beat:a>frame:f1")
check("content hash stable under reformat",
      sg.content_hash("a:  1\n\nb: 2") == sg.content_hash("a: 1\nb: 2"))

whole = sg.validate_request(spec, character_lock=LOCK,
                            skeleton=SKELETON,
                            trace_id=req["trace_id"],
                            skill_packs={"stillgen": "b" * 40})
check("whole request passes", whole["passed"])
check("malformed trace is error",
      not sg.validate_request(spec, trace_id="nope")["passed"])

print("\n%d/%d passed" % (passed, passed + failed))
print("ALL PASS" if failed == 0 else "FAILURES: %d" % failed)
raise SystemExit(0 if failed == 0 else 1)
