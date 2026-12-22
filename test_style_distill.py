#!/usr/bin/env python3
"""style_distill (일러스트·2.5D 스타일 분리 추출) tests.

No external dependencies for the core tests. The optional pixel
measurement tests need Pillow; when Pillow is absent they are reported
as SKIP instead of FAIL, and the missing-Pillow path is tested via a
monkeypatched loader either way.
"""
import os
import shutil
import tempfile

import stillgen as sg
import live_action as la
import style_distill as sd

DSL = """
frame(width=1024, height=576)
field subject: "a knight resting beneath a bare tree" count=1
field action: "catching breath, sword lowered" motion=subtle
field setting: "a windswept ridge before dawn"
field style: "2.5D illustration"
field lighting: "low dawn light from the left"
object knight at(0.5, 0.45, 1.0) size=0.4 depth=front
palette navy=#1E2A38:0.5 cream=#E8DCC8:0.3 accent=#E07A5F:0.2
"""

PALETTE = {"dominant": ["#E8DCC8", "#D9C7B0"],
           "shadow": ["#3A4A5C", "#2B3644"],
           "accent": ["#E07A5F"]}

passed = failed = skipped = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL", name)


def skip(name, why):
    global skipped
    skipped += 1
    print("SKIP", name, "-", why)


def _rules(verdict, kind="errors"):
    return [e["rule"] for e in verdict[kind]]


def _has_rule(verdict, rule):
    return any(i["rule"] == rule for i in verdict["lint"])


def _lint_item(verdict, rule):
    for i in verdict["lint"]:
        if i["rule"] == rule:
            return i
    return None


spec = sg.parse_spec(DSL)
no_style = sg.parse_spec("\n".join(
    ln for ln in DSL.splitlines() if "field style:" not in ln))

# =============================================================== distill_spec
prof = sd.distill_spec({"medium_style": "2.5d_illustration",
                        "palette": PALETTE,
                        "style_text": "2.5D illustration, thin dark brown "
                                      "linework, soft gradient shading"})
check("distill_spec returns StyleProfile (dict + attr access)",
      isinstance(prof, sd.StyleProfile) and isinstance(prof, dict)
      and prof.medium_style == "2.5d_illustration"
      and prof["schema"] == sd.SCHEMA and prof["kind"] == "style_profile"
      and prof["preset"] == sd.PRESET_ID
      and prof["axis"] == "L5_style_expression")
check("unknown attribute raises AttributeError",
      isinstance(getattr(prof, "nope", None), type(None)))
try:
    prof.nope
    attr_raised = False
except AttributeError:
    attr_raised = True
check("StyleProfile attr accessor raises AttributeError", attr_raised)
check("separated axes present (linework/shading/contrast_lighting)",
      set(prof["linework"]) == set(sd.LINEWORK_KEYS)
      and set(prof["shading"]) == set(sd.SHADING_KEYS)
      and set(prof["contrast_lighting"]) == set(sd.CONTRAST_KEYS))
check("palette has dominant/shadow/accent HEX lists",
      set(prof["palette"]) == set(sd.PALETTE_SLOTS)
      and prof["palette"]["dominant"] == ["#E8DCC8", "#D9C7B0"]
      and prof["palette"]["shadow"] == ["#3A4A5C", "#2B3644"]
      and prof["palette"]["accent"] == ["#E07A5F"])
check("all preset defaults filled and recorded",
      all("%s.%s" % (sec, k) in prof["preset_filled"]
          for sec, keys in (("linework", sd.LINEWORK_KEYS),
                            ("shading", sd.SHADING_KEYS),
                            ("contrast_lighting", sd.CONTRAST_KEYS))
          for k in keys))
check("preset-filled sections tagged prompt_intent, palette declared",
      prof["evidence"]["linework"] == "prompt_intent"
      and prof["evidence"]["shading"] == "prompt_intent"
      and prof["evidence"]["contrast_lighting"] == "prompt_intent"
      and prof["evidence"]["palette"] == "declared")
check("style_text kept verbatim with declared wording",
      prof["style_text"].startswith("2.5D illustration"))

for medium in sd.MEDIUM_STYLES:
    p = sd.distill_spec(medium)
    preset = sd.PRESETS[medium]
    check("preset %s fills all axes" % medium,
          p["medium_style"] == medium
          and p["linework"] == preset["linework"]
          and p["shading"] == preset["shading"]
          and p["contrast_lighting"] == preset["contrast_lighting"]
          and p["unsupported"] == [])
check("string shorthand equals dict medium_style",
      sd.distill_spec("watercolor")["shading"]["type"] == "watercolor_bleed")
check("None source defaults to 2.5d_illustration",
      sd.distill_spec()["medium_style"] == "2.5d_illustration")
check("ink_monochrome preset is hatching monochrome",
      sd.distill_spec("ink_monochrome")["linework"]["hatching"] is True
      and sd.distill_spec("ink_monochrome")["linework"]["color"]
      == "ink_black")
check("watercolor preset uses bleed + paper highlights",
      sd.distill_spec("watercolor")["shading"]
      == {"type": "watercolor_bleed", "highlight_hardness": "paper"})
check("cel_shaded preset uses cel + hard rim",
      sd.distill_spec("cel_shaded")["shading"]["type"] == "cel"
      and sd.distill_spec("cel_shaded")["contrast_lighting"]["rim_light"]
      == "hard_rim")
check("sharp_manga_color preset uses crisp line + high contrast",
      sd.distill_spec("sharp_manga_color")["linework"]["thickness"]
      == "crisp_variable"
      and sd.distill_spec("sharp_manga_color")
      ["contrast_lighting"]["contrast"] == "high")

partial = sd.distill_spec({
    "medium_style": "2.5d_illustration",
    "linework": {"thickness": "hairline"},
    "shading": {"type": "semi_real_gradient",
                "highlight_hardness": "diffuse"}})
check("partial override merges over preset defaults",
      partial["linework"]["thickness"] == "hairline"
      and partial["linework"]["color"] == "dark_brown"
      and partial["shading"]["type"] == "semi_real_gradient"
      and partial["evidence"]["linework"] == "declared"
      and partial["evidence"]["shading"] == "declared")
check("preset_filled lists only preset-supplied keys",
      "linework.color" in partial["preset_filled"]
      and "linework.thickness" not in partial["preset_filled"]
      and "shading.type" not in partial["preset_filled"])

unk_src = sd.distill_spec({"medium_style": "2.5d_illustration",
                           "linework": {"glow": "x"},
                           "mystery": 1})
check("unknown source/section keys recorded as dropped loss",
      any(u["source"] == "style_distill.linework.glow"
          and u["loss"] == "dropped" for u in unk_src["unsupported"])
      and any(u["source"] == "style_distill.mystery"
              and u["loss"] == "dropped" for u in unk_src["unsupported"]))

bad_sec = sd.distill_spec({"medium_style": "watercolor",
                           "shading": "soft"})
check("non-dict section falls back to preset with partial loss",
      bad_sec["shading"] == sd.PRESETS["watercolor"]["shading"]
      and any(u["source"] == "style_distill.shading"
              and u["loss"] == "partial" for u in bad_sec["unsupported"]))

unk_med = sd.distill_spec("oil_painting")
check("unknown medium_style keeps declaration + preset defaults + loss",
      unk_med["medium_style"] == "oil_painting"
      and unk_med["linework"] == sd.PRESETS["2.5d_illustration"]["linework"]
      and any(u["source"] == "style_distill.medium_style"
              and u["loss"] == "partial" for u in unk_med["unsupported"]))
check("unknown medium_style fails validation",
      not sd.validate_style_isolation(unk_med)["passed"]
      and "style_medium_style" in _rules(
          sd.validate_style_isolation(unk_med)))

bad_ev = sd.distill_spec({"medium_style": "watercolor",
                          "evidence": "vibes",
                          "palette": PALETTE})
check("unknown evidence tag recorded as hypothesis with loss",
      bad_ev["evidence"]["palette"] == "hypothesis"
      and any(u["source"] == "style_distill.evidence.palette"
              and u["loss"] == "partial" for u in bad_ev["unsupported"]))
ev_dict = sd.distill_spec({"medium_style": "watercolor",
                           "palette": PALETTE,
                           "evidence": {"palette": "measured"}})
check("evidence dict applies per section",
      ev_dict["evidence"]["palette"] == "measured"
      and ev_dict["evidence"]["linework"] == "prompt_intent")

pal_norm = sd.distill_spec({
    "medium_style": "watercolor",
    "palette": {"dominant": "#e8dcc8", "shadow": ["#3a4a5c"],
                "accent": ["#e07a5f"], "extra": ["#000000"]}})
check("palette normalises single string -> list and upper-cases hex",
      pal_norm["palette"]["dominant"] == ["#E8DCC8"]
      and pal_norm["palette"]["shadow"] == ["#3A4A5C"])
check("unknown palette slot dropped with loss",
      any(u["source"] == "style_distill.palette.extra"
          and u["loss"] == "dropped" for u in pal_norm["unsupported"]))
pal_bad = sd.distill_spec({"medium_style": "watercolor",
                           "palette": {"dominant": ["rose"],
                                       "shadow": ["#3A4A5C"],
                                       "accent": ["#E07A5F"]}})
check("non-hex palette value kept verbatim for the gate",
      pal_bad["palette"]["dominant"] == ["rose"]
      and not sd.validate_style_isolation(pal_bad)["passed"])
non_str_text = sd.distill_spec({"medium_style": "watercolor",
                                "style_text": 123})
check("non-string style_text dropped with loss",
      "style_text" not in non_str_text
      and any(u["source"] == "style_distill.style_text"
              for u in non_str_text["unsupported"]))

# ========================================================= validate: clean
v = sd.validate_style_isolation(prof)
check("clean profile passes isolation",
      v["passed"] and v["schema"] == "verdict/1"
      and v["tool"] == "stillgen-style-distill"
      and v["errors"] == [] and v["warnings"] == [])
check("clean profile verdict carries mode/hits/fixes",
      v["mode"] == "illustration" and v["subject_hits"] == []
      and v["live_action_hits"] == [] and v["fixes"] == []
      and v["fixed_style_text"] is None)
check("clean profile reports isolation rules ok",
      _has_rule(v, "style_subject_isolation")
      and _lint_item(v, "style_subject_isolation")["ok"]
      and _has_rule(v, "style_live_action_contamination")
      and _lint_item(v, "style_live_action_contamination")["ok"]
      and _lint_item(v, "style_live_action_exclusive")["ok"]
      and _lint_item(v, "style_palette_hex")["ok"])

wrapper = {"profile": prof, "project_style": "2.5d_illustration",
           "style_text": "clean expression wording: thin brown line, "
                         "soft gradient shading, muted palette",
           "prompt": "2.5D illustration, soft shading, thin linework"}
check("wrapper decl with clean style_text and prompt passes",
      sd.validate_style_isolation(wrapper)["passed"] and
      sd.validate_style_isolation(wrapper)["fixes"] == [])

# ================================================== validate: subject leaks
for term_text, expected in (("2.5D illustration with roses in the "
                             "background", "roses"),
                            ("soft shading, a single rose", "rose"),
                            ("thin line, flower border", "flower"),
                            ("cel shading, cherry blossom decoration",
                             "cherry blossom"),
                            ("portrait of a calm expression", "portrait of"),
                            ("2.5D style for character name", "character name")):
    d = sd.distill_spec({"medium_style": "2.5d_illustration",
                         "style_text": term_text})
    r = sd.validate_style_isolation(d)
    item = _lint_item(r, "style_subject_isolation")
    ok = (not r["passed"] and "style_subject_isolation" in _rules(r)
          and item is not None and not item["ok"]
          and any(f["found"] == expected for f in r["fixes"])
          and any(expected in f["fix"] for f in r["fixes"])
          and "fix" in item
          and expected not in r["fixed_style_text"])
    check("subject leak blocked: %s" % expected, ok)

for ko_text, expected in (("배경에 장미가 있는 스타일", "장미"),
                          ("꽃 장식이 있는 셀 셰이딩", "꽃"),
                          ("벚꽃 배경의 일러스트", "벚꽃"),
                          ("인물 묘사가 섞인 스타일", "인물"),
                          ("얼굴 클로즈업 스타일", "얼굴")):
    d = sd.distill_spec({"medium_style": "cel_shaded",
                         "style_text": ko_text})
    r = sd.validate_style_isolation(d)
    check("Korean subject leak blocked: %s" % expected,
          not r["passed"]
          and any(f["found"] == expected for f in r["fixes"])
          and any(h["term"] == expected for h in r["subject_hits"]))

clean_substrings = sd.distill_spec({
    "medium_style": "watercolor",
    "style_text": "delicate outline, prose-like calm, category of soft "
                  "tone, rosemary_wash"})
r_clean = sd.validate_style_isolation(clean_substrings)
check("word-boundary guard avoids false positives "
      "(delicate/prose/category/rosemary_wash)",
      r_clean["passed"] and r_clean["subject_hits"] == [])

pal_leak = sd.distill_spec({
    "medium_style": "2.5d_illustration",
    "palette": {"dominant": ["rose"], "shadow": ["#3A4A5C"],
                "accent": ["#E07A5F"]}})
r_pal = sd.validate_style_isolation(pal_leak)
check("object name inside palette blocked (hex + subject isolation)",
      not r_pal["passed"]
      and "style_palette_hex" in _rules(r_pal)
      and "style_subject_isolation" in _rules(r_pal)
      and any(h["where"] == "profile.palette.dominant[0]"
              for h in r_pal["subject_hits"])
      and any(f["rule"] == "style_palette_hex"
              and "#RRGGBB" in f["fix"] for f in r_pal["fixes"]))

text_only = {"style_text": "2.5D illustration, roses everywhere",
             "project_style": "2.5d_illustration"}
r_txt = sd.validate_style_isolation(text_only)
check("text-only declaration still blocked on subject leak",
      not r_txt["passed"] and "style_subject_isolation" in _rules(r_txt)
      and "roses" not in r_txt["fixed_style_text"]
      and "2.5D illustration" in r_txt["fixed_style_text"])

r_prompt = sd.validate_style_isolation({
    "profile": sd.distill_spec("cel_shaded"),
    "prompt": "cel shaded style, cherry blossoms falling"})
check("wrapper prompt text leaks are scanned too",
      not r_prompt["passed"]
      and any(h["where"] == "prompt" and h["term"] == "cherry blossoms"
              for h in r_prompt["subject_hits"]))

# ============================================= validate: live_action barrier
r_la_proj = sd.validate_style_isolation(
    {"profile": prof, "project_style": "live_action"})
check("project_style live_action rejected as exclusive",
      not r_la_proj["passed"]
      and "style_live_action_exclusive" in _rules(r_la_proj)
      and _lint_item(r_la_proj, "style_live_action_exclusive")["fix"]
      and any(f["rule"] == "style_live_action_exclusive"
              for f in r_la_proj["fixes"]))
check("project_style live-action-cinema alias rejected",
      not sd.validate_style_isolation(
          {"profile": prof, "project_style":
           "live-action-cinema"})["passed"])

r_la_marker = sd.validate_style_isolation({
    "profile": prof,
    "live_action": {"preset": "live-action-cinema", "applied": True}})
check("active live_action marker rejected as exclusive",
      not r_la_marker["passed"]
      and "style_live_action_exclusive" in _rules(r_la_marker))
r_la_refused = sd.validate_style_isolation({
    "profile": prof,
    "live_action": {"preset": "live-action-cinema", "applied": False}})
check("refused live_action marker (applied=False) does not fail",
      r_la_refused["passed"]
      and _lint_item(r_la_refused,
                     "style_live_action_exclusive")["ok"])
r_preset = sd.validate_style_isolation({
    "profile": prof, "preset": "live-action-cinema"})
check("live-action preset field rejected as exclusive",
      not r_preset["passed"]
      and "style_live_action_exclusive" in _rules(r_preset))

for la_phrase in ("delicate organic film grain",
                  "subtle optical aberration",
                  "natural skin with visible pores",
                  "subsurface scattering skin",
                  "filmed at 24fps",
                  "광학 수차가 있는 필름 그레인",
                  "모공이 보이는 피부",
                  "부표면 산란"):
    d = sd.distill_spec({"medium_style": "2.5d_illustration",
                         "style_text": "2.5D illustration, " + la_phrase})
    r = sd.validate_style_isolation(d)
    check("live_action vocabulary blocked in illustration mode: %s"
          % la_phrase.split()[0],
          not r["passed"]
          and "style_live_action_contamination" in _rules(r)
          and any(f["rule"] == "style_live_action_contamination"
                  and "fix" in f for f in r["fixes"])
          and "fix" in _lint_item(r,
                                  "style_live_action_contamination"))

r_block = sd.validate_style_isolation({
    "profile": prof, "style_text": la.PROMPT_BLOCK_KO})
check("live_action PROMPT_BLOCK_KO pasted into style is blocked",
      not r_block["passed"]
      and "style_live_action_contamination" in _rules(r_block))

# cross-module symmetry with live_action.py
check("live_action.is_excluded_style lists 2.5d_illustration",
      la.is_excluded_style("2.5d_illustration")
      and la.is_excluded_style("cel_shaded"))
la_decl_bad = {"preset": "live-action-cinema", "opt_in": True,
               "project_style": "2.5d_illustration",
               "equipment": ["ARRI Alexa Mini LF"],
               "assets": {"face_identity": {"ref": "f.png"},
                          "body_proportion": {"ref": "b.png"},
                          "scene_structure": {"ref": "s.png"},
                          "color_palette": {
                              "ref": "c.png",
                              "slots": {"dominant": "#1E2A38",
                                        "secondary": "#C98A3A",
                                        "shadow": "#0B0F14",
                                        "highlight": "#E8D9B8"}}}}
r_la = la.validate_live_action(la_decl_bad)
check("live_action rejects 2.5d (symmetric guard)",
      not r_la["passed"] and "live_action_scope" in _rules(r_la))
check("style_distill mode detection: live_action vs illustration",
      sd.validate_style_isolation({"profile": prof})["mode"]
      == "illustration"
      and sd.validate_style_isolation(
          {"project_style": "live_action"})["mode"] == "live_action"
      and sd.validate_style_isolation(
          {"project_style": "oil_painting",
           "style_text": "soft"})["mode"] == "unknown")

# ================================================ validate: structure/palette
r_nopal = sd.validate_style_isolation(sd.distill_spec("watercolor"))
check("empty palette slots are warning, not error",
      r_nopal["passed"]
      and "style_palette_slots" in _rules(r_nopal, "warnings")
      and _lint_item(r_nopal, "style_palette_slots")["severity"] == "warning")
bad_hex = sd.distill_spec({
    "medium_style": "watercolor",
    "palette": {"dominant": ["#12345"], "shadow": ["#3A4A5C"],
                "accent": ["#E07A5F"]}})
r_hex = sd.validate_style_isolation(bad_hex)
check("malformed palette hex is an error with fix",
      not r_hex["passed"] and "style_palette_hex" in _rules(r_hex)
      and _lint_item(r_hex, "style_palette_hex")["fix"])
missing_key = sd.distill_spec("2.5d_illustration")
missing_key["linework"].pop("hatching")
r_miss = sd.validate_style_isolation(missing_key)
check("missing linework key is an error with fix",
      not r_miss["passed"] and "style_linework_fields" in _rules(r_miss)
      and "hatching" in _lint_item(r_miss,
                                   "style_linework_fields")["detail"]
      and any(f["rule"] == "style_linework_fields"
              for f in r_miss["fixes"]))
bad_vocab = sd.distill_spec({"medium_style": "2.5d_illustration",
                             "linework": {"thickness": "zigzag"},
                             "palette": PALETTE})
r_vocab = sd.validate_style_isolation(bad_vocab)
check("unknown vocabulary token is warning only",
      r_vocab["passed"]
      and _lint_item(r_vocab, "style_vocabulary")["severity"] == "warning"
      and "zigzag" in _lint_item(r_vocab, "style_vocabulary")["detail"])
bad_bool = sd.distill_spec({"medium_style": "2.5d_illustration",
                            "linework": {"hatching": "yes"},
                            "palette": PALETTE})
r_bool = sd.validate_style_isolation(bad_bool)
check("non-boolean hatching is an error",
      not r_bool["passed"] and "style_boolean_fields" in _rules(r_bool))
bad_ev_profile = sd.distill_spec({"medium_style": "watercolor",
                                  "palette": PALETTE})
bad_ev_profile["evidence"]["palette"] = "vibes"
r_ev = sd.validate_style_isolation(bad_ev_profile)
check("unknown evidence tag caught by validator",
      not r_ev["passed"] and "style_evidence_tags" in _rules(r_ev))
r_non = sd.validate_style_isolation("not a dict")
check("non-dict declaration rejected",
      not r_non["passed"]
      and "style_isolation_declaration" in _rules(r_non))
r_scope = sd.validate_style_isolation({"project_style": "oil_painting",
                                       "style_text": "soft gradient"})
check("unknown project_style is warning scope rule",
      r_scope["passed"] and "style_project_scope" in _rules(r_scope,
                                                            "warnings"))

# ===================================================== compile_style_prompt
cp = sd.compile_style_prompt(prof)
check("compile returns str subclass with positive/negative parts",
      isinstance(cp, str) and isinstance(cp, sd.CompiledStylePrompt)
      and isinstance(cp.positive, str) and len(cp.negative) > 0)
check("positive prompt carries medium/line/shading/contrast/palette",
      "2.5D 일러스트레이션" in cp.positive
      and "가는 선" in cp.positive
      and "진한 갈색 선색" in cp.positive
      and "부드러운 외곽선" in cp.positive
      and "해칭 없음" in cp.positive
      and "부드러운 그라데이션 셰이딩" in cp.positive
      and "부드러운 하이라이트" in cp.positive
      and "중간 명암 대비" in cp.positive
      and "부드러운 림라이트" in cp.positive
      and "그래픽 대비 톤 없음" in cp.positive
      and "주조 #E8DCC8 #D9C7B0" in cp.positive
      and "그림자 #3A4A5C #2B3644" in cp.positive
      and "강조 #E07A5F" in cp.positive)
check("positive prompt is compact (<= 400 chars, single line)",
      len(cp.positive) <= 400 and "\n" not in cp.positive)
check("positive prompt has zero subject words",
      list(sd._SUBJECT_RE.finditer(cp.positive)) == []
      and list(sd._LA_RE.finditer(cp.positive)) == [])
check("negative tail attached by default",
      "\nnegative: " in str(cp) and str(cp).startswith(cp.positive)
      and "장미" in cp.negative and "필름 그레인" in cp.negative
      and any(tok in str(cp).split("\nnegative: ")[1]
              for tok in cp.negative))
cp_noneg = sd.compile_style_prompt(prof, include_negative=False)
check("include_negative=False omits negative tail",
      "negative:" not in str(cp_noneg) and str(cp_noneg) == cp_noneg.positive)
cp_extra = sd.compile_style_prompt(prof, extra_negative=["text watermark"])
check("extra_negative appended to tail",
      "text watermark" in str(cp_extra)
      and any("text watermark" in n for n in cp_extra.negative))

cp_en = sd.compile_style_prompt(prof, language="en")
check("English compile carries labels and palette",
      "2.5D illustration" in cp_en.positive
      and "thin line" in cp_en.positive
      and "dark brown line colour" in cp_en.positive
      and "soft gradient shading" in cp_en.positive
      and "medium tonal contrast" in cp_en.positive
      and "dominant #E8DCC8 #D9C7B0" in cp_en.positive
      and "accent #E07A5F" in cp_en.positive
      and "roses" in cp_en.negative
      and list(sd._SUBJECT_RE.finditer(cp_en.positive)) == [])
cp_fr = sd.compile_style_prompt(prof, language="fr")
check("invalid language falls back to ko with loss",
      cp_fr.positive == cp.positive
      and any(u["source"] == "style_distill.language"
              for u in cp_fr.losses))

leak_profile = sd.distill_spec({
    "medium_style": "2.5d_illustration",
    "style_text": "2.5D illustration with roses and film grain",
    "palette": PALETTE})
try:
    sd.compile_style_prompt(leak_profile)
    raised = False
    raised_verdict = None
except sd.StyleIsolationError as exc:
    raised = True
    raised_verdict = exc.verdict
check("compile refuses leaking profile with StyleIsolationError",
      raised and raised_verdict is not None
      and not raised_verdict["passed"]
      and "roses" in str(raised_verdict["fixes"]))
loose = sd.compile_style_prompt(leak_profile, strict=False)
check("strict=False compiles anyway and records gate loss",
      any(u["source"] == "style_distill.isolation"
          and u["loss"] == "partial" for u in loose.losses))

for medium, expected_bits in (
        ("sharp_manga_color", ("선명한 컬러 만화", "셀 셰이딩",
                               "강한 외곽선")),
        ("ink_monochrome", ("흑백 잉크", "해칭 있음", "먹색 선색",
                            "강한 명암 대비")),
        ("watercolor", ("수채화", "수채 번짐", "종이 흰 여백 "
                        "하이라이트")),
        ("cel_shaded", ("셀 셰이딩 애니메이션", "선명한 림라이트",
                        "그래픽 대비 톤 있음"))):
    p = sd.distill_spec({"medium_style": medium, "palette": PALETTE})
    prompt = sd.compile_style_prompt(p, include_negative=False)
    check("medium %s compiles clean" % medium,
          all(b in prompt.positive for b in expected_bits)
          and list(sd._SUBJECT_RE.finditer(prompt.positive)) == []
          and list(sd._LA_RE.finditer(prompt.positive)) == []
          and len(prompt.positive) <= 400)

nopal_prompt = sd.compile_style_prompt(sd.distill_spec("watercolor"),
                                       include_negative=False)
check("profile without palette compiles without palette wording + loss",
      "색상표:" not in str(nopal_prompt)
      and any(u["source"] == "style_distill.palette.dominant"
              for u in nopal_prompt.losses))
vocab_prompt = sd.compile_style_prompt(bad_vocab, include_negative=False)
check("unknown vocabulary token emitted verbatim",
      "zigzag" in vocab_prompt.positive)

# ================================================ optional pixel measures
HAS_PIL = sd._load_pil() is not None
tmpdir = tempfile.mkdtemp(prefix="style-distill-test-")


def _make_image(path, w, h, pixel_fn):
    Image = sd._load_pil()
    im = Image.new("RGB", (w, h))
    im.putdata([pixel_fn(x, y) for y in range(h) for x in range(w)])
    im.save(path)


if HAS_PIL:
    regions_p = os.path.join(tmpdir, "regions.png")
    solid_p = os.path.join(tmpdir, "solid.png")
    checker_p = os.path.join(tmpdir, "checker.png")
    big_p = os.path.join(tmpdir, "big.png")
    _make_image(regions_p, 64, 64,
                lambda x, y: (30, 42, 56) if x < 38 else
                ((232, 220, 200) if x < 57 else (224, 122, 95)))
    _make_image(solid_p, 32, 32, lambda x, y: (128, 128, 128))
    _make_image(checker_p, 32, 32,
                lambda x, y: (0, 0, 0) if (x + y) % 2 == 0
                else (255, 255, 255))
    _make_image(big_p, 400, 200, lambda x, y: (200, 120, 60))

    meas = sd.extract_style_measurements(regions_p, top_n=2)
    check("measurement returns measured status + tags",
          meas["status"] == "measured"
          and meas["schema"] == sd.SCHEMA
          and meas["kind"] == "style_measurements"
          and meas["tags"]["measured"] == "[측정값]"
          and meas["tags"]["estimate"] == "[추정/수동 확인]")
    m = meas["measured"]
    check("dominant HEX extracted (top_n=2)",
          m["palette"]["dominant"] == ["#1E2A38", "#E8DCC8"]
          and m["palette"]["tag"] == "[측정값]")
    check("shadow HEX extracted from darkest quartile",
          m["palette"]["shadow"] == ["#1E2A38"])
    check("accent HEX extracted (high-chroma, non-dominant)",
          m["palette"]["accent"] == ["#E07A5F"])
    check("luminance contrast measured (mean/std/percentiles)",
          0.35 < m["luminance"]["mean"] < 0.50
          and m["luminance"]["std"] > 0.25
          and m["luminance"]["p05"] <= m["luminance"]["p50"]
          < m["luminance"]["p95"]
          and m["luminance"]["percentile_span"] > 0.3
          and m["luminance"]["tag"] == "[측정값]")
    check("saturation summary measured",
          0.3 < m["saturation"]["mean"] < 0.45
          and m["saturation"]["std"] > 0
          and 0.0 <= m["saturation"]["high_ratio"] <= 1.0
          and m["saturation"]["tag"] == "[측정값]")
    check("edge density measured with assumed threshold",
          m["edge_density"]["edge_ratio"] > 0
          and m["edge_density"]["threshold"] == 0.1
          and m["edge_density"]["threshold_basis"] == "assumed"
          and m["edge_density"]["tag"] == "[측정값]")
    check("sample metadata recorded",
          m["sample"]["width"] == 64 and m["sample"]["height"] == 64
          and m["sample"]["pixels"] == 4096
          and m["sample"]["resampled"] is False
          and m["sample"]["tag"] == "[측정값]")
    check("all measured evidence tags say measured",
          all(v == "measured" for v in meas["evidence"].values()))
    est = meas["estimates"]
    check("aesthetic estimates kept as [추정/수동 확인], value None",
          set(est) == {"medium_style", "linework", "shading",
                       "contrast_lighting"}
          and all(e["tag"] == "[추정/수동 확인]" and e["value"] is None
                  for e in est.values())
          and "엣지 밀도" in est["linework"]["hint"]
          and "표준편차" in est["shading"]["hint"])
    check("estimates never promote to measured evidence",
          "medium_style" not in meas["evidence"]
          and "linework" not in meas["evidence"])

    meas3 = sd.extract_style_measurements(regions_p)
    check("default top_n=3 dominant includes third cluster",
          len(meas3["measured"]["palette"]["dominant"]) == 3
          and "#E07A5F" in meas3["measured"]["palette"]["dominant"])

    solid = sd.extract_style_measurements(solid_p)
    checker = sd.extract_style_measurements(checker_p)
    region_edge = m["edge_density"]["edge_ratio"]
    solid_edge = solid["measured"]["edge_density"]["edge_ratio"]
    checker_edge = checker["measured"]["edge_density"]["edge_ratio"]
    check("flat image has zero edge density and zero gradient",
          solid_edge == 0
          and solid["measured"]["edge_density"]["mean_gradient"] == 0)
    check("edge density orders flat < regions < checkerboard",
          solid_edge < region_edge < checker_edge
          and checker_edge > 0.9)
    check("flat gray image has no accent cluster",
          solid["measured"]["palette"]["accent"] == []
          and solid["measured"]["saturation"]["mean"] == 0)

    big = sd.extract_style_measurements(big_p, max_side=64)
    check("large image downscaled for measurement with resampled flag",
          big["status"] == "measured"
          and big["measured"]["sample"]["resampled"] is True
          and big["measured"]["sample"]["width"] == 64
          and big["measured"]["sample"]["original_width"] == 400
          and big["measured"]["sample"]["height"] == 32)

    combined = sd.distill_spec({
        "medium_style": "watercolor",
        "palette": meas["measured"]["palette"],
        "evidence": "measured"})
    check("measured palette feeds distill_spec cleanly",
          combined["palette"]["dominant"] == ["#1E2A38", "#E8DCC8"]
          and combined["palette"]["accent"] == ["#E07A5F"]
          and combined["evidence"]["palette"] == "measured"
          and sd.validate_style_isolation(combined)["passed"])
else:
    for name in ("measurement returns measured status + tags",
                 "dominant HEX extracted (top_n=2)",
                 "shadow HEX extracted from darkest quartile",
                 "accent HEX extracted (high-chroma, non-dominant)",
                 "luminance contrast measured (mean/std/percentiles)",
                 "saturation summary measured",
                 "edge density measured with assumed threshold",
                 "sample metadata recorded",
                 "all measured evidence tags say measured",
                 "aesthetic estimates kept as [추정/수동 확인], value None",
                 "estimates never promote to measured evidence",
                 "default top_n=3 dominant includes third cluster",
                 "flat image has zero edge density and zero gradient",
                 "edge density orders flat < regions < checkerboard",
                 "flat gray image has no accent cluster",
                 "large image downscaled for measurement with resampled flag",
                 "measured palette feeds distill_spec cleanly"):
        skip(name, "Pillow not installed")

missing = sd.extract_style_measurements(
    os.path.join(tmpdir, "does-not-exist.png"))
check("missing file returns explicit skipped/file_not_found",
      missing["status"] == "skipped"
      and (missing["reason"] == "file_not_found"
           if HAS_PIL else
           missing["reason"] in ("file_not_found", "pillow_not_installed"))
      and missing["measured"] is None
      and missing["unsupported"][0]["loss"] == "dropped")

not_image_p = os.path.join(tmpdir, "not-an-image.png")
with open(not_image_p, "w") as fh:
    fh.write("this is not a png")
bad_img = sd.extract_style_measurements(not_image_p)
if HAS_PIL:
    check("corrupt image returns explicit skipped/unreadable_image",
          bad_img["status"] == "skipped"
          and bad_img["reason"] == "unreadable_image"
          and bad_img["measured"] is None)
else:
    skip("corrupt image returns explicit skipped/unreadable_image",
         "Pillow not installed")

orig_load_pil = sd._load_pil
try:
    sd._load_pil = lambda: None
    no_pil = sd.extract_style_measurements(
        os.path.join(tmpdir, "regions.png"))
finally:
    sd._load_pil = orig_load_pil
check("missing Pillow returns explicit skipped/pillow_not_installed",
      no_pil["status"] == "skipped"
      and no_pil["reason"] == "pillow_not_installed"
      and no_pil["measured"] is None
      and "Pillow" in no_pil["detail"])

# ================================================= apply_style_distill
filled = sd.apply_style_distill(no_style, prof, mode="fill")
check("fill applies compiled prompt to undeclared style",
      filled["fields"]["style"]["text"]
      == sd.compile_style_prompt(prof, include_negative=True)
      and filled["style_distill"]["applied"] is True
      and filled["style_distill"]["preset"] == sd.PRESET_ID
      and filled["style_distill"]["medium_style"] == "2.5d_illustration"
      and filled["style_distill"]["mode"] == "fill")
check("input spec not mutated by apply",
      "style" not in no_style["fields"]
      and "style_distill" not in no_style)
kept_fill = sd.apply_style_distill(spec, prof, mode="fill")
check("fill keeps declared style and records dropped loss",
      kept_fill["fields"]["style"]["text"] == "2.5D illustration"
      and kept_fill["style_distill"]["applied"] is False
      and any(u["source"] == "style_distill.style"
              and u["loss"] == "dropped"
              for u in kept_fill["unsupported"]))
appended = sd.apply_style_distill(spec, prof, mode="append",
                                  include_negative=False)
check("append keeps declaration and adds compiled prompt",
      appended["fields"]["style"]["text"].startswith("2.5D illustration ")
      and "negative:" not in appended["fields"]["style"]["text"]
      and appended["style_distill"]["applied"] is True
      and appended["style_distill"]["mode"] == "append")
replaced = sd.apply_style_distill(spec, prof, mode="replace")
check("replace overwrites with partial loss recorded",
      str(replaced["fields"]["style"]["text"]).startswith(
          "표현 층 전용 스타일")
      and any(u["source"] == "style_distill.style"
              and u["loss"] == "partial"
              for u in replaced["unsupported"])
      and spec["fields"]["style"]["text"] == "2.5D illustration")
bad_mode = sd.apply_style_distill(no_style, prof, mode="nope")
check("invalid mode falls back to fill with loss",
      bad_mode["style_distill"]["applied"] is True
      and bad_mode["style_distill"]["mode"] == "fill"
      and any(u["source"] == "style_distill.mode"
              and u["loss"] == "partial" for u in bad_mode["unsupported"]))
refused = sd.apply_style_distill(spec, leak_profile, mode="replace")
check("leaking profile not applied; refusal recorded",
      refused["fields"]["style"]["text"] == "2.5D illustration"
      and refused["style_distill"]["applied"] is False
      and refused["style_distill"]["reason"] == "style_isolation_failed"
      and any(u["source"] == "style_distill.isolation"
              for u in refused["unsupported"])
      and not any(u["source"] == "style_distill.isolation"
                  for u in spec.get("unsupported", [])))
applied_en = sd.apply_style_distill(no_style, prof, mode="fill",
                                    language="en", include_negative=False)
en_text = applied_en["fields"]["style"]["text"]
check("apply supports English compiled prompt",
      "2.5D illustration" in en_text
      and "Expression-layer style only" in en_text)

req = sg.compile_request(replaced, negative=["blurry"],
                         trace_id="beat:ridge>shot:rest>dsl:knight-v1")
check("compile_request carries style_distill marker",
      req["style_distill"]["preset"] == sd.PRESET_ID
      and req["style_distill"]["applied"] is True
      and req["style_distill"]["medium_style"] == "2.5d_illustration")
check("compile_request prompt contains compiled style positive",
      any("2.5D 일러스트레이션" in f and "부드러운 그라데이션 셰이딩" in f
          for f in req["prompt_fragments"]))
whole = sg.validate_request(replaced, trace_id=req["trace_id"],
                            skill_packs={"stillgen": "c" * 40})
check("whole request still passes", whole["passed"])
check("verdict/1 shape consistent with sibling modules",
      whole["schema"] == "verdict/1"
      and sd.validate_style_isolation(prof)["schema"] == "verdict/1"
      and sd.validate_style_isolation(prof)["tool"]
      == "stillgen-style-distill")

shutil.rmtree(tmpdir, ignore_errors=True)
print("\n%d/%d passed%s" % (
    passed, passed + failed,
    (" (%d skipped - Pillow not installed)" % skipped) if skipped else ""))
print("ALL PASS" if failed == 0 else "FAILURES: %d" % failed)
raise SystemExit(0 if failed == 0 else 1)
