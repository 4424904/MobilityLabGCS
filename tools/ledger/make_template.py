#!/usr/bin/env python3
"""Builds the empty 비행로그기록부 workbook that the GCS copies on first use
(custom/res/ledger/flight_ledger_template.xlsx).

Layout follows the company flight-log sheet ("초기 데이터양식": headers in rows 2-3, data from row 4,
columns A-Z 사업년도 … 경유지2), with the GCS / FC-log columns added after Z.
The column order here must match kCols in custom/src/MLLedger.cc.

Row 4 is an empty row that carries the cell styles; the GCS fills it first and copies its styles
for every later row. Printing: A4 landscape, fit to one page wide, rows 2-3 repeated, grayscale.
"""
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.pagebreak import Break, ColBreak

FONT = "맑은 고딕"
# (header, width, kind)  kind: t text · c coordinate · m metres · a altitude · n number · v volts
COLS = [
    ("사업년도", 7, "t"), ("사업명", 22, "t"), ("대표 컨소시엄명", 12, "t"), ("비행일자", 10, "t"),
    ("비행장소", 16, "t"), ("비행목적", 12, "t"), ("비행결과", 30, "t"), ("기체 종류", 12, "t"),
    ("형식", 9, "t"), ("비행승인여부", 9, "t"), ("촬영승인여부", 9, "t"), ("특별비행여부", 9, "t"),
    ("시간", 9, "t"), ("위도", 11, "c"), ("경도", 12, "c"),
    ("시간", 9, "t"), ("위도", 11, "c"), ("경도", 12, "c"),
    ("비행거리(m)", 9, "m"), ("최대비행고도(m)", 9, "a"),
    ("시간", 9, "t"), ("위도", 11, "c"), ("경도", 12, "c"),
    ("시간", 9, "t"), ("위도", 11, "c"), ("경도", 12, "c"),
    ("기체 ID", 6, "n"), ("조종자", 9, "t"), ("비행시간", 8, "t"), ("최대속도(m/s)", 8, "a"),
    ("배터리 %(이륙→착륙)", 11, "t"), ("최저전압(V)", 8, "v"), ("최소 위성수", 7, "n"),
    ("통신두절(회)", 7, "n"), ("비행모드", 22, "t"),
    ("판정", 7, "t"), ("주요 내용", 30, "t"), ("펌웨어", 12, "t"),
    ("기록번호", 22, "t"), ("비고", 20, "t"),
]
GROUPS = [  # (first col, last col, title)
    (1, 12, "비행 기본정보"), (13, 15, "이륙"), (16, 18, "착륙"), (19, 20, "비행"),
    (21, 23, "경유지1"), (24, 26, "경유지2"), (27, 35, "GCS 기록"), (36, 38, "FC 로그 분석"),
    (39, 40, "관리"),
]
assert len(COLS) == 40

CODES = {
    "기체 종류": ["무인멀티콥터", "무인헬리콥터", "무인비행기"],
    "형식": ["쿼드콥터", "헥사콥터", "옥토콥터", "싱글로터", "탠덤로터", "동축로터", "고정익", "수직이착륙"],
    "승인여부": ["해당없음", "승인", "미승인"],
    "특별비행": ["해당없음", "야간", "가시권 밖", "야간·가시권 밖"],
    "비행목적": ["비행안정화", "기체 시험", "통신 시험", "자동비행 시험", "군집비행 시험", "회피기동 시험",
             "시연", "교육·훈련", "실증"],
    "비행장소": ["화성드론비행시험장", "시흥 포동"],
    "FC 판정": ["정상", "주의", "문제", "참고"],
}


def main(out: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "비행로그기록부"
    thin = Side(style="thin", color="808080")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill("solid", fgColor="D9D9D9")
    grp_fill = PatternFill("solid", fgColor="BFBFBF")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws["A1"] = "비행로그기록부"
    ws["A1"].font = Font(name=FONT, size=14, bold=True)
    ws["G1"] = "모빌리티랩 · MobilityLab GCS 자동 작성 (착륙 후 확인 창에서 저장)"
    ws["G1"].font = Font(name=FONT, size=9, color="000000")
    ws.row_dimensions[1].height = 24

    for c0, c1, title in GROUPS:
        cell = ws.cell(row=2, column=c0, value=title)
        if c1 > c0:
            ws.merge_cells(start_row=2, start_column=c0, end_row=2, end_column=c1)
        for c in range(c0, c1 + 1):
            x = ws.cell(row=2, column=c)
            x.fill = grp_fill
            x.border = box
            x.font = Font(name=FONT, size=9, bold=True)
            x.alignment = center
    for i, (name, width, kind) in enumerate(COLS, start=1):
        h = ws.cell(row=3, column=i, value=name)
        h.font = Font(name=FONT, size=9, bold=True)
        h.fill = hdr_fill
        h.border = box
        h.alignment = center
        ws.column_dimensions[get_column_letter(i)].width = width
        d = ws.cell(row=4, column=i)            # style-carrier row (empty)
        d.font = Font(name=FONT, size=9)
        d.border = box
        d.alignment = Alignment(horizontal="left" if kind == "t" and width >= 16 else "center",
                                vertical="center", wrap_text=kind == "t" and width >= 20)
        d.number_format = {"t": "@", "c": "0.000000", "m": "#,##0", "a": "0.0", "n": "0", "v": "0.00"}[kind]
    ws.row_dimensions[2].height = 18
    ws.row_dimensions[3].height = 30
    ws.freeze_panes = "D4"

    # code lists
    cs = wb.create_sheet("코드")
    cs["A1"] = "드롭다운 목록 — 항목을 추가하면 기록부 입력 칸의 목록에도 나타납니다 (각 열 20개까지)"
    cs["A1"].font = Font(name=FONT, size=9, bold=True)
    refs = {}
    for j, (title, items) in enumerate(CODES.items(), start=1):
        col = get_column_letter(j)
        cs.cell(row=2, column=j, value=title).font = Font(name=FONT, size=9, bold=True)
        cs.cell(row=2, column=j).fill = hdr_fill
        for k, it in enumerate(items, start=3):
            cs.cell(row=k, column=j, value=it).font = Font(name=FONT, size=9)
        cs.column_dimensions[col].width = 16
        refs[title] = f"코드!${col}$3:${col}$22"

    def dv(src, cols, strict=False):
        v = DataValidation(type="list", formula1=f"={refs[src]}", allow_blank=True)
        v.showErrorMessage = strict
        v.errorStyle = "warning"
        v.error = "목록에 없는 값입니다. 그대로 입력하려면 [예]를 누르세요."
        ws.add_data_validation(v)
        for c in cols:
            v.add(f"{c}4:{c}3000")

    dv("비행장소", ["E"])
    dv("비행목적", ["F"])
    dv("기체 종류", ["H"], True)
    dv("형식", ["I"], True)
    dv("승인여부", ["J", "K"], True)
    dv("특별비행", ["L"], True)
    dv("FC 판정", ["AJ"], True)

    # how-to sheet
    hs = wb.create_sheet("작성안내")
    lines = [
        ("비행로그기록부 작성 안내", True),
        ("", False),
        ("· 이 파일은 MobilityLab GCS가 착륙 후 '비행로그기록부 작성 확인' 창에서 [기록부에 저장]을 누를 때 한 줄씩 추가합니다.", False),
        ("· 한 줄 = 기체 1대의 비행 1회(이륙~착륙). 여러 대가 같이 날면 기체마다 한 줄씩 들어갑니다.", False),
        ("· 시간·좌표·거리·고도·배터리·위성·통신두절·비행모드는 GCS가 비행 중 2Hz로 기록한 실제 값입니다. 임의로 만든 값은 넣지 않습니다.", False),
        ("· 경유지1·2는 임무비행에서 기체가 실제로 경유지에 도달한 시각과 그때의 위치입니다. 수동 비행이면 비어 있습니다.", False),
        ("· 비행거리는 이륙~착륙 사이 GPS 궤적 길이(수평), 최대비행고도는 이륙지점 기준 상대고도입니다.", False),
        ("· 사업명·컨소시엄·장소·목적·조종자·비행결과는 확인 창에서 고칠 수 있고, 마지막에 쓴 값이 다음 비행의 기본값이 됩니다.", False),
        ("· FC 로그 분석은 비행 기록 화면에서 .ulg/.bin 파일을 붙인 뒤 [기록부에 추가]를 다시 누르면 같은 줄(기록번호 기준)에 채워집니다.", False),
        ("· 저장 직전 원본은 같은 폴더에 .bak 으로 남습니다. 엑셀에서 이 파일을 열어 둔 채로는 GCS가 저장하지 못하니 닫고 저장하세요.", False),
        ("· 직접 입력한 칸은 GCS가 같은 줄을 갱신할 때 빈 값으로 지우지 않습니다(GCS가 새 값을 줄 때만 바뀜).", False),
        ("· 열 순서를 바꾸거나 열을 지우면 GCS가 잘못된 칸에 쓸 수 있습니다. 열은 그대로 두고, 필요하면 오른쪽 끝(AO 이후)에 추가하세요.", False),
    ]
    for i, (t, b) in enumerate(lines, start=1):
        c = hs.cell(row=i, column=1, value=t)
        c.font = Font(name=FONT, size=12 if b else 10, bold=b)
    hs.column_dimensions["A"].width = 130

    # print setup
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "landscape"
    # three A4 pages across: 기본정보 (A-L) · 이착륙/경유지 (M-Z) · GCS/FC/관리 (AA-AN); C:D (컨소시엄·날짜) repeat
    ws.col_breaks = ColBreak()
    ws.col_breaks.append(Break(id=12))
    ws.col_breaks.append(Break(id=26))
    ws.page_setup.fitToWidth = 3
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "2:3"
    ws.print_title_cols = "D:D"
    ws.page_setup.blackAndWhite = True
    ws.page_margins.left = ws.page_margins.right = 0.3
    ws.page_margins.top = ws.page_margins.bottom = 0.5
    ws.oddFooter.center.text = "&P / &N"
    for s in (cs, hs):
        s.page_setup.paperSize = s.PAPERSIZE_A4
    wb.active = 0
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "custom/res/ledger/flight_ledger_template.xlsx"))
