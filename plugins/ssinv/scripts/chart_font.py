"""그림에 쓸 한글 글꼴을 고른다. 한글 글꼴이 없으면 글자가 깨진 그림 대신 멈춘다."""
import sys

import matplotlib.pyplot as plt
from matplotlib import font_manager

CANDIDATES = ["Apple SD Gothic Neo", "Malgun Gothic", "NanumGothic", "Noto Sans CJK KR",
              "Noto Sans KR"]


def use_korean_font():
    installed = {font.name for font in font_manager.fontManager.ttflist}
    name = next((name for name in CANDIDATES if name in installed), None)
    if name is None:
        sys.exit(f"한글 글꼴이 없음. 다음 중 하나를 설치하세요: {', '.join(CANDIDATES)}")
    plt.rcParams["font.family"] = name
    plt.rcParams["axes.unicode_minus"] = False
