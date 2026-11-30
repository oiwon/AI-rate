"""분석 결과를 제공하는 FastAPI 서버.

계산은 analysis.py가 하고, 이 파일은 요청을 받아 결과를 JSON으로 돌려주기만 한다.
오류가 나도 서버는 멈추지 않고 {"detail": "한국어 안내"} 모양으로 돌려준다.

실행 (프로젝트 맨 위 폴더에서):
    .venv\\Scripts\\python.exe -m uvicorn api:app --app-dir src
브라우저에서 http://127.0.0.1:8000/docs 를 열면 직접 호출해 볼 수 있다.
"""

import inspect
import logging

import pandas as pd
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import analysis

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="기준금리 변화에 대한 상품군별 소비 민감도 API")

# 기본값은 analysis.run_analysis()에 적힌 값을 그대로 읽어 온다 (예: {"index_type": "계절조정지수", "max_lag": 6, ...})
# 서버에 따로 적지 않으므로, analysis.py의 기본값을 바꾸면 서버도 자동으로 따라 바뀐다
RUN_DEFAULTS = {
    name: parameter.default
    for name, parameter in inspect.signature(analysis.run_analysis).parameters.items()
}


# ---------- 데이터 읽기 ----------

def read_data():
    """결합 데이터를 읽는다 (없으면 샘플, 둘 다 없으면 FileNotFoundError).

    서버를 켤 때가 아니라 요청이 올 때마다 읽는다. 그래야 파일이 없어도 서버는 켜져 있고,
    나중에 파일을 넣으면 서버를 다시 켜지 않아도 바로 쓸 수 있다.
    """
    return analysis.load_data()


# ---------- 표를 JSON으로 바꾸기 ----------

def plain(value):
    """빈 값(NaN 등)은 None으로, numpy 숫자는 파이썬 숫자로 바꾼다.

    JSON에는 NaN이 없어서 그대로 보내면 오류가 난다. None은 JSON의 null이 된다.
    """
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def to_records(table):
    """표를 [{열 이름: 값, ...}, ...] 목록으로 바꾼다."""
    return [{key: plain(value) for key, value in row.items()} for row in table.to_dict("records")]


def clean_meta(meta):
    """meta 딕셔너리 값을 JSON에 넣을 수 있게 바꾼다 (안내 문장 목록은 그대로 둔다)."""
    return {key: value if isinstance(value, list) else plain(value) for key, value in meta.items()}


# ---------- 오류를 한국어 안내로 바꾸기 ----------

# 형식 오류 안내에 쓸 입력값 이름
PARAM_LABELS = {
    "products": "상품군(products)",
    "start": "시작 연월(start)",
    "end": "종료 연월(end)",
    "index_type": "지수 종류(index_type)",
    "max_lag": "최대 시차(max_lag)",
    "exclude_covid": "코로나 제외(exclude_covid)",
}


def error_response(status_code, message):
    return JSONResponse(status_code=status_code, content={"detail": message})


@app.exception_handler(analysis.InputError)
def wrong_input(request: Request, error: analysis.InputError):
    """잘못된 입력 (analysis.py가 한국어 안내와 함께 낸 오류) → 400"""
    return error_response(400, str(error))


@app.exception_handler(analysis.DataError)
def bad_data_file(request: Request, error: analysis.DataError):
    """데이터 파일 문제 (analysis.py가 한국어 안내와 함께 낸 오류) → 503

    입력을 바꿔도 해결되지 않으므로 400이 아니라 '지금은 결과를 줄 수 없음'으로 돌려준다.
    그 밖의 ValueError(파이썬·pandas 내부 오류, 영어 메시지)는 아래 500 처리로 간다.
    """
    return error_response(503, str(error))


@app.exception_handler(FileNotFoundError)
def no_data_file(request: Request, error: FileNotFoundError):
    """데이터 파일 없음 → 503 (서버는 켜져 있지만 지금은 결과를 줄 수 없음)"""
    return error_response(503, str(error))


@app.exception_handler(RequestValidationError)
def wrong_format(request: Request, error: RequestValidationError):
    """형식이 틀린 입력 (예: max_lag=abc) → 422. FastAPI 기본 안내는 영어라 한국어로 바꾼다."""
    first = error.errors()[0]
    name = str(first["loc"][-1])
    label = PARAM_LABELS.get(name, name)
    if first["type"].startswith("int"):
        message = f"{label} 값은 정수로 입력하세요."
    elif first["type"].startswith("bool"):
        message = f"{label} 값은 true 또는 false로 입력하세요."
    else:
        message = f"{label} 값의 형식이 올바르지 않습니다."
    return error_response(422, message)


@app.exception_handler(Exception)
def unexpected_error(request: Request, error: Exception):
    """예상하지 못한 오류 → 500. 자세한 내용은 서버 터미널에만 남기고 화면에는 안내만 보낸다."""
    # 오류 처리 함수는 except 블록 밖에서 불리므로 exc_info에 오류를 직접 넘겨야 내용이 남는다
    logger.error("요청 처리 중 오류", exc_info=error)
    return error_response(500, "서버에서 처리 중 오류가 났습니다. 잠시 후 다시 시도하거나 서버 터미널의 기록을 확인하세요.")


# ---------- 주소(엔드포인트) ----------

@app.get("/health")
def health():
    """서버가 켜져 있는지 확인한다."""
    return {"status": "ok"}


@app.get("/options")
def options():
    """화면의 선택 상자에 쓸 값과 기본값, 데이터 정보(출처, 마지막 수집 일자)를 돌려준다."""
    data, info = read_data()

    # 고를 수 있는 기간 = 전년동월비를 구할 수 있는 달 (run_analysis와 같은 기준)
    with_yoy = analysis.add_yoy(data)
    months = with_yoy.loc[with_yoy["sales_yoy"].notna(), "year_month"]
    if months.empty:
        raise analysis.DataError("전년동월비를 계산할 수 있는 데이터가 없습니다. 데이터 파일을 확인하세요.")
    first_month, last_month = months.min(), months.max()

    products = data[["C1", "C1_NM", "group"]].drop_duplicates("C1").sort_values("C1")
    return {
        "products": to_records(products),
        # run_analysis는 start·end를 비워 두면 처음~마지막 달을 쓰므로 기본값도 같다
        "period": {
            "first": first_month,
            "last": last_month,
            "default_start": RUN_DEFAULTS["start"] or first_month,
            "default_end": RUN_DEFAULTS["end"] or last_month,
        },
        "index_types": {"choices": list(analysis.INDEX_CODES), "default": RUN_DEFAULTS["index_type"]},
        "max_lag": {"min": 0, "max": analysis.MAX_LAG_LIMIT, "default": RUN_DEFAULTS["max_lag"]},
        "exclude_covid": {"default": RUN_DEFAULTS["exclude_covid"]},
        "data": clean_meta(info),
    }


@app.get("/analysis")
def analysis_result(
    products: list[str] | None = Query(None, description="상품군 코드 (여러 개 가능, 빼면 전체)"),
    start: str | None = Query(None, description="시작 연월 YYYYMM (빼면 처음 달)"),
    end: str | None = Query(None, description="종료 연월 YYYYMM (빼면 마지막 달)"),
    index_type: str = Query(RUN_DEFAULTS["index_type"], description="계절조정지수 또는 불변지수"),
    max_lag: int = Query(RUN_DEFAULTS["max_lag"], description="최대 시차 0~12개월"),
    exclude_covid: bool = Query(RUN_DEFAULTS["exclude_covid"], description="코로나19 시기(2020~2021) 제외"),
):
    """조건에 맞는 분석 결과(시차별 상관, 민감도 순위, 인상기·인하기 평균, 요약 문장)를 돌려준다."""
    if products is not None:
        # products= 처럼 빈 값만 오면 '상품군 미선택'으로 본다
        codes = [code.strip() for code in products if code.strip()]
        # 같은 코드가 여러 번 오면 한 번만 남긴다 (dict.fromkeys는 처음 나온 순서를 지킨다)
        products = list(dict.fromkeys(codes))

    data, info = read_data()
    result = analysis.run_analysis(
        products=products, start=start, end=end, index_type=index_type,
        max_lag=max_lag, exclude_covid=exclude_covid, data=data, info=info,
    )
    return {
        "meta": clean_meta(result["meta"]),
        "summary": result["summary"],
        "ranking": to_records(result["ranking"]),
        "lag_corr": to_records(result["lag_corr"]),
        "hike_cut": to_records(result["hike_cut"]),
        "excluded": to_records(result["excluded"]),
    }
