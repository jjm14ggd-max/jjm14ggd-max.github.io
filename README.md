# 미니데이터 — DB & AI Engineering Notes

`https://jjm14ggd-max.github.io` — Oracle·PostgreSQL·MySQL 튜닝, 장애 대응, 벡터 검색과
Text-to-SQL을 직접 재현하고 측정한 기록을 모으는 정적 블로그입니다.

Jekyll 없이 **순수 HTML/CSS + 파이썬 생성 스크립트**로 만들어 GitHub Pages가 `main` 브랜치
루트를 그대로 서빙합니다. 빌드 실패로 배포가 막히는 일이 없습니다.

## 글 발행 (한 줄)

```bash
cd /workspace/blog-repo   # 이 저장소
python3 build.py && git push
```

`build.py`가 하는 일:

1. `../downloads/블로그-연구노트/` 에 새 원고가 있으면 `posts/` 로 가져옵니다.
   - 파일명이 `YYYY-MM-DD_*.md` 인 것만 (안내문·메모 제외)
   - `-게시본.md` 를 우선 사용하고, 같은 이름의 `-연구노트.md` 는 건너뜁니다
   - 같은 날짜 폴더 `YYYY-MM-DD_카드/*.png` 가 있으면 `assets/<slug>/` 로 복사해
     글 상단 카드뉴스 갤러리로 붙입니다
   - 이미 가져온 원고는 front matter 의 `source:` 로 기억해 두 번 올리지 않습니다
2. `index.html`, `posts/<slug>/index.html`, `tags/<태그>/index.html`, `feed.xml`,
   `sitemap.xml`, `robots.txt`, `404.html` 을 다시 만듭니다.
3. 사라진 글·태그의 옛 페이지는 지웁니다.

## 직접 글을 쓸 때

`posts/` 에 마크다운 파일을 하나 추가하고 `python3 build.py && git push`.

```markdown
---
title: "글 제목"
date: 2026-12-12
series: "연구노트 03 · MySQL"
tags: [MySQL, InnoDB, 데드락]
summary: "목록 카드에 보이는 두 줄 요약."
cards: [assets/2026-12-12-innodb/01.png]   # 없으면 줄을 지웁니다
---

본문 (첫 `# 제목` 은 템플릿이 그리므로 넣지 않아도 됩니다)
```

지원 마크다운: 제목, 문단, 목록, 표(GFM), 코드펜스(```` ```sql ````, `python`, `bash` 등),
인용문, 이미지, 링크, 굵게/기울임, 구분선. 외부 패키지 없이 빌드됩니다
(`markdown` 패키지가 설치돼 있으면 그쪽을 사용).

## 파일 구조

```
build.py          사이트 생성기 (의존성 없음)
posts/*.md        원고 (front matter + 본문)
style.css         라이트/다크 테마, 모바일·데스크톱 레이아웃
app.js            테마 전환, 태그 필터, 코드 복사, 카드뉴스 라이트박스
assets/           카드뉴스 이미지, 파비콘
index.html        생성물 — 직접 수정하지 말 것
posts/  tags/     생성물
feed.xml  sitemap.xml  robots.txt   생성물
```

## 설정

사이트 이름·설명·주소는 `build.py` 상단의 `SITE_TITLE`, `SITE_DESC`, `SITE_URL` 에 있습니다.
