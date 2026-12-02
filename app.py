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



@st.cache_data(ttl=300)
def get_options():
    response = requests.get(f"{API_URL}/options", timeout=30)
    response.raise_for_status()
    return response.json()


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

st.caption(
    f"사용 데이터: {data_info.get('source', '정보 없음')} "
    f"| 마지막 수집일: {data_info.get('collected_at', '정보 없음')} "
    f"| 데이터 건수: {data_info.get('rows', 0):,}건"
)

st.caption(
    "데이터 출처: 한국은행 ECOS 기준금리 · "
    "국가통계포털 KOSIS 소매판매액지수"
)

st.caption(
    f"분석 가능 기간: {period['first']} ~ {period['last']}"
)

st.sidebar.header("분석 조건")

selected_products = st.sidebar.multiselect(
    "상품군",
    options=[p["C1_NM"] for p in products],
    default=[p["C1_NM"] for p in products],
)

selected_index = st.sidebar.selectbox(
    "지수 종류",
    options=index_types["choices"],
    index=index_types["choices"].index(index_types["default"]),
)

start = st.sidebar.text_input(
    "시작 월 (YYYYMM)",
    value=period["default_start"],
)

end = st.sidebar.text_input(
    "종료 월 (YYYYMM)",
    value=period["default_end"],
)

selected_lag = st.sidebar.slider(
    "최대 시차 (개월)",
    min_value=max_lag["min"],
    max_value=max_lag["max"],
    value=max_lag["default"],
)

exclude_covid = st.sidebar.checkbox(
    "코로나19 기간 제외",
    value=options["exclude_covid"]["default"],
)

st.subheader("선택한 분석 조건")

st.write(f"상품군: {len(selected_products)}개")
st.write(f"지수 종류: {selected_index}")
st.write(f"분석 기간: {start} ~ {end}")
st.write(f"최대 시차: {selected_lag}개월")
st.write(f"코로나19 기간 제외: {'예' if exclude_covid else '아니요'}")

# 상품군 이름을 API 코드로 변환
product_codes = [
    p["C1"]
    for p in products
    if p["C1_NM"] in selected_products
]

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

if "analysis_result" not in st.session_state:
    st.session_state.analysis_result = None


def valid_month(value):
    if len(value) != 6 or not value.isdigit():
        return False

    month = int(value[4:6])
    return 1 <= month <= 12


if st.button("분석 실행", type="primary"):
    st.session_state.analysis_result = None

    if not product_codes:
        st.warning("상품군을 하나 이상 선택해 주세요.")

    elif not valid_month(start) or not valid_month(end):
        st.warning("분석 기간은 YYYYMM 형식의 올바른 연월로 입력해 주세요.")

    elif start > end:
        st.warning("시작 월은 종료 월보다 늦을 수 없습니다.")

    elif start < period["first"] or end > period["last"]:
        st.warning(
            f"분석 가능한 기간은 {period['first']}부터 "
            f"{period['last']}까지입니다."
        )

    else:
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

            st.session_state.analysis_result = result
            st.session_state.analysis_products = tuple(product_codes)

        except requests.RequestException:
            st.error("FastAPI 서버에 연결하지 못했습니다.")
        except ValueError as error:
            st.error(str(error))


# 버튼을 누르지 않아도 저장된 분석 결과를 표시
if st.session_state.analysis_result is not None:
    result = st.session_state.analysis_result

    meta = result.get("meta", {})
    warnings = meta.get("warnings", [])

    # 분석 결과가 비어 있는지 확인
    ranking = result.get("ranking", [])
    lag_corr = result.get("lag_corr", [])
    hike_cut = result.get("hike_cut", [])

    if not ranking and not lag_corr and not hike_cut:
        st.warning(
            "선택한 조건에 해당하는 분석 결과가 없습니다. "
            "기간이나 상품군을 변경해 주세요."
        )
        st.stop()

    st.success("분석 결과를 표시하고 있습니다.")
    st.caption(
        f"실제 분석 조건: {meta.get('start')} ~ {meta.get('end')} "
        f"| 지수: {meta.get('index_type')} "
        f"| 최대 시차: {meta.get('max_lag')}개월 "
        f"| 상품군: {meta.get('products')}개"
    )

    if (
        start != meta.get("start")
        or end != meta.get("end")
        or selected_index != meta.get("index_type")
        or selected_lag != meta.get("max_lag")
        or exclude_covid != meta.get("exclude_covid")
        or tuple(product_codes) != st.session_state.get("analysis_products", ())
    ):
        st.warning(
            "분석 조건이 변경되었습니다. "
            "새로운 조건을 적용하려면 '분석 실행'을 다시 눌러 주세요."
        )

    # 서버에서 전달한 경고 메시지 표시
    for warning in warnings:
        st.warning(str(warning))

    st.subheader("분석 요약")
    summary = result.get("summary", {})

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("#### 금리 수준")
        st.write(summary.get("수준", "요약 결과가 없습니다."))

    with col2:
        st.markdown("#### 금리 변화폭")
        st.write(summary.get("변화폭", "요약 결과가 없습니다."))

    st.subheader("상품군별 금리 민감도 순위")

    ranking_df = pd.DataFrame(result.get("ranking", []))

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
            st.dataframe(filtered_ranking, hide_index=True)

        st.caption(
            "상관계수의 절댓값이 큰 순서입니다. "
            "양수와 음수의 방향을 함께 확인해야 하며, "
            "상관관계가 인과관계를 의미하지는 않습니다."
        )

    st.subheader("시차별 상관계수")

    lag_df = pd.DataFrame(result.get("lag_corr", []))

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

    st.subheader("금리 인상기·인하기 판매 증가율 비교")

    hike_df = pd.DataFrame(result.get("hike_cut", []))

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

        st.bar_chart(
            comparison_df,
            x_label="상품군",
            y_label="평균 판매 전년동월비 (%)",
            stack=False,
        )

        st.caption(
            "금리 인상기와 인하기의 상품군별 평균 판매 증가율을 비교합니다. "
            "이 결과는 시기별 관측값의 평균이며 인과관계를 의미하지 않습니다."
        )
    st.subheader("분석 제외 정보")

    excluded_df = pd.DataFrame(result.get("excluded", []))

    if excluded_df.empty:
        st.info("분석에서 제외된 상품군이 없습니다.")
    else:
        excluded_df = excluded_df.rename(
            columns={
                "C1_NM": "상품군",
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
            use_container_width=True,
        )