# stillgen

단일 이미지 생성 전용 층. stillframe 명세와 실제 생성 사이에 비어 있던
소비자/생산자를 채운다: 스타일 추출·부여, 캐릭터 고정, 스켈레톤 조건,
명세→프롬프트 컴파일, canvaslint 선언 export, framecheck 검수 spec export.
인체 변형 생성용 벡터 층(`vector_body`), 이미지 위키 라이브러리의
본체인 스켈레톤 기준 추출·재배열 층(`skeleton_extract`), 실사
영화 프로젝트 전용 opt-in 광학·질감 프리셋(`live_action`), 일러스트·2.5D
표현 층 스타일 분리 모듈(`style_distill`)도 포함한다.

stillgen은 이미지를 생성하지 않고 모델을 호출하지 않는다. 선언을
생성 **요청**으로 바꾸는 층이며, 모델이 그 요청을 따르는지는 이 층의
판정 범위 밖이다. 그 보장을 주장하는 문구는 어디에도 없다.

## 파이프라인 위치

| 층 | 역할 | 입력 → 출력 |
|---|---|---|
| stillframe | 이미지 명세 엔진 | 선언 → 5필드·오브제·광원·팔레트 명세 판정 |
| **stillgen** (이 레포) | 단일 이미지 생성 층 | 명세 + 스타일/캐릭터/골격 선언 → 생성 요청 + canvaslint 선언 + framecheck spec |
| canvaslint | 선언 lint | 컴파일된 선언 + 재현 메타데이터 검사 |
| (생성 모델) | 실제 생성 | 외부 도구. 이 레포에 없음 |
| framecheck | 생성 후 픽셀 검수 | 결과 이미지 vs 선언 팔레트·치수·마스크 측정 |

이전 구조의 구멍: stillframe 명세를 프롬프트로 바꾸는 생산자가 없고,
canvaslint는 검사할 선언의 생산자가 없으며, 캐릭터 고정·골격 조건·
스타일이 갈 곳이 없었다. stillgen이 그 접착을 선언 구조로 만든다.
사람이 손으로 옮기던 지점은 아래 "사람 접착"에 명시한다.

## 기능

### 스타일 추출·부여 (`extract_style` / `apply_style`)

이미지 위키 기준. 추출은 증거 태그를 달고 온다
(`measured`/`declared`/`model_estimate`/`human_interpretation`/
`hypothesis`/`prompt_intent`).

- 픽셀 샘플 → 양자화 팔레트(색 분포 **측정**). 스타일 정체성은
  측정되지 않으며, `style_text`는 선언/사람 해석 태그로만 남는다.
- 선언 팔레트·스타일 문구 → 프로필로 보존.
- 부여는 `replace`(덮어씀)와 `fill`(빈 곳만) 두 모드. 선언값을
  덮거나 버리는 모든 경우는 `unsupported`에 손실로 기록된다.
  조용히 지워지는 선언은 없다.

### 실사 영화 질감 프리셋 (`live_action` — Live-Action Cinema, opt-in)

**실사(live-action) 영화 프로젝트 전용, opt-in 프리셋이다.** 〈그래도 안녕〉·
《경계》 같은 2.5D 일러스트/애니메이션 프로젝트에는 적용하지 않는다 — 모공·
필름 그레인·국소 과노출이 깔끔한 그림체를 지저분하게 만든다. `opt_in=True`
없이는 컴파일·적용을 거부하고(`refused: "opt_in_required"`),
`validate_live_action`은 `project_style`이 `live_action`이 아니면(2.5D·애니·
일러스트 등) `live_action_scope` 오류로 막는다.

역할 분담: 이 모듈은 **렌즈·광학 결함·질감·독립 색상표**를 맡고,
**24fps+180° 셔터·모션 블러·초점 거리 공간 관계·물리 무게감**은 `directingskill`
`live-action-cinema` 스킬이 맡는다.

- **장비명 대신 결상 효과 서술 원칙** — `Cinematic, 8K, Ultra realistic` 같은
  형용사 나열이나 장비명만 던지지 않는다. 장비 이름은 그 장비가 만드는 시각적
  결과를 펼치는 인덱스다.

  | 장비명 | 프롬프트에 쓸 결상 효과 |
  |---|---|
  | ARRI Alexa Mini LF | 자연스러운 피부색과 부드러운 하이라이트 롤오프 |
  | Cooke Panchro/i Classic | 따뜻하고 부드러운 레트로 영화 질감 |
  | Black Pro-Mist 1/8 또는 1/4 | 하이라이트와 가장자리의 자연스러운 확산·부드러움 |
  | Kodak Vision3 | 따뜻한 피부와 깊은 그림자의 영화 필름 색 응답 |

  기본 광학 결상 효과: 부드러운 하이라이트 롤오프 · 자연스러운 하이라이트
  확산 · 섬세하고 유기적인 필름 그레인 · 미세한 광학 수차 · 절제된 디지털
  선명도 · 국소적인 자연스러운 과노출 · 실제 촬영 시스템의 미세한 광학 결함
  보존. 모르는 장비명은 이름만 내보내지 않고 `unsupported`에 `partial`로
  기록한다(효과 서술을 손으로 보태야 함).
- **실사 피부·재질 질감** — 매끄러운 플라스틱 한 겹 금지. 모공·솜털·미세한
  색 차이·자연스러운 부표면 산란(SSS)이 읽히는 피부를 서술한다(기본 네거티브:
  `plastic skin`, `waxy single-layer skin`, `beauty-filter smooth skin`,
  `over-sharpened digital crispness`).
- **에셋 4분리 & 독립 색상표(Color Palette)** — 참고 자료마다 고정하는 역할을
  하나씩 나눈다.
  - `face_identity` — 인물 얼굴 에셋: 정체성 고정
  - `body_proportion` — 전신 에셋: 체형·비율 고정
  - `scene_structure` — 장면 에셋: 공간 구조 고정
  - `color_palette` — 색상표 에셋: 주조색(`dominant`)·보조색(`secondary`)·
    그림자색(`shadow`)·하이라이트색(`highlight`)을 분리 규정해 샷 간 색감 통일
- **재사용 프리셋 블록** — `PROMPT_BLOCK_KO` / `PROMPT_BLOCK_EN`:

  > ARRI Alexa Mini LF에 Cooke Panchro/i Classic 영화 렌즈를 조합해 촬영한
  > 것을 모사한다. 50mm 초점 거리, T2.8 조리개, 1/8 Black Pro-Mist 블랙
  > 소프트 필터, 24fps, 180° 셔터 각도, Kodak Vision3 필름 색감. 부드러운
  > 하이라이트 롤오프, 자연스러운 하이라이트 확산, 섬세하고 유기적인 필름
  > 그레인, 실제 대기 원근, 절제된 디지털 선명도, 자연스러운 피부 질감(모공·
  > 솜털·미세한 색 차이·자연스러운 부표면 산란), 물리 법칙에 부합하는 빛의
  > 반사와 모션 블러, 실제 촬영 시스템의 미세한 광학 결함을 보존한다.

  `compile_live_action_preset(opt_in=True)`는 장비별 결상효과 문장 + 광학
  결상 효과 + 피부·재질 문장을 `fragments`로, 위 블록을 `prompt_block`으로
  낸다. `apply_live_action_preset(spec, mode="fill"|"append"|"replace",
  opt_in=True)`는 `style` 필드에 블록을 넣고(선언 보존·덮어쓰기는 `apply_style`
  과 같은 손실 기록), `live_action` 표식이 `compile_request` 출력까지 따라간다.

```python
import stillgen as sg
import live_action as la

spec = sg.parse_spec(open("examples/example.sf").read())
spec = la.apply_live_action_preset(spec, mode="replace", opt_in=True)
decl = {"preset": "live-action-cinema", "opt_in": True,
        "project_style": "live_action",
        "equipment": ["ARRI Alexa Mini LF", "Cooke Panchro/i Classic",
                      "Black Pro-Mist 1/8", "Kodak Vision3"],
        "assets": {
            "face_identity": {"ref": "face.png"},
            "body_proportion": {"ref": "body.png"},
            "scene_structure": {"ref": "scene.png"},
            "color_palette": {"ref": "grade.png", "slots": {
                "dominant": "#1E2A38", "secondary": "#C98A3A",
                "shadow": "#0B0F14", "highlight": "#E8D9B8"}}}}
verdict = la.validate_live_action(decl)
req = sg.compile_request(spec, negative=["blurry"])
```

### 일러스트·2.5D 스타일 분리 (`style_distill`)

`live_action`과 대칭인 표현 층(L5) 전용 모듈. 이미지 위키의 `현실 장면 층`
(L2–L4)과 `예술 표현 층`(L5) 분리를 코드로 옮겨 `distill_spec(source)`가
`StyleProfile`을 낸다: `medium_style`(`2.5d_illustration`·`sharp_manga_color`·
`ink_monochrome`·`watercolor`·`cel_shaded`) + `linework`(굵기·선색·외곽선
강도·해칭) + `shading`(셀/부드러운 그라데이션/반실사/수채 번짐·하이라이트
경도) + `contrast_lighting`(명암 대비·림라이트·그래픽 대비 톤) + 독립
`palette`(dominant·shadow·accent `#RRGGBB` 리스트 — 오브젝트명 금지).
빠진 축은 매체 프리셋 기본값으로 채우고 `preset_filled`·`evidence`에 기록한다.

- **피사체·배경 오염 차단** — `validate_style_isolation(decl)`은 스타일
  스펙·프롬프트 어디에든 장미(`rose`/`roses`/`장미`)·꽃(`flower`/`꽃`/`벚꽃`/
  `cherry blossom`)·`face of`·`character name` 같은 배경 장식·구체 피사체가
  섞이면 `style_subject_isolation` error로 막고, 규칙별 `fix` 제안·`fixes`
  목록·`fixed_style_text`(오염 단어 제거 제안)를 함께 돌려준다. 단어 경계를
  지켜 `delicate`·`prose` 같은 부분 문자열은 오탐하지 않는다.
- **`live_action` 상호 배타** — 일러스트/2.5D 모드에서 `live_action` 프로젝트·
  활성 프리셋 표식은 `style_live_action_exclusive`, 필름 그레인·광학 수차·
  모공·부표면 산란·24fps 같은 실사 전용 어휘는
  `style_live_action_contamination` error로 막는다. `live_action.py`의
  `live_action_scope` 가드와 대칭이다(적용 안 된 `applied=False` 표식은 통과).
- **컴팩트 표현 층 프롬프트** — `compile_style_prompt(profile)`은 "이 스타일"
  로 바로 쓸 짧은 한 줄 문자열을 내고, `positive`에는 피사체 단어 0건을
  보장한다(게이트 실패 시 `StyleIsolationError`). 기본으로
  `negative: ...` 차단어 꼬리를 붙이며 `include_negative=False`로 끈다.
- **선택적 픽셀 측정** — `extract_style_measurements(path)`는 Pillow가 있을
  때만 대표 HEX(dominant/shadow/accent)·명암 대비(평균·표준편차·퍼센타일)·
  채도 요약·엣지 밀도 근사치를 `[측정값]`(`evidence: measured`)으로 반환하고,
  매체·선·명암 양식 해석은 값 없는 `estimates`의 `[추정/수동 확인]`으로
  남긴다. Pillow 미설치·파일 없음·깨진 이미지는 예외 대신 명시적
  `status: "skipped"` + `reason`.
- **적용** — `apply_style_distill(spec, profile, mode="fill"|"append"|
  "replace")`는 `apply_live_action_preset`과 같은 손실 기록 계약이며
  `style_distill` 표식이 `compile_request` 출력까지 따라간다.

```python
import style_distill as sd
profile = sd.distill_spec({"medium_style": "2.5d_illustration",
                           "palette": {"dominant": ["#E8DCC8", "#D9C7B0"],
                                       "shadow": ["#3A4A5C", "#2B3644"],
                                       "accent": ["#E07A5F"]}})
verdict = sd.validate_style_isolation(profile)   # passed True
prompt = sd.compile_style_prompt(profile)        # positive 피사체 단어 0
meas = sd.extract_style_measurements("ref.png")  # Pillow 없으면 skipped
```

### 캐릭터 고정 (`validate_character_lock`)

`character_id` + 불변 조건(`invariants`) + 역할·우선순위가 선언된
레퍼런스(`identity`/`style`/`pose`/`composition`/`product`) +
금지 변경(`forbidden_changes`). 불변 조건이 없으면 잠그는 게 없는
것으로 error, 레퍼런스 우선순위 중복·누락도 error다(컴파일 순서가
모델 재량이 되면 안 되므로). 동일인물 판정 자체는 하지 않는다 —
선언 완전성까지만이다. 금지 변경은 negative 문구로만 나가며,
프롬프트가 강제할 수 없다는 손실이 기록된다.

### 스켈레톤 조건 (`validate_skeleton`)

관절(정규화 프레임 좌표 0..1, y 위쪽 — stillframe 오브제와 같은
규약)·뼈대 간선·접촉 관절·뼈 비율·조건 강도를 선언 판정한다.
프레임 밖 관절, 선언 안 된 관절을 가리키는 간선/접촉은 error.
뼈 비율 허용오차 25%와 기본 강도 0.8은 **가정값**이며 결과에
그렇게 표기된다. 조건 구조는 생성 도구가 소비하는 형태로 export
되며, 조건을 지원하지 않는 도구에서는 통째로 버려진다는 손실이
컴파일 기록에 남는다. 우리 골격이 모델 내부로 들어가는 구조가
아니다 — 조건 입력으로 건네는 것까지가 이 층이다.

### 벡터 인체 변형 (`vector_body`)

골격도 변형도 면도 벡터합이라는 choreo `steel_parallel` 규약을
stillgen 안으로 가져온 층이다(레포가 달라 import가 아니라 규약 재사용).

- **골격 벡터합**: 관절 위치 = root + 체인 뼈 오프셋 벡터합.
  트리 깊이별 레벨 배치(FK)로 계산하고, 체인 합 참조형과 일치함을
  테스트로 검증한다.
- **변형 필드**: 변위 = 가중 필드 벡터합
  (`max(0, 1-dist/radius)**falloff`). 눌림·늘어남·굽힘은 선언
  벡터 선택일 뿐 코드 경로가 갈리지 않는다.
- **면 벡터**: 몸통 패치는 origin + u/v span 쿼드, 면적은 2D
  cross. 관절 앵커 형태(`origin_joint`/`u_joint`/`v_joint`)는
  골격을 따라간다. u∥v 퇴화 면은 숨기지 않고 보고한다.
- **비율·접촉 조건**: 뼈 비율(가장 긴 뼈 대비, scale-free)과
  접촉 쌍 거리를 선언 판정한다. 접촉 허용오차 0.03, 최대 변위
  0.15, 비율 허용오차 25%는 **가정값**이다.
- **연결**: `to_skeleton(decl)`이 벡터 선언을 기존 스켈레톤 조건
  dict로 생산하고(뼈 비율 키는 `parent-joint`로 변환),
  `compile_request(..., vector_body=decl)` / `validate_request(...,
  vector_body=decl)`가 이를 소비한다. 명시 스켈레톤이 있으면 그쪽이
  이기고, 파생본을 안 쓴 사실이 손실로 기록된다. 비율·변형·접촉은
  시각 언어 조각으로 번역되며 양자화 손실이 `unsupported`에 남는다.

한계: 2D 정규화 프레임뿐이다. 깊이·가림·실제 3D 비율은 이 층 밖이며,
생성 도구가 골격 조건·변형 필드·면 패치를 따르는지는 보장·측정하지
않는다.

### 스켈레톤 추출·재배열 (`skeleton_extract`)

이미지 위키 라이브러리(pose-calendar·BioMotion·인간 표현형 규격)의
본체 방식이다. 포즈를 선언하는 게 아니라 레퍼런스 레코드에서
스켈레톤을 **추출**하고 새 대상/프레임에 **재배열**한다.

- **추출 레코드**: `morphology_group × view_family × pose_phase`
  캘린더 셀(체형 6군·뷰·국면 6종), 랜드마크별 가시성
  (`visible`/`estimated`/`occluded`/`not_observed` — 가려진 관절은
  기록만 하고 좌표를 지어내지 않으며, 관측으로 위장하면 error),
  접촉·지지, 증거(원문 라벨 vs 큐레이터 추론 분리), 신뢰도, 권리
  (원본 미디어/주석/제어맵 분리 기록). 체형별 코어 스키마(관절·뼈·
  중심선)는 위키 설계 제안이며 검증된 표준이 아니다.
- **추출**: visible/estimated만 관절이 되고 occluded는 제외+손실
  기록. 스키마 뼈는 양끝이 추출됐을 때만 남는다.
- **조건맵 층**: 실루엣 bbox → 핵심 관절/중심선 → 지지·접촉 순의
  최소 조건 층(위키 순서). 맵 이미지를 렌더하지는 않는다.
- **재배열**: mirror(피사체 좌우 스왑+`mirrored` 기록), place(새
  프레임 박스에 균일 스케일 배치), retarget(뼈 비율 스케일로 다른
  몸에 이식), facet overlay(몸 구조+활동+전통/학교+구성 요소,
  원문 용어 보존). 모든 연산이 버린 것을 손실로 기록한다.
- **연결**: `to_vector_body`가 추출 스켈레톤을 뼈 벡터 선언으로
  바꿔 FK가 추출 좌표를 재현하고, `compile_request(...,
  extraction=record, rearrange_ops=...)` /
  `validate_request(..., extraction=record)`가 추출→재배열→
  스켈레톤 조건으로 소비한다. 국면·뷰·접촉은 시각 언어 조각이 된다.

한계: 픽셀에서 포즈 추정을 실행하지 않는다(주석 레코드 소비).
키포인트 스키마가 있어도 생성 모델이 그 의미를 이해한다는 보장은
없다 — 추정/조건맵/모델 지원은 별개 단계다(BioMotion).

### 명세→프롬프트 컴파일 (`compile_request`)

5필드는 원문 그대로, 오브제 좌표는 3×3 위치 문구로, 팔레트 share는
구간 문구로 번역한다. 수치 선언을 그대로 던지면 소실되므로 시각
언어로 바꾸고, 양자화·부분·탈락은 전부 `unsupported`
(`quantized`/`partial`/`dropped`)에 기록한다. choreo
`prompt_compile`과 같은 개념이다.

### 연결 export

- `to_canvaslint_text(spec, request, metadata)` — canvaslint가
  lint하는 라벨 선언(5필드, negative, model/seed/sampler/steps/
  guidance, width/height, condition_conflict, trace_id,
  skill_packs). 없는 메타데이터는 지어내지 않고 비워서 내보내며,
  canvaslint가 누락으로 보고한다.
- `to_framecheck_spec(spec, trace_id)` — framecheck가 생성 후
  측정할 canonical 팔레트(`[{name?, hex, share, colorspace}]`)와
  선언 치수. hex 없는 이름만 팔레트는 측정 불가라 `unsupported`
  기록과 함께 제외된다.

### 추적 (`trace_id`, `content_hash`, `skill_packs`)

trace/1: `beat:>shot:>dsl:>frame:>check:` 순서의 안정 ID로 단계를
잇는다. 줄 번호는 연결 키가 아니다. `content_hash`는 canvaslint와
같은 정규화(공백 축소 후 sha256 앞 12 hex)라 여기서 export한 선언이
canvaslint에서도 같은 해시를 낸다(아래 실측). 재현 메타데이터에는
모델·시드와 함께 스킬 팩 커밋 해시(`repo@<40자리 hex>`)를 남긴다.

알려진 갭: canvaslint의 알려진 팩 목록에 아직 `stillgen`이 없어
`skill_packs_unknown` warning이 뜬다(2026-12-18 실측). canvaslint
쪽 목록 갱신이 필요한 항목이며, warning이라 통과를 막지는 않는다.

## 실행

```sh
python3 test_stillgen.py   # 테스트 (외부 의존성 없음)
python3 test_vector_body.py
python3 test_skeleton_extract.py
python3 test_live_action.py
python3 test_style_distill.py
```

```python
import stillgen as sg

spec = sg.parse_spec(open("examples/example.sf").read())
profile = sg.extract_style({"pixels": [(200, 30, 30)] * 60
                                     + [(30, 30, 200)] * 40,
                            "style_text": "woodcut print"})
spec = sg.apply_style(spec, profile, mode="fill")
lock = {"character_id": "knight-1",
        "invariants": ["gold crown", "red glowing sword only"],
        "references": [{"role": "identity",
                        "ref": "sheet-knight.png", "priority": 1}],
        "forbidden_changes": ["extra fingers"]}
skeleton = {"joints": {"shoulder": [0.3, 0.7], "wrist": [0.5, 0.6]},
            "edges": [["shoulder", "wrist"]], "contacts": ["wrist"]}
tid = "beat:duel>shot:contact>dsl:knight-v1"
req = sg.compile_request(spec, character_lock=lock,
                         skeleton=skeleton, negative=["blurry"],
                         trace_id=tid)
decl = sg.to_canvaslint_text(spec, req,
                             {"model": "example-model", "seed": 42,
                              "sampler": "euler_a", "steps": 30,
                              "guidance": 7.5,
                              "condition_conflict": "none"})
fc_spec = sg.to_framecheck_spec(spec, trace_id=tid)
verdict = sg.validate_request(spec, character_lock=lock,
                              skeleton=skeleton, trace_id=tid)
```

## 판정 목록

전부 verdict/1 (`{schema, tool, passed, lint[], errors, warnings}` +
도구별 추가 필드). severity는 SARIF 2.1.0 어휘
(`error|warning|note|none`)만 쓴다.

| 규칙 | 심각도 | 내용 |
|---|---|---|
| `character_id` / `invariants` | error | 고정 앵커·불변 조건 부재 |
| `reference_roles` / `reference_priority` | error | 레퍼런스 역할 미선언, 우선순위 누락·중복 |
| `forbidden_changes` | warning | 금지 변경 미선언 (드리프트 경계 없음) |
| `evidence_tag` | error | 알 수 없는 증거 태그 |
| `joints_present` / `joints_in_frame` | error | 관절 부재, 프레임 밖·형식 오류 |
| `edges_resolve` / `contacts_resolve` | error | 선언 안 된 관절 참조 |
| `edges_nonzero` / `bone_ratio` | warning | 길이 0 뼈, 선언 비율 vs 기하 불일치 (허용오차 가정값) |
| `condition_strength` | error | 강도 범위 밖 (기본 0.8은 가정값) |
| `chain_resolves` / `joints_in_frame` | error | 벡터 체인 순환·미해결, FK+변형 후 프레임 밖 관절 |
| `bones_nonzero` / `bone_ratio` | warning | 길이 0 뼈 벡터, 선언 비율 vs 뼈 벡터 기하 불일치 (가정값) |
| `contact_meets` | warning | 접촉 쌍 거리 > 허용오차 0.03 (가정값) |
| `face_resolves` / `face_nondegenerate` | error/warning | 면 미해결, u∥v 퇴화 면 |
| `deform_magnitude` | warning | 최대 변위 > 0.15 (가정값) |
| `morphology_group` / `view_family` / `pose_phase` | error | 캘린더 셀 미선언·미지 값 |
| `landmark_visibility` / `occluded_not_invented` | error | 가시성 미기록, 가려진 관절 좌표 발명 |
| `core_coverage` | warning | 체형 코어 관절 미주석 (기록된 공백) |
| `contact_support` / `evidence_separated` / `rights_recorded` / `confidence` | warning | 접촉·증거·권리·신뢰도 미기록 |
| `field_*` | error | 5필드 누락 |
| `trace_id` | warning/error | 누락은 warning, 형식 오류는 error |
| `skill_packs` | warning/error | 누락은 warning, `repo@<40-hex>` 형식 오류는 error |
| `live_action_preset` / `live_action_opt_in` | error | 프리셋 ID 불일치, `opt_in` 미선언 |
| `live_action_scope` | error | `project_style`이 `live_action`이 아님 — 2.5D 일러스트·애니메이션 혼용 차단 |
| `live_action_equipment_known` | warning | 효과 서술로 펼 수 없는 장비명 |
| `live_action_asset_roles` | error | 얼굴·전신·장면·색상표 에셋 4역할(또는 `ref`) 누락 |
| `live_action_palette_slots` / `live_action_palette_hex` | error | 주조·보조·그림자·하이라이트 색 슬롯 누락, `#RRGGBB` 형식 오류 |
| `style_medium_style` | error | `medium_style` 미지·미선언 (5종 프리셋 밖) |
| `style_linework_fields` / `style_shading_fields` / `style_contrast_fields` | error | 선·명암·대비·조명 필수 키 누락 |
| `style_vocabulary` / `style_boolean_fields` | warning/error | 어휘집 밖 토큰(원문 출력), `hatching`·`graphic_tone` 불리언 아님 |
| `style_palette_slots` / `style_palette_hex` | warning/error | dominant·shadow·accent 슬롯 비어 있음, `#RRGGBB` 아님(오브젝트명 포함) |
| `style_subject_isolation` | error | 스타일 스펙·프롬프트에 배경 장식·구체 피사체 어휘 혼입 — `fix`·`fixed_style_text` 반환 |
| `style_live_action_exclusive` / `style_live_action_contamination` | error | live_action 프로젝트·프리셋 표식과 상호 배타, 실사 전용 광학·질감 어휘 혼입 |
| `style_evidence_tags` | error | 알 수 없는 증거 태그 |

## 한계 (정직한 상한)

- **생성 준수는 보장·측정하지 않는다.** 통과는 "요청 선언이 완전하고
  자기일관적이다"까지다. 캐릭터가 실제로 고정되는지, 골격 조건이
  지켜지는지, 스타일이 입혀지는지는 생성 후 framecheck 측정 가능한
  부분 + 사람 눈 구간이다.
- 스타일 추출의 측정 부분은 색 분포뿐이다. 양식·분위기·상징은
  선언/사람 해석 태그로 기록 분리까지만 가능하고, 분류기 라벨은
  양식의 정의가 아니다.
- 골격 조건은 조건 입력을 받는 도구에서만 의미가 있다. 프롬프트
  전용 도구에서는 좌표가 문구로 양자화되며 그 손실이 기록된다.
- 임계값(뼈 비율 허용오차, 기본 조건 강도, share 구간 경계)은
  가정값이다. 실제 생성 결과로 보정된 값이 아니다.
- `style_distill`의 차단은 어휘집 기반이다 — 알려진 배경 장식·구체
  피사체·실사 어휘만 잡고, 어휘집 밖 구체 명사는 사람 검수가 필요하다.
  픽셀 측정은 색·명암·채도·엣지 통계일 뿐 매체·선·셰이딩 판정이 아니다
  (4비트 버킷 평균 HEX, sRGB 인코딩 luma, 엣지 임계 0.1은 가정값).

### 사람 접착 지점

아래는 자동 파이프라인이 아니라 사람이 결정하는 지점이다.

1. 어떤 레퍼런스가 정체성인지, 불변 조건이 무엇인지 선언.
2. 스타일 프로필의 `style_text` 문구와 증거 태그 판정.
3. 골격 관절 배치와 접촉 지정 (프리비즈에서 가져올지 손으로 찍을지).
4. canvaslint warning 수용 여부, framecheck `human_review` 판정,
   재생성 여부와 수정량 결정. 검출→재생성은 자동 루프가 아니다.

## 테스트 실측

2026-12-22 로컬 실행: `python3 test_style_distill.py` → **124/124 passed,
ALL PASS** (5종 매체 프리셋·부분 덮어쓰기와 `preset_filled`·증거 태그,
장미/꽃/벚꽃/`cherry blossom`/`face of`/`character name`·한국어 오염 차단과
`fix`·`fixed_style_text`, 단어 경계 오탐 방지, `live_action` 프로젝트·표식·
어휘 상호 배타와 `PROMPT_BLOCK_KO` 차단·`live_action.py` 가드 대칭, 팔레트
HEX/슬롯·구조·어휘·증거 판정, 컴팩트 ko/en 프롬프트·negative 꼬리·0건 보장·
`StyleIsolationError`, 더미 RGB 이미지로 dominant/shadow/accent·명암·채도·
엣지 밀도(평면 < 영역 < 체커보드)·리샘플·`skipped` 3종, apply 손실 기록·
`compile_request` 표식 전달 포함). Pillow 없는 환경(`python3 -S`)에서
**106/106 passed, 18 skipped, ALL PASS** (측정 테스트만 명시적 SKIP).
기존 테스트 유지: `test_stillgen.py` 37/37 · `test_vector_body.py` 22/22 ·
`test_skeleton_extract.py` 24/24 · `test_live_action.py` 45/45, ALL PASS.

2026-12-21 로컬 실행: `python3 test_live_action.py` → **45/45 passed, ALL PASS**
(opt-in 거부, 장비명→결상 효과 확장·미지 장비 partial 기록, 광학 결상 효과·
피부 모공·SSS 문장, 4에셋 역할·4색 슬롯·hex 검증, 2.5D/anime 스코프 차단,
fill/append/replace 적용과 손실 기록·입력 불변, `compile_request` 표식 전달
포함). 기존 테스트 유지: `test_stillgen.py` 37/37 · `test_vector_body.py`
22/22 · `test_skeleton_extract.py` 24/24, ALL PASS.

2026-12-18 로컬 실행: `python3 test_stillgen.py` → **37/37 passed,
ALL PASS**. `python3 test_vector_body.py
python3 test_skeleton_extract.py` → **22/22 passed, ALL PASS**
(FK=체인 벡터합, 변형 필드 중심/밖, 면 면적·퇴화, 순환 실패, 접촉
미달 warning, 파생 스켈레톤의 stillgen 판정 통과, 컴파일·전체 요청
연결 포함). `python3 test_skeleton_extract.py` → **24/24 passed,
ALL PASS** (캘린더 셀, 가려진 관절 발명 error·제외, 조건맵 층 순서,
mirror/place/retarget/facet 재배열, 추출→벡터 FK 재현, 컴파일 연결). 포함: DSL 파싱·미지원 줄 수집, 픽셀 팔레트 측정 share,
fill/replace 부여와 손실 기록·입력 불변, 캐릭터 고정 통과/실패
(불변 조건 부재, 우선순위 중복), 골격 통과/실패(프레임 밖 관절,
댕글링 간선), 컴파일 조각·negative 승계·조건/레퍼런스 export·손실
기록·trace 통과, canvaslint/framecheck export, 이름만 팔레트 제외
기록, trace 형식·순서, content_hash 재포맷 안정성, 전체 요청 판정.

연결 실측 (같은 날, 로컬 레포끼리): `examples/example.sf` →
stillgen 컴파일 → `to_canvaslint_text` → canvaslint `lint_text`
**passed, error 0** (warning은 `skill_packs_unknown` 1건, 위 갭
참조). `content_hash` 양쪽 일치 (`cffd15fac230`).
`to_framecheck_spec`은 canonical 팔레트 3색 + 치수 1024×576 +
trace_id를 냈다.

## 공통 스키마 (verdict/1)

stillframe·canvaslint·framecheck·choreo와 같은 판정 스키마를 쓴다.

```json
{"schema": "verdict/1", "tool": "stillgen", "passed": true,
 "lint": [{"rule": "invariants", "ok": true, "severity": "error",
           "detail": "2 invariant(s) locked"}],
 "errors": [], "warnings": []}
```

- `lint[]` 항목: `{rule, ok, severity, detail}`. severity는 SARIF
  2.1.0 `level` 어휘만 쓰며 `warn`은 출력하지 않는다.
- 팔레트 canonical: `[{name?, hex: "#RRGGBB", share, colorspace}]`,
  CSS Color 4 hex(sRGB). 색공간은 이름 문자열 선언이며 모르면
  `unknown`을 명시하고 추측하지 않는다.
- trace/1 ID와 skill_packs 해시 규약은 canvaslint README와 동일하다.

근거 출처:

- severity 어휘: SARIF 2.1.0 `level` — https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html
- 판정 객체 형태: MCP `outputSchema` + `structuredContent` — https://modelcontextprotocol.io/specification/2025-06-18/server/tools
- 팔레트 hex: CSS Color 4 — https://www.w3.org/TR/css-color-4/#hex-notation
- 증거 상태 태그·5필드·조건 역할 분리는 사용자 이미지 위키
  (image-prompt-wiki 백업, 2026-12-18 분석) 기준이며, 위키 원본은
  이 레포에 포함되지 않는다.

## License

PolyForm Noncommercial 1.0.0. 전문은 [`LICENSE`](LICENSE) 참조.

Commercial use is permitted only with a K-Prompt purchase receipt and prior written permission from the copyright holder.
상업 이용은 k-prompt 구매 영수증이 있고 저작권자 서면 허가를 받은 경우에만 가능하다.
