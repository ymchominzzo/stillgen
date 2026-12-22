#!/usr/bin/env python3
"""style_distill — illustration / 2.5D / manga style separation for stillgen.

The sibling of ``live_action``. Where live_action carries the live-action
cinema optical/texture preset, style_distill carries the opposite layer:
the L5 expression-only style spec for illustration / 2.5D / manga /
cel-shaded / watercolour work — linework, shading, contrast/lighting and
an independent colour palette — with the real-scene (L2–L3) content
kept out.

Why a separate module: the image wiki (master-visual-architecture.md)
separates the reality-scene layer from the artistic-expression layer.
A style prompt must describe only how the image is drawn (medium, line,
shading, tonal design, palette), never what is drawn (subject, objects,
background decoration). When a "style" string leaks "roses" or a
character name, the model renders the object, not just the style.

Boundary, stated plainly: style_distill is for illustration / 2.5D /
manga / cel / watercolour projects only. It is mutually exclusive with
the live-action cinema preset (``live_action.py``): film grain, optical
aberration, pores and subsurface scattering dirty clean line art, and
``validate_style_isolation`` blocks them. Symmetrically, live_action's
``validate_live_action`` rejects these illustration styles.

What it connects to:

- ``distill_spec(source)`` -> ``StyleProfile`` — separated style spec:
  medium_style, linework, shading, contrast_lighting, palette
  (dominant / shadow / accent HEX lists, no scene-object names).
- ``validate_style_isolation(decl)`` -> verdict/1 — blocks background
  decorations / concrete subjects in a style spec or style prompt and
  the live_action vocabulary in illustration mode; returns ``fix``
  suggestions and ``fixed_style_text`` with the verdict.
- ``extract_style_measurements(path)`` -> optional Pillow-only pixel
  measurements (palette / contrast / saturation / edge density) tagged
  ``[측정값]``; aesthetic judgement stays ``[추정/수동 확인]``. Without
  Pillow it returns status "skipped" — it never raises.
- ``compile_style_prompt(profile)`` -> compact expression-layer prompt
  string (no subject words), optional ``negative`` tail.
- ``apply_style_distill(spec, profile, mode=...)`` — same loss-recording
  contract as ``stillgen.apply_style`` / ``apply_live_action_preset``.

Stdlib only. Pillow is imported lazily, only inside
``extract_style_measurements``. Deterministic: same input, same output.
"""

import copy
import math
import re

SCHEMA = "stillgen-style-distill/1"
TOOL = "stillgen-style-distill"
PRESET_ID = "style-distill"
AXIS = "L5_style_expression"
EVIDENCE_TAGS = ("measured", "declared", "model_estimate",
                 "human_interpretation", "hypothesis", "prompt_intent")

MEDIUM_STYLES = ("2.5d_illustration", "sharp_manga_color",
                 "ink_monochrome", "watercolor", "cel_shaded")
DEFAULT_MEDIUM = "2.5d_illustration"

LINEWORK_KEYS = ("thickness", "color", "outline_strength", "hatching")
SHADING_KEYS = ("type", "highlight_hardness")
CONTRAST_KEYS = ("contrast", "rim_light", "graphic_tone")
PALETTE_SLOTS = ("dominant", "shadow", "accent")

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

MEDIUM_LABEL = {
    "2.5d_illustration": {"ko": "2.5D 일러스트레이션",
                          "en": "2.5D illustration"},
    "sharp_manga_color": {"ko": "선명한 컬러 만화", "en": "sharp colour manga"},
    "ink_monochrome": {"ko": "흑백 잉크", "en": "ink monochrome"},
    "watercolor": {"ko": "수채화", "en": "watercolour"},
    "cel_shaded": {"ko": "셀 셰이딩 애니메이션",
                   "en": "cel-shaded animation"},
}

LINEWORK_THICKNESS = {
    "hairline": {"ko": "극세선", "en": "hairline"},
    "thin": {"ko": "가는 선", "en": "thin line"},
    "clean_uniform": {"ko": "균일하고 깔끔한 선", "en": "clean uniform line"},
    "variable": {"ko": "굵고 가는 변화가 있는 선",
                 "en": "variable-weight line"},
    "crisp_variable": {"ko": "날렵하게 굵기가 바뀌는 선",
                       "en": "crisp variable-weight line"},
    "bold": {"ko": "굵은 선", "en": "bold line"},
    "fine_loose": {"ko": "가늘고 느슨한 선", "en": "fine loose line"},
}
LINEWORK_COLOR = {
    "black": {"ko": "검은 선색", "en": "black line colour"},
    "ink_black": {"ko": "먹색 선색", "en": "ink-black line colour"},
    "dark_brown": {"ko": "진한 갈색 선색", "en": "dark brown line colour"},
    "sepia_brown": {"ko": "세피아 갈색 선색", "en": "sepia-brown line colour"},
    "warm_gray": {"ko": "따뜻한 회색 선색", "en": "warm grey line colour"},
    "colored": {"ko": "유색 선색", "en": "coloured line"},
}
OUTLINE_STRENGTH = {
    "none": {"ko": "외곽선 없음", "en": "no outline"},
    "soft": {"ko": "부드러운 외곽선", "en": "soft outline"},
    "medium": {"ko": "중간 강도 외곽선", "en": "medium outline"},
    "strong": {"ko": "강한 외곽선", "en": "strong outline"},
    "delicate": {"ko": "섬세한 외곽선", "en": "delicate outline"},
}
SHADING_TYPE = {
    "cel": {"ko": "셀 셰이딩", "en": "cel shading"},
    "soft_gradient": {"ko": "부드러운 그라데이션 셰이딩",
                      "en": "soft gradient shading"},
    "semi_real_gradient": {"ko": "반실사 그라데이션 셰이딩",
                           "en": "semi-realistic gradient shading"},
    "watercolor_bleed": {"ko": "수채 번짐", "en": "watercolour bleed"},
    "hatching_wash": {"ko": "해칭과 엷은 담채",
                      "en": "hatching with light wash"},
    "flat": {"ko": "플랫 톤", "en": "flat tone"},
}
HIGHLIGHT_HARDNESS = {
    "hard": {"ko": "딱 떨어지는 단단한 하이라이트",
             "en": "hard-edged highlights"},
    "soft": {"ko": "부드러운 하이라이트", "en": "soft highlights"},
    "paper": {"ko": "종이 흰 여백 하이라이트",
              "en": "paper-white highlights"},
    "diffuse": {"ko": "확산된 하이라이트", "en": "diffuse highlights"},
}
CONTRAST = {
    "low": {"ko": "낮은 명암 대비", "en": "low tonal contrast"},
    "low_to_medium": {"ko": "낮음에서 중간 사이의 명암 대비",
                      "en": "low-to-medium tonal contrast"},
    "medium": {"ko": "중간 명암 대비", "en": "medium tonal contrast"},
    "medium_to_high": {"ko": "중간에서 강한 사이의 명암 대비",
                       "en": "medium-to-high tonal contrast"},
    "high": {"ko": "강한 명암 대비", "en": "high tonal contrast"},
    "graphic": {"ko": "그래픽적 명암 대비", "en": "graphic tonal contrast"},
}
RIM_LIGHT = {
    "none": {"ko": "림라이트 없음", "en": "no rim light"},
    "soft_rim": {"ko": "부드러운 림라이트", "en": "soft rim light"},
    "hard_rim": {"ko": "선명한 림라이트", "en": "crisp rim light"},
}
PALETTE_LABEL = {
    "dominant": {"ko": "주조", "en": "dominant"},
    "shadow": {"ko": "그림자", "en": "shadow"},
    "accent": {"ko": "강조", "en": "accent"},
}

_VOCAB = {
    ("linework", "thickness"): LINEWORK_THICKNESS,
    ("linework", "color"): LINEWORK_COLOR,
    ("linework", "outline_strength"): OUTLINE_STRENGTH,
    ("shading", "type"): SHADING_TYPE,
    ("shading", "highlight_hardness"): HIGHLIGHT_HARDNESS,
    ("contrast_lighting", "contrast"): CONTRAST,
    ("contrast_lighting", "rim_light"): RIM_LIGHT,
}
_BOOL_FIELDS = (("linework", "hatching"), ("contrast_lighting", "graphic_tone"))

# Medium style -> default separated axes. Every preset fills all required
# keys so distill_spec never leaves a section half-empty; filled keys are
# recorded in ``preset_filled`` and evidence stays ``prompt_intent``.
PRESETS = {
    "2.5d_illustration": {
        "linework": {"thickness": "thin", "color": "dark_brown",
                     "outline_strength": "soft", "hatching": False},
        "shading": {"type": "soft_gradient", "highlight_hardness": "soft"},
        "contrast_lighting": {"contrast": "medium", "rim_light": "soft_rim",
                              "graphic_tone": False},
    },
    "sharp_manga_color": {
        "linework": {"thickness": "crisp_variable", "color": "black",
                     "outline_strength": "strong", "hatching": False},
        "shading": {"type": "cel", "highlight_hardness": "hard"},
        "contrast_lighting": {"contrast": "high", "rim_light": "none",
                              "graphic_tone": True},
    },
    "ink_monochrome": {
        "linework": {"thickness": "variable", "color": "ink_black",
                     "outline_strength": "strong", "hatching": True},
        "shading": {"type": "hatching_wash", "highlight_hardness": "paper"},
        "contrast_lighting": {"contrast": "high", "rim_light": "none",
                              "graphic_tone": True},
    },
    "watercolor": {
        "linework": {"thickness": "fine_loose", "color": "sepia_brown",
                     "outline_strength": "delicate", "hatching": False},
        "shading": {"type": "watercolor_bleed",
                    "highlight_hardness": "paper"},
        "contrast_lighting": {"contrast": "low_to_medium",
                              "rim_light": "none", "graphic_tone": False},
    },
    "cel_shaded": {
        "linework": {"thickness": "clean_uniform", "color": "black",
                     "outline_strength": "medium", "hatching": False},
        "shading": {"type": "cel", "highlight_hardness": "hard"},
        "contrast_lighting": {"contrast": "medium_to_high",
                              "rim_light": "hard_rim", "graphic_tone": True},
    },
}

# ------------------------------------------------------- contamination gates

# Background decoration and concrete subjects belong to L2 (stillframe
# subject/setting fields), never to an L5 style spec or style prompt.
SUBJECT_LEXICON = {
    "background_decor": (
        "cherry blossoms", "cherry blossom", "bokeh lights", "sunflower",
        "butterfly", "confetti", "fireworks", "flowers", "flower",
        "floral", "blossoms", "blossom", "petals", "petal", "roses",
        "rose", "tulip", "lily", "daisy", "vines", "hearts", "ribbon",
        "꽃다발", "벚꽃", "꽃잎", "장미", "꽃", "나비", "리본", "하트",
        "풍선", "불꽃",
    ),
    "concrete_subject": (
        "character name", "portrait of", "picture of", "photo of",
        "image of", "face of", "warrior", "knight", "samurai",
        "detective", "dragon", "robot", "woman", "person", "girl",
        "boy", "man", "cat", "dog",
        "캐릭터 이름", "주인공", "얼굴", "인물", "소녀", "소년", "여자",
        "남자", "전사", "기사", "무사", "탐정", "로봇", "고양이", "강아지",
    ),
}

# Live-action cinema vocabulary (live_action.py preset). Mutually
# exclusive with illustration / 2.5D style_distill.
LIVE_ACTION_LEXICON = (
    "localized natural overexposure", "delicate organic film grain",
    "restrained digital sharpness", "natural highlight diffusion",
    "soft highlight roll-off", "subsurface scattering", "vellus hair",
    "pores", "film grain", "optical aberration", "chromatic aberration",
    "lens aberration", "halation", "black pro-mist", "pro-mist",
    "kodak vision3", "arri alexa", "alexa mini", "cooke panchro",
    "24fps", "180° shutter", "shutter angle",
    "국소적인 자연스러운 과노출", "섬세하고 유기적인 필름 그레인",
    "절제된 디지털 선명도", "자연스러운 하이라이트 확산",
    "부드러운 하이라이트 롤오프", "광학 수차", "색수차", "렌즈 수차",
    "필름 그레인", "부표면 산란", "모공", "솜털", "셔터 각도",
    "블랙 프로미스트", "코닥 비전3", "아리 알렉사",
)

# Default negative tail carried by compiled style prompts (expression
# layer only — blocks subject/background drift and live-action leakage).
NEGATIVE_KO = ("장미", "꽃", "벚꽃", "꽃잎", "나비", "리본", "하트",
               "인물", "얼굴", "소녀", "소년", "캐릭터", "배경 장식",
               "필름 그레인", "광학 수차", "모공", "부표면 산란",
               "24fps", "셔터 각도")
NEGATIVE_EN = ("roses", "flowers", "cherry blossom", "petals",
               "butterflies", "ribbons", "hearts", "face of",
               "character name", "people", "background decoration",
               "film grain", "optical aberration", "pores",
               "subsurface scattering", "24fps", "shutter angle")


def _term_regex(terms):
    parts = []
    for t in sorted(terms, key=len, reverse=True):
        esc = re.escape(t).replace("\\ ", r"\s+")
        if re.match(r"[A-Za-z0-9]", t[0]):
            esc = r"(?<![A-Za-z0-9])" + esc
        if re.match(r"[A-Za-z0-9]", t[-1]):
            esc = esc + r"(?![A-Za-z0-9])"
        parts.append(esc)
    return re.compile("|".join(parts), re.IGNORECASE)


_SUBJECT_TERMS = [t for terms in SUBJECT_LEXICON.values() for t in terms]
_SUBJECT_CAT = {t: cat for cat, terms in SUBJECT_LEXICON.items()
                for t in terms}
_SUBJECT_LOOKUP = {re.sub(r"\s+", " ", t.strip().lower()): t
                   for t in _SUBJECT_TERMS}
_SUBJECT_RE = _term_regex(_SUBJECT_TERMS)

_LA_LOOKUP = {re.sub(r"\s+", " ", t.strip().lower()): t
              for t in LIVE_ACTION_LEXICON}
_LA_RE = _term_regex(LIVE_ACTION_LEXICON)


# ---------------------------------------------------------------- helpers

def _style_key(name):
    return re.sub(r"[\s-]+", "_", str(name).strip().lower())


def _norm_name(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def _label(table, value, lang):
    if isinstance(value, str):
        entry = table.get(_style_key(value))
        if entry:
            return entry[lang]
        return str(value).strip().replace("_", " ")
    return str(value)


def _lint(rule, ok, severity, detail, fix=None):
    out = {"rule": rule, "ok": bool(ok), "severity": severity,
           "detail": detail}
    if not ok and fix:
        out["fix"] = fix
    return out


def _verdict(lint, extra=None):
    errors = [i for i in lint if not i["ok"] and i["severity"] == "error"]
    warnings = [i for i in lint
                if not i["ok"] and i["severity"] == "warning"]
    out = {"schema": "verdict/1", "tool": TOOL, "passed": not errors,
           "lint": lint, "errors": errors, "warnings": warnings}
    if extra:
        out.update(extra)
    return out


def _scan_terms(text, regex, lookup):
    """Unique lexicon hits in text, longest alternative wins."""
    hits, seen = [], set()
    for m in regex.finditer(text):
        norm = re.sub(r"\s+", " ", m.group(0).strip().lower())
        term = lookup.get(norm)
        if term is None or term in seen:
            continue
        seen.add(term)
        hits.append((term, m.group(0)))
    return hits


# ------------------------------------------------------------ StyleProfile

class StyleProfile(dict):
    """Separated L5 style spec (dict with attribute access)."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)


class StyleIsolationError(ValueError):
    """Raised when compile_style_prompt gets a spec that fails the gate."""

    def __init__(self, message, verdict=None):
        super().__init__(message)
        self.verdict = verdict


class CompiledStylePrompt(str):
    """Compiled prompt string carrying positive / negative parts apart."""

    def __new__(cls, text, positive, negative=None, losses=None):
        obj = str.__new__(cls, text)
        obj.positive = positive
        obj.negative = list(negative or [])
        obj.losses = list(losses or [])
        return obj


# ------------------------------------------------------------- distill_spec

def distill_spec(source=None):
    """Separate a style declaration into an expression-layer profile.

    ``source``: None (preset defaults), a ``medium_style`` string, or a
    dict with optional keys ``medium_style``, ``linework``, ``shading``,
    ``contrast_lighting``, ``palette`` ({slot: [#RRGGBB, ...]}),
    ``style_text`` (verbatim wording kept for the isolation gate only)
    and ``evidence`` (tag or {section: tag}).

    Missing section keys are filled from the medium preset and recorded
    in ``preset_filled`` with evidence ``prompt_intent``. Unknown keys
    are collected in ``unsupported`` — nothing is silently dropped.
    Palette entries are kept verbatim (valid hex upper-cased) so the
    isolation gate can reject object names and malformed hex instead of
    losing them here.
    """
    losses = []
    if source is None:
        source = {}
    elif isinstance(source, str):
        source = {"medium_style": source}
    if not isinstance(source, dict):
        raise TypeError("source must be a dict, a medium_style string or "
                        "None")
    raw_medium = source.get("medium_style", DEFAULT_MEDIUM)
    medium = _style_key(raw_medium) if isinstance(raw_medium, str) \
        else str(raw_medium)
    if medium not in PRESETS:
        losses.append({
            "source": "style_distill.medium_style", "value": raw_medium,
            "reason": "unknown medium_style; preset defaults taken from %r "
                      "and the declaration is kept for the isolation gate"
                      % DEFAULT_MEDIUM,
            "loss": "partial"})
    preset = PRESETS.get(medium, PRESETS[DEFAULT_MEDIUM])

    ev_src = source.get("evidence", "declared")

    def tag_for(section):
        if isinstance(ev_src, dict):
            tag = ev_src.get(section, "declared")
        elif isinstance(ev_src, str):
            tag = ev_src
        else:
            tag = "declared"
        if tag not in EVIDENCE_TAGS:
            losses.append({
                "source": "style_distill.evidence." + section, "value": tag,
                "reason": "unknown evidence tag; recorded as hypothesis",
                "loss": "partial"})
            return "hypothesis"
        return tag

    evidence, preset_filled = {}, []
    out = StyleProfile({
        "schema": SCHEMA, "kind": "style_profile", "tool": TOOL,
        "preset": PRESET_ID, "axis": AXIS, "medium_style": medium,
    })
    for sec, keys in (("linework", LINEWORK_KEYS),
                      ("shading", SHADING_KEYS),
                      ("contrast_lighting", CONTRAST_KEYS)):
        base = dict(preset[sec])
        raw = source.get(sec)
        merged = dict(base)
        if raw is None:
            out[sec] = merged
            evidence[sec] = "prompt_intent"
            preset_filled.extend("%s.%s" % (sec, k) for k in keys)
        elif isinstance(raw, dict):
            used = False
            for k, v in raw.items():
                if k not in keys:
                    losses.append({
                        "source": "style_distill.%s.%s" % (sec, k),
                        "value": v,
                        "reason": "unknown %s key; allowed: %s"
                                  % (sec, ", ".join(keys)),
                        "loss": "dropped"})
                    continue
                merged[k] = v
                used = True
            for k in keys:
                if k not in raw:
                    preset_filled.append("%s.%s" % (sec, k))
            out[sec] = merged
            evidence[sec] = tag_for(sec) if used else "prompt_intent"
        else:
            losses.append({
                "source": "style_distill." + sec, "value": raw,
                "reason": "section must be a dict; preset defaults used",
                "loss": "partial"})
            out[sec] = merged
            evidence[sec] = "prompt_intent"
            preset_filled.extend("%s.%s" % (sec, k) for k in keys)

    palette_raw = source.get("palette")
    palette = {slot: [] for slot in PALETTE_SLOTS}
    if palette_raw is not None:
        if not isinstance(palette_raw, dict):
            losses.append({
                "source": "style_distill.palette", "value": palette_raw,
                "reason": "palette must be a dict {dominant, shadow, accent}"
                          " of #RRGGBB lists; ignored",
                "loss": "dropped"})
        else:
            for slot, values in palette_raw.items():
                if slot not in PALETTE_SLOTS:
                    losses.append({
                        "source": "style_distill.palette." + str(slot),
                        "value": values,
                        "reason": "unknown palette slot; allowed: %s"
                                  % ", ".join(PALETTE_SLOTS),
                        "loss": "dropped"})
                    continue
                if isinstance(values, str):
                    values = [values]
                if not isinstance(values, (list, tuple)):
                    losses.append({
                        "source": "style_distill.palette." + slot,
                        "value": values,
                        "reason": "slot must be a list of #RRGGBB",
                        "loss": "dropped"})
                    continue
                cleaned = []
                for item in values:
                    if isinstance(item, str):
                        s = item.strip()
                        cleaned.append(s.upper() if _HEX_RE.match(s) else s)
                    else:
                        cleaned.append(str(item))
                palette[slot] = cleaned
            evidence["palette"] = tag_for("palette") \
                if any(palette.values()) else "prompt_intent"
    if palette_raw is None:
        evidence["palette"] = "prompt_intent"

    style_text = source.get("style_text")
    if style_text is not None:
        if isinstance(style_text, str):
            out["style_text"] = style_text
        else:
            losses.append({
                "source": "style_distill.style_text", "value": style_text,
                "reason": "style_text must be a string; dropped",
                "loss": "dropped"})

    known = {"medium_style", "linework", "shading", "contrast_lighting",
             "palette", "style_text", "evidence"}
    for k in sorted(set(source) - known, key=str):
        losses.append({
            "source": "style_distill." + str(k), "value": source[k],
            "reason": "unknown style source key", "loss": "dropped"})

    out["palette"] = palette
    out["evidence"] = evidence
    out["preset_filled"] = preset_filled
    out["unsupported"] = losses
    return out


# ----------------------------------------------------- isolation validation

def _norm_project(project_style):
    return re.sub(r"[\s-]+", "_", str(project_style or "").strip().lower())


_LA_PROJECT = ("live_action", "liveaction", "live_action_cinema",
               "live-action-cinema", "live_action_cinema_preset")
_ILLUSTRATION_TOKENS = ("2.5d", "illustr", "manga", "anime", "animat",
                        "webtoon", "manhwa", "cel_shaded", "watercolor",
                        "watercolour", "ink_monochrome", "ink")


def _project_mode(project_style):
    norm = _norm_project(project_style)
    if not norm:
        return "unknown"
    if norm in _LA_PROJECT or "live_action" in norm or "liveaction" in norm:
        return "live_action"
    if norm in MEDIUM_STYLES or any(tok in norm
                                    for tok in _ILLUSTRATION_TOKENS):
        return "illustration"
    return "unknown"


def _profile_strings(profile):
    """Yield (where, text) for every string carried by a StyleProfile."""
    st = profile.get("style_text")
    if isinstance(st, str) and st.strip():
        yield "style_text", st
    ms = profile.get("medium_style")
    if isinstance(ms, str) and ms.strip():
        yield "medium_style", ms
    for sec in ("linework", "shading", "contrast_lighting"):
        entry = profile.get(sec)
        if isinstance(entry, dict):
            for k, v in entry.items():
                if isinstance(v, str) and v.strip():
                    yield "%s.%s" % (sec, k), v
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    yield "%s.%s" % (sec, k), str(v)
    pal = profile.get("palette")
    if isinstance(pal, dict):
        for slot in PALETTE_SLOTS:
            vals = pal.get(slot)
            if isinstance(vals, (list, tuple)):
                for i, v in enumerate(vals):
                    if isinstance(v, str) and v.strip():
                        yield "palette.%s[%d]" % (slot, i), v
    # A misplaced key might hide text anywhere else; scan remainders too.
    for key in ("prompt", "text"):
        v = profile.get(key)
        if isinstance(v, str) and v.strip():
            yield key, v


def validate_style_isolation(decl):
    """Judge style-subject / style-live_action isolation. verdict/1.

    ``decl`` may be a StyleProfile/dict (medium_style, linework, shading,
    contrast_lighting, palette, style_text), or a wrapper
    {profile: ..., style_text: ..., prompt: ..., project_style: ...,
    live_action: ..., preset: ..., opt_in: ...}. It blocks:

    - background decorations and concrete subjects (rose, flower, 장미,
      벚꽃, cherry blossom, face of, character name, ...) anywhere in the
      style spec or style prompt (rule ``style_subject_isolation``);
    - live_action preset targets/markers and live-action-only optical /
      texture vocabulary (film grain, optical aberration, pores,
      subsurface scattering, ...) in illustration mode
      (``style_live_action_exclusive`` / ``style_live_action_contamination``
      — the symmetric counterpart of live_action's ``live_action_scope``);
    - palette slots that are empty (warning) or not #RRGGBB (error,
      includes scene-object colour names), missing section keys, unknown
      medium style, non-boolean switches and unknown evidence tags.

    Returns ``fixes`` (rule/where/found/fix per leak) and
    ``fixed_style_text`` (style_text with leaked terms removed) with the
    verdict. Generation compliance is never judged here.
    """
    if not isinstance(decl, dict):
        return _verdict([_lint("style_isolation_declaration", False,
                               "error", "declaration must be a dict")])

    if isinstance(decl.get("profile"), dict):
        profile, wrapper = decl["profile"], decl
    elif isinstance(decl, StyleProfile) or any(
            k in decl for k in ("medium_style", "linework", "shading",
                                "contrast_lighting", "palette")):
        profile, wrapper = decl, decl
    else:
        profile, wrapper = None, decl
    has_profile = profile is not None

    project_style = (wrapper.get("project_style")
                     or (profile or {}).get("medium_style")
                     or wrapper.get("medium_style"))
    mode = _project_mode(project_style)

    strings = []
    if has_profile:
        strings.extend(("profile." + w, s)
                       for w, s in _profile_strings(profile))
        for key in ("prompt", "text"):
            v = wrapper.get(key)
            if isinstance(v, str) and v.strip():
                strings.append((key, v))
        if wrapper is not profile:
            v = wrapper.get("style_text")
            if isinstance(v, str) and v.strip():
                strings.append(("style_text", v))
    else:
        for key in ("style_text", "prompt", "text"):
            v = wrapper.get(key)
            if isinstance(v, str) and v.strip():
                strings.append((key, v))

    subject_hits, la_hits = [], []
    seen_subj, seen_la = set(), set()
    for where, text in strings:
        for term, matched in _scan_terms(text, _SUBJECT_RE,
                                         _SUBJECT_LOOKUP):
            key = (where, term)
            if key in seen_subj:
                continue
            seen_subj.add(key)
            subject_hits.append({
                "where": where, "term": term, "matched": matched,
                "category": _SUBJECT_CAT.get(term, "unknown")})
        for term, matched in _scan_terms(text, _LA_RE, _LA_LOOKUP):
            key = (where, term)
            if key in seen_la:
                continue
            seen_la.add(key)
            la_hits.append({"where": where, "term": term,
                            "matched": matched})

    exclusive = []
    if mode == "live_action":
        exclusive.append({
            "where": "project_style", "value": project_style,
            "reason": "live_action project is mutually exclusive with "
                      "illustration style_distill"})
    la_marker = wrapper.get("live_action")
    if la_marker:
        applied = la_marker.get("applied") \
            if isinstance(la_marker, dict) else True
        if applied is not False:
            exclusive.append({
                "where": "live_action", "value": str(la_marker)[:120],
                "reason": "live_action preset marker is active"})
    preset_val = wrapper.get("preset")
    if isinstance(preset_val, str) and "live" in preset_val.lower() \
            and "action" in preset_val.lower():
        exclusive.append({
            "where": "preset", "value": preset_val,
            "reason": "live_action preset declared on an illustration "
                      "style declaration"})

    lint, fixes = [], []

    # --- profile structure -------------------------------------------------
    if has_profile:
        ms = profile.get("medium_style")
        ms_ok = isinstance(ms, str) and _style_key(ms) in MEDIUM_STYLES
        lint.append(_lint(
            "style_medium_style", ms_ok, "error",
            "medium_style=%s" % ms if ms_ok else
            "medium_style must be one of %s (got %r)"
            % (list(MEDIUM_STYLES), ms),
            None if ms_ok else
            "medium_style을 %s 중 하나로 선언하세요."
            % "/".join(MEDIUM_STYLES)))
        if not ms_ok:
            fixes.append({
                "rule": "style_medium_style", "where": "profile.medium_style",
                "found": str(ms),
                "fix": "medium_style을 %s 중 하나로 선언하세요."
                       % "/".join(MEDIUM_STYLES)})
        for sec, keys in (("linework", LINEWORK_KEYS),
                          ("shading", SHADING_KEYS),
                          ("contrast_lighting", CONTRAST_KEYS)):
            entry = profile.get(sec)
            missing = [k for k in keys
                       if not isinstance(entry, dict) or k not in entry
                       or (isinstance(entry.get(k), str)
                           and not entry[k].strip())]
            lint.append(_lint(
                "style_%s_fields" % sec, not missing, "error",
                "%s complete (%s)" % (sec, ", ".join(keys))
                if not missing else "%s missing: %s" % (sec, missing),
                None if not missing else
                "%s에 %s 키를 모두 채우세요(distill_spec 프리셋 기본값 "
                "사용 가능)." % (sec, "/".join(missing))))
            if missing:
                fixes.append({
                    "rule": "style_%s_fields" % sec,
                    "where": "profile." + sec, "found": missing,
                    "fix": "%s에 %s 키를 추가하세요." % (sec, ", ".join(missing))})
        unknown_vocab, bad_bool = [], []
        for (sec, key), table in _VOCAB.items():
            entry = profile.get(sec)
            if isinstance(entry, dict) and key in entry:
                val = entry.get(key)
                if isinstance(val, str) and _style_key(val) not in table:
                    unknown_vocab.append("%s.%s=%r" % (sec, key, val))
        for sec, key in _BOOL_FIELDS:
            entry = profile.get(sec)
            if isinstance(entry, dict) and key in entry \
                    and not isinstance(entry.get(key), bool):
                bad_bool.append("%s.%s=%r" % (sec, key, entry.get(key)))
        lint.append(_lint(
            "style_vocabulary", not unknown_vocab, "warning",
            "어휘 토큰이 모두 알려진 어휘집 안" if not unknown_vocab else
            "어휘집 밖 토큰(원문 그대로 출력됨): %s" % unknown_vocab))
        lint.append(_lint(
            "style_boolean_fields", not bad_bool, "error",
            "hatching·graphic_tone 불리언" if not bad_bool else
            "불리언이어야 함: %s" % bad_bool))
        if bad_bool:
            fixes.append({
                "rule": "style_boolean_fields", "where": "profile",
                "found": bad_bool,
                "fix": "hatching·graphic_tone은 true/false 불리언으로 "
                       "선언하세요."})

        ev = profile.get("evidence")
        if isinstance(ev, dict):
            bad_ev = {k: v for k, v in ev.items()
                      if v not in EVIDENCE_TAGS}
            lint.append(_lint(
                "style_evidence_tags", not bad_ev, "error",
                "증거 태그 유효" if not bad_ev else
                "알 수 없는 증거 태그: %s" % bad_ev))

    # --- palette -----------------------------------------------------------
    pal = (profile or {}).get("palette")
    if has_profile and pal is not None:
        if not isinstance(pal, dict):
            lint.append(_lint(
                "style_palette_slots", False, "error",
                "palette must be a dict with dominant/shadow/accent",
                "palette를 {dominant: [#RRGGBB], shadow: [...], "
                "accent: [...]} 형태로 선언하세요."))
            fixes.append({
                "rule": "style_palette_slots", "where": "profile.palette",
                "found": str(pal)[:80],
                "fix": "palette를 {dominant: [...], shadow: [...], "
                       "accent: [...]}로 선언하세요."})
        else:
            missing_slots = [s for s in PALETTE_SLOTS
                             if not isinstance(pal.get(s), list)
                             or not pal.get(s)]
            lint.append(_lint(
                "style_palette_slots", not missing_slots, "warning",
                "독립 색상표 슬롯 dominant/shadow/accent 선언됨"
                if not missing_slots else
                "색상표 슬롯 비어 있음: %s" % missing_slots,
                None if not missing_slots else
                "palette의 %s 슬롯에 #RRGGBB 리스트를 채우세요(픽셀 "
                "추출이면 extract_style_measurements의 measured.palette)."
                % missing_slots))
            bad_hex = []
            for slot in PALETTE_SLOTS:
                vals = pal.get(slot)
                if not isinstance(vals, list):
                    continue
                for v in vals:
                    if not (isinstance(v, str)
                            and _HEX_RE.match(v.strip())):
                        bad_hex.append({"slot": slot, "value": v})
            if bad_hex:
                fix = ("팔레트 항목은 #RRGGBB만 허용: %s — 색 이름·오브젝트명"
                       "은 독립 색상표에 넣지 말고 실제 HEX로 바꾸거나 "
                       "제거하세요." % ", ".join(
                           "%s[%r]" % (b["slot"], b["value"])
                           for b in bad_hex))
                lint.append(_lint("style_palette_hex", False, "error",
                                  "팔레트 HEX 형식 오류: %s" % bad_hex, fix))
                for b in bad_hex:
                    fixes.append({
                        "rule": "style_palette_hex",
                        "where": "palette.%s" % b["slot"],
                        "found": str(b["value"]),
                        "fix": "'%s'는 #RRGGBB가 아닙니다 — 오브젝트명·"
                               "색 이름은 독립 색상표에서 제거하고 실제 "
                               "색 HEX로 바꾸세요." % b["value"]})
            else:
                lint.append(_lint("style_palette_hex", True, "error",
                                  "팔레트 HEX 값 모두 #RRGGBB"))

    # --- subject / background contamination --------------------------------
    if subject_hits:
        terms = sorted({h["term"] for h in subject_hits})
        wheres = sorted({h["where"] for h in subject_hits})
        fix = ("스타일 층에서 %s 제거 — 구체 피사체·배경 장식은 L2 장면 "
               "필드(subject/setting)로 옮기고, 스타일에는 매체·선·명암·"
               "대비·팔레트(HEX)만 남깁니다."
               % ", ".join("'%s'" % t for t in terms))
        lint.append(_lint(
            "style_subject_isolation", False, "error",
            "배경 장식·구체 피사체 어휘가 스타일 스펙/프롬프트에 섞임: %s "
            "(위치 %s)" % (terms, wheres), fix))
        for h in subject_hits:
            fixes.append({
                "rule": "style_subject_isolation", "where": h["where"],
                "found": h["term"],
                "fix": "'%s' 제거 — 피사체·배경 오브젝트는 L2(subject/"
                       "setting) 소관이며 스타일 표현 층에 두면 모델이 "
                       "그 물체를 그립니다." % h["term"]})
    else:
        subj_detail = ("표현 층 전용: 배경 장식·구체 피사체 어휘 0건"
                       if profile is not None or strings else
                       "검사할 스타일 텍스트 없음")
        lint.append(_lint("style_subject_isolation", True, "error",
                          subj_detail))

    # --- live_action mutual exclusion --------------------------------------
    if exclusive:
        fix = ("style_distill은 일러스트·2.5D 전용이며 live_action(실사 "
               "영화) 프리셋과 상호 배타입니다. live_action 프로젝트는 "
               "live_action.py의 opt-in 프리셋만 쓰고, 이 스타일 표식은 "
               "제거하세요.")
        lint.append(_lint(
            "style_live_action_exclusive", False, "error",
            "live_action 프로젝트·프리셋 표식과 상호 배타: %s"
            % [e["where"] for e in exclusive], fix))
        for e in exclusive:
            fixes.append({
                "rule": "style_live_action_exclusive", "where": e["where"],
                "found": e["value"], "fix": fix})
    else:
        lint.append(_lint("style_live_action_exclusive", True, "error",
                          "일러스트·2.5D 모드 확인 — live_action 표식 없음"))
    if la_hits:
        terms = sorted({h["term"] for h in la_hits})
        where_la = sorted({h["where"] for h in la_hits})
        fix = ("일러스트 스타일에서 live_action 전용 어휘 %s 제거 — 필름 "
               "그레인·광학 수차·모공·부표면 산란은 깔끔한 선화를 "
               "더럽힙니다. 표현 층에는 선·셀/그라데이션 셰이딩·명암 "
               "대비·독립 색상표만 씁니다." % ", ".join(
                   "'%s'" % t for t in terms))
        lint.append(_lint(
            "style_live_action_contamination", False, "error",
            "live_action 전용 광학·질감 어휘가 %s에 섞임: %s"
            % (where_la, terms), fix))
        for h in la_hits:
            fixes.append({
                "rule": "style_live_action_contamination",
                "where": h["where"], "found": h["term"],
                "fix": "'%s' 제거 — live_action(실사 영화) 전용 어휘는 "
                       "2.5D·일러스트와 상호 배타입니다." % h["term"]})
    else:
        lint.append(_lint("style_live_action_contamination", True, "error",
                          "실사 영화 전용 광학·질감 어휘 0건"))

    if project_style and mode == "unknown":
        lint.append(_lint(
            "style_project_scope", False, "warning",
            "project_style=%r 모드 미상; 알려진 일러스트 medium_style 중 "
            "하나를 쓰십시오: %s" % (project_style, list(MEDIUM_STYLES))))

    # --- fixed style_text suggestion ---------------------------------------
    base_text = None
    if has_profile and isinstance(profile.get("style_text"), str):
        base_text = profile["style_text"]
    elif isinstance(wrapper.get("style_text"), str):
        base_text = wrapper["style_text"]
    fixed = None
    if base_text is not None and (subject_hits or la_hits):
        cleaned = base_text
        matched_terms = {h["matched"] for h in subject_hits + la_hits}
        for m in sorted(matched_terms, key=len, reverse=True):
            cleaned = re.sub(re.escape(m), " ", cleaned,
                             flags=re.IGNORECASE)
        cleaned = re.sub(r"\s+", " ", cleaned)
        cleaned = re.sub(r"\s+([,.;:])", r"\1", cleaned)
        cleaned = re.sub(r",\s*,+", ",", cleaned)
        cleaned = re.sub(r"^[\s,;:]+|[\s,;:]+$", "", cleaned)
        fixed = cleaned.strip()

    return _verdict(lint, {
        "mode": mode, "medium_style": project_style,
        "subject_hits": subject_hits, "live_action_hits": la_hits,
        "exclusive": exclusive, "fixes": fixes,
        "fixed_style_text": fixed,
    })


# ----------------------------------------------------------- compile prompt

def compile_style_prompt(profile, language="ko", include_negative=True,
                         extra_negative=None, strict=True):
    """Compile a StyleProfile into a compact expression-layer prompt.

    The returned ``CompiledStylePrompt`` is a str whose ``.positive``
    part is guaranteed free of subject/background vocabulary (the
    isolation gate runs first; a failing profile raises
    ``StyleIsolationError`` carrying the verdict unless ``strict=False``).
    With ``include_negative=True`` (default) the prompt carries a
    newline-separated ``negative:`` tail of blocking words (roses,
    flowers, film grain, optical aberration, ...); ``.positive`` and
    ``.negative`` expose the two parts separately.
    """
    verdict = validate_style_isolation(profile)
    losses = []
    if not verdict["passed"]:
        if strict:
            rules = sorted({e["rule"] for e in verdict["errors"]})
            raise StyleIsolationError(
                "style isolation failed: %s — fixes: %s"
                % (rules, [f["fix"] for f in verdict["fixes"]]), verdict)
        losses.append({"source": "style_distill.isolation",
                       "value": [e["rule"] for e in verdict["errors"]],
                       "reason": "gate failed but strict=False; compiled "
                                 "anyway", "loss": "partial"})

    lang = language if language in ("ko", "en") else "ko"
    if language not in ("ko", "en"):
        losses.append({"source": "style_distill.language", "value": language,
                       "reason": "language must be ko|en; used ko",
                       "loss": "partial"})

    prof = profile["profile"] if isinstance(profile.get("profile"), dict) \
        else profile
    medium = prof.get("medium_style")
    medium_key = _style_key(medium) if isinstance(medium, str) else medium
    medium_label = MEDIUM_LABEL.get(medium_key, {}).get(
        lang, str(medium).replace("_", " "))
    lw = prof.get("linework") or {}
    sh = prof.get("shading") or {}
    cl = prof.get("contrast_lighting") or {}
    pal = prof.get("palette") or {}

    pal_bits = []
    for slot in PALETTE_SLOTS:
        vals = [v.strip().upper() for v in (pal.get(slot) or [])
                if isinstance(v, str) and _HEX_RE.match(v.strip())]
        if vals:
            pal_bits.append((PALETTE_LABEL[slot][lang],
                             " ".join(vals)))
        else:
            losses.append({
                "source": "style_distill.palette." + slot,
                "value": pal.get(slot),
                "reason": "slot empty or no valid #RRGGBB; palette wording "
                          "omitted", "loss": "dropped"})

    if lang == "ko":
        parts = ["표현 층 전용 스타일(피사체·배경·구도 제외): %s" % medium_label]
        hatch = lw.get("hatching")
        hatch_txt = "해칭 있음" if hatch is True else (
            "해칭 없음" if hatch is False else "해칭 %s" % hatch)
        parts.append("선: %s · %s · %s · %s" % (
            _label(LINEWORK_THICKNESS, lw.get("thickness"), lang),
            _label(LINEWORK_COLOR, lw.get("color"), lang),
            _label(OUTLINE_STRENGTH, lw.get("outline_strength"), lang),
            hatch_txt))
        parts.append("명암: %s · %s" % (
            _label(SHADING_TYPE, sh.get("type"), lang),
            _label(HIGHLIGHT_HARDNESS, sh.get("highlight_hardness"), lang)))
        gt = cl.get("graphic_tone")
        gt_txt = "그래픽 대비 톤 있음" if gt is True else (
            "그래픽 대비 톤 없음" if gt is False else "그래픽 대비 톤 %s" % gt)
        parts.append("대비·조명: %s · %s · %s" % (
            _label(CONTRAST, cl.get("contrast"), lang),
            _label(RIM_LIGHT, cl.get("rim_light"), lang), gt_txt))
        if pal_bits:
            parts.append("색상표: " + " · ".join(
                "%s %s" % (label, hexes) for label, hexes in pal_bits))
    else:
        parts = ["Expression-layer style only (no subject, background or "
                 "composition): %s" % medium_label]
        hatch = lw.get("hatching")
        hatch_txt = "hatching" if hatch is True else (
            "no hatching" if hatch is False else "hatching %s" % hatch)
        parts.append("Line: %s · %s · %s · %s" % (
            _label(LINEWORK_THICKNESS, lw.get("thickness"), lang),
            _label(LINEWORK_COLOR, lw.get("color"), lang),
            _label(OUTLINE_STRENGTH, lw.get("outline_strength"), lang),
            hatch_txt))
        parts.append("Shading: %s · %s" % (
            _label(SHADING_TYPE, sh.get("type"), lang),
            _label(HIGHLIGHT_HARDNESS, sh.get("highlight_hardness"), lang)))
        gt = cl.get("graphic_tone")
        gt_txt = "graphic contrast tone" if gt is True else (
            "no graphic tone" if gt is False else "graphic tone %s" % gt)
        parts.append("Contrast & light: %s · %s · %s" % (
            _label(CONTRAST, cl.get("contrast"), lang),
            _label(RIM_LIGHT, cl.get("rim_light"), lang), gt_txt))
        if pal_bits:
            parts.append("Palette: " + " · ".join(
                "%s %s" % (label, hexes) for label, hexes in pal_bits))
    positive = ". ".join(parts) + "."

    neg = list(NEGATIVE_EN if lang == "en" else NEGATIVE_KO)
    if extra_negative:
        neg.extend(str(x) for x in extra_negative)
    text = positive
    if include_negative:
        text = positive + "\nnegative: " + ", ".join(neg)
    return CompiledStylePrompt(text, positive, neg, losses)


# ----------------------------------------------------------- apply to spec

def apply_style_distill(spec, profile, mode="fill", language="ko",
                        include_negative=True, extra_negative=None):
    """Apply the compiled style prompt to a parsed spec's style field.

    mode: "fill" fills only when style is absent (a declared style is
    kept, loss recorded); "append" keeps the declared style and adds the
    compiled prompt; "replace" overwrites (overwrite recorded as partial
    loss). A profile that fails the isolation gate is not applied at
    all — the refusal and its errors are recorded in ``unsupported`` and
    ``style_distill``. The input spec is never mutated; the
    ``style_distill`` marker travels into ``compile_request`` output.
    """
    out = copy.deepcopy(spec)
    losses = list(out.get("unsupported", []))
    prof = profile["profile"] if isinstance(profile, dict) \
        and isinstance(profile.get("profile"), dict) else profile
    marker = {"preset": PRESET_ID, "scope": AXIS,
              "medium_style": prof.get("medium_style")
              if isinstance(prof, dict) else None}
    verdict = validate_style_isolation(profile)
    if not verdict["passed"]:
        for e in verdict["errors"]:
            losses.append({"source": "style_distill.isolation",
                           "value": e["rule"], "reason": e["detail"],
                           "loss": "dropped"})
        out["unsupported"] = losses
        out["style_distill"] = dict(marker, applied=False,
                                    reason="style_isolation_failed")
        return out
    compiled = compile_style_prompt(
        profile, language=language, include_negative=include_negative,
        extra_negative=extra_negative)
    losses.extend(compiled.losses)
    if mode not in ("fill", "append", "replace"):
        losses.append({"source": "style_distill.mode", "value": mode,
                       "reason": "mode must be fill|append|replace; used "
                                 "fill", "loss": "partial"})
        mode = "fill"
    text = str(compiled)
    entry = out["fields"].get("style", {})
    current = (entry.get("text") or "").strip()
    applied = True
    new_text = current
    if mode == "fill":
        if current:
            losses.append({"source": "style_distill.style", "value": text,
                           "reason": "spec already declares style; fill "
                                     "mode keeps the declaration",
                           "loss": "dropped"})
            applied = False
        else:
            new_text = text
    elif mode == "replace":
        if current and current != text:
            losses.append({"source": "style_distill.style", "value": current,
                           "reason": "declared style overwritten by "
                                     "style_distill prompt",
                           "loss": "partial"})
        new_text = text
    else:  # append
        new_text = ("%s %s" % (current, text)).strip() if current else text
    if applied:
        out["fields"]["style"] = {"text": new_text,
                                  "attrs": dict(entry.get("attrs", {}))}
    out["unsupported"] = losses
    out["style_distill"] = dict(marker, applied=applied, mode=mode)
    return out


# ------------------------------------------ optional pixel measurements

def _load_pil():
    """Import Pillow's Image lazily; None when Pillow is unavailable."""
    try:
        from PIL import Image
    except Exception:  # ImportError or a broken install
        return None
    return Image


def _measure_skipped(reason, detail, path):
    return {
        "schema": SCHEMA, "kind": "style_measurements", "tool": TOOL,
        "status": "skipped", "reason": reason, "detail": detail,
        "source": str(path) if path is not None else None,
        "tags": {"measured": "[측정값]", "estimate": "[추정/수동 확인]"},
        "measured": None, "evidence": {}, "estimates": None,
        "unsupported": [{"source": "style_distill.extract", "value": reason,
                         "reason": detail, "loss": "dropped"}],
    }


def extract_style_measurements(path, max_side=256, top_n=3,
                               edge_threshold=0.1):
    """Measure palette / contrast / saturation / edge density from pixels.

    Requires Pillow; without it (or for a missing / unreadable file) an
    explicit ``status: "skipped"`` result with ``reason`` is returned —
    this function never raises for those cases.

    Everything under ``measured`` is a pixel computation and tagged
    ``[측정값]`` (``evidence: measured``). Interpretation — medium style,
    linework identity, shading family, contrast level wording — is never
    derived here; those stay ``estimates`` tagged ``[추정/수동 확인]``
    with value None for a person to decide.

    Methods (all recorded in the output): 4-bit RGB buckets with
    hex = bucket mean RGB; luminance = sRGB-encoded Rec.709 luma /255
    (not linear light), population std and nearest-rank percentiles;
    saturation = HSV S=(max-min)/max; edge density = forward-difference
    luma gradient magnitude /255 with an assumed 0.1 threshold. Images
    larger than ``max_side`` are downscaled before measuring.
    """
    Image = _load_pil()
    if Image is None:
        return _measure_skipped(
            "pillow_not_installed",
            "Pillow is not installed; pixel measurement skipped explicitly"
            " (style_distill itself stays stdlib-only)", path)
    try:
        im = Image.open(path)
        im.load()
    except FileNotFoundError as exc:
        return _measure_skipped("file_not_found", str(exc), path)
    except Exception as exc:
        return _measure_skipped(
            "unreadable_image", "%s: %s" % (type(exc).__name__, exc), path)
    try:
        orig_size = im.size
        im = im.convert("RGB")
        resampled = max(im.size) > max_side
        if resampled:
            im.thumbnail((max_side, max_side))
        iw, ih = im.size
        raw = list(im.getdata())
    except Exception as exc:
        return _measure_skipped(
            "unreadable_image", "%s: %s" % (type(exc).__name__, exc), path)
    n = len(raw)
    if n == 0:
        return _measure_skipped("empty_image", "image has no pixels", path)

    luma = [0.0] * n
    sat = [0.0] * n
    buckets = {}
    for i, (r, g, b) in enumerate(raw):
        y = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
        mx = r if r >= g and r >= b else (g if g >= b else b)
        mn = r if r <= g and r <= b else (g if g <= b else b)
        s = (mx - mn) / mx if mx > 0 else 0.0
        luma[i] = y
        sat[i] = s
        key = (r >> 4, g >> 4, b >> 4)
        e = buckets.get(key)
        if e is None:
            buckets[key] = [1, r, g, b, s]
        else:
            e[0] += 1
            e[1] += r
            e[2] += g
            e[3] += b
            e[4] += s

    def pct(sorted_vals, p):
        if not sorted_vals:
            return 0.0
        idx = int(round((p / 100.0) * (len(sorted_vals) - 1)))
        return sorted_vals[max(0, min(len(sorted_vals) - 1, idx))]

    def hex_of(entry):
        c = entry[0]
        return "#%02X%02X%02X" % (int(round(entry[1] / c)),
                                  int(round(entry[2] / c)),
                                  int(round(entry[3] / c)))

    ls = sorted(luma)
    mean_l = sum(luma) / n
    std_l = math.sqrt(sum((v - mean_l) ** 2 for v in luma) / n)
    p05, p50, p95 = pct(ls, 5), pct(ls, 50), pct(ls, 95)
    mean_s = sum(sat) / n
    std_s = math.sqrt(sum((v - mean_s) ** 2 for v in sat) / n)
    high_ratio = sum(1 for v in sat if v >= 0.6) / n

    ranked = sorted(buckets.items(), key=lambda kv: (-kv[1][0], kv[0]))
    dominant = []
    for _key, e in ranked:
        h = hex_of(e)
        if h not in dominant:
            dominant.append(h)
        if len(dominant) >= top_n:
            break

    dark_cut = pct(ls, 25)
    shadow_b, accent_rank = {}, []
    for i, (r, g, b) in enumerate(raw):
        if luma[i] <= dark_cut:
            key = (r >> 4, g >> 4, b >> 4)
            e = shadow_b.get(key)
            if e is None:
                shadow_b[key] = [1, r, g, b, sat[i]]
            else:
                e[0] += 1
                e[1] += r
                e[2] += g
                e[3] += b
                e[4] += sat[i]
    shadow_ranked = sorted(shadow_b.items(), key=lambda kv: (-kv[1][0],
                                                             kv[0]))
    shadow = []
    for _key, e in shadow_ranked:
        h = hex_of(e)
        if h not in dominant and h not in shadow:
            shadow.append(h)
        if len(shadow) >= 2:
            break
    if not shadow and shadow_ranked:
        shadow = [hex_of(shadow_ranked[0][1])]

    for _key, e in ranked:
        share = e[0] / n
        mean_sat = e[4] / e[0]
        mean_luma = (0.2126 * e[1] + 0.7152 * e[2] + 0.0722 * e[3]) \
            / e[0] / 255.0
        h = hex_of(e)
        if h in dominant:
            continue
        if mean_sat >= 0.35 and share >= 0.01 \
                and 0.08 <= mean_luma <= 0.95:
            accent_rank.append((e[0], h))
    accent_rank.sort(key=lambda t: (-t[0], t[1]))
    accent = []
    for _count, h in accent_rank:
        if h not in accent:
            accent.append(h)
        if len(accent) >= 2:
            break
    if not accent:
        fallback = []
        for _key, e in ranked:
            h = hex_of(e)
            mean_sat = e[4] / e[0]
            if h in dominant or mean_sat < 0.25:
                continue
            fallback.append((mean_sat * (e[0] / n), h))
        fallback.sort(key=lambda t: (-t[0], t[1]))
        if fallback:
            accent = [fallback[0][1]]

    grads_n = 0
    grad_sum = 0.0
    edges = 0
    if iw > 1 and ih > 1:
        for yy in range(ih - 1):
            row = yy * iw
            nxt = row + iw
            for xx in range(iw - 1):
                l0 = luma[row + xx]
                gx = luma[row + xx + 1] - l0
                gy = luma[nxt + xx] - l0
                m = math.hypot(gx, gy)
                grad_sum += m
                grads_n += 1
                if m >= edge_threshold:
                    edges += 1
    mean_grad = grad_sum / grads_n if grads_n else 0.0
    edge_ratio = edges / grads_n if grads_n else 0.0

    measured = {
        "palette": {
            "dominant": dominant, "shadow": shadow, "accent": accent,
            "method": "4-bit RGB bucket mode; hex = bucket mean RGB (sRGB)",
            "tag": "[측정값]",
        },
        "luminance": {
            "mean": round(mean_l, 4), "std": round(std_l, 4),
            "p05": round(p05, 4), "p50": round(p50, 4),
            "p95": round(p95, 4),
            "percentile_span": round(p95 - p05, 4),
            "scale": "0..1 (sRGB-encoded Rec.709 luma /255; not linear)",
            "tag": "[측정값]",
        },
        "saturation": {
            "mean": round(mean_s, 4), "std": round(std_s, 4),
            "high_ratio": round(high_ratio, 4),
            "definition": "HSV S=(max-min)/max per pixel; high = S>=0.6",
            "tag": "[측정값]",
        },
        "edge_density": {
            "mean_gradient": round(mean_grad, 4),
            "edge_ratio": round(edge_ratio, 4),
            "threshold": edge_threshold,
            "threshold_basis": "assumed",
            "method": "forward-difference luma gradient magnitude /255",
            "tag": "[측정값]",
        },
        "sample": {
            "width": iw, "height": ih,
            "original_width": orig_size[0], "original_height": orig_size[1],
            "pixels": n, "resampled": resampled, "max_side": max_side,
            "tag": "[측정값]",
        },
    }
    estimates = {
        "medium_style": {
            "value": None, "tag": "[추정/수동 확인]",
            "reason": "픽셀 통계는 매체·양식을 판정하지 않는다 — "
                      "medium_style은 사람이 선언한다."},
        "linework": {
            "value": None, "tag": "[추정/수동 확인]",
            "hint": "엣지 밀도 %.3f(임계 %.2f 가정)는 윤곽·디테일의 근사 "
                    "단서일 뿐 선 굵기·선색·외곽선 강도·해칭을 판정하지 "
                    "않는다." % (edge_ratio, edge_threshold)},
        "shading": {
            "value": None, "tag": "[추정/수동 확인]",
            "hint": "명암 표준편차 %.3f·퍼센타일 폭 %.3f는 명암 폭의 "
                    "측정이며 셀/그라데이션/수채 번짐 구분은 사람이 "
                    "확인한다." % (std_l, p95 - p05)},
        "contrast_lighting": {
            "value": None, "tag": "[추정/수동 확인]",
            "hint": "대비 수준·림라이트·그래픽 대비 톤 해석은 수동 확인."},
    }
    return {
        "schema": SCHEMA, "kind": "style_measurements", "tool": TOOL,
        "status": "measured", "source": str(path),
        "tags": {"measured": "[측정값]", "estimate": "[추정/수동 확인]"},
        "measured": measured,
        "evidence": {"palette": "measured", "luminance": "measured",
                     "saturation": "measured",
                     "edge_density": "measured", "sample": "measured"},
        "estimates": estimates,
        "unsupported": [],
    }
