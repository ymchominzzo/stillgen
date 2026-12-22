#!/usr/bin/env python3
"""stillgen — single-image generation layer.

Position in the pipeline (the missing consumer/producer between spec
and pixels):

    stillframe  spec declaration (5 fields, objects, lights, palette)
    stillgen    THIS layer: style extract/apply, character lock,
                skeleton condition, spec -> prompt compile,
                canvaslint declaration export, framecheck spec export
                (+ vector_body: bone-vector FK, deformation fields
                and surface faces producing the skeleton condition)
    canvaslint  declaration lint of the compiled prompt + metadata
    (model)     actual image generation — external, not in this repo
    framecheck  post-generation pixel inspection

stillgen never generates an image and never calls a model. It turns a
declaration into a generation *request* whose every part is declared:
what style was extracted from where, which character invariants are
locked, which skeleton condition is attached, what the prompt says,
and what the compile step dropped (``unsupported``, same concept as
choreo ``prompt_compile`` and the verdict side). Whether a model
honours any of it is outside this layer and is never claimed.

Evidence tags follow the image-wiki convention: every extracted or
applied value carries how it is known (``measured`` / ``declared`` /
``model_estimate`` / ``human_interpretation`` / ``hypothesis`` /
``prompt_intent``). Extraction from pixels measures colour
distribution only; style identity is not measured and stays a
declared/human tag.

Standard library only. Deterministic: same input, same output.
"""

import hashlib
import math
import re

SCHEMA = "stillgen/1"
EVIDENCE_TAGS = ("measured", "declared", "model_estimate",
                 "human_interpretation", "hypothesis", "prompt_intent")
REFERENCE_ROLES = ("identity", "style", "pose", "composition", "product")
CONDITION_KINDS = ("skeleton", "depth", "edge", "segmentation",
                   "reference_image")
TRACE_STAGES = ("beat", "shot", "dsl", "frame", "check")
# Assumed defaults, labelled as such wherever they surface.
DEFAULT_CONDITION_STRENGTH = 0.8
BONE_RATIO_TOLERANCE = 0.25  # relative, assumed

_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
_NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
_FIELD_RE = re.compile(r'^field\s+(%s)\s*:\s*"([^"]*)"\s*(.*)$' % _NAME)
_OBJECT_RE = re.compile(
    r"^object\s+(%s)\s+at\(\s*(%s)\s*,\s*(%s)\s*,\s*(%s)\s*\)\s*(.*)$"
    % (_NAME, _NUM, _NUM, _NUM))
_LIGHT_RE = re.compile(
    r"^light\s+(%s)\s+at\(\s*(%s)\s*,\s*(%s)\s*\)\s*(.*)$"
    % (_NAME, _NUM, _NUM))
_FRAME_RE = re.compile(r"^frame\s*\(\s*width=(\d+)\s*,\s*height=(\d+)\s*\)$")
_PALETTE_RE = re.compile(r"^palette\s+(.+)$")
_INTENT_RE = re.compile(r"^intent\s+(.+)$")
_KV_RE = re.compile(r"(%s)=([^\s,]+)" % _NAME)
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_TRACE_SEG_RE = re.compile(r"^(beat|shot|dsl|frame|check):([a-z0-9_-]+)$")
_SKILL_PACK_RE = re.compile(r"^([a-z0-9_-]+)@([0-9a-f]{40})$")
FIELDS = ("subject", "action", "setting", "style", "lighting")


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


# ---------------------------------------------------------------- parsing

def parse_spec(dsl):
    """Parse the stillframe DSL subset stillgen consumes.

    Returns dict(frame, fields{ordered}, objects, lights, palette,
    intent, unsupported). Unknown lines are collected in
    ``unsupported`` — never silently dropped. Full declaration
    judgement stays stillframe's job; this parser only reads what the
    compile step needs.
    """
    spec = {"frame": None, "fields": {}, "objects": [], "lights": [],
            "palette": [], "intent": None, "unsupported": []}
    for raw in (dsl or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _FRAME_RE.match(line)
        if m:
            spec["frame"] = {"width": int(m.group(1)),
                             "height": int(m.group(2))}
            continue
        m = _FIELD_RE.match(line)
        if m:
            spec["fields"][m.group(1)] = {
                "text": m.group(2),
                "attrs": dict(_KV_RE.findall(m.group(3)))}
            continue
        m = _OBJECT_RE.match(line)
        if m:
            spec["objects"].append({
                "name": m.group(1),
                "at": [float(m.group(2)), float(m.group(3)),
                       float(m.group(4))],
                "attrs": dict(_KV_RE.findall(m.group(5)))})
            continue
        m = _LIGHT_RE.match(line)
        if m:
            spec["lights"].append({
                "name": m.group(1),
                "at": [float(m.group(2)), float(m.group(3))],
                "attrs": dict(_KV_RE.findall(m.group(4)))})
            continue
        m = _PALETTE_RE.match(line)
        if m:
            spec["palette"] = _parse_palette(m.group(1), spec)
            continue
        m = _INTENT_RE.match(line)
        if m:
            spec["intent"] = dict(_KV_RE.findall(m.group(1)))
            continue
        spec["unsupported"].append(
            {"source": "dsl_line", "value": line,
             "reason": "line not in the stillgen-consumed stillframe "
                       "subset; declaration judgement is stillframe's",
             "loss": "dropped"})
    return spec


def _parse_palette(rest, spec):
    out, colorspace = [], "srgb"
    for tok in rest.split():
        if tok.startswith("colorspace="):
            colorspace = tok.split("=", 1)[1]
            continue
        if "=" not in tok:
            spec["unsupported"].append(
                {"source": "palette", "value": tok,
                 "reason": "palette token without '='", "loss": "dropped"})
            continue
        name, val = tok.split("=", 1)
        hexv, share = None, val
        if ":" in val:
            hexv, share = val.split(":", 1)
            if not _HEX_RE.match(hexv):
                spec["unsupported"].append(
                    {"source": "palette." + name, "value": val,
                     "reason": "hex is not #RRGGBB", "loss": "dropped"})
                continue
            hexv = hexv.upper()
        try:
            share = float(share)
        except ValueError:
            spec["unsupported"].append(
                {"source": "palette." + name, "value": val,
                 "reason": "share is not a number", "loss": "dropped"})
            continue
        entry = {"name": name, "share": share, "colorspace": colorspace}
        if hexv:
            entry["hex"] = hexv
        out.append(entry)
    return out


# ------------------------------------------------------- style extract/apply

def extract_style(source):
    """Extract a style profile from a declaration or pixel sample.

    ``source`` is a dict with any of:
      palette   canonical [{hex, share, name?, colorspace?}] (declared)
      pixels    [(r, g, b), ...] 0..255 sample -> measured palette
      style_text / lighting_text  declared wording, kept verbatim
      evidence  tag for the wording (default "declared")

    Pixel extraction measures colour distribution only (quantized
    buckets, shares). It does not identify a style; ``style_text``
    stays whatever evidence tag the caller declares.
    """
    if not isinstance(source, dict):
        raise TypeError("source must be a dict")
    profile = {"schema": SCHEMA, "kind": "style_profile",
               "palette": [], "style_text": None, "lighting_text": None,
               "evidence": {}, "unsupported": []}
    if source.get("pixels"):
        profile["palette"] = _palette_from_pixels(source["pixels"])
        profile["evidence"]["palette"] = "measured"
    elif source.get("palette"):
        profile["palette"] = [dict(p) for p in source["palette"]]
        profile["evidence"]["palette"] = "declared"
    ev = source.get("evidence", "declared")
    if ev not in EVIDENCE_TAGS:
        profile["unsupported"].append(
            {"source": "evidence", "value": ev,
             "reason": "unknown evidence tag; recorded as hypothesis",
             "loss": "partial"})
        ev = "hypothesis"
    for key in ("style_text", "lighting_text"):
        if source.get(key):
            profile[key] = str(source[key]).strip()
            profile["evidence"][key] = ev
    for k in sorted(set(source) - {"palette", "pixels", "style_text",
                                   "lighting_text", "evidence"}, key=str):
        profile["unsupported"].append(
            {"source": str(k), "value": source[k],
             "reason": "unknown style source key", "loss": "dropped"})
    return profile


def _palette_from_pixels(pixels, top_n=6, bits=4):
    shift = 8 - bits
    counts, total = {}, 0
    for px in pixels:
        r, g, b = (max(0, min(255, int(c))) for c in px[:3])
        key = (r >> shift, g >> shift, b >> shift)
        counts[key] = counts.get(key, 0) + 1
        total += 1
    if not total:
        return []
    centre = (1 << (shift - 1)) if shift else 0
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [{"hex": "#%02X%02X%02X" % tuple(
                (c << shift) + centre for c in key),
             "share": round(n / total, 6), "colorspace": "srgb"}
            for key, n in ranked[:top_n]]


def apply_style(spec, profile, mode="replace"):
    """Apply a style profile to a parsed spec (dict from parse_spec).

    mode: "replace" overwrites style/lighting fields and palette;
    "fill" only fills what the spec does not declare. Every overwrite
    of a declared value is recorded in ``unsupported`` as a partial
    loss — applying a style must not silently erase a declaration.
    Returns a new spec dict; the input is not mutated.
    """
    import copy
    out = copy.deepcopy(spec)
    losses = list(out.get("unsupported", []))
    if mode not in ("replace", "fill"):
        losses.append({"source": "apply_style.mode", "value": mode,
                       "reason": "mode must be replace|fill; used fill",
                       "loss": "partial"})
        mode = "fill"
    for field, key in (("style", "style_text"),
                       ("lighting", "lighting_text")):
        text = profile.get(key)
        if not text:
            continue
        current = out["fields"].get(field, {}).get("text")
        if current and mode == "fill":
            losses.append({"source": "style." + field, "value": text,
                           "reason": "spec already declares %s; fill "
                                     "mode keeps the declaration" % field,
                           "loss": "dropped"})
            continue
        if current and current != text:
            losses.append({"source": "style." + field, "value": current,
                           "reason": "declared %s overwritten by style "
                                     "profile (evidence=%s)"
                                     % (field, profile.get(
                                         "evidence", {}).get(key)),
                           "loss": "partial"})
        attrs = out["fields"].get(field, {}).get("attrs", {})
        out["fields"][field] = {"text": text, "attrs": attrs}
    if profile.get("palette"):
        if out["palette"] and mode == "fill":
            losses.append({"source": "style.palette",
                           "value": profile["palette"],
                           "reason": "spec already declares a palette; "
                                     "fill mode keeps it",
                           "loss": "dropped"})
        else:
            if out["palette"] and out["palette"] != profile["palette"]:
                losses.append({"source": "style.palette",
                               "value": out["palette"],
                               "reason": "declared palette overwritten by "
                                         "style profile",
                               "loss": "partial"})
            out["palette"] = [dict(p) for p in profile["palette"]]
    out["unsupported"] = losses
    out["style_evidence"] = dict(profile.get("evidence", {}))
    return out


# ------------------------------------------------------------- character lock

def validate_character_lock(lock):
    """Judge a character-lock declaration. verdict/1.

    lock: {character_id, invariants [str], references
    [{role, ref, priority}], forbidden_changes [str],
    evidence?}. A lock with no invariants locks nothing; references
    need a declared role and priority so compile order is not left
    to the model. Identity itself is never judged here — only that
    the declaration is complete.
    """
    lint = []
    if not isinstance(lock, dict):
        return _verdict([_lint("character_lock", False, "error",
                               "lock must be a dict")])
    lint.append(_lint("character_id", bool(lock.get("character_id")),
                      "error", "character_id declared"
                      if lock.get("character_id")
                      else "character_id missing: identity chain has "
                           "no anchor"))
    inv = lock.get("invariants") or []
    lint.append(_lint("invariants", bool(inv), "error",
                      "%d invariant(s) locked" % len(inv) if inv else
                      "no invariants: the lock locks nothing"))
    refs = lock.get("references") or []
    bad_role = [r for r in refs if r.get("role") not in REFERENCE_ROLES]
    lint.append(_lint("reference_roles", not bad_role, "error",
                      "all reference roles declared" if not bad_role else
                      "references without a valid role %s: %s"
                      % (list(REFERENCE_ROLES),
                         [r.get("ref") for r in bad_role])))
    prios = [r.get("priority") for r in refs]
    dup = len(prios) != len(set(prios)) or None in prios
    lint.append(_lint("reference_priority", not dup, "error",
                      "reference priorities unique and declared"
                      if not dup else
                      "reference priority missing or duplicated: "
                      "compile order would be ambiguous"))
    lint.append(_lint("forbidden_changes",
                      bool(lock.get("forbidden_changes")), "warning",
                      "forbidden changes declared"
                      if lock.get("forbidden_changes") else
                      "no forbidden_changes: drift has no declared "
                           "boundary (warning only)"))
    ev = lock.get("evidence", "declared")
    lint.append(_lint("evidence_tag", ev in EVIDENCE_TAGS, "error",
                      "evidence=%s" % ev if ev in EVIDENCE_TAGS else
                      "unknown evidence tag %r" % (ev,)))
    return _verdict(lint, {"character_id": lock.get("character_id")})


# ----------------------------------------------------------- skeleton condition

def validate_skeleton(skeleton):
    """Judge a skeleton condition declaration. verdict/1.

    skeleton: {joints {name: [x, y]}, edges [[a, b], ...],
    contacts [joint-name], bone_ratios? {"a-b": ratio},
    strength?}. Coordinates are normalised frame space (0..1, y up),
    same convention as stillframe objects. Bone-ratio checking
    compares declared ratios against joint geometry; the tolerance
    is an assumed value. This judges the declaration, not whether a
    model follows the condition.
    """
    lint = []
    if not isinstance(skeleton, dict):
        return _verdict([_lint("skeleton", False, "error",
                               "skeleton must be a dict")])
    joints = skeleton.get("joints") or {}
    lint.append(_lint("joints_present", bool(joints), "error",
                      "%d joint(s)" % len(joints) if joints
                      else "no joints declared"))
    outside = [n for n, p in joints.items()
               if not (isinstance(p, (list, tuple)) and len(p) == 2
                       and 0.0 <= p[0] <= 1.0 and 0.0 <= p[1] <= 1.0)]
    lint.append(_lint("joints_in_frame", not outside, "error",
                      "all joints inside the frame" if not outside else
                      "joints outside normalised frame or malformed: %s"
                      % outside))
    edges = skeleton.get("edges") or []
    dangling = [e for e in edges
                if len(e) != 2 or e[0] not in joints or e[1] not in joints]
    lint.append(_lint("edges_resolve", not dangling, "error",
                      "all edges resolve to declared joints"
                      if not dangling else
                      "edges referencing undeclared joints: %s" % dangling))
    zero = [e for e in edges if len(e) == 2
            and e[0] in joints and e[1] in joints
            and _dist(joints[e[0]], joints[e[1]]) == 0]
    lint.append(_lint("edges_nonzero", not zero, "warning",
                      "no zero-length bones" if not zero else
                      "zero-length bones (coincident joints): %s" % zero))
    contacts = skeleton.get("contacts") or []
    bad_c = [c for c in contacts if c not in joints]
    lint.append(_lint("contacts_resolve", not bad_c, "error",
                      "contact joints declared" if not bad_c else
                      "contacts not in joints: %s" % bad_c))
    for key, ratio in sorted((skeleton.get("bone_ratios") or {}).items()):
        a, _, b = key.partition("-")
        if a not in joints or b not in joints or not ratio:
            lint.append(_lint("bone_ratio", False, "error",
                              "bone_ratios[%s] does not resolve" % key))
            continue
        # Ratio is against the longest declared bone (scale-free).
        longest = max((_dist(joints[e[0]], joints[e[1]])
                       for e in edges
                       if len(e) == 2 and e[0] in joints
                       and e[1] in joints), default=0)
        actual = (_dist(joints[a], joints[b]) / longest) if longest else 0
        ok = abs(actual - ratio) <= BONE_RATIO_TOLERANCE * max(ratio, 1e-9)
        lint.append(_lint("bone_ratio", ok, "warning",
                          "%s declared ratio %.3f vs geometry %.3f "
                          "(tolerance %.0f%%, assumed)"
                          % (key, ratio, actual,
                             BONE_RATIO_TOLERANCE * 100)))
    strength = skeleton.get("strength", DEFAULT_CONDITION_STRENGTH)
    lint.append(_lint("condition_strength",
                      isinstance(strength, (int, float))
                      and 0.0 <= strength <= 1.0, "error",
                      "strength=%s (default %s is an assumed value)"
                      % (strength, DEFAULT_CONDITION_STRENGTH)))
    return _verdict(lint, {"joints": len(joints), "edges": len(edges)})


def _dist(p, q):
    return math.hypot(p[0] - q[0], p[1] - q[1])


# ------------------------------------------------------------------- compile

def _share_band(share):
    if share >= 0.5:
        return "화면의 절반 이상을 차지하는"
    if share >= 0.25:
        return "화면의 큰 부분을 차지하는"
    if share >= 0.1:
        return "눈에 띄게 섞인"
    return "아주 조금만 비치는"


def compile_request(spec, character_lock=None, skeleton=None,
                    negative=None, trace_id=None, vector_body=None,
                    extraction=None, rearrange_ops=None):
    """Compile a parsed spec (+ lock/skeleton) into a generation request.

    Output: {schema, prompt_fragments, negative, conditions,
    references, unsupported, trace_id?}. Numeric declarations become
    visual wording; every quantisation/drop is recorded in
    ``unsupported``. Conditions and references are exported as
    declared structures for whatever generation tool consumes them —
    stillgen does not run them.
    """
    fragments, losses = [], list(spec.get("unsupported", []))
    for field in FIELDS:
        entry = spec["fields"].get(field)
        if entry and entry["text"].strip():
            fragments.append(entry["text"].strip())
        else:
            losses.append({"source": "field." + field, "value": None,
                           "reason": "5-field %s missing; prompt has "
                                     "no %s wording" % (field, field),
                           "loss": "dropped"})
    for obj in spec["objects"]:
        x, y, z = obj["at"]
        horiz = "왼쪽" if x < 0.4 else ("오른쪽" if x > 0.6 else "가운데")
        vert = "위쪽" if y > 0.6 else ("아래쪽" if y < 0.4 else "중앙 높이")
        depth = obj["attrs"].get("depth", "")
        fragments.append("%s은(는) 화면 %s %s%s에 위치"
                         % (obj["name"], horiz, vert,
                            (" (%s)" % depth) if depth else ""))
        losses.append({"source": "object." + obj["name"],
                       "value": obj["at"],
                       "reason": "normalised coordinates quantised to "
                                 "a 3x3 position phrase; exact "
                                 "placement needs a condition image",
                       "loss": "quantized"})
    for p in spec["palette"]:
        if p.get("hex"):
            fragments.append("%s %s 색" % (_share_band(p["share"]),
                                           p["hex"]))
        losses.append({"source": "palette." + str(p.get("name")),
                       "value": p["share"],
                       "reason": "share %.3f quantised to a wording "
                                 "band; exact share is framecheck's "
                                 "measurement, not prompt wording"
                                 % p["share"],
                       "loss": "quantized"})
    if vector_body is not None:
        # Vector declaration is the producer; the skeleton condition
        # stays the consumer. An explicit skeleton wins over the
        # derived one, and the override is recorded, not silent.
        import vector_body as _vb
        derived = _vb.to_skeleton(vector_body)
        if skeleton is None:
            skeleton = derived
        else:
            losses.append({"source": "vector_body",
                           "value": "%d joints" % len(derived["joints"]),
                           "reason": "explicit skeleton declared; "
                                     "vector-derived skeleton not used "
                                     "as the condition",
                           "loss": "partial"})
        frags, vb_losses = _vb.compile_vector_fragments(vector_body)
        fragments.extend(frags)
        losses.extend(vb_losses)
    if extraction is not None:
        # Wiki method: extract skeleton from the reference record,
        # rearrange it, then feed the skeleton condition. Explicit
        # skeleton/vector_body still win; override is recorded.
        import skeleton_extract as _se
        derived, ex_losses = _se.extract_skeleton(extraction)
        if rearrange_ops:
            derived, re_losses = _se.rearrange(derived, rearrange_ops)
            ex_losses.extend(re_losses)
        if skeleton is None and vector_body is None:
            skeleton = derived
        else:
            ex_losses.append({"source": "extraction",
                              "value": "%d joints" % len(derived["joints"]),
                              "reason": "explicit skeleton/vector_body "
                                        "declared; extracted skeleton "
                                        "not used as the condition",
                              "loss": "partial"})
        frags, cf_losses = _se.compile_extraction_fragments(extraction)
        fragments.extend(frags)
        losses.extend(ex_losses)
        losses.extend(cf_losses)
    references, conditions = [], []
    if character_lock:
        fragments.append("캐릭터 고정: %s"
                         % "; ".join(character_lock.get("invariants", [])))
        for ref in sorted(character_lock.get("references", []),
                          key=lambda r: r.get("priority", 0)):
            references.append({"role": ref.get("role"),
                               "ref": ref.get("ref"),
                               "priority": ref.get("priority")})
        for change in character_lock.get("forbidden_changes", []):
            losses.append({"source": "character_lock.forbidden",
                           "value": change,
                           "reason": "forbidden change exported to "
                                     "negative wording only; a prompt "
                                     "cannot enforce it",
                           "loss": "partial"})
    if skeleton:
        conditions.append({
            "kind": "skeleton",
            "strength": skeleton.get("strength",
                                     DEFAULT_CONDITION_STRENGTH),
            "strength_basis": "assumed default"
            if "strength" not in skeleton else "declared",
            "joints": skeleton.get("joints", {}),
            "edges": skeleton.get("edges", []),
            "contacts": skeleton.get("contacts", [])})
        fragments.append("선언된 골격 자세를 따름 (관절 %d개, 접촉 %s)"
                         % (len(skeleton.get("joints", {})),
                            ", ".join(skeleton.get("contacts", []))
                            or "없음"))
        losses.append({"source": "skeleton",
                       "value": "%d joints" % len(skeleton.get(
                           "joints", {})),
                       "reason": "joint coordinates travel as a "
                                 "condition structure, not prompt "
                                 "wording; tools without condition "
                                 "support drop them entirely",
                       "loss": "partial"})
    neg = list(negative or [])
    if character_lock:
        neg.extend(character_lock.get("forbidden_changes", []))
    out = {"schema": SCHEMA, "kind": "generation_request",
           "prompt_fragments": fragments, "negative": neg,
           "conditions": conditions, "references": references,
           "unsupported": losses}
    if spec.get("live_action"):
        out["live_action"] = dict(spec["live_action"])
    if spec.get("style_distill"):
        out["style_distill"] = dict(spec["style_distill"])
    if trace_id is not None:
        out["trace_id"] = trace_id
    return out


# ------------------------------------------------------------- trace / exports

def validate_trace_id(trace_id):
    """trace/1 format check (same rules canvaslint enforces)."""
    if not trace_id:
        return False
    seen = []
    for seg in str(trace_id).split(">"):
        m = _TRACE_SEG_RE.match(seg.strip())
        if not m or m.group(1) in seen:
            return False
        seen.append(m.group(1))
    return seen == sorted(seen, key=TRACE_STAGES.index)


def append_trace_segment(trace_id, stage, slug):
    """Append this stage's segment, keeping earlier ones (trace/1)."""
    seg = "%s:%s" % (stage, slug)
    return seg if not trace_id else "%s>%s" % (trace_id, seg)


def content_hash(text):
    """First 12 hex of sha256 over whitespace-normalised text.

    Same normalisation as canvaslint, so a declaration exported here
    hashes identically there.
    """
    lines = [" ".join(ln.split()) for ln in
             str(text).replace("\r\n", "\n").split("\n")]
    body = "\n".join(ln for ln in lines if ln)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]


def to_canvaslint_text(spec, request, metadata):
    """Export the label-line declaration canvaslint lints.

    metadata: model, seed, sampler, steps, guidance (width/height
    come from the spec frame). Missing metadata is exported as
    absent — canvaslint reports it; stillgen does not invent values.
    """
    lines = []
    for field in FIELDS:
        entry = spec["fields"].get(field)
        if entry:
            lines.append("%s: %s" % (field, entry["text"]))
    if request.get("negative"):
        lines.append("negative: %s" % ", ".join(request["negative"]))
    for key in ("model", "seed", "sampler", "steps", "guidance"):
        if metadata.get(key) is not None:
            lines.append("%s: %s" % (key, metadata[key]))
    frame = spec.get("frame") or {}
    for key in ("width", "height"):
        value = metadata.get(key, frame.get(key))
        if value is not None:
            lines.append("%s: %s" % (key, value))
    if metadata.get("condition_conflict") is not None:
        lines.append("condition_conflict: %s"
                     % metadata["condition_conflict"])
    if request.get("trace_id"):
        lines.append("trace_id: %s" % request["trace_id"])
    packs = metadata.get("skill_packs") or {}
    if packs:
        lines.append("skill_packs: %s" % ", ".join(
            "%s@%s" % (repo, packs[repo]) for repo in sorted(packs)))
    return "\n".join(lines) + "\n"


def to_framecheck_spec(spec, trace_id=None):
    """Export what framecheck measures after generation.

    Canonical palette (hex required — name-only entries are reported
    in ``unsupported``, not silently passed), declared dimensions,
    and the trace_id echoed for the check stage.
    """
    palette, losses = [], []
    for p in spec["palette"]:
        if p.get("hex"):
            palette.append({"name": p.get("name"), "hex": p["hex"],
                            "share": p["share"],
                            "colorspace": p.get("colorspace", "srgb")})
        else:
            losses.append({"source": "palette." + str(p.get("name")),
                           "value": p["share"],
                           "reason": "name-only palette entry has no "
                                     "hex; framecheck cannot measure "
                                     "it",
                           "loss": "dropped"})
    out = {"schema": SCHEMA, "kind": "framecheck_spec",
           "declared_palette": palette, "unsupported": losses}
    if spec.get("frame"):
        out["dimensions"] = dict(spec["frame"])
    if trace_id is not None:
        out["trace_id"] = trace_id
    return out


def validate_request(spec, character_lock=None, skeleton=None,
                     trace_id=None, skill_packs=None, vector_body=None,
                     extraction=None):
    """Whole-request declaration judgement. verdict/1.

    Combines field completeness, lock/skeleton verdicts, trace/1
    format and skill-pack hash format. Generation compliance is
    never part of the verdict.
    """
    lint = []
    for field in FIELDS:
        entry = spec["fields"].get(field)
        lint.append(_lint("field_" + field,
                          bool(entry and entry["text"].strip()),
                          "error", "%s declared" % field if entry
                          else "%s missing from the 5 fields" % field))
    if character_lock is not None:
        sub = validate_character_lock(character_lock)
        lint.extend(sub["lint"])
    if skeleton is not None:
        sub = validate_skeleton(skeleton)
        lint.extend(sub["lint"])
    if vector_body is not None:
        import vector_body as _vb
        lint.extend(_vb.validate_vector_body(vector_body)["lint"])
        if skeleton is None:
            # The derived skeleton is what compile will export, so
            # it is judged here too, not just the declaration.
            lint.extend(validate_skeleton(
                _vb.to_skeleton(vector_body))["lint"])
    if extraction is not None:
        import skeleton_extract as _se
        lint.extend(_se.validate_extraction(extraction)["lint"])
        if skeleton is None and vector_body is None:
            derived, _ = _se.extract_skeleton(extraction)
            lint.extend(validate_skeleton(derived)["lint"])
    lint.append(_lint("trace_id", validate_trace_id(trace_id),
                      "warning" if not trace_id else "error",
                      "trace_id %s" % trace_id if trace_id
                      and validate_trace_id(trace_id) else
                      "trace_id missing (warning) or malformed "
                      "(error): stages cannot be joined"))
    packs = skill_packs or {}
    bad = [r for r, sha in packs.items()
           if not _SKILL_PACK_RE.match("%s@%s" % (r, sha))]
    lint.append(_lint("skill_packs", bool(packs) and not bad,
                      "warning" if not packs else "error",
                      "skill pack commit hashes recorded" if packs
                      and not bad else
                      "skill_packs missing (warning) or malformed "
                      "repo@<40-hex> (error): %s" % bad))
    extra = {"trace_id": trace_id}
    return _verdict(lint, extra)
