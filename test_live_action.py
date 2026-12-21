#!/usr/bin/env python3
"""live_action (실사 영화 질감 프리셋) tests. No external dependencies."""
import stillgen as sg
import live_action as la

DSL = """
frame(width=1024, height=576)
field subject: "a weary detective in a rain-soaked alley" count=1
field action: "turning toward a distant siren" motion=subtle
field setting: "a narrow alley after midnight rain"
field style: "cinematic photographic"
field lighting: "cold street sodium light from the right"
object detective at(0.35, 0.5, 1.0) size=0.4 depth=front
palette naver=#1E2A38:0.5 amber=#C98A3A:0.3 shadow=#0B0F14:0.2
"""

ASSETS = {
    "face_identity": {"ref": "face_detective.png"},
    "body_proportion": {"ref": "body_detective.png"},
    "scene_structure": {"ref": "alley_blocking.png"},
    "color_palette": {"ref": "grade_ref.png",
                      "slots": {"dominant": "#1E2A38",
                                "secondary": "#C98A3A",
                                "shadow": "#0B0F14",
                                "highlight": "#E8D9B8"}},
}

DECL = {
    "preset": "live-action-cinema",
    "opt_in": True,
    "project_style": "live_action",
    "equipment": ["ARRI Alexa Mini LF", "Cooke Panchro/i Classic",
                  "Black Pro-Mist 1/8", "Kodak Vision3"],
    "assets": ASSETS,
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


spec = sg.parse_spec(DSL)
no_style = sg.parse_spec("\n".join(
    ln for ln in DSL.splitlines() if "field style:" not in ln))

# opt-in gate: default refuses
refused = la.compile_live_action_preset()
check("compile refuses without opt_in",
      refused["applied"] is False
      and refused["refused"] == "opt_in_required"
      and refused["fragments"] == [])
check("refusal recorded as dropped loss",
      any(u["source"] == "live_action.opt_in" and u["loss"] == "dropped"
          for u in refused["unsupported"]))
check("scope boundary states 2.5D excluded",
      "2.5d_illustration" in refused["scope"]["excluded_styles"]
      and "2.5D" in refused["scope"]["boundary_ko"])

# opt-in compile: equipment names expand to effect wording
compiled = la.compile_live_action_preset(opt_in=True)
check("compile applies with opt_in",
      compiled["applied"] is True and compiled["refused"] is None)
check("default equipment used (4)",
      [e["name"] for e in compiled["equipment_used"]]
      == list(la.DEFAULT_EQUIPMENT))
eq_frags = [f for f in compiled["fragments"] if f.startswith("촬영 장비 결상")]
check("equipment fragment carries effect, not bare name",
      len(eq_frags) == 4
      and all("—" in f and len(f.split("— ")[1].strip()) > 4
              for f in eq_frags))
check("optical effects present",
      any("부드러운 하이라이트 롤오프" in f for f in compiled["fragments"])
      and any("필름 그레인" in f for f in compiled["fragments"])
      and any("국소적인 자연스러운 과노출" in f for f in compiled["fragments"])
      and any("절제된 디지털 선명도" in f for f in compiled["fragments"]))
check("skin texture present (pores, SSS)",
      any("피부·재질" in f and "모공" in f and "부표면 산란" in f
          for f in compiled["fragments"]))
check("prompt block is reusable method block",
      compiled["prompt_block"] == la.PROMPT_BLOCK_KO
      and "ARRI Alexa Mini LF" in compiled["prompt_block"]
      and "180° 셔터" in compiled["prompt_block"])
check("no adjective-only buzzwords in block",
      "8K" not in compiled["prompt_block"]
      and "Ultra realistic" not in compiled["prompt_block"])
check("4 asset roles carried",
      set(compiled["asset_roles"]) == set(la.ASSET_ROLES)
      and "색상표 에셋" in compiled["asset_roles"]["color_palette"]["ko"])
check("palette slots carried",
      set(compiled["palette_slots"])
      == {"dominant", "secondary", "shadow", "highlight"})
check("negative wording carried", "plastic skin" in compiled["negative"])

eng = la.compile_live_action_preset(
    equipment=["ARRI Alexa Mini LF"], language="en", opt_in=True)
check("english compile uses effect wording",
      eng["applied"] and len(eng["equipment_used"]) == 1
      and any("soft highlight roll-off" in f for f in eng["fragments"])
      and eng["prompt_block"] == la.PROMPT_BLOCK_EN)
check("english skin texture", any("subsurface scattering" in f
                                  for f in eng["fragments"]))

unk = la.compile_live_action_preset(
    equipment=["ARRI Alexa Mini LF", "Mystery Camera X"], opt_in=True)
check("unknown equipment skipped, not emitted bare",
      len(unk["equipment_used"]) == 1
      and all("Mystery Camera X" not in f for f in unk["fragments"])
      and any(u["value"] == "Mystery Camera X" and u["loss"] == "partial"
              for u in unk["unsupported"]))

noskin = la.compile_live_action_preset(opt_in=True,
                                       include_skin_texture=False)
check("skin texture optional",
      not any(f.startswith("피부·재질") for f in noskin["fragments"]))

badlang = la.compile_live_action_preset(opt_in=True, language="fr")
check("unknown language falls back to ko with loss",
      badlang["prompt_block"] == la.PROMPT_BLOCK_KO
      and any(u["source"] == "live_action.language"
              for u in badlang["unsupported"]))

# validation
v = la.validate_live_action(DECL)
check("declaration passes", v["passed"] and v["schema"] == "verdict/1"
      and v["tool"] == "stillgen-live-action")
check("no warnings on full declaration", v["warnings"] == [])

for excluded in ("2.5d_illustration", "anime", "animation",
                 "illustration", "2.5D"):
    bad = dict(DECL, project_style=excluded)
    r = la.validate_live_action(bad)
    check("scope rejects %s" % excluded,
          not r["passed"]
          and any(i["rule"] == "live_action_scope" and not i["ok"]
                  for i in r["lint"]))

r = la.validate_live_action(dict(DECL, opt_in=False))
check("opt_in=false rejected",
      not r["passed"]
      and any(i["rule"] == "live_action_opt_in" and not i["ok"]
              for i in r["lint"]))

r = la.validate_live_action(dict(DECL, preset="other"))
check("wrong preset rejected",
      not r["passed"]
      and any(i["rule"] == "live_action_preset" and not i["ok"]
              for i in r["lint"]))

missing_role = dict(ASSETS)
missing_role.pop("scene_structure")
r = la.validate_live_action(dict(DECL, assets=missing_role))
check("missing asset role rejected",
      not r["passed"]
      and any(i["rule"] == "live_action_asset_roles" and not i["ok"]
              for i in r["lint"]))

no_ref = dict(ASSETS, face_identity={"ref": "  "})
r = la.validate_live_action(dict(DECL, assets=no_ref))
check("asset role without ref rejected",
      not r["passed"]
      and any(i["rule"] == "live_action_asset_roles" and not i["ok"]
              for i in r["lint"]))

flat_palette = dict(ASSETS, color_palette={
    "ref": "grade_ref.png",
    "slots": {"dominant": "#1E2A38", "secondary": "#C98A3A",
              "shadow": "#0B0F14"}})
r = la.validate_live_action(dict(DECL, assets=flat_palette))
check("missing palette slot rejected",
      not r["passed"]
      and any(i["rule"] == "live_action_palette_slots" and not i["ok"]
              for i in r["lint"]))

direct_slots = dict(ASSETS, color_palette={
    "ref": "grade_ref.png", "dominant": "#1E2A38",
    "secondary": "#C98A3A", "shadow": "#0B0F14",
    "highlight": "#E8D9B8"})
check("palette slots accepted directly on color_palette",
      la.validate_live_action(dict(DECL, assets=direct_slots))["passed"])

bad_hex = dict(ASSETS, color_palette={
    "ref": "grade_ref.png",
    "slots": {"dominant": "#12345", "secondary": "#C98A3A",
              "shadow": "#0B0F14", "highlight": "#E8D9B8"}})
r = la.validate_live_action(dict(DECL, assets=bad_hex))
check("malformed palette hex rejected",
      not r["passed"]
      and any(i["rule"] == "live_action_palette_hex" and not i["ok"]
              for i in r["lint"]))

r = la.validate_live_action(dict(DECL, equipment=["Mystery Camera X"]))
check("unknown equipment is warning, not error",
      r["passed"]
      and any(i["rule"] == "live_action_equipment_known"
              and i["severity"] == "warning" for i in r["warnings"]))

# apply
kept = la.apply_live_action_preset(spec, mode="replace", opt_in=False)
check("apply refuses without opt_in",
      kept["fields"]["style"]["text"] == "cinematic photographic"
      and kept["live_action"]["applied"] is False
      and any(u["source"] == "live_action.opt_in"
              for u in kept["unsupported"]))
check("apply does not mutate input",
      spec["fields"]["style"]["text"] == "cinematic photographic"
      and "live_action" not in spec)

filled = la.apply_live_action_preset(no_style, mode="fill", opt_in=True)
check("fill applies to undeclared style",
      filled["fields"]["style"]["text"] == la.PROMPT_BLOCK_KO
      and filled["live_action"]["applied"] is True
      and filled["live_action"]["opt_in"] is True)
check("fill keeps existing declared style (loss recorded)",
      la.apply_live_action_preset(spec, mode="fill", opt_in=True)
      ["fields"]["style"]["text"] == "cinematic photographic")
kept_fill = la.apply_live_action_preset(spec, mode="fill", opt_in=True)
check("fill-kept declaration marked not applied",
      kept_fill["live_action"]["applied"] is False
      and any(u["source"] == "live_action.style"
              and u["loss"] == "dropped"
              for u in kept_fill["unsupported"]))

appended = la.apply_live_action_preset(spec, mode="append", opt_in=True)
check("append keeps declared style and adds preset block",
      appended["fields"]["style"]["text"]
      == "cinematic photographic " + la.PROMPT_BLOCK_KO
      and appended["live_action"]["applied"] is True)

replaced = la.apply_live_action_preset(spec, mode="replace", opt_in=True)
check("replace overwrites with loss recorded",
      replaced["fields"]["style"]["text"] == la.PROMPT_BLOCK_KO
      and any(u["source"] == "live_action.style"
              and u["loss"] == "partial"
              for u in replaced["unsupported"]))
check("input spec still not mutated",
      spec["fields"]["style"]["text"] == "cinematic photographic")

badmode = la.apply_live_action_preset(no_style, mode="nope", opt_in=True)
check("invalid mode falls back to fill with loss",
      badmode["fields"]["style"]["text"] == la.PROMPT_BLOCK_KO
      and any(u["source"] == "live_action.mode"
              for u in badmode["unsupported"]))

# connect to compile_request / validate_request
req = sg.compile_request(replaced, negative=["blurry"],
                         trace_id="beat:alley>shot:turn>dsl:live")
check("compile_request carries live_action marker",
      req["live_action"]["preset"] == "live-action-cinema"
      and req["live_action"]["opt_in"] is True)
check("compile_request prompt contains preset block",
      any("ARRI Alexa Mini LF" in f and "하이라이트 롤오프" in f
          for f in req["prompt_fragments"]))
whole = sg.validate_request(replaced, trace_id=req["trace_id"],
                            skill_packs={"stillgen": "c" * 40})
check("whole request still passes", whole["passed"])

print("\n%d/%d passed" % (passed, passed + failed))
print("ALL PASS" if failed == 0 else "FAILURES: %d" % failed)
raise SystemExit(0 if failed == 0 else 1)
