"""api.py 서버가 결과와 한국어 안내를 제대로 돌려주는지 확인하는 테스트.

TestClient는 실제 서버를 켜지 않고 요청을 보내 볼 수 있는 도구다.
데이터는 conftest.py의 작은 표를 쓰므로 실제 데이터 파일이 없어도 돌아간다.
실행: .venv\\Scripts\\python.exe -m pytest
"""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import analysis
import api
from conftest import make_data, month_list

INFO = {"source": "샘플 데이터", "path": "테스트", "collected_at": "2026-11-25", "rows": 0, "dropped": 0}


def has_hangul(text):
    return any("가" <= letter <= "힣" for letter in text)


def client_with(monkeypatch, reader):
    """read_data를 reader로 바꾼 TestClient를 만든다.

    raise_server_exceptions=False: 500 오류도 실제 서버처럼 응답으로 받아 확인한다.
    """
    monkeypatch.setattr(api, "read_data", reader)
    return TestClient(api.app, raise_server_exceptions=False)


@pytest.fixture
def client(monkeypatch, three_years):
    return client_with(monkeypatch, lambda: (three_years.copy(), dict(INFO)))


# ---------- 정상 응답 ----------

def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_options(client):
    body = client.get("/options").json()
    assert [p["C1"] for p in body["products"]] == ["G14", "G31"]
    assert body["products"][0] == {"C1": "G14", "C1_NM": "가구", "group": "내구재"}
    assert body["data"]["collected_at"] == "2026-11-25"


def test_options_defaults_match_requirements(client):
    """요건정의서 기본값: 기간 처음~끝 달, 계절조정지수, 최대 시차 6개월, 코로나 제외 안 함"""
    body = client.get("/options").json()
    assert body["period"] == {
        "first": "201601", "last": "201712", "default_start": "201601", "default_end": "201712",
    }
    assert body["index_types"] == {"choices": ["계절조정지수", "불변지수"], "default": "계절조정지수"}
    assert body["max_lag"] == {"min": 0, "max": 12, "default": 6}
    assert body["exclude_covid"] == {"default": False}


def test_options_defaults_are_read_from_analysis():
    """서버의 기본값은 따로 적은 값이 아니라 analysis.run_analysis()에 적힌 기본값이다."""
    assert api.RUN_DEFAULTS["index_type"] == "계절조정지수"
    assert api.RUN_DEFAULTS["max_lag"] == 6
    assert api.RUN_DEFAULTS["exclude_covid"] is False
    assert api.RUN_DEFAULTS["start"] is None and api.RUN_DEFAULTS["end"] is None


def test_options_defaults_same_as_analysis_without_params(client):
    """화면이 /options 기본값으로 고른 조건 = 아무것도 안 보낸 /analysis 조건"""
    options = client.get("/options").json()
    meta = client.get("/analysis").json()["meta"]
    assert meta["start"] == options["period"]["default_start"]
    assert meta["end"] == options["period"]["default_end"]
    assert meta["index_type"] == options["index_types"]["default"]
    assert meta["max_lag"] == options["max_lag"]["default"]
    assert meta["exclude_covid"] == options["exclude_covid"]["default"]
    assert meta["products"] == len(options["products"])


def test_analysis_default_has_all_outputs(client):
    response = client.get("/analysis")
    assert response.status_code == 200
    body = response.json()

    assert set(body) == {"meta", "summary", "ranking", "lag_corr", "hike_cut", "excluded"}
    assert body["meta"]["start"] == "201601"
    assert body["meta"]["end"] == "201712"
    assert body["meta"]["index_type"] == "계절조정지수"
    assert body["meta"]["max_lag"] == 6
    assert body["meta"]["collected_at"] == "2026-11-25"
    assert len(body["ranking"]) == 4              # 상품군 2개 × 수준·변화폭
    assert len(body["lag_corr"]) == 2 * 2 * 7     # 상품군 2개 × 수준·변화폭 × 시차 0~6
    assert set(body["summary"]) == {"수준", "변화폭"}


def test_analysis_same_as_run_analysis(client, three_years):
    """서버를 거쳐도 숫자가 바뀌지 않는다."""
    body = client.get("/analysis", params={"max_lag": 3}).json()
    direct = analysis.run_analysis(data=three_years, max_lag=3)
    assert [row["corr"] for row in body["ranking"]] == pytest.approx(direct["ranking"]["corr"].tolist())
    assert body["summary"] == direct["summary"]


def test_analysis_with_chosen_products(client):
    body = client.get("/analysis", params={"products": ["G14"], "exclude_covid": "true"}).json()
    assert {row["C1"] for row in body["ranking"]} == {"G14"}
    assert body["meta"]["products"] == 1
    assert body["meta"]["exclude_covid"] is True


@pytest.mark.parametrize("products, expected", [
    (["G14", "G14"], ["G14"]),
    (["G14", " G14 ", "G14"], ["G14"]),            # 앞뒤 빈칸만 다른 것도 같은 코드
    (["G31", "G14", "G31"], ["G14", "G31"]),
])
def test_duplicate_products_are_counted_once(client, products, expected):
    body = client.get("/analysis", params={"products": products}).json()
    assert body["meta"]["products"] == len(expected)
    assert sorted({row["C1"] for row in body["ranking"]}) == expected
    assert len(body["ranking"]) == len(expected) * 2       # 상품군마다 수준·변화폭 1행씩, 중복 행 없음
    assert len(body["hike_cut"]) == len(expected)


def test_empty_values_become_null(client):
    """2017년은 금리 인상 달이 없고 금리 수준이 고정 → 빈 값이 null로 나와야 응답이 깨지지 않는다."""
    response = client.get("/analysis", params={"start": "201701", "end": "201712"})
    assert response.status_code == 200
    body = response.json()

    assert all(row["hike_avg"] is None for row in body["hike_cut"])
    level = [row for row in body["lag_corr"] if row["rate_type"] == "수준"]
    assert all(row["corr"] is None for row in level)
    assert all(row["reason"] == "기간 중 금리 변동 없음" for row in level)


def test_no_result_returns_message_not_error(monkeypatch, three_years):
    """코로나 기간만 고르고 코로나 제외를 켜면 결과가 0건 → 200과 안내 문장"""
    months = dict(zip(month_list(2015, 36), month_list(2019, 36)))
    data = three_years.assign(year_month=three_years["year_month"].map(months))
    client = client_with(monkeypatch, lambda: (data, dict(INFO)))

    response = client.get("/analysis", params={"start": "202003", "end": "202110", "exclude_covid": "true"})
    assert response.status_code == 200
    body = response.json()
    assert body["ranking"] == []
    assert "결과가 없습니다" in body["summary"]["변화폭"]
    assert "쓸 수 있는 달이 없습니다" in body["meta"]["warnings"][0]


# ---------- 잘못된 입력 ----------

@pytest.mark.parametrize("params, expected", [
    ({"products": ""}, "상품군을 하나 이상"),
    ({"products": ["G14", "G99"]}, "없는 상품군 코드"),
    ({"start": "201712", "end": "201601"}, "시작 연월이 종료 연월보다 늦습니다"),
    ({"start": "2016-01"}, "YYYYMM 형식"),
    ({"end": "201613"}, "YYYYMM 형식"),
    ({"start": "201501"}, "분석 기간은 201601~201712"),
    ({"max_lag": 13}, "0~12개월"),
    ({"max_lag": -1}, "0~12개월"),
    ({"index_type": "경상지수"}, "계절조정지수 또는 불변지수"),
])
def test_wrong_input_returns_400_with_korean_message(client, params, expected):
    response = client.get("/analysis", params=params)
    assert response.status_code == 400
    assert expected in response.json()["detail"]


@pytest.mark.parametrize("params, expected", [
    ({"max_lag": "abc"}, "최대 시차(max_lag) 값은 정수로"),
    ({"max_lag": "1.5"}, "최대 시차(max_lag) 값은 정수로"),
    ({"exclude_covid": "maybe"}, "코로나 제외(exclude_covid) 값은 true 또는 false로"),
])
def test_wrong_format_returns_422_with_korean_message(client, params, expected):
    response = client.get("/analysis", params=params)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, str)      # FastAPI 기본(영어 목록) 대신 한국어 문장 하나
    assert expected in detail


# ---------- 데이터 파일 없음, 예상 못 한 오류 ----------

def test_missing_data_file_returns_503_and_server_keeps_running(monkeypatch, tmp_path):
    def no_file():
        return analysis.load_data(merged_path=tmp_path / "a.csv", sample_path=tmp_path / "b.csv")

    client = client_with(monkeypatch, no_file)
    for path in ("/analysis", "/options"):
        response = client.get(path)
        assert response.status_code == 503
        assert "데이터 파일이 없습니다" in response.json()["detail"]

    # 오류 뒤에도 서버는 계속 응답한다
    assert client.get("/health").status_code == 200


# ---------- 데이터 파일 문제: 입력 오류(400)와 구분한다 ----------

def two_years(**changes):
    """2015~2016년 24개월, 상품군 1개짜리 데이터 (changes로 일부 열을 바꿀 수 있다)"""
    months = month_list(2015, 24)
    data = make_data(months, [1.5] * 24, {"G14": list(range(100, 124))})
    return data.assign(**changes)


@pytest.mark.parametrize("path", ["/analysis", "/options"])
def test_no_yoy_data_returns_503(monkeypatch, path):
    """12개월뿐이라 전년동월비를 구할 달이 없다 → 입력을 바꿔도 해결되지 않으므로 503"""
    data = two_years().head(12)
    client = client_with(monkeypatch, lambda: (data, dict(INFO)))
    response = client.get(path)
    assert response.status_code == 503
    assert "전년동월비를 계산할 수 있는 데이터가 없습니다" in response.json()["detail"]


def test_two_rates_in_one_month_returns_503(monkeypatch):
    data = two_years()
    data.loc[0, "base_rate"] = 9.9          # 201501 G14의 한 행만 금리가 다름
    data = pd.concat([two_years(), data.head(1)], ignore_index=True)
    client = client_with(monkeypatch, lambda: (data, dict(INFO)))

    response = client.get("/analysis")
    assert response.status_code == 503
    assert "같은 연월에 기준금리가 2개 이상" in response.json()["detail"]


def test_broken_year_month_returns_500_without_english_message(monkeypatch):
    """연월이 '2015-01'처럼 깨지면 pandas 내부 오류(ValueError, 영어)가 난다 → 400이 아니라 500"""
    data = two_years()
    data = data.assign(year_month=data["year_month"].str[:4] + "-" + data["year_month"].str[4:])
    client = client_with(monkeypatch, lambda: (data, dict(INFO)))

    response = client.get("/analysis")
    assert response.status_code == 500
    detail = response.json()["detail"]
    assert has_hangul(detail)
    assert "invalid literal" not in detail


def test_broken_csv_encoding_returns_500_without_english_message(monkeypatch, tmp_path):
    """CSV가 utf-8이 아니면 UnicodeDecodeError(ValueError의 한 종류)가 난다 → 400이 아니라 500"""
    merged = tmp_path / "merged.csv"
    merged.write_bytes(two_years().to_csv(index=False).encode("cp949"))
    client = client_with(
        monkeypatch, lambda: analysis.load_data(merged_path=merged, sample_path=tmp_path / "b.csv")
    )

    response = client.get("/analysis")
    assert response.status_code == 500
    detail = response.json()["detail"]
    assert has_hangul(detail)
    assert "codec" not in detail


def test_unexpected_error_returns_500_with_korean_message(monkeypatch):
    def broken():
        raise RuntimeError("internal detail")

    client = client_with(monkeypatch, broken)
    response = client.get("/analysis")
    assert response.status_code == 500
    detail = response.json()["detail"]
    assert has_hangul(detail)
    assert "internal detail" not in detail      # 내부 오류 내용은 화면에 보내지 않는다
    assert client.get("/health").status_code == 200
