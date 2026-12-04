import pandas as pd
import requests
import streamlit as st

API_URL = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="금리가 움직이면 무엇이 덜 팔리는가?",
    layout="wide",
)

st.title("금리가 움직이면 무엇이 덜 팔리는가?")
st.caption("기준금리와 상품군별 소매판매의 관계 분석")
st.caption("**데이터 출처**: 한국은행 ECOS 기준금리 · KOSIS 소매판매액지수")

# 분석 조건 박스(key="condition_box") 안의 카드 값 글씨만 작게 해서 박스 높이를 줄인다
st.markdown(
    """
    <style>
    .st-key-condition_box [data-testid="stMetricValue"] {
        font-size: 1.4rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=300)
def get_options():
    response = requests.get(f"{API_URL}/options", timeout=30)
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=300)
def get_analysis(codes, start_month, end_month,
                 index_type, max_lag, exclude_covid):
    params = {
        "products": list(codes),
        "start": start_month,
        "end": end_month,
        "index_type": index_type,
        "max_lag": max_lag,
        "exclude_covid": exclude_covid,
    }

    response = requests.get(
        f"{API_URL}/analysis",
        params=params,
        timeout=120,
    )

    if not response.ok:
        try:
            detail = response.json().get("detail", "분석 요청에 실패했습니다.")
        except ValueError:
            detail = "서버 응답을 해석할 수 없습니다."
        raise ValueError(str(detail))

    return response.json()


def show_month(value):
    """YYYYMM 문자열을 'YYYY.MM' 모양으로 바꿔 보여 준다."""
    value = str(value)
    return f"{value[:4]}.{value[4:6]}" if len(value) == 6 else value


try:
    options = get_options()
except requests.RequestException as error:
    st.error("FastAPI 서버에 연결하지 못했습니다.")
    st.caption(str(error))
    st.stop()

products = options["products"]
period = options["period"]
index_types = options["index_types"]
max_lag = options["max_lag"]
data_info = options.get("data", {})

# 데이터 정보: 아이콘을 붙인 회색 작은 글씨 한 줄 (값은 서버에서 받은 값)
info_items = [
    (":material/folder:", "사용 데이터", data_info.get("source", "정보 없음")),
    (":material/update:", "마지막 수집일", data_info.get("collected_at", "정보 없음")),
    (":material/numbers:", "데이터 건수", f"{data_info.get('rows', 0):,}건"),
    (
        ":material/date_range:",
        "분석 가능 기간",
        f"{show_month(period['first'])} ~ {show_month(period['last'])}",
    ),
]
# EM SPACE(넓은 공백)는 일반 띄어쓰기와 달리 한 칸으로 줄어들지 않아 항목 사이를 넉넉히 띄운다.
# 줄바꿈은 막지 않으므로, 화면이 좁으면 자연스럽게 다음 줄로 넘어간다.
SEPARATOR = "\N{EM SPACE}·\N{EM SPACE}"
st.caption(
    SEPARATOR.join(f"{icon} {label}: {value}" for icon, label, value in info_items)
)


# ---------------- 사이드바: 분석 조건 ----------------
FIRST_YEAR, FIRST_MONTH = int(period["first"][:4]), int(period["first"][4:6])
LAST_YEAR, LAST_MONTH = int(period["last"][:4]), int(period["last"][4:6])


def month_picker(label, key, default):
    """분석 가능 기간 안에서만 연도·월을 고르는 선택 상자. 'YYYYMM'을 돌려준다."""
    year_key, month_key = f"{key}_year", f"{key}_month"

    # 처음 열 때 기본값을 넣어 둔다
    if year_key not in st.session_state:
        st.session_state[year_key] = int(default[:4])
        st.session_state[month_key] = int(default[4:6])

    st.sidebar.markdown(f"**{label}**")
    year_col, month_col = st.sidebar.columns(2)

    year = year_col.selectbox(
        "연도",
        options=list(range(FIRST_YEAR, LAST_YEAR + 1)),
        key=year_key,
        format_func=lambda y: f"{y}년",
    )

    # 고른 연도에서 고를 수 있는 달만 보여 준다 (예: 마지막 해는 마지막 달까지)
    low = FIRST_MONTH if year == FIRST_YEAR else 1
    high = LAST_MONTH if year == LAST_YEAR else 12

    # 연도를 바꿔 이전에 고른 달이 목록에 없으면 가장 가까운 달로 맞춘다
    st.session_state[month_key] = min(max(st.session_state[month_key], low), high)

    month = month_col.selectbox(
        "월",
        options=list(range(low, high + 1)),
        key=month_key,
        format_func=lambda m: f"{m:02d}월",
    )

    return f"{year}{month:02d}"


st.sidebar.header("분석 조건")

selected_products = st.sidebar.multiselect(
    "상품군",
    options=[p["C1_NM"] for p in products],
    default=[p["C1_NM"] for p in products],
    # help는 마크다운이라 줄 끝에 공백 두 칸 + \n을 넣어야 줄이 바뀐다
    help=(
        "내구재: 승용차, 가전제품, 통신기기 및 컴퓨터, 가구, 기타내구재  \n"
        "준내구재: 의복, 신발 및 가방, 오락 취미 경기용품, 기타준내구재  \n"
        "비내구재: 음식료품, 의약품, 화장품, 서적 문구, 차량연료, 기타비내구재"
    ),
)

selected_index = st.sidebar.selectbox(
    "지수 종류",
    options=index_types["choices"],
    index=index_types["choices"].index(index_types["default"]),
)

start = month_picker("시작 연월", "start", period["default_start"])
end = month_picker("종료 연월", "end", period["default_end"])

selected_lag = st.sidebar.slider(
    "최대 시차 (개월)",
    min_value=max_lag["min"],
    max_value=max_lag["max"],
    value=max_lag["default"],
)

exclude_covid = st.sidebar.checkbox(
    "코로나19 기간 제외 (2020~2021)",
    value=options["exclude_covid"]["default"],
)


# ---------------- 입력 확인 → 분석 (조건이 바뀌면 바로 다시 실행) ----------------
product_codes = [
    p["C1"]
    for p in products
    if p["C1_NM"] in selected_products
]

if not product_codes:
    st.warning("상품군을 하나 이상 선택해 주세요.")
    st.stop()

if start > end:
    st.warning("시작 연월은 종료 연월보다 늦을 수 없습니다. 기간을 다시 골라 주세요.")
    st.stop()

try:
    with st.spinner("분석 결과를 불러오는 중입니다..."):
        result = get_analysis(
            tuple(product_codes),
            start,
            end,
            selected_index,
            selected_lag,
            exclude_covid,
        )
except requests.RequestException:
    st.error("FastAPI 서버에 연결하지 못했습니다.")
    st.stop()
except ValueError as error:
    st.error(str(error))
    st.stop()

meta = result.get("meta", {})
ranking = result.get("ranking", [])
lag_corr = result.get("lag_corr", [])
hike_cut = result.get("hike_cut", [])

if not ranking and not lag_corr and not hike_cut:
    # 서버가 0건인 이유를 알려 주면 그 문구를 먼저 보여 주고, 없을 때만 일반 문구를 쓴다
    empty_warnings = meta.get("warnings", [])
    if empty_warnings:
        for warning in empty_warnings:
            st.warning(str(warning))
    else:
        st.warning(
            "선택한 조건에 해당하는 분석 결과가 없습니다. "
            "기간이나 상품군을 변경해 주세요."
        )
    st.stop()


# ---------------- 분석 조건 요약 (서버가 실제로 사용한 값) ----------------
st.subheader("분석 조건")

with st.container(border=True, key="condition_box"):
    # 분석 기간은 글자가 길어 칸을 넓게 준다
    card_products, card_index, card_period, card_lag = st.columns([1, 1.2, 2, 1])
    card_products.metric("상품군", f"{meta.get('products', len(product_codes))}개")
    card_index.metric("지수 종류", meta.get("index_type", selected_index))
    card_period.metric(
        "분석 기간",
        f"{show_month(meta.get('start', start))} ~ {show_month(meta.get('end', end))}",
    )
    card_lag.metric("최대 시차", f"{meta.get('max_lag', selected_lag)}개월")

    if meta.get("exclude_covid", exclude_covid):
        st.markdown("**코로나19 기간(2020~2021)**: 제외하고 분석했습니다.")
    else:
        st.markdown("**코로나19 기간(2020~2021)**: 포함해 분석했습니다.")

    # 고른 상품군을 재화 구분(내구재·준내구재·비내구재)별로 한 줄씩 보여 준다
    selected_rows = [p for p in products if p["C1"] in product_codes]
    groups = {}
    for p in selected_rows:
        groups.setdefault(p.get("group") or "기타", []).append(p["C1_NM"])

    with st.expander(f"선택한 상품군 보기 ({len(selected_rows)}개)"):
        for group_name, names in groups.items():
            name_col, list_col = st.columns([1, 5])
            name_col.markdown(f"**{group_name}** ({len(names)}개)")
            list_col.markdown(" · ".join(names))

# 서버에서 전달한 경고 메시지 표시
for warning in meta.get("warnings", []):
    st.warning(str(warning))


# ---------------- 분석 요약 문장 ----------------
st.subheader("분석 요약")
summary = result.get("summary", {})

sum_col1, sum_col2 = st.columns(2)

with sum_col1.container(border=True):
    st.markdown("##### 금리 수준")
    st.write(summary.get("수준", "요약 결과가 없습니다."))

with sum_col2.container(border=True):
    st.markdown("##### 금리 변화폭")
    st.write(summary.get("변화폭", "요약 결과가 없습니다."))


# ---------------- 상세 결과 (한 페이지에 차례대로) ----------------

st.divider()
st.subheader("상품군별 금리 민감도 순위")

ranking_df = pd.DataFrame(ranking)

if ranking_df.empty:
    st.info("표시할 민감도 순위 데이터가 없습니다.")
else:
    selected_rate_type = st.radio(
        "비교할 금리 지표",
        options=["수준", "변화폭"],
        horizontal=True,
    )

    filtered_ranking = ranking_df[
        ranking_df["rate_type"] == selected_rate_type
    ].copy()

    filtered_ranking = filtered_ranking[
        ["rank", "C1_NM", "group", "lag", "corr", "pairs"]
    ]

    filtered_ranking = filtered_ranking.rename(
        columns={
            "rank": "순위",
            "C1_NM": "상품군",
            "group": "재화 구분",
            "lag": "최적 시차(개월)",
            "corr": "상관계수",
            "pairs": "관측값 수",
        }
    )

    if filtered_ranking.empty:
        st.info(
            f"선택한 기간에는 금리 {selected_rate_type}에 대한 "
            "민감도 순위를 계산할 수 없습니다."
        )
    else:
        # height="content": 표 높이를 행 수에 맞춰 스크롤 없이 모든 순위를 보여 준다
        st.dataframe(filtered_ranking, hide_index=True, width="stretch", height="content")

    st.caption(
        "상관계수의 절댓값이 큰 순서입니다. "
        "양수와 음수의 방향을 함께 확인해야 하며, "
        "상관관계가 인과관계를 의미하지는 않습니다."
    )

st.divider()
st.subheader("시차별 상관계수")

lag_df = pd.DataFrame(lag_corr)

if lag_df.empty:
    st.info("표시할 시차별 상관계수 데이터가 없습니다.")
else:
    product_names = sorted(lag_df["C1_NM"].unique())

    chart_product = st.selectbox(
        "그래프에서 확인할 상품군",
        options=product_names,
    )

    chart_df = lag_df[
        lag_df["C1_NM"] == chart_product
    ]

    chart_data = chart_df.pivot(
        index="lag",
        columns="rate_type",
        values="corr",
    )

    st.line_chart(
        chart_data,
        x_label="시차 (개월)",
        y_label="상관계수",
    )

    st.caption(
        "상관계수가 음수일수록 금리와 판매 증가율이 "
        "반대 방향으로 움직이는 경향이 있습니다. "
        "상관관계가 인과관계를 의미하지는 않습니다."
    )

st.divider()
st.subheader("금리 인상기·인하기 판매 증가율 비교")

hike_df = pd.DataFrame(hike_cut)

if hike_df.empty:
    st.info("금리 인상기·인하기 비교 데이터가 없습니다.")
else:
    comparison_df = hike_df[
        ["C1_NM", "hike_avg", "cut_avg"]
    ].copy()

    comparison_df = comparison_df.rename(
        columns={
            "C1_NM": "상품군",
            "hike_avg": "금리 인상기",
            "cut_avg": "금리 인하기",
        }
    )

    comparison_df = comparison_df.set_index("상품군")

    # 인상기·인하기가 각각 몇 달이었는지 (금리 변화는 모든 상품군에 같으므로 가장 큰 값을 쓴다)
    hike_months = int(hike_df["hike_months"].max())
    cut_months = int(hike_df["cut_months"].max())
    period_text = f"{show_month(meta.get('start', start))}~{show_month(meta.get('end', end))}"

    # 한쪽 달이 0개월이면 평균을 낼 수 없어 막대가 없다 → 이유를 알려 준다
    if hike_months == 0:
        st.info(
            f"선택한 기간({period_text})에는 1년 전보다 기준금리가 높은 달(금리 인상기)이 없어 "
            "인상기 막대를 표시하지 않습니다."
        )
    if cut_months == 0:
        st.info(
            f"선택한 기간({period_text})에는 1년 전보다 기준금리가 낮은 달(금리 인하기)이 없어 "
            "인하기 막대를 표시하지 않습니다."
        )

    # 색을 이름에 고정: 한쪽 막대가 빠져도 남은 쪽 색이 바뀌지 않는다
    # (인상기 = 진한 파랑, 인하기 = 연한 파랑, 열 순서와 같은 순서)
    st.bar_chart(
        comparison_df,
        x_label="상품군",
        y_label="평균 판매 전년동월비 (%)",
        color=["#0068c9", "#83c9ff"],
        stack=False,
    )

    st.caption(
        "금리 인상기와 인하기의 상품군별 평균 판매 증가율을 비교합니다. "
        "이 결과는 시기별 관측값의 평균이며 인과관계를 의미하지 않습니다.  \n"
        f"이 기간의 금리 인상기 {hike_months}개월 · 인하기 {cut_months}개월 "
        "(변화폭이 0인 달은 제외)"
    )

st.divider()
st.subheader("분석 제외 정보")

excluded_df = pd.DataFrame(result.get("excluded", []))

if excluded_df.empty:
    st.info("분석에서 제외된 상품군이 없습니다.")
else:
    # 서버가 보내는 열(C1, C1_NM, group, rate_type, reason) 중 코드(C1)는 빼고 한글 이름으로 바꾼다
    excluded_df = excluded_df.drop(columns=["C1"], errors="ignore").rename(
        columns={
            "C1_NM": "상품군",
            "group": "재화 구분",
            "rate_type": "금리 기준",
            "lag": "시차(개월)",
            "corr": "상관계수",
            "pairs": "관측값 수",
            "reason": "제외 사유",
        }
    )

    st.dataframe(
        excluded_df,
        hide_index=True,
        width="stretch",
    )
