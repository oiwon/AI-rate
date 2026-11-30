"""여러 테스트 파일이 같이 쓰는 작은 데이터 만들기 함수.

pytest가 테스트를 실행하기 전에 이 파일을 자동으로 읽는다.
실제 데이터(data/processed)는 GitHub에 올라가지 않으므로, 작은 표를 직접 만들어 확인한다.
"""

import pandas as pd
import pytest

import analysis

NAMES = {"G11": "승용차", "G14": "가구", "G31": "음식료품"}


def month_list(first_year, count):
    """first_year 1월부터 count개월의 연월(YYYYMM) 목록"""
    return [f"{first_year + i // 12}{i % 12 + 1:02d}" for i in range(count)]


def make_data(months, base_rates, sales_by_product, index_ids=("T3",)):
    """load_data()가 돌려주는 것과 같은 모양의 작은 표를 만든다."""
    rows = []
    for code, values in sales_by_product.items():
        for item in index_ids:
            for month, rate, value in zip(months, base_rates, values):
                rows.append({
                    "year_month": month, "C1": code, "C1_NM": NAMES[code], "ITM_ID": item,
                    "retail_index": value, "base_rate": rate, "collected_at": "2026-11-25",
                    "group": analysis.GROUP_BY_PREFIX[code[:2]],
                })
    return pd.DataFrame(rows)


@pytest.fixture
def three_years():
    """2015~2017년 36개월, 상품군 2개, 지수 2개짜리 데이터"""
    months = month_list(2015, 36)
    rates = [1.5] * 12 + [1.5, 1.5, 1.75, 1.75, 2.0, 2.0, 2.0, 1.75, 1.5, 1.5, 1.25, 1.25] + [1.25] * 12
    sales = {
        "G14": [100 + i + (i % 5) for i in range(36)],
        "G31": [100 + (i % 7) * 0.5 for i in range(36)],
    }
    return make_data(months, rates, sales, index_ids=("T2", "T3"))
