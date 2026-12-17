# -*- coding: utf-8 -*-
"""메뉴얼 md → html 변환 (exe에 동봉용). 한국어·영어 두 벌을 만든다.

build.bat에서 자동 실행됩니다. 수동 실행:
  python make_manual.py
필요 패키지: pip install markdown
"""
import os
import sys
import unicodedata

import markdown

# (원본 md, 결과 html, 언어 코드, 제목) — 한국어·영어 두 벌
MANUALS = [
    ("사용자_메뉴얼.md", "사용자_메뉴얼.html", "ko", "Photo Culler 사용자 메뉴얼"),
    ("User_Manual.md", "User_Manual.html", "en", "Photo Culler User Manual"),
]

# 프로그램 다크 테마와 어울리는 간단한 스타일
TEMPLATE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  body {{ max-width: 860px; margin: 0 auto; padding: 24px 16px;
         font-family: 'Segoe UI', 'Malgun Gothic', sans-serif;
         line-height: 1.65; color: #24292f; background: #ffffff; }}
  h1, h2, h3 {{ line-height: 1.3; }}
  h1 {{ border-bottom: 2px solid #3b8eea; padding-bottom: 8px; }}
  h2 {{ border-bottom: 1px solid #d0d7de; padding-bottom: 5px; margin-top: 2em; }}
  table {{ border-collapse: collapse; margin: 12px 0; width: 100%; }}
  th, td {{ border: 1px solid #d0d7de; padding: 6px 12px; text-align: left; }}
  th {{ background: #f0f4f8; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  code {{ background: #f0f4f8; padding: 2px 5px; border-radius: 4px;
          font-size: 0.9em; }}
  pre {{ background: #f0f4f8; padding: 12px; border-radius: 8px;
         overflow-x: auto; }}
  pre code {{ background: none; padding: 0; }}
  blockquote {{ border-left: 4px solid #3b8eea; margin: 12px 0;
                padding: 4px 16px; background: #f4f8fc; color: #444; }}
  a {{ color: #2f7bd0; }}
  @media (prefers-color-scheme: dark) {{
    body {{ background: #181a1d; color: #e7e9ec; }}
    th, td {{ border-color: #383c41; }}
    th {{ background: #232629; }}
    tr:nth-child(even) td {{ background: #1f2225; }}
    code, pre {{ background: #232629; }}
    blockquote {{ background: #1f2429; color: #c7ccd3; }}
    h2 {{ border-color: #383c41; }}
    a {{ color: #5b9bd5; }}
  }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def slugify(text, sep="-"):
    """제목 → 주소. GitHub와 같은 규칙이라 목차 링크가 양쪽에서 모두 작동한다.

    (markdown 기본값은 한글을 지워서 목차 링크가 끊어진다)
    """
    keep = (c for c in text.strip().lower()
            if c in "-_ " or unicodedata.category(c)[0] in "LM"
            or unicodedata.category(c) == "Nd")
    return "".join(keep).replace(" ", "-")


def render(md, lang, title):
    """메뉴얼 md 본문 → 완성된 HTML 문서."""
    # 메뉴얼끼리의 .md 링크는 exe 안에서도 열리도록 .html 로 바꾼다
    for s, d, _, _ in MANUALS:
        md = md.replace(f"]({s})", f"]({d})")
    body = markdown.markdown(
        md, extensions=["tables", "fenced_code", "toc"],
        extension_configs={"toc": {"slugify": slugify}})
    return TEMPLATE.format(body=body, lang=lang, title=title)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    failed = False
    for src_name, dst_name, lang, title in MANUALS:
        src = os.path.join(here, src_name)
        dst = os.path.join(here, dst_name)
        if not os.path.exists(src):
            print(f"[오류] {src_name} 를 찾을 수 없습니다.")
            failed = True
            continue
        with open(src, encoding="utf-8") as f:
            md = f.read()
        with open(dst, "w", encoding="utf-8") as f:
            f.write(render(md, lang, title))
        print(f"생성 완료: {dst}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
