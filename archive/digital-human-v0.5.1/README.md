# EVE v0.5.1 Digital Human — 보류 (보존용)

2026-12-16 외형 시안 A·B·C 검토 후 **추가 개발 보류**. 삭제하지 않고 이 브랜치에 보존.
EVE 본 프로그램에는 통합되어 있지 않음 (v0.5.0 의 홀로그램 아바타 코드는 main 작업 브랜치에 그대로 있음).

## 내용
- `web/cand_[ABC].glb` 얼굴(표정 19종 포함), `hair_*.glb` 머리카락 카드, `body_*.glb` 상반신·의상, `tex_*` 피부·메이크업 텍스처
- `web/studio.html|js` 시안 렌더러 (Digital Human / Red Hologram 모드). `vendor/three` 는 eve/web/vendor 를 링크해서 사용
- `tools/` 생성 스크립트: cand.py(얼굴 조형) skin.py(텍스처) hair.py(머리카락) body.py(의상) build.py(glb) render_all.py(시안 렌더)
  — ICT-FaceKit 저장소(/home/claude/ictfk)와 MakeHuman 저장소 데이터가 필요
- `renders/` 시안 이미지

## 라이선스
- 얼굴 위상·표정: ICT-FaceKit © 2020 USC ICT, MIT
- 몸 기반: MakeHuman 기본 메시·타깃, CC0 1.0
- 나머지(얼굴 조형, 텍스처, 머리카락, 의상, 셰이더): MOBILITY LAB 자체 제작
