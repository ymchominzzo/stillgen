#!/usr/bin/env python3
"""live_action — Live-Action Cinema optical/texture preset for stillgen.

OPT-IN, live-action only. This preset carries the "why AI images look
fake" method: describe what real capture *does* — soft highlight
roll-off, organic film grain, restrained digital sharpness, skin with
pores — instead of stacking adjectives ("Cinematic, 8K, Ultra
realistic") or dropping equipment names alone.

Boundary, stated plainly: this preset is for live-action cinema
projects only. It is never applied to 2.5D illustration / anime /
animation projects — pores, film grain and localised overexposure
dirty clean line art. The module refuses to compile or apply unless the
caller opts in (``opt_in=True``), and ``validate_live_action`` rejects
a declared ``project_style`` that is not ``live_action``.

Role split with directingskill ``live-action-cinema``:

    stillgen (this module)   lens / optical defects, skin & material
                             texture, independent colour palette
                             (4 asset roles)
    directingskill           24fps + 180° shutter, motion blur, lens
                             breathing, focal length spatial relation,
                             physical weight & inertia

What it connects to:

- ``compile_live_action_preset(opt_in=True)`` -> reusable prompt block,
  prompt fragments, equipment effect wording, asset roles, negatives.
- ``apply_live_action_preset(spec, mode=..., opt_in=True)`` -> fill /
  append / replace the spec ``style`` field with the preset block (same
  loss-recording contract as ``stillgen.apply_style``; input is not
  mutated).
- ``validate_live_action(decl)`` -> verdict/1 over the declaration
  (opt-in, scope, equipment, 4 asset roles, palette slots).

Limits: this translates a declaration into wording. It does not render
and does not claim a generation model honours the optical effects.
Equipment names are only an index into the effect wording — the
wording is what travels in the prompt.
"""

import copy
import re

SCHEMA = "stillgen-live-action/1"
PRESET_ID = "live-action-cinema"
TARGET_STYLE = "live_action"
EXCLUDED_STYLES = ("2.5d_illustration", "2.5d", "illustration", "anime",
                   "animation", "cel_shaded", "webtoon", "manhwa")
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

# Equipment name -> the visual result it produces. The name is never the
# prompt wording by itself; the effect sentence is.
EQUIPMENT_EFFECTS = {
    "arri_alexa_mini_lf": {
        "name": "ARRI Alexa Mini LF",
        "effect_ko": "자연스러운 피부색과 부드러운 하이라이트 롤오프",
        "effect_en": "natural skin tones and soft highlight roll-off",
    },
    "cooke_panchro_i_classic": {
        "name": "Cooke Panchro/i Classic",
        "effect_ko": "따뜻하고 부드러운 레트로 영화 질감",
        "effect_en": "warm, soft retro film texture",
    },
    "black_pro_mist_1_8": {
        "name": "Black Pro-Mist 1/8",
        "effect_ko": "하이라이트와 가장자리의 자연스러운 확산과 부드러움",
        "effect_en": "natural highlight diffusion and gently softened "
                     "edges",
    },
    "black_pro_mist_1_4": {
        "name": "Black Pro-Mist 1/4",
        "effect_ko": "더 넓은 하이라이트 확산과 가장자리 부드러움",
        "effect_en": "wider natural highlight bloom and softened edges",
    },
    "kodak_vision3": {
        "name": "Kodak Vision3",
        "effect_ko": "따뜻한 피부와 깊은 그림자의 영화 필름 색 응답",
        "effect_en": "filmic colour response with warm skin and deep "
                     "shadows",
    },
}
DEFAULT_EQUIPMENT = ("ARRI Alexa Mini LF", "Cooke Panchro/i Classic",
                     "Black Pro-Mist 1/8", "Kodak Vision3")

OPTICAL_EFFECTS = (
    {"id": "soft_highlight_rolloff",
     "ko": "부드러운 하이라이트 롤오프",
     "en": "soft highlight roll-off"},
    {"id": "natural_highlight_diffusion",
     "ko": "자연스러운 하이라이트 확산",
     "en": "natural highlight diffusion"},
    {"id": "delicate_organic_film_grain",
     "ko": "섬세하고 유기적인 필름 그레인",
     "en": "delicate organic film grain"},
    {"id": "subtle_optical_aberration",
     "ko": "미세한 광학 수차",
     "en": "subtle optical aberration"},
    {"id": "restrained_digital_sharpness",
     "ko": "절제된 디지털 선명도",
     "en": "restrained digital sharpness"},
    {"id": "localized_natural_overexposure",
     "ko": "국소적인 자연스러운 과노출",
     "en": "localized natural overexposure"},
    {"id": "preserved_capture_imperfections",
     "ko": "실제 촬영 시스템의 미세한 광학 결함 보존",
     "en": "preserved subtle optical imperfections of a real capture "
           "system"},
)

SKIN_TEXTURE_KO = ("매끄러운 플라스틱 한 겹이 아닌, 모공·솜털·미세한 색 차이·"
                   "자연스러운 부표면 산란(SSS)이 읽히는 실사 피부")
SKIN_TEXTURE_EN = ("real skin with visible pores, vellus hair, subtle "
                   "colour variation and natural subsurface scattering — "
                   "never a smooth single layer of plastic")

# 4 asset roles kept separate so each reference fixes exactly one thing.
ASSET_ROLES = ("face_identity", "body_proportion", "scene_structure",
               "color_palette")
ASSET_ROLE_INFO = {
    "face_identity": {
        "ko": "인물 얼굴 에셋 — 정체성 고정",
        "en": "face asset — identity lock",
    },
    "body_proportion": {
        "ko": "전신 에셋 — 체형·비율 고정",
        "en": "full-body asset — body shape and proportion lock",
    },
    "scene_structure": {
        "ko": "장면 에셋 — 공간 구조 고정",
        "en": "scene asset — spatial structure lock",
    },
    "color_palette": {
        "ko": "색상표 에셋 — 주조색·보조색·그림자색·하이라이트색을 분리 "
              "규정해 샷 간 색감 통일",
        "en": "colour-palette asset — dominant, secondary, shadow and "
              "highlight colours fixed separately so the grade stays "
              "consistent across shots",
    },
}
PALETTE_SLOTS = {
    "dominant": {"ko": "주조색", "en": "dominant"},
    "secondary": {"ko": "보조색", "en": "secondary"},
    "shadow": {"ko": "그림자색", "en": "shadow"},
    "highlight": {"ko": "하이라이트색", "en": "highlight"},
}

PROMPT_BLOCK_KO = (
    "ARRI Alexa Mini LF에 Cooke Panchro/i Classic 영화 렌즈를 조합해 "
    "촬영한 것을 모사한다. 50mm 초점 거리, T2.8 조리개, 1/8 Black "
    "Pro-Mist 블랙 소프트 필터, 24fps, 180° 셔터 각도, Kodak Vision3 "
    "필름 색감. 부드러운 하이라이트 롤오프, 자연스러운 하이라이트 확산, "
    "섬세하고 유기적인 필름 그레인, 실제 대기 원근, 절제된 디지털 선명도, "
    "자연스러운 피부 질감(모공·솜털·미세한 색 차이·자연스러운 부표면 "
    "산란), 물리 법칙에 부합하는 빛의 반사와 모션 블러, 실제 촬영 "
    "시스템의 미세한 광학 결함을 보존한다."
)
PROMPT_BLOCK_EN = (
    "Recreate the look of an ARRI Alexa Mini LF with a Cooke Panchro/i "
    "Classic cinema lens: 50mm focal length, T2.8 aperture, 1/8 Black "
    "Pro-Mist soft filter, 24fps, 180° shutter angle, Kodak Vision3 "
    "film colour. Soft highlight roll-off, natural highlight diffusion, "
    "delicate organic film grain, natural atmospheric perspective, "
    "restrained digital sharpness, natural skin texture (pores, vellus "
    "hair, subtle colour variation, natural subsurface scattering), "
    "light reflection and motion blur that obey physical law, and the "
    "subtle optical imperfections of a real capture system preserved."
)

NEGATIVE = ("plastic skin", "waxy single-layer skin",
            "beauty-filter smooth skin", "over-sharpened digital "
            "crispness", "HDR halos", "CGI look")

SCOPE = {
    "target": TARGET_STYLE,
    "opt_in": True,
    "excluded_styles": list(EXCLUDED_STYLES),
    "boundary_ko": "실사 영화 프로젝트 전용(opt-in). 2.5D 일러스트·"
                   "애니메이션 프로젝트에는 적용하지 않는다 — 모공·필름 "
                   "그레인·과노출이 그림체를 지저분하게 만든다.",
    "boundary_en": "Live-action cinema projects only (opt-in). Never "
                   "applied to 2.5D illustration / anime / animation "
                   "projects — pores, film grain and overexposure dirty "
                   "line art.",
}


def _norm(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def resolve_equipment(name):
    """Return the equipment entry with its effect wording, or None."""
    if isinstance(name, dict):
        key = _norm(name.get("name") or name.get("id") or "")
        if key in EQUIPMENT_EFFECTS:
            return EQUIPMENT_EFFECTS[key]
        return None
    return EQUIPMENT_EFFECTS.get(_norm(name))


# ---------------------------------------------------------------- verdict

def _lint(rule, ok, severity, detail):
    return {"rule": rule, "ok": bool(ok), "severity": severity,
            "detail": detail}


def _verdict(lint, extra=None):
    errors = [i for i in lint if not i["ok"] and i["severity"] == "error"]
    warnings = [i for i in lint
                if not i["ok"] and i["severity"] == "warning"]
    out = {"schema": "verdict/1", "tool": "stillgen-live-action",
           "passed": not errors, "lint": lint,
           "errors": errors, "warnings": warnings}
    if extra:
        out.update(extra)
    return out


def is_excluded_style(project_style):
    norm = str(project_style or "").strip().lower()
    norm = re.sub(r"[\s-]+", "_", norm)
    return (norm in EXCLUDED_STYLES
            or any(tok in norm for tok in
                   ("2.5d", "illustr", "anime", "animat", "cel_shaded",
                    "webtoon", "manhwa")))


# ---------------------------------------------------------------- compile

def compile_live_action_preset(equipment=None, language="ko",
                               opt_in=False, include_skin_texture=True):
    """Compile the live-action cinema preset into prompt wording.

    Refuses unless ``opt_in=True``: an opt-in preset must never leak into
    2.5D illustration/animation work by default. Known equipment names
    are expanded to their optical effect wording; unknown names are not
    emitted bare — they are recorded in ``unsupported`` so the caller
    adds effect wording by hand.
    """
    losses = []
    lang = language if language in ("ko", "en") else "ko"
    if language not in ("ko", "en"):
        losses.append({"source": "live_action.language", "value": language,
                       "reason": "language must be ko|en; used ko",
                       "loss": "partial"})
    base = {
        "schema": SCHEMA, "kind": "live_action_preset",
        "preset": PRESET_ID, "scope": copy.deepcopy(SCOPE),
        "asset_roles": copy.deepcopy(ASSET_ROLE_INFO),
        "palette_slots": copy.deepcopy(PALETTE_SLOTS),
        "negative": list(NEGATIVE),
    }
    if opt_in is not True:
        losses.append({"source": "live_action.opt_in", "value": opt_in,
                       "reason": "live-action cinema preset is opt-in "
                                 "only and live-action only; pass "
                                 "opt_in=True for a live-action project",
                       "loss": "dropped"})
        base.update({
            "applied": False, "refused": "opt_in_required",
            "fragments": [], "prompt_block": None,
            "equipment_used": [], "unsupported": losses,
        })
        return base

    names = DEFAULT_EQUIPMENT if equipment is None else equipment
    if isinstance(names, str):
        names = [names]
    fragments, used = [], []
    for raw in names:
        entry = resolve_equipment(raw)
        label = raw.get("name") if isinstance(raw, dict) else raw
        if entry is None:
            losses.append({"source": "live_action.equipment", "value": raw,
                           "reason": "unknown equipment: the name alone "
                                     "carries no described optical "
                                     "effect; add effect wording by hand",
                           "loss": "partial"})
            continue
        used.append({"name": entry["name"],
                     "effect": entry["effect_" + lang]})
        if lang == "ko":
            fragments.append("촬영 장비 결상: %s — %s"
                             % (entry["name"], entry["effect_ko"]))
        else:
            fragments.append("capture optics: %s — %s"
                             % (entry["name"], entry["effect_en"]))
    effects = ", ".join(e[lang] for e in OPTICAL_EFFECTS)
    fragments.append(("광학 결상 효과: " if lang == "ko"
                      else "optical imaging effects: ") + effects)
    if include_skin_texture:
        fragments.append(("피부·재질: " if lang == "ko" else
                          "skin & material texture: ")
                         + (SKIN_TEXTURE_KO if lang == "ko"
                            else SKIN_TEXTURE_EN))
    base.update({
        "applied": True, "refused": None, "fragments": fragments,
        "prompt_block": PROMPT_BLOCK_KO if lang == "ko"
        else PROMPT_BLOCK_EN,
        "equipment_used": used, "unsupported": losses,
    })
    return base


def apply_live_action_preset(spec, mode="fill", opt_in=False,
                             equipment=None, language="ko",
                             include_skin_texture=True):
    """Apply the live-action preset block to a parsed spec's style field.

    mode: "fill" fills only when style is absent (a declared style is
    kept, loss recorded); "append" keeps the declared style and adds the
    preset block; "replace" overwrites (overwrite recorded as partial
    loss). Without ``opt_in=True`` nothing is applied and the refusal is
    recorded in ``unsupported`` — the input spec is never mutated.
    """
    out = copy.deepcopy(spec)
    losses = list(out.get("unsupported", []))
    compiled = compile_live_action_preset(
        equipment=equipment, language=language, opt_in=opt_in,
        include_skin_texture=include_skin_texture)
    losses.extend(compiled["unsupported"])
    marker = {"preset": PRESET_ID, "opt_in": opt_in is True,
              "scope": TARGET_STYLE}
    if not compiled["applied"]:
        out["unsupported"] = losses
        out["live_action"] = dict(marker, applied=False,
                                  reason=compiled["refused"])
        return out
    if mode not in ("fill", "append", "replace"):
        losses.append({"source": "live_action.mode", "value": mode,
                       "reason": "mode must be fill|append|replace; "
                                 "used fill",
                       "loss": "partial"})
        mode = "fill"
    text = compiled["prompt_block"]
    entry = out["fields"].get("style", {})
    current = (entry.get("text") or "").strip()
    applied = True
    new_text = current
    if mode == "fill":
        if current:
            losses.append({"source": "live_action.style", "value": text,
                           "reason": "spec already declares style; fill "
                                     "mode keeps the declaration",
                           "loss": "dropped"})
            applied = False
        else:
            new_text = text
    elif mode == "replace":
        if current and current != text:
            losses.append({"source": "live_action.style", "value": current,
                           "reason": "declared style overwritten by "
                                     "live-action cinema preset",
                           "loss": "partial"})
        new_text = text
    else:  # append
        new_text = ("%s %s" % (current, text)).strip() if current else text
    if applied:
        out["fields"]["style"] = {"text": new_text,
                                  "attrs": dict(entry.get("attrs", {}))}
    out["unsupported"] = losses
    out["live_action"] = dict(
        marker, applied=applied, mode=mode,
        equipment=[e["name"] for e in compiled["equipment_used"]])
    return out


# ------------------------------------------------------------- validation

def validate_live_action(decl):
    """Judge a live-action preset declaration. verdict/1.

    decl: {preset: "live-action-cinema", opt_in: true,
    project_style: "live_action", equipment: [name, ...], assets:
    {face_identity: {ref}, body_proportion: {ref},
     scene_structure: {ref},
     color_palette: {ref, slots|dominant/secondary/shadow/highlight}}}.
    Checks opt-in, scope (2.5D/anime rejected), equipment names resolving
    to effect wording (warning), the 4 asset roles and the 4 colour
    palette slots. Generation compliance is never judged here.
    """
    if not isinstance(decl, dict):
        return _verdict([_lint("live_action_declaration", False, "error",
                               "declaration must be a dict")])
    lint = []
    lint.append(_lint("live_action_preset",
                      decl.get("preset") == PRESET_ID, "error",
                      "preset=%s" % decl.get("preset")
                      if decl.get("preset") == PRESET_ID else
                      "preset must be %r (got %r)"
                      % (PRESET_ID, decl.get("preset"))))
    lint.append(_lint("live_action_opt_in", decl.get("opt_in") is True,
                      "error",
                      "opt_in=true" if decl.get("opt_in") is True else
                      "live-action preset requires explicit opt_in=true"))
    style = decl.get("project_style")
    excluded = is_excluded_style(style)
    ok_style = str(style or "").strip().lower() == TARGET_STYLE
    lint.append(_lint(
        "live_action_scope", ok_style and not excluded, "error",
        "project_style=live_action" if ok_style and not excluded else
        ("project_style=%r is not live-action: this preset is "
         "live-action only and must not be mixed into 2.5D "
         "illustration/animation work (pores, film grain and "
         "overexposure dirty line art)" % (style,))))
    eq = decl.get("equipment")
    if isinstance(eq, str):
        eq = [eq]
    eq = eq or []
    unknown = [e for e in eq if resolve_equipment(e) is None]
    lint.append(_lint(
        "live_action_equipment_known", not unknown, "warning",
        "equipment names resolve to optical effect wording"
        if not unknown else
        "unknown equipment (the name alone carries no described optical "
        "effect): %s" % unknown))
    assets = decl.get("assets") or {}
    missing_roles = []
    for role in ASSET_ROLES:
        entry = assets.get(role)
        ok = isinstance(entry, dict) and bool(str(entry.get("ref") or "")
                                              .strip())
        if not ok:
            missing_roles.append(role)
    lint.append(_lint(
        "live_action_asset_roles", not missing_roles, "error",
        "4 asset roles declared (face identity / body proportion / "
        "scene structure / colour palette)" if not missing_roles else
        "asset roles missing or without ref: %s" % missing_roles))
    cp = assets.get("color_palette") or {}
    slots = cp.get("slots") if isinstance(cp.get("slots"), dict) else {}
    slots = dict(slots)
    for key in PALETTE_SLOTS:
        if not str(slots.get(key) or "").strip() and cp.get(key):
            slots[key] = cp.get(key)
    missing_slots = [k for k in PALETTE_SLOTS
                     if not str(slots.get(k) or "").strip()]
    lint.append(_lint(
        "live_action_palette_slots", not missing_slots, "error",
        "colour palette slots declared: dominant / secondary / shadow / "
        "highlight" if not missing_slots else
        "colour palette asset missing slots: %s" % missing_slots))
    bad_hex = [k for k, v in slots.items()
               if isinstance(v, str) and v.strip().startswith("#")
               and not _HEX_RE.match(v.strip())]
    lint.append(_lint(
        "live_action_palette_hex", not bad_hex, "error",
        "palette hex values are #RRGGBB" if not bad_hex else
        "palette hex is not #RRGGBB: %s" % bad_hex))
    return _verdict(lint, {"preset": decl.get("preset"),
                           "project_style": style})
