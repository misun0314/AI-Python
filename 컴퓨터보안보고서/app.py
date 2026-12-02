"""
컴퓨터보안 조사 보고서 과제 — 주제 선택 대시보드 (구글 시트 저장)
- 정해진 주제(A1~A6, B1~B7) 중 하나를 고르거나, 자율 주제를 직접 제안할 수 있습니다.
- 정해진 주제는 정원(기본 1명)을 넘지 않도록, 자율 주제는 제목이 겹치지 않도록 관리합니다.
- 자율 주제는 담당 교수가 관리자 탭에서 승인/반려합니다.

실행:  streamlit run app.py
설정:  .streamlit/secrets.toml (README.md 참고)
"""

import os
import re
import uuid
from datetime import datetime, timedelta, timezone

import gspread
import pandas as pd
import streamlit as st

st.set_page_config(page_title="컴퓨터보안 조사 보고서 과제", page_icon="🛡️", layout="wide")

KST = timezone(timedelta(hours=9))

# ─────────────────────────────────────────────
# 주제 목록 (과제 안내문 기준)
# ─────────────────────────────────────────────
TOPICS = [
    dict(id="A1", area="IoT 보안", title="기본 비밀번호와 IoT 봇넷",
         question="공장 출고 비밀번호 하나가 어떻게 인터넷 전체를 마비시킬 수 있었나?",
         keywords="미라이(Mirai) 봇넷(2016), DDoS"),
    dict(id="A2", area="IoT 보안", title="스마트홈·IP 카메라 보안",
         question="집 안 카메라가 외부에 노출되는 경로는 무엇이고, 사용자는 무엇을 해야 하나?",
         keywords="기본 계정, 원격 접속 포트 노출, 펌웨어 업데이트"),
    dict(id="A3", area="IoT 보안", title="커넥티드카 보안",
         question="자동차가 네트워크에 연결되면서 생긴 공격 경로는 무엇인가?",
         keywords="지프 체로키 원격 해킹 시연(2015), 차량 내부 통신(CAN)"),
    dict(id="A4", area="IoT 보안", title="산업 제어 시스템(OT) 보안",
         question="공장·발전소처럼 멈추면 안 되는 시스템은 일반 IT와 무엇이 다르게 보호되어야 하나?",
         keywords="스턱스넷(2010), IEC 62443, 망 분리"),
    dict(id="A5", area="IoT 보안", title="스마트 선박·조선소 보안",
         question="원격으로 감시·제어되는 선박과 스마트 야드의 사이버 위협은 무엇인가?",
         keywords="IACS 통일규칙 UR E26·E27(2024년 7월 이후 건조 선박 적용)"),
    dict(id="A6", area="IoT 보안", title="IoT 보안 제도 비교",
         question="각국은 안전하지 않은 IoT 기기의 판매를 어떻게 막고 있나?",
         keywords="국내 IoT 보안인증(KISA), 영국 PSTI 법(기본 비밀번호 금지), EU 사이버 복원력법(CRA)"),
    dict(id="B1", area="AI 보안", title="프롬프트 인젝션",
         question="문서나 웹페이지에 숨긴 문장 하나로 AI 챗봇·에이전트를 조종할 수 있는 이유는 무엇인가?",
         keywords="OWASP Top 10 for LLM Applications(2025), 간접 프롬프트 인젝션"),
    dict(id="B2", area="AI 보안", title="적대적 예제와 데이터 오염",
         question="사람 눈에는 같아 보이는 입력이 AI를 속이는 원리와, 학습 데이터를 오염시키는 공격은 무엇인가?",
         keywords="정지 표지판 스티커 실험, 데이터 포이즈닝, MITRE ATLAS"),
    dict(id="B3", area="AI 보안", title="딥페이크와 AI 피싱",
         question="AI로 만든 목소리·얼굴이 기존 인증(콜백, 화상 확인)을 어떻게 무력화하는가?",
         keywords="홍콩 기업 딥페이크 화상회의 송금 사기(2024), 보이스피싱"),
    dict(id="B4", area="AI 보안", title="생성형 AI와 기업 정보 유출",
         question="직원이 AI에 붙여 넣은 데이터는 어디로 가며, 기업은 무엇으로 막아야 하나?",
         keywords="섀도 AI, 기업용 AI 서비스, 입력 데이터 마스킹"),
    dict(id="B5", area="AI 보안", title="AI 에이전트 보안",
         question="사람 대신 메일을 보내고 결제하는 AI 에이전트에게는 어떤 권한 통제가 필요한가?",
         keywords="최소 권한, 사람의 최종 승인, 도구 오용"),
    dict(id="B6", area="AI 보안", title="AI 기반 방어",
         question="AI는 보안관제와 침입 탐지를 어떻게 바꾸고 있으며, 한계는 무엇인가?",
         keywords="머신러닝 이상 탐지, EDR·XDR, 오탐"),
    dict(id="B7", area="AI 보안", title="AI 법·제도",
         question="AI의 위험을 관리하려는 법은 보안 측면에서 무엇을 요구하나?",
         keywords="한국 인공지능 기본법(2026년 1월 시행), EU AI Act"),
]
TOPIC_BY_ID = {t["id"]: t for t in TOPICS}
AREA_ICON = {"IoT 보안": "📡", "AI 보안": "🤖"}

# 상태값
ST_FIXED, ST_PENDING, ST_OK, ST_REJECT = "확정", "승인 대기", "승인", "반려"
ST_CANCEL, ST_VOID = "취소", "무효(중복)"
# 시트의 행은 절대 지우지 않음(행 번호가 밀려 다른 학생 행을 건드리는 사고 방지) → 상태만 바꿈
KIND_LIST, KIND_SELF = "목록", "자율"

# 구글 시트 열 구성
SEL_SHEET = "신청명단"
SEL_HEADER = ["학번", "이름", "주제번호", "구분", "분야", "주제명", "탐구질문",
              "키워드", "선정이유", "상태", "교수메모", "신청시각", "token"]
SET_SHEET = "설정"
SET_HEADER = ["key", "value"]
DEFAULT_SETTINGS = {"capacity": "1", "is_open": "1", "allow_self": "1", "deadline": "(담당 교수 기입)"}


# ─────────────────────────────────────────────
# 구글 시트 연결
# ─────────────────────────────────────────────
def secret(path, default=None):
    try:
        cur = st.secrets
        for p in path.split("."):
            cur = cur[p]
        return cur
    except Exception:
        return default


@st.cache_resource(show_spinner=False)
def get_spreadsheet():
    if os.environ.get("FAKE_GSHEETS"):  # 개발·테스트용
        import fake_gsheets
        return fake_gsheets.open_spreadsheet()
    creds = secret("gcp_service_account")
    url = secret("gsheets.spreadsheet_url")
    if not creds or not url:
        return None
    gc = gspread.service_account_from_dict(dict(creds))
    return gc.open_by_url(url)


@st.cache_resource(show_spinner=False)
def get_ws(name, header_key):
    header = {"sel": SEL_HEADER, "set": SET_HEADER}[header_key]
    sh = get_spreadsheet()
    try:
        ws = sh.worksheet(name)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=name, rows=200, cols=len(header))
    if not ws.row_values(1):
        ws.append_row(header, value_input_option="RAW")
    return ws


def sel_ws():
    return get_ws(SEL_SHEET, "sel")


def set_ws():
    return get_ws(SET_SHEET, "set")


def _to_df(values, header):
    rows = values[1:] if values else []
    rows = [(r + [""] * len(header))[: len(header)] for r in rows]
    df = pd.DataFrame(rows, columns=header)
    df["_row"] = range(2, len(df) + 2)  # 시트의 실제 행 번호
    return df


def read_selections_fresh() -> pd.DataFrame:
    return _to_df(sel_ws().get_all_values(), SEL_HEADER)


@st.cache_data(ttl=10, show_spinner=False)
def read_selections() -> pd.DataFrame:
    return read_selections_fresh()


@st.cache_data(ttl=30, show_spinner=False)
def read_settings() -> dict:
    vals = set_ws().get_all_values()[1:]
    s = dict(DEFAULT_SETTINGS)
    s.update({r[0]: r[1] for r in vals if len(r) >= 2 and r[0]})
    return s


def clear_cache():
    read_selections.clear()
    read_settings.clear()


def set_setting(key, value):
    ws = set_ws()
    vals = ws.get_all_values()
    for i, r in enumerate(vals[1:], start=2):
        if r and r[0] == key:
            ws.update_cell(i, 2, str(value))
            return
    ws.append_row([key, str(value)], value_input_option="RAW")


def col(name):
    return SEL_HEADER.index(name) + 1


def mark_by_token(token, status):
    """행을 지우지 않고 상태만 바꿈. 쓰기 전에 그 행의 token을 다시 확인."""
    df = read_selections_fresh()
    hit = df[df["token"] == token]
    for r in hit["_row"]:
        r = int(r)
        row = sel_ws().row_values(r)
        if len(row) >= col("token") and row[col("token") - 1] == token:
            sel_ws().update_cell(r, col("상태"), status)


def now_str():
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")


def norm(s: str) -> str:
    """제목 비교용: 공백·기호 제거, 소문자"""
    return re.sub(r"[\s\W_]+", "", s).lower()


def active(df):
    """자리를 차지하는 신청: 반려·취소·무효 제외"""
    return df[~df["상태"].isin([ST_REJECT, ST_CANCEL, ST_VOID])]


def live(df):
    """학생에게 보여 줄 신청: 취소·무효 제외(반려는 메모 확인용으로 포함)"""
    return df[~df["상태"].isin([ST_CANCEL, ST_VOID])]


# ─────────────────────────────────────────────
# 신청 처리 (구글 시트는 잠금이 없으므로 '쓰고 → 다시 읽어 확인' 방식)
# ─────────────────────────────────────────────
def _precheck_student(sid):
    df = read_selections_fresh()
    mine = active(df)[active(df)["학번"] == sid]  # 반려·취소된 신청은 새로 신청 가능
    if not mine.empty:
        r = mine.iloc[0]
        return f"이미 [{r['주제번호']}] {r['주제명']} 주제를 신청했습니다. 바꾸려면 먼저 신청을 취소하세요.", df
    return None, df


def _verify_after_write(token, sid, check):
    """방금 쓴 행이 규칙을 지키는지 다시 읽어 확인. 어기면 내 행을 지움."""
    df = read_selections_fresh()
    mine_rows = active(df)[active(df)["학번"] == sid].sort_values("_row")
    if mine_rows.empty or mine_rows.iloc[0]["token"] != token:
        mark_by_token(token, ST_VOID)
        return False, "같은 학번으로 이미 신청된 내역이 있습니다. '내 신청 확인'에서 확인하세요."
    err = check(df)
    if err:
        mark_by_token(token, ST_VOID)
        return False, err
    return True, None


def apply_listed(sid, name, topic_id, capacity):
    err, df = _precheck_student(sid)
    if err:
        return False, err
    if len(active(df)[active(df)["주제번호"] == topic_id]) >= capacity:
        return False, f"[{topic_id}] 주제는 이미 마감되었습니다. 다른 주제를 골라 주세요."
    t = TOPIC_BY_ID[topic_id]
    token = uuid.uuid4().hex
    sel_ws().append_row(
        [sid, name, topic_id, KIND_LIST, t["area"], t["title"], t["question"], t["keywords"],
         "", ST_FIXED, "", now_str(), token],
        value_input_option="RAW",
    )

    def check(df2):
        same = active(df2)[active(df2)["주제번호"] == topic_id].sort_values("_row")
        if token not in same["token"].head(capacity).tolist():
            return f"방금 다른 학생이 [{topic_id}] 주제를 먼저 신청했습니다. 다른 주제를 골라 주세요."
        return None

    ok, msg = _verify_after_write(token, sid, check)
    clear_cache()
    return (True, f"[{topic_id}] {t['title']} 주제 신청이 완료되었습니다.") if ok else (False, msg)


def find_duplicate_title(title, df, exclude_token=None):
    key = norm(title)
    for t in TOPICS:
        if norm(t["title"]) == key:
            return f"목록에 있는 [{t['id']}] {t['title']} 주제와 같습니다. 목록 주제로 신청해 주세요."
    others = active(df)
    others = others[(others["구분"] == KIND_SELF) & (others["token"] != exclude_token)]
    for _, r in others.iterrows():
        if norm(r["주제명"]) == key:
            return f"다른 학생이 이미 같은 제목의 자율 주제('{r['주제명']}')를 신청했습니다. 주제를 바꿔 주세요."
    return None


def apply_self(sid, name, area, title, question, keywords, reason):
    err, df = _precheck_student(sid)
    if err:
        return False, err
    dup = find_duplicate_title(title, df)
    if dup:
        return False, dup
    token = uuid.uuid4().hex
    topic_id = f"S-{sid}"
    sel_ws().append_row(
        [sid, name, topic_id, KIND_SELF, area, title, question, keywords,
         reason, ST_PENDING, "", now_str(), token],
        value_input_option="RAW",
    )
    ok, msg = _verify_after_write(
        token, sid,
        lambda df2: None if _first_with_title(df2, title) == token
        else "방금 다른 학생이 같은 제목의 자율 주제를 먼저 신청했습니다. 주제를 바꿔 주세요.")
    clear_cache()
    return (True, "자율 주제를 제출했습니다. 담당 교수 승인 후 확정됩니다.") if ok else (False, msg)


def _first_with_title(df, title):
    same = active(df)[(active(df)["구분"] == KIND_SELF) & (active(df)["주제명"].map(norm) == norm(title))]
    return same.sort_values("_row").iloc[0]["token"] if not same.empty else None


def cancel(sid, name=None):
    df = live(read_selections_fresh())
    hit = df[df["학번"] == sid]
    if name is not None:
        hit = hit[hit["이름"] == name]
    for tok in hit["token"]:
        mark_by_token(tok, ST_CANCEL)
    clear_cache()
    return not hit.empty


def update_row(token, **fields):
    df = read_selections_fresh()
    hit = df[df["token"] == token]
    if hit.empty:
        return False
    r = int(hit.iloc[0]["_row"])
    row = sel_ws().row_values(r)
    if len(row) < col("token") or row[col("token") - 1] != token:
        return False
    for k, v in fields.items():
        sel_ws().update_cell(r, col(k), v)
    clear_cache()
    return True


def mask_name(name: str) -> str:
    if len(name) <= 1:
        return name
    if len(name) == 2:
        return name[0] + "*"
    return name[0] + "*" * (len(name) - 2) + name[-1]


def file_tag(area):
    return "IoT보안" if area == "IoT 보안" else "AI보안"


# ─────────────────────────────────────────────
# 연결 확인
# ─────────────────────────────────────────────
if get_spreadsheet() is None:
    st.title("🛡️ 컴퓨터보안 조사 보고서 과제")
    st.error("구글 시트가 연결되지 않았습니다. `.streamlit/secrets.toml`에 "
             "`[gcp_service_account]`와 `[gsheets] spreadsheet_url`을 넣어 주세요. (README.md 참고)")
    st.stop()

try:
    settings = read_settings()
    sel = read_selections()
except Exception as e:
    st.error(f"구글 시트를 읽지 못했습니다. 시트를 서비스 계정 이메일과 '편집자'로 공유했는지 확인하세요.\n\n{e}")
    st.stop()

capacity = int(settings.get("capacity", 1) or 1)
is_open = settings.get("is_open") == "1"
allow_self = settings.get("allow_self") == "1"
deadline = settings.get("deadline", "")
act = active(sel)
count_by_topic = act[act["구분"] == KIND_LIST]["주제번호"].value_counts().to_dict()
self_rows = act[act["구분"] == KIND_SELF]


def remaining(tid):
    return capacity - count_by_topic.get(tid, 0)


available = [t for t in TOPICS if remaining(t["id"]) > 0]

# ─────────────────────────────────────────────
# 스타일
# ─────────────────────────────────────────────
st.markdown(
    """
    <style>
    .topic-card {border:1px solid rgba(128,128,128,.3); border-radius:12px; padding:14px 16px;
                 margin-bottom:12px; min-height:190px;}
    .topic-card.full {opacity:.55; background:rgba(128,128,128,.08);}
    .topic-id {font-weight:700; font-size:.85rem; padding:2px 8px; border-radius:6px;
               background:rgba(59,130,246,.15);}
    .topic-id.B {background:rgba(168,85,247,.15);}
    .topic-id.S {background:rgba(234,179,8,.22);}
    .topic-title {font-weight:700; font-size:1.05rem; margin:6px 0 4px;}
    .topic-q {font-size:.9rem; margin-bottom:6px;}
    .topic-kw {font-size:.8rem; opacity:.75;}
    .badge-ok {color:#16a34a; font-weight:700; font-size:.85rem;}
    .badge-full {color:#dc2626; font-weight:700; font-size:.85rem;}
    .badge-wait {color:#d97706; font-weight:700; font-size:.85rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────
# 헤더 + 지표
# ─────────────────────────────────────────────
st.title("🛡️ 컴퓨터보안 조사 보고서 과제")
st.caption("IoT 보안 · AI 보안 중 세부 주제 1개를 골라 개인 보고서 1편을 제출합니다. 발표는 없습니다.")

m1, m2, m3, m4 = st.columns(4)
m1.metric("신청한 학생", f"{len(act)}명")
m2.metric("남은 목록 주제", f"{sum(max(remaining(t['id']), 0) for t in TOPICS)}자리")
m3.metric("자율 주제", f"{len(self_rows)}건", help="승인 대기 포함")
m4.metric("신청 상태", "🟢 신청 가능" if is_open else "🔴 신청 마감")

tab_guide, tab_select, tab_board, tab_admin = st.tabs(
    ["📄 과제 안내", "✍️ 주제 신청", "📊 신청 현황", "🔐 관리자"]
)

# ─────────────────────────────────────────────
# 탭 1. 과제 안내
# ─────────────────────────────────────────────
with tab_guide:
    st.subheader("과제 개요")
    st.write("수업에서 다루지 않은 교재 10장(IoT·AI 보안)을 스스로 조사하고, "
             "9장에서 배운 보안 시스템의 원리로 새로운 위협을 분석해 보는 과제입니다.")
    st.table(pd.DataFrame(
        {
            "항목": ["주제", "형식", "분량", "제출 파일", "안내", "제출 기한"],
            "내용": [
                "IoT 보안과 AI 보안 중 하나를 골라, 주제 목록에서 세부 주제 1개 선택 "
                "(목록 밖의 자율 주제도 가능 — '주제 신청' 탭에서 제안하면 담당 교수가 승인)",
                "개인 보고서 1편, 발표 없음",
                "A4 5~7쪽 (표지·참고문헌 제외), 본문 11pt",
                "PDF 1개, 파일 이름은 학번_이름_IoT보안 또는 학번_이름_AI보안",
                "12주차",
                deadline,
            ],
        }
    ).set_index("항목"))

    st.markdown("**이 과제로 확인하려는 것**")
    st.markdown(
        "- 새로운 기술이 어떤 보안 위협을 만드는지 실제 사례로 설명할 수 있는가\n"
        "- 인증, 방화벽, 침입 탐지, VPN, NAC 같은 9장의 보안 시스템을 새로운 환경에 적용해 볼 수 있는가\n"
        "- 기술 대책뿐 아니라 관리 대책과 법·제도까지 생각할 수 있는가"
    )

    with st.expander("📑 보고서 구성 (6개 항목 + 참고문헌)", expanded=True):
        st.markdown(
            "1. **주제와 선정 이유** (0.5쪽): 고른 세부 주제와 그 주제를 고른 이유\n"
            "2. **기술 개념** (1~1.5쪽): 해당 기술이 어떻게 동작하는지, 보안을 모르는 사람도 이해할 수 있게 설명. "
            "직접 그리거나 출처를 밝힌 그림 1개 이상\n"
            "3. **실제 사례 분석** (1.5~2쪽): 사례 1개 이상을 골라 공격 대상, 공격 경로, 피해, 원인을 순서대로 정리\n"
            "4. **9장 보안 시스템과의 연결** (1쪽): 인증, 방화벽, 침입 탐지·방지, VPN, VLAN, NAC, DRM 중 "
            "어떤 시스템이 이 위협을 막을 수 있었는지, 그리고 기존 시스템만으로는 왜 부족한지\n"
            "5. **대응 방안** (1쪽): 기술 대책, 관리 대책(사람·절차), 법·제도를 각각 하나 이상\n"
            "6. **결론과 나의 생각** (0.5쪽): 조사하며 새로 알게 된 점, 앞으로 개발자나 보안 담당자로서 지킬 원칙"
        )
        st.info(
            "**작성할 때 지킬 점**\n\n"
            "- 사례와 수치에는 반드시 출처를 답니다. 뉴스 기사보다 정부·공공기관 발표, 보안 기업 보고서, 논문을 우선합니다.\n"
            "- 공격 방법은 원리 수준까지만 설명합니다. 실제 공격 코드나 단계별 공격 절차는 쓰지 않습니다.\n"
            "- 참고문헌은 저자(기관), 제목, 발행처, 날짜, URL 순으로 적습니다."
        )

    with st.expander("🤖 생성형 AI 사용 규칙"):
        st.write("생성형 AI(ChatGPT, Gemini, Claude 등)는 자료 조사와 이해를 돕는 도구로 쓸 수 있습니다. "
                 "다만 보고서의 판단과 문장은 본인 것이어야 합니다.")
        c1, c2, c3 = st.columns(3)
        c1.success("**허용**\n\n개념 설명 요청, 자료 검색 방향 잡기, 맞춤법·문장 다듬기, 목차 아이디어")
        c2.error("**금지**\n\nAI가 쓴 문단을 그대로 붙여 넣기, AI가 알려 준 사례·수치·출처를 확인 없이 쓰기")
        c3.warning("**필수**\n\n보고서 끝에 부록 'AI 사용 내역'을 붙여 사용한 도구, 질문 예시 2~3개, "
                   "결과를 어떻게 확인하고 고쳤는지 적기")
        st.caption("AI는 존재하지 않는 사건이나 논문을 그럴듯하게 만들어 내기도 합니다. "
                   "출처를 직접 열어 확인하지 않은 사례는 감점 대상입니다. "
                   "AI 보안을 주제로 고른 학생이라면, 이 확인 과정 자체를 보고서의 소재로 써도 좋습니다.")

    with st.expander("💯 평가 기준 (100점)"):
        rubric = pd.DataFrame(
            [
                ["기술 개념 이해", 20, "동작 원리를 그림과 함께 정확하고 쉽게 설명",
                 "개념은 맞지만 설명이 피상적", "개념 오류가 있거나 출처 문장을 옮겨 적음"],
                ["사례 분석", 25, "공격 대상·경로·피해·원인을 근거와 함께 논리적으로 정리",
                 "사례는 소개했으나 원인 분석이 부족", "사례 나열 수준이거나 출처 확인이 안 됨"],
                ["9장 보안 시스템과의 연결", 20, "구체적인 보안 시스템을 짚고 그 한계까지 설명",
                 "관련 시스템을 언급했으나 근거가 약함", "연결이 없음"],
                ["대응 방안", 20, "기술·관리·법제도를 모두 다루고 실현 가능성을 제시",
                 "한두 영역만 다룸", "일반론(\"보안을 강화해야 한다\")에 그침"],
                ["구성·출처·AI 사용 내역", 15, "분량·형식을 지키고 출처와 AI 사용 내역이 정확함",
                 "일부 누락", "출처나 AI 사용 내역이 없음"],
            ],
            columns=["평가 항목", "배점", "우수", "보통", "미흡"],
        )
        st.dataframe(rubric, hide_index=True, width="stretch")
        st.caption("제출 기한을 넘기면 하루에 10%씩 감점하고, 다른 학생의 보고서나 AI 결과물을 "
                   "그대로 옮긴 경우는 0점 처리합니다.")


# ─────────────────────────────────────────────
# 카드
# ─────────────────────────────────────────────
def card_html(tid, cls, badge, title, question, keywords, full=False):
    return f"""
    <div class="topic-card {'full' if full else ''}">
      <span class="topic-id {cls}">{tid}</span> {badge}
      <div class="topic-title">{title}</div>
      <div class="topic-q">❓ {question or '-'}</div>
      <div class="topic-kw">🔑 {keywords or '-'}</div>
    </div>"""


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def render_cards(area_topics):
    cols = st.columns(3)
    for i, t in enumerate(area_topics):
        left = remaining(t["id"])
        full = left <= 0
        if full:
            names = act.loc[act["주제번호"] == t["id"], "이름"].map(mask_name).tolist()
            badge = f'<span class="badge-full">● 마감 ({", ".join(names)})</span>'
        else:
            badge = f'<span class="badge-ok">● 신청 가능 · {left}자리 남음</span>'
        cols[i % 3].markdown(card_html(t["id"], "B" if t["id"].startswith("B") else "", badge,
                                       t["title"], t["question"], t["keywords"], full),
                             unsafe_allow_html=True)


def render_self_cards(rows):
    cols = st.columns(3)
    for i, (_, r) in enumerate(rows.iterrows()):
        if r["상태"] == ST_OK:
            badge = f'<span class="badge-full">● 승인 ({mask_name(r["이름"])})</span>'
        else:
            badge = f'<span class="badge-wait">● 승인 대기 ({mask_name(r["이름"])})</span>'
        cols[i % 3].markdown(
            card_html(f"{AREA_ICON.get(r['분야'], '')} 자율", "S", badge, esc(r["주제명"]),
                      esc(r["탐구질문"]), esc(r["키워드"]), full=True),
            unsafe_allow_html=True)


# ─────────────────────────────────────────────
# 탭 2. 주제 신청
# ─────────────────────────────────────────────
SELF_LABEL = "✏️ 자율 주제 (직접 제안)"

with tab_select:
    if not is_open:
        st.error("주제 신청이 마감되었습니다. 변경이 필요하면 담당 교수에게 문의하세요.")
    else:
        st.subheader("1️⃣ 주제 둘러보기")
        st.caption("회색 카드는 이미 다른 학생이 신청한 주제입니다. 먼저 신청한 사람이 우선입니다.")

        st.markdown("#### 📡 A. IoT 보안")
        render_cards([t for t in TOPICS if t["area"] == "IoT 보안"])
        st.markdown("#### 🤖 B. AI 보안")
        st.caption("AI 보안은 'AI를 노리는 공격', 'AI를 이용한 공격', 'AI로 하는 방어' 세 방향으로 "
                   "나눠 볼 수 있습니다. 어느 방향인지 보고서에 밝혀 주세요.")
        render_cards([t for t in TOPICS if t["area"] == "AI 보안"])
        if not self_rows.empty:
            st.markdown("#### ✏️ C. 다른 학생이 제안한 자율 주제")
            st.caption("같은 제목의 자율 주제는 신청할 수 없습니다.")
            render_self_cards(self_rows)

        st.divider()
        st.subheader("2️⃣ 신청하기")
        choices = ["📡 IoT 보안 목록", "🤖 AI 보안 목록"] + ([SELF_LABEL] if allow_self else [])
        mode = st.radio("어디서 고를까요?", choices, horizontal=True)

        if mode == SELF_LABEL:
            st.info("목록에 없는 주제를 직접 제안합니다. **IoT 보안 또는 AI 보안 범위 안**이어야 하며, "
                    "담당 교수가 승인하면 확정됩니다. 반려되면 다시 신청할 수 있습니다.")
            with st.form("self_form"):
                c1, c2 = st.columns(2)
                sid_in = c1.text_input("학번", placeholder="예: 20221234")
                name_in = c2.text_input("이름", placeholder="예: 홍길동")
                s_area = st.radio("분야", ["IoT 보안", "AI 보안"], horizontal=True)
                s_title = st.text_input("주제 이름 *", max_chars=40, placeholder="예: 의료 IoT 기기(인슐린 펌프) 보안")
                s_q = st.text_area("탐구 질문 *", max_chars=200, height=80,
                                   placeholder="이 보고서로 답하고 싶은 질문을 한 문장으로")
                s_kw = st.text_input("출발점 사례·키워드 *", max_chars=150,
                                     placeholder="조사를 시작할 실제 사례, 기관 보고서, 키워드")
                s_reason = st.text_area("선정 이유", max_chars=300, height=80)
                agree = st.checkbox("목록 주제와 겹치지 않는지 확인했고, 승인 전까지는 확정이 아님을 이해했습니다.")
                sub_self = st.form_submit_button("📨 자율 주제 제출", type="primary", width="stretch")
            if sub_self:
                sid, nm = sid_in.strip(), name_in.strip()
                if not sid.isdigit() or len(sid) < 6:
                    st.error("학번을 숫자로 정확히 입력하세요.")
                elif not nm:
                    st.error("이름을 입력하세요.")
                elif not (s_title.strip() and s_q.strip() and s_kw.strip()):
                    st.error("* 표시 항목을 모두 채워 주세요.")
                elif not agree:
                    st.error("확인란에 체크해 주세요.")
                else:
                    with st.spinner("저장 중…"):
                        ok, msg = apply_self(sid, nm, s_area, s_title.strip(), s_q.strip(),
                                             s_kw.strip(), s_reason.strip())
                    (st.success if ok else st.error)(msg)
                    if ok:
                        st.info(f"승인되면 제출 파일 이름: **{sid}_{nm}_{file_tag(s_area)}.pdf**")
        else:
            area = "IoT 보안" if "IoT" in mode else "AI 보안"
            opts = {f"{t['id']}  {t['title']}": t["id"] for t in available if t["area"] == area}
            if not opts:
                st.warning(f"{area} 목록 주제가 모두 마감되었습니다."
                           + (" 자율 주제를 제안해 보세요." if allow_self else ""))
            else:
                with st.form("list_form"):
                    c1, c2 = st.columns(2)
                    sid_in = c1.text_input("학번", placeholder="예: 20221234")
                    name_in = c2.text_input("이름", placeholder="예: 홍길동")
                    pick = st.selectbox("세부 주제 (남은 주제만 표시)", list(opts.keys()))
                    agree = st.checkbox("한 번 신청하면 다른 학생에게 주제가 마감됩니다. 신중히 골랐습니다.")
                    sub_list = st.form_submit_button("✅ 이 주제로 신청", type="primary", width="stretch")
                if sub_list:
                    sid, nm = sid_in.strip(), name_in.strip()
                    if not sid.isdigit() or len(sid) < 6:
                        st.error("학번을 숫자로 정확히 입력하세요.")
                    elif not nm:
                        st.error("이름을 입력하세요.")
                    elif not agree:
                        st.error("확인란에 체크해 주세요.")
                    else:
                        with st.spinner("저장 중…"):
                            ok, msg = apply_listed(sid, nm, opts[pick], capacity)
                        (st.success if ok else st.error)(msg)
                        if ok:
                            st.balloons()
                            st.info(f"제출 파일 이름: **{sid}_{nm}_{file_tag(area)}.pdf**")

    st.divider()
    st.subheader("3️⃣ 내 신청 확인 · 취소")
    with st.form("check_form"):
        c1, c2 = st.columns(2)
        q_id = c1.text_input("학번", key="q_id")
        q_name = c2.text_input("이름", key="q_name")
        b1, b2 = st.columns(2)
        check = b1.form_submit_button("🔍 확인", width="stretch")
        do_cancel = b2.form_submit_button("🗑️ 신청 취소", width="stretch", disabled=not is_open)
    if check or do_cancel:
        fresh = live(read_selections_fresh()).sort_values("_row", ascending=False)
        mine = fresh[(fresh["학번"] == q_id.strip()) & (fresh["이름"] == q_name.strip())]
        if mine.empty:
            st.warning("학번과 이름이 일치하는 신청 내역이 없습니다.")
        elif check:
            r = mine.iloc[0]
            label = r["주제번호"] if r["구분"] == KIND_LIST else "자율"
            text = f"**[{label}] {r['주제명']}** · 상태: **{r['상태']}** · 신청 시각 {r['신청시각']}"
            if r["상태"] == ST_REJECT:
                st.error(text + (f"\n\n교수 메모: {r['교수메모']}" if r["교수메모"] else "")
                         + "\n\n반려된 신청은 다시 신청하면 자동으로 바뀝니다.")
            elif r["상태"] == ST_PENDING:
                st.warning(text)
            else:
                st.success(text + (f"\n\n교수 메모: {r['교수메모']}" if r["교수메모"] else ""))
        elif do_cancel:
            if cancel(q_id.strip(), q_name.strip()):
                st.success("신청을 취소했습니다. 주제가 다시 열렸습니다.")
            else:
                st.error("취소하지 못했습니다.")


# ─────────────────────────────────────────────
# 탭 3. 신청 현황
# ─────────────────────────────────────────────
with tab_board:
    st.subheader("주제별 신청 현황")
    if st.button("🔄 새로 고침", key="refresh_board"):
        clear_cache()
        st.rerun()

    rows = []
    for t in TOPICS:
        names = act.loc[act["주제번호"] == t["id"], "이름"].map(mask_name).tolist()
        rows.append({"번호": t["id"], "분야": t["area"], "세부 주제": t["title"],
                     "신청": f"{len(names)}/{capacity}",
                     "상태": "마감" if len(names) >= capacity else "신청 가능",
                     "신청자": ", ".join(names)})
    for _, r in self_rows.iterrows():
        rows.append({"번호": "자율", "분야": r["분야"], "세부 주제": r["주제명"], "신청": "1/1",
                     "상태": r["상태"], "신청자": mask_name(r["이름"])})
    board = pd.DataFrame(rows)

    c1, c2 = st.columns([3, 2])
    with c1:
        st.dataframe(board, hide_index=True, width="stretch",
                     height=min(700, 36 * (len(board) + 1) + 4))
    with c2:
        st.markdown("**분야별 신청 인원**")
        area_counts = act["분야"].value_counts().reindex(["IoT 보안", "AI 보안"], fill_value=0)
        st.bar_chart(area_counts.rename("신청 인원"), horizontal=True, height=180)

        st.markdown("**목록 주제 마감 현황**")
        for area in ["IoT 보안", "AI 보안"]:
            at = [t for t in TOPICS if t["area"] == area]
            done = sum(1 for t in at if remaining(t["id"]) <= 0)
            st.progress(done / len(at), text=f"{AREA_ICON[area]} {area}: {done}개 마감 / 전체 {len(at)}개")
        if len(self_rows):
            n_wait = int((self_rows["상태"] == ST_PENDING).sum())
            st.markdown(f"**자율 주제** {len(self_rows)}건 (승인 대기 {n_wait}건)")

# ─────────────────────────────────────────────
# 탭 4. 관리자
# ─────────────────────────────────────────────
def admin_password():
    return str(secret("ADMIN_PASSWORD", os.environ.get("ADMIN_PASSWORD", "security2026")))


with tab_admin:
    if not st.session_state.get("admin"):
        with st.form("login"):
            pw = st.text_input("관리자 비밀번호", type="password")
            if st.form_submit_button("로그인"):
                if pw == admin_password():
                    st.session_state["admin"] = True
                    st.rerun()
                else:
                    st.error("비밀번호가 틀렸습니다.")
    else:
        top1, top2 = st.columns([4, 1])
        top1.success("관리자로 로그인했습니다.")
        if top2.button("로그아웃", width="stretch"):
            st.session_state["admin"] = False
            st.rerun()
        sheet_url = secret("gsheets.spreadsheet_url")
        if sheet_url:
            st.link_button("📗 구글 시트 열기", sheet_url)

        # ── 자율 주제 심사
        st.subheader("✏️ 자율 주제 심사")
        pending = live(sel)[live(sel)["구분"] == KIND_SELF].sort_values("_row")
        if pending.empty:
            st.caption("제출된 자율 주제가 없습니다.")
        for _, r in pending.iterrows():
            icon = {"승인 대기": "🟡", "승인": "🟢", "반려": "🔴"}.get(r["상태"], "")
            with st.expander(f"{icon} [{r['상태']}] {r['학번']} {r['이름']} — {r['분야']} · {r['주제명']}",
                             expanded=r["상태"] == ST_PENDING):
                st.markdown(f"**탐구 질문**: {r['탐구질문']}\n\n**출발점 사례·키워드**: {r['키워드']}\n\n"
                            f"**선정 이유**: {r['선정이유'] or '-'}\n\n신청 시각: {r['신청시각']}")
                memo = st.text_input("교수 메모 (학생이 '내 신청 확인'에서 봅니다)", value=r["교수메모"],
                                     key=f"memo_{r['token']}")
                b1, b2, b3 = st.columns(3)
                if b1.button("✅ 승인", key=f"ok_{r['token']}", width="stretch"):
                    update_row(r["token"], 상태=ST_OK, 교수메모=memo)
                    st.rerun()
                if b2.button("❌ 반려", key=f"no_{r['token']}", width="stretch"):
                    update_row(r["token"], 상태=ST_REJECT, 교수메모=memo)
                    st.rerun()
                if b3.button("💾 메모만 저장", key=f"memo_save_{r['token']}", width="stretch"):
                    update_row(r["token"], 교수메모=memo)
                    st.rerun()

        # ── 전체 명단
        st.subheader("📋 전체 신청 명단")
        show_all = st.checkbox("취소·무효 기록까지 보기", value=False)
        full = (sel if show_all else live(sel)).drop(columns=["token", "_row"])
        st.dataframe(full, hide_index=True, width="stretch")
        st.download_button("⬇️ 명단 CSV 내려받기 (엑셀용)", full.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"보고서주제_신청명단_{datetime.now(KST):%Y%m%d}.csv", mime="text/csv")

        st.divider()
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("⚙️ 신청 설정")
            new_open = st.toggle("신청 받기", value=is_open)
            new_self = st.toggle("자율 주제 제안 허용", value=allow_self)
            new_cap = st.number_input("목록 주제당 정원", min_value=1, max_value=10, value=capacity,
                                      help="수강생이 많으면 정원을 2명 이상으로 늘리세요.")
            new_deadline = st.text_input("제출 기한 (안내 탭에 표시)", value=deadline)
            if st.button("설정 저장", type="primary"):
                max_now = max(count_by_topic.values(), default=0)
                if new_cap < max_now:
                    st.error(f"이미 {max_now}명이 신청한 주제가 있어 정원을 {new_cap}명으로 줄일 수 없습니다.")
                else:
                    set_setting("is_open", "1" if new_open else "0")
                    set_setting("allow_self", "1" if new_self else "0")
                    set_setting("capacity", new_cap)
                    set_setting("deadline", new_deadline)
                    clear_cache()
                    st.rerun()

        with c2:
            st.subheader("🛠️ 개별 수정")
            lv = live(sel)
            if lv.empty:
                st.caption("아직 신청자가 없습니다.")
            else:
                tok = st.selectbox(
                    "학생 선택", lv["token"].tolist(),
                    format_func=lambda k: (lambda r: f"{r['학번']} {r['이름']} → {r['주제명']} ({r['상태']})")(
                        lv[lv["token"] == k].iloc[0]),
                )
                if st.button("이 학생 신청 취소 처리"):
                    mark_by_token(tok, ST_CANCEL)
                    clear_cache()
                    st.rerun()
                st.caption("목록 주제로 옮기기 (정원 무시, 교수 권한으로 배정)")
                move_to = st.selectbox("옮길 주제", [t["id"] for t in TOPICS],
                                       format_func=lambda x: f"{x} {TOPIC_BY_ID[x]['title']}")
                if st.button("주제 변경"):
                    t = TOPIC_BY_ID[move_to]
                    update_row(tok, 주제번호=move_to, 구분=KIND_LIST, 분야=t["area"], 주제명=t["title"],
                               탐구질문=t["question"], 키워드=t["keywords"], 상태=ST_FIXED)
                    st.rerun()

            st.subheader("⚠️ 전체 초기화")
            confirm = st.text_input("모든 신청을 지우려면 '초기화'라고 입력하세요")
            if st.button("전체 신청 삭제", disabled=confirm != "초기화"):
                ws = sel_ws()
                ws.clear()
                ws.append_row(SEL_HEADER, value_input_option="RAW")
                clear_cache()
                st.rerun()
