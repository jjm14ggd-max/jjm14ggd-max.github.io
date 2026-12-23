# -*- coding: utf-8 -*-
"""/shop/ — 미니데이터 통합 샵·유입 허브.

build.py 가 page()/url_path() 를 넘겨 준다(순환 import 회피).
상품 링크는 2026-12-15 실등록·검증분만 넣는다. 새 상품이 공개되면 여기 한 곳만 고친다.
"""
from __future__ import annotations

import html

# ---------------------------------------------------------------- 판매처
LINE_AUTHOR = "https://store.line.me/stickershop/author/6897645"
KO_FI = "https://ko-fi.com/minidata/shop"
PAYHIP = "https://payhip.com/minidata"
# 2026-12-22 뮤즈-피클 수익화 회의: 올인원 번들($9.90 · 첫 10건 한정) + 무료 샘플 8컷($0)
BUNDLE_URL = "https://payhip.com/b/jXiGP"
FREE_SAMPLE_URL = "https://payhip.com/b/zmFWw"
# 2026-12-22 저녁 회의 1순위: MINIDATA FINANCE 3부작 올인원 번들 ($14.90 · 19,900원)
FINANCE_BUNDLE_PAYHIP = "https://payhip.com/b/ThKfP"
FINANCE_BUNDLE_KOFI = "https://ko-fi.com/s/811add56c9"
FINANCE_BUNDLE_STORE = "https://smartstore.naver.com/minidata_life/products/13969551155"
# 2026-12-22 EDITORIAL 3부작 올인원 번들 ($14.90 · 19,900원)
EDITORIAL_BUNDLE_PAYHIP = "https://payhip.com/b/9R5Ak"
EDITORIAL_BUNDLE_KOFI = "https://ko-fi.com/s/ce6097ba82"
EDITORIAL_BUNDLE_STORE = "https://smartstore.naver.com/minidata_life/products/13969558613"
# 2026-12-22 MINIDATA LIFE Vol.01 — 2027 새해 인사 SNS 카드 템플릿 30종
NEWYEAR_TEMPLATE_PAYHIP = "https://payhip.com/b/QOi0b"
NEWYEAR_TEMPLATE_KOFI = "https://ko-fi.com/s/ede93e7671"
NEWYEAR_TEMPLATE_STORE = "https://smartstore.naver.com/minidata_life/products/13969690025"
NEWYEAR_TEMPLATE_FREE = "https://payhip.com/b/fo9Uk"
SMARTSTORE = "https://smartstore.naver.com/minidata_life"
# 2026-12-22 2030 에디토리얼 리뉴얼 — Pretendard 가변 폰트(서브셋) CDN
PRETENDARD_LINK = (
    '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/'
    'dist/web/variable/pretendardvariable-dynamic-subset.min.css">'
)
GUMROAD = "https://minidata.gumroad.com"
MARPPLE = "https://marpple.shop/kr/minidata"
REDBUBBLE = "https://www.redbubble.com/people/minidata/shop"

# 크몽 — 2026-12-17 승인·판매중 4종 (공개 판매 페이지, 2026-12-18 200 확인)
KMONG_AUTHOR = "https://kmong.com/@minidata"
KMONG_911 = "https://kmong.com/gig/907215"
KMONG_CAREER = "https://kmong.com/gig/907635"
KMONG_SQL = "https://kmong.com/gig/907649"
KMONG_REVIEW = "https://kmong.com/gig/908773"

INSTA = "https://www.instagram.com/minidata_life/"
YOUTUBE = "https://www.youtube.com/@eirynic"
GITHUB = "https://github.com/jjm14ggd-max"
PICKLE = "https://pickle.com/i/8558R5LFKW5W"
MUSE = "https://muse.ai/join"
MUSE_CODE = "GFS97W"

# ---------------------------------------------------------------- 상품 카드
# buy: (판매처 라벨, URL)
STICKER_PACKS = [
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "아기 북극곰 '솜이' 굿노트 스티커 24종 + A4 시트 ($3.99)",
        "desc": "솜이처럼 포근한 크림화이트 아기 북극곰 솜이 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 대사 6컷(안녕!·고마워!·좋아♥·화이팅!·잘자~·포근해~). Payhip은 740px 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/1e26280d81"),
            ("Payhip", "https://payhip.com/b/Lvz81"),
            ("Gumroad", "https://minidata.gumroad.com/l/somi-baby-polar-bear-goodnotes-stickers"),
        ],
        "note": "망그러진 곰 화풍 신작. 크림화이트 몸통 + 살짝 굵은 코코아 펜선, 하늘색 니트 목도리·버터옐로우 별·담요·핑크 하트. 시장조사(인기 랭킹 벤치마킹)로 실사용 빈도 순 24컷 구성. LINE 이모티콘은 심사 중입니다.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "2027 아기자기 몽글 캘린더 + 연초 목표 세트 21p + 스티커 24종 ($5.99)",
        "desc": "2027년 1~12월 아기자기 몽글 월간 캘린더(A4 가로) + 새해 목표·버킷리스트 20·만다라트 9x9·비전보드·공휴일 시트(A4 세로) 21페이지 하이퍼링크 PDF. 2027년 실제 요일·날짜와 공휴일 24일(대체공휴일 7일)·음력 반영. 달마다 다른 파스텔 테마와 캐릭터 배너, 이달의 목표·메모·기념일. 보너스 목표·일정 스티커 24종 투명 PNG + A4 시트(300dpi).",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/9b03f5e508"),
            ("Payhip", "https://payhip.com/b/BESo0"),
            ("Gumroad", "https://minidata.gumroad.com/l/2027-monggeul-calendar-year-goals-set"),
        ],
        "note": "2027 월력요항(우주항공청, 2026-06-29) 기준 공휴일 24일. 월간 캘린더는 A4 가로, 목표 시트는 A4 세로로 그대로 인쇄해도 되고 굿노트 내부 링크 85개로 달 이동이 됩니다. 스티커: 목표 달성·화이팅!·여행·저축·운동·생일·월급날·응원 등 24종.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "2026 몽글 굿노트 플래너 38페이지 + 스티커 20종 (2026년판 · $6.99)",
        "desc": "2026년 1~12월용 하이퍼링크 굿노트 플래너(2026년판). 1024×1366pt 38페이지에 월간 12개월·주간 12주·연간/월간 습관 트래커·무드·가계부·독서·공부·버킷리스트·메모, 2026 공휴일 22일 표시. 내부 링크 132개로 목차에서 달 이름을 누르면 그 달로 이동합니다. 보너스로 몽글 스티커 20종 투명 PNG + A4 시트(300dpi). Payhip은 740px 경량본.",
        "price": "$6.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/942fd9b7f2"),
            ("Payhip", "https://payhip.com/b/lsi2U"),
            ("Gumroad", "https://minidata.gumroad.com/l/2026-monggeul-goodnotes-planner"),
        ],
        "note": "표지부터 12월까지 전 페이지 하이퍼링크. 주간 페이지는 달마다 1주씩 들어 있고 복제해서 주 수만큼 늘려 씁니다. 파스텔 크림 톤에 몽룡이·두부·보리·달콩이 스티커를 얹었습니다.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "아기 물범 '두부' 굿노트 스티커 24종 + A4 시트 ($3.99)",
        "desc": "두부처럼 하얗고 몽글몽글한 아기 물범 두부 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 대사 6컷. Payhip은 740px 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/d6ed1a9b64"),
            ("Payhip", "https://payhip.com/b/hqzYT"),
            ("Gumroad", "https://minidata.gumroad.com/l/dubu-baby-seal-goodnotes-stickers"),
        ],
        "note": "망그러진 곰 화풍 신작. 하얀 두부빛 아이보리 몸통에 얇고 삐뚤빼뚤한 갈색 펜선, 수염·콩눈·발그레 볼. 안녕! · 힝.. · 화이팅! · 잘자 · 냠냠 · 퇴근! 6컷 대사와 무대사 리액션 18컷. LINE 이모티콘은 심사 중입니다.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "아기 강아지 '보리' 굿노트 스티커 24종 + A4 시트 ($3.99)",
        "desc": "몽글몽글 허니베이지 아기 강아지 보리 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 대사 6컷. Payhip은 740px 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/56c53f31db"),
            ("Payhip", "https://payhip.com/b/Ysri6"),
            ("Gumroad", "https://minidata.gumroad.com/l/bori-baby-puppy-goodnotes-stickers"),
        ],
        "note": "망그러진 곰 화풍 신작. 코코아빛 축 늘어진 귀에 크림 배·주둥이 패치, 콩눈·발그레 볼. 안녕! · 힝.. · 잘자 · 냠냠 · 고마워 · 퇴근! 6컷 대사와 무대사 리액션 18컷. LINE 이모티콘은 심사 중입니다.",
    },
    {
        "tag": "Ko-fi · Payhip",
        "title": "새해 양 몽글 PNG 20종 + A4 시트 2종 ($3.99)",
        "desc": "새해 인사·세배·복주머니·떡국·해돋이·목도리·폭죽·하트·빼꼼·구름 낮잠·한복·엽전·꼬옥 안기·새해 카드·윙크·스파클러·귤·리본·꿈나라·만세 점프 양 20종. 1500px 투명 PNG(150dpi) + 점선 재단선이 들어간 A4 스티커 시트 2종(300dpi).",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/04bafe494a"),
            ("Payhip", "https://payhip.com/b/Y5Tbt"),
            ("Gumroad", "https://minidata.gumroad.com/l/new-year-monggeul-sheep-sticker-png-pack"),
        ],
        "note": "망그러진 곰 화풍 새해 양 캐릭터 20종. 파스텔 크레용 손그림에 크림색 다이컷 여백. Ko-fi는 1500px 원본(10 ZIP), Payhip은 740px 경량본(2 ZIP). 인쇄용 A4 시트 포함.",
    },
    {
        "tag": "Ko-fi · Payhip",
        "title": "아기 수달 '달콩이' 굿노트 스티커 24종 + A4 시트 ($3.99)",
        "desc": "몽글몽글한 연샌드빛 아기 수달 달콩이 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 대사 7컷. Payhip은 740px 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/ac6477e0eb"),
            ("Payhip", "https://payhip.com/b/GEtN0"),
            ("Gumroad", "https://minidata.gumroad.com/l/dalkong-baby-otter-goodnotes-stickers"),
        ],
        "note": "망그러진 곰 화풍 신작. 크림 배에 콩눈·발그레 볼, 조개·물방울 소품. 안녕! · 힝.. · 화이팅! · 잘자 · 냠냠 · 고마워 · 퇴근! 7컷 대사와 무대사 리액션 17컷. LINE 이모티콘은 심사 중입니다.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "몽글 다꾸 데코 PNG 20종 + A4 시트 2종 ($3.99)",
        "desc": "하트·별·리본·커피·포스트잇·마스킹테이프·새싹 화분·케이크·구름·무지개·체크·말풍선·달력·편지·도넛·딸기·연필·음표·폴라로이드·우유팩 20종. 1500px 투명 PNG(150dpi) + 점선 재단선이 들어간 A4 스티커 시트 2종(300dpi).",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/fad58571a7"),
            ("Payhip", "https://payhip.com/b/ubRnY"),
            ("Gumroad", "https://minidata.gumroad.com/l/monggeul-journal-deco-sticker-png-pack"),
        ],
        "note": "망그러진 곰 화풍 신작. 파스텔 크레용 손그림에 크림색 다이컷 여백 — 어떤 배경 위에도 흰 박스 없이 붙습니다. 5개 ZIP 분할 + 인쇄용 A4 시트.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "아기 펭귄 '포포' 굿노트 스티커 24종 + A4 시트 ($3.99)",
        "desc": "더스티 블루빛 아기 펭귄 포포 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 대사 6컷. Payhip은 740px 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/725d80d955"),
            ("Payhip", "https://payhip.com/b/unDTh"),
            ("Gumroad", "https://minidata.gumroad.com/l/popo-baby-penguin-goodnotes-stickers"),
        ],
        "note": "망그러진 곰 화풍 신작. 안녕! · 힝.. · 잘자 · 냠냠 · 고마워 · 퇴근! 6컷 대사와 무대사 리액션 18컷. LINE 이모티콘은 심사 중입니다.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "아기 판다 '또또' 굿노트 스티커 24종 + A4 시트 ($3.99)",
        "desc": "찹쌀떡처럼 몽글몽글한 아이보리 크림빛 아기 판다 또또 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 대사 8컷.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/1513ed3591"),
            ("Payhip", "https://payhip.com/b/zC5fn"),
            ("Gumroad", "https://minidata.gumroad.com/l/ttotto-squishy-baby-panda-goodnotes-stickers"),
        ],
        "note": "망그러진 곰 화풍 신작. 차콜 귀·눈패치·팔다리와 발그레 볼터치. 안녕! · 힝.. · 화이팅 · 잘자 · 냠냠 · 미안 · 퇴근! · 고마워 8컷 대사와 무대사 리액션 16컷.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "아기 토끼 '뭉실이' 굿노트 스티커 24종 + A4 시트 ($3.99)",
        "desc": "찹쌀떡처럼 동글동글한 크림빛 아기 토끼 뭉실이 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 대사 8컷.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/7ed7add5b0"),
            ("Payhip", "https://payhip.com/b/FyY5W"),
            ("Gumroad", "https://minidata.gumroad.com/l/moongsil-baby-bunny-goodnotes-stickers"),
        ],
        "note": "망그러진 곰 화풍 신작. 안녕! · 좋아해 · 힝.. · 화이팅! · 잘자 · 냠냠 · 고마워 · 퇴근! 8컷 대사와 무대사 리액션 16컷.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "말랑이 굿노트 스티커 24종 + A4 시트 ($3.99)",
        "desc": "버터크림빛 아기 고양이 말랑이 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 짧은 대사 6컷.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/7b3bb67d4c"),
            ("Payhip", "https://payhip.com/b/M3rBe"),
            ("Gumroad", "https://minidata.gumroad.com/l/mallangi-baby-cat-goodnotes-stickers"),
        ],
        "note": "망그러진 곰 화풍의 몽글몽글 신작. GoodNotes·Notability에 바로 붙이는 리액션 스티커입니다.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "아기 돼지 '단추' 굿노트 스티커 24종 ($3.99)",
        "desc": "통통한 아기 돼지 단추 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 매일 쓰는 표정 24컷.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/feb8d94622"),
            ("Payhip", "https://payhip.com/b/1Ioew"),
            ("Gumroad", "https://minidata.gumroad.com/l/danchu-baby-pig-goodnotes-stickers"),
        ],
        "note": "둥근 콩눈·볼터치·작은 버튼 코. 포근한 파스텔 핑크 손그림 세트입니다.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "아기 공룡 '몽룡이' 굿노트 스티커 24종 ($3.99)",
        "desc": "말랑말랑 민트빛 아기 공룡 몽룡이 손그림 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 시트 2종, 대사 6컷.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/c52540281e"),
            ("Payhip", "https://payhip.com/b/OWVZn"),
            ("Gumroad", "https://minidata.gumroad.com/l/mongryongi-baby-dino-goodnotes-stickers"),
        ],
        "note": "안녕! · 힝.. · 잘자 · 냠냠 · 고마워 · 퇴근! 6컷 대사와 무대사 리액션 18컷.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "Y2K 홀로그램 스티커 PNG 20종 ($3.99)",
        "desc": "크롬 별·홀로그램 나비·플립폰·디스코볼·무표정 달걀 캐릭터까지 Y2K 감성 투명 PNG 20장(짧은 축 1000px·150dpi).",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/f2ab317ca0"),
            ("Payhip", "https://payhip.com/b/pKjCl"),
            ("Gumroad", "https://minidata.gumroad.com/l/y2k-holographic-sticker-png-pack"),
        ],
        "note": "다꾸·굿노트·인스타 스토리·썸네일에 그대로 쓰는 홀로그램 클립아트 20종(3개 ZIP 분할).",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "테크·생산성 아이콘 PNG 20종 ($4.99)",
        "desc": "서버·클라우드·DB·API·보안·대시보드·로켓·팀워크까지 1500px 투명 PNG 20장. 발표자료·노션·피치덱에 바로.",
        "price": "$4.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/07e48ed84b"),
            ("Payhip", "https://payhip.com/b/ybAiP"),
            ("Gumroad", "https://minidata.gumroad.com/l/tech-productivity-icon-pack-png"),
        ],
        "note": "인디고·틸 두 색으로 통일해 슬라이드에 섞어 써도 톤이 맞습니다.",
    },
    {
        "tag": "LINE 스토어",
        "title": "캐릭터 이모티콘 44세트 공개 중",
        "desc": "복돌이·말랑판다 포포·찹쌀이·도트냥·시루까지 전부 24컷 세트. 지금 LINE 스토어에 44세트가 공개돼 있고(등록은 48세트, 신작은 순차 반영), 2,500원부터 전 지역에서 씁니다. 2026-12-18에 새로 공개된 아기 수달 '달콩이'·아기 펭귄 '포포'·아기 판다 '또또'·아기 고양이 '말랑이'에 이어, 신작 아기 강아지 '보리'·아기 물범 '두부'·아기 북극곰 '솜이'는 심사 중입니다.",
        "price": "2,500원~",
        "buy": [("LINE에서 보기", LINE_AUTHOR)],
        "note": "카톡·라인 대화에 바로 쓰는 스티커. 심사가 끝난 신작은 같은 작가 페이지에 자동으로 올라갑니다.",
    },
    {
        "tag": "마플샵",
        "title": "캐릭터 실물 굿즈 6종",
        "desc": "복돌이 하트 리무버블 스티커 3,950원 · 찹쌀이 하트 씰 스티커 (5매) 3,900원 · 도트냥 하트 자유형 스마트톡 12,000원 · 도트냥 케이크 아크릴 마그넷 집게 5,100원 · 복돌이 응원 리무버블 스티커 3,950원 · 도토리 하트 아크릴 코롯토 11,500원.",
        "price": "3,900원~",
        "buy": [("마플샵에서 보기", MARPPLE)],
        "note": "실물 배송 상품이라 판매 승인(2~5영업일) 뒤 주문이 열립니다. 지금은 상품 페이지에서 도안을 먼저 보실 수 있습니다.",
    },
    {
        "tag": "Ko-fi · Payhip",
        "title": "굿노트 다꾸 스티커 21종 ($3.99)",
        "desc": "손그림 캐릭터 24컷 + A4 시트를 ZIP으로. 굿노트·노션·다꾸에 바로 붙이는 디지털 스티커.",
        "price": "$3.99",
        "buy": [("Ko-fi 샵", KO_FI), ("Payhip", PAYHIP)],
        "note": "원하는 만큼 더 내기(페이 왓 유 원트)가 켜져 있고, 결제 즉시 다운로드됩니다.",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "파스텔 동물·데코 PNG 20종 ($3.99)",
        "desc": "1500px 투명 PNG 20장. 다꾸·썸네일·굿즈 시안에 그대로 쓰는 파스텔 클립아트.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/46b22abb62"),
            ("Payhip", "https://payhip.com/b/HFusT"),
            ("Gumroad", "https://minidata.gumroad.com/l/cute-pastel-animal-deco-sticker-pack"),
        ],
        "note": "",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "움직이는 GIF 스티커 10종 ($4.99)",
        "desc": "카톡·디스코드·슬랙에 올리는 움직이는 캐릭터 GIF 10종. 배경 투명.",
        "price": "$4.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/29ab48f350"),
            ("Payhip", "https://payhip.com/b/IkwZ4"),
            ("Gumroad", "https://minidata.gumroad.com/l/animated-cute-gif-sticker-pack"),
        ],
        "note": "",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "파스텔 배경 20종 ($3.99)",
        "desc": "블로그·인스타 카드뉴스·발표자료 배경으로 쓰는 파스텔 JPG 20장.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/a144003916"),
            ("Payhip", "https://payhip.com/b/V0ivY"),
            ("Gumroad", "https://minidata.gumroad.com/l/pastel-aesthetic-backgrounds"),
        ],
        "note": "",
    },
    {
        "tag": "Gumroad",
        "title": "빈티지 오일파스텔 PNG 팩 ($4.99)",
        "desc": "오일파스텔 질감의 요소 PNG. 해외 구매자를 위한 영문 상세.",
        "price": "$4.99",
        "buy": [("Gumroad", "https://minidata.gumroad.com/l/vintage-oil-pastel-png-pack")],
        "note": "",
    },
]

KMONG_KITS = [
    {
        "tag": "크몽 · 판매중 · PDF 4권 85쪽",
        "title": "새벽 DB 장애 감으로 찍지 마세요 (85쪽)",
        "desc": "새벽 3시에 문자가 왔을 때 '어디를 먼저 볼지'의 순서를 담은 4권. Vol.1 실무 SQL 튜닝·장애 대응(22쪽), Vol.2 Oracle AWR·옵티마이저(22쪽), Vol.3 MySQL·PostgreSQL MVCC·락·Vacuum(23쪽), Vol.4 벡터·RAG·Text-to-SQL(18쪽). 권마다 진단 SQL 치트시트와 체크리스트 부록.",
        "price": "19,000원~ (3단)",
        "buy": [("크몽에서 구매", KMONG_911)],
        "note": "STANDARD 19,000원 Vol.1 단권 · DELUXE 39,000원 Vol.1~3 · PREMIUM 49,000원 Vol.1~4 풀세트.",
    },
    {
        "tag": "크몽 · 판매중 · SQL 170",
        "title": "현직 DBA가 쓰는 DB 장애 진단 SQL 170",
        "desc": "PostgreSQL 13~16에서 99개, MySQL 8.0에서 71개 SELECT. 락·세션 진단, 미사용·중복 인덱스, bloat·청크 삭제, 실행계획·통계, 긴급장애 런북 5개 주제를 두 DBMS 문법으로. 섹션마다 [무엇] [읽는 법] [조치] 세 블록과 양호/주의/위험 임계값 표.",
        "price": "14,000원~ (3단)",
        "buy": [("크몽에서 구매", KMONG_SQL)],
        "note": "STANDARD 14,000원 진단 SQL 팩 v2.0 · DELUXE 24,000원 팩+실습 세트(더미 DB 생성 스크립트·실습 SQL 1,785줄) · PREMIUM 39,000원 팩+전자책 85쪽.",
    },
    {
        "tag": "크몽 · 판매중 · 이직",
        "title": "현직 DBA가 쓴 DB 직무 이직 바이블",
        "desc": "DBA 직무로 옮기거나 처음 뽑히는 사람을 위해 A4 127쪽으로 정리한 이직 자료. 직무기술서에 실제로 쓰이는 표현, 면접에서 나오는 DB 질문 유형, 연봉 협상에서 근거로 쓸 수 있는 실무 지표를 부록 2종과 함께 담았습니다.",
        "price": "29,000원~ (3단)",
        "buy": [("크몽에서 구매", KMONG_CAREER)],
        "note": "STANDARD 29,000원 · DELUXE 39,000원 · PREMIUM 59,000원 구성은 상품 페이지 참조.",
    },
    {
        "tag": "크몽 · 판매중 · 부업",
        "title": "SNS 없이 체험단 구매평 부수입 하루 30분 시스템",
        "desc": "블로그·인스타 없이 구매평형(선결제 후 캐시백) 캠페인만으로 돌리는 루틴. 본문 41쪽에 7일 세팅, 하루 30분 3블록 신청 루틴, 선정 후 72시간 처리, 월 결산 지표, 세금·건강보험·겸업 주의까지. 부록 A~D 체크리스트·문구 템플릿·프롬프트 12종.",
        "price": "19,000원~ (3단)",
        "buy": [("크몽에서 구매", KMONG_REVIEW)],
        "note": "STANDARD 19,000원 PDF 41쪽 · DELUXE 29,000원 PDF+엑셀 트래커 5시트 · PREMIUM 49,000원 +AI 프롬프트 12종. 수익·선정을 보장하지 않는다고 상품에 명시했습니다.",
    },
]

PLAYBOOK = [
    {
        "tag": "신작 · BEST SNS 템플릿 · MINIDATA LIFE Vol.01 · 2027 새해 인사 SNS 카드 템플릿 30종 · 확인일 2026-12-22",
        "img": "/shop-img/cover-newyear-template-30.jpg",
        "title": "2027 새해 인사 SNS 카드 템플릿 30종 — MINIDATA LIFE Vol.01 (PPTX 30장 + PNG 30장 + 스토리 12장 + 투명 PNG 20종) ($5.99)",
        "desc": "2027년 새해 인사를 1분 만에 고급스럽게 끝내는 카드 템플릿 세트. 크림 한지·딥 네이비·세이지 그린 3가지 팔레트로 10가지 레이아웃을 담아 총 30종(상단 타이틀+하단 일러스트, 중앙 福 메달, 근하신년 구름·해·산, 새해 아침, 사진·셀카 미니멀 여백, 타이포 과시형, 2027.01 세로 캘린더형 등). PPTX 30슬라이드(1080×1080, 모든 문구가 텍스트 박스 285개로 편집 가능) + 완성 PNG 1080×1080 30장 + 인스타 스토리 1080×1920 12장 + 투명 PNG 일러스트 20종(양 14종 + 산과 해·구름·복주머니·한복·노리개·매화가지 6종) + 가이드 PDF 12쪽 + 보너스 ChatGPT 레이아웃 프롬프트. 상업적 이용 가능(템플릿 원본 재판매·재배포 금지).",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", NEWYEAR_TEMPLATE_KOFI),
            ("Payhip", NEWYEAR_TEMPLATE_PAYHIP),
            ("네이버 스마트스토어 (9,900원)", NEWYEAR_TEMPLATE_STORE),
            ("무료 샘플 3장 ($0)", NEWYEAR_TEMPLATE_FREE),
        ],
        "note": "2026년 12월 22일 확인. 10 레이아웃 × 3 팔레트 = 30장, 스토리 12장, 투명 PNG 20종. DOM 텍스트 겹침 0·화면 이탈 0·단어 중간 줄바꿈 0·PII 0건, 4인 UX/UI·디자인 보드 96.5점(97·96·97·96) 통과. PPTX 30슬라이드·편집 텍스트 285개·1.71MB. 업로드 용량에 따라 분할 ZIP(part01~09)으로 제공되며, 모든 part를 같은 폴더에 받아 각각 압축을 풀면 전체 파일이 복원됩니다. 스마트스토어는 주문 시 판매자센터에서 ZIP을 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · MINIDATA LIFE Vol. 02 · 할인 쿠폰 & 이벤트 카드 템플릿 20종 · PPTX 20장 편집본 + PNG 20장 + 스토리 8장 + 가이드 10쪽 · 확인일 2026-12-22",
        "img": "/shop-img/cover-life-vol02-coupon-20.jpg",
        "title": "할인 쿠폰 & 이벤트 카드 템플릿 20종 — MINIDATA LIFE Vol. 02 (PPTX 20장 + PNG 20장 + 스토리 8장 + 가이드 10쪽) ($5.99)",
        "desc": "쿠폰 카드를 새로 디자인하지 말고, 글자·금액·기간만 바꿔 30초 만에. 광원 1개·보케·4각 스파클·그라디언트 티켓 노치 카드·반투명 띠지 7원칙으로 만든 20종(5 레이아웃 × 4 팔레트). 회원가입 쿠폰(4,000원) · 시즌 타임세일(50%) · 1+1 오픈 이벤트 · 무료배송 첫구매 웰컴 · 팔로우·리뷰 감사 쿠폰(10%). PPTX 20장(1080×1080, 모든 문구 텍스트 상자 편집 가능) + PNG 20장 + 스토리 1080×1920 8장 + 가이드 PDF 10쪽 + Pretendard 폰트 5종. 상업용 사용 가능(재판매·재배포 금지).",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/3fc458079b"),
            ("Payhip", "https://payhip.com/b/w1uUq"),
            ("네이버 스마트스토어 (9,900원)", "https://smartstore.naver.com/minidata_life/products/13969676738"),
        ],
        "note": "2026년 12월 22일 확인. 5 레이아웃 × 4 팔레트(블랙틸·크림코랄·네이비시안·세이지버터) = 20장. DOM 겹침 0·넘침 0, 개인정보 0건, ZIP 19.4MB(PPTX 20장·PNG 28장·가이드 10쪽·폰트 5종). 스마트스토어는 주문 시 ZIP을 이메일·톡톡으로 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · MINIDATA FINANCE Vol. 03 · 고정비·구독료 누수 다이어트 키트 · 가이드북 32쪽 + 자동 트래커 엑셀 5시트 + 웹 누수 진단기 · 확인일 2026-12-22",
        "img": "/shop-img/cover-finance-vol03-fixed-cost-kit.jpg",
        "title": "고정비·구독료 누수 다이어트 키트 — MINIDATA FINANCE Vol. 03 (가이드북 32쪽 + 자동 트래커 엑셀 5시트 + 웹 누수 진단기) ($8.90)",
        "desc": "숨은 고정비, 연 100만 원이 새고 있었습니다. 가이드북 PDF 32쪽: 고정비 누수의 5가지 법칙·6대 영역 지도, 월별 누수 TOP 15 체크리스트(2026.12 요금), OTT 2026.12 요금표와 12월 31일 이후 바뀌는 것, AI 구독 하나만 남기기(웹 vs iOS 결제 경로), 멤버십 본전 계산, 유지 vs 공유 vs 해지 의사결정 트리, 2026 최신 해지 경로·환불 12개 서비스, 선택약정 25%·알뜰폰 24개월 총액·인터넷 결합할인 3사 비교, 카드 연회비 손익분기점 계산법(대표 카드 4종)·전월실적 함정, 30일 실행 캘린더 Day 1~30·주차별 체크리스트·협상 스크립트 5·해지 확인 3단계·10년 복리 기회비용, 사례 3종 Before/After(2030 사회초년생 월 268,255→176,240·연 1,104,180원 절약 / 맞벌이 신혼부부 710,380→532,380·연 2,136,000원 절약 / 외벌이 신혼부부 564,980→455,090·연 1,318,680원 절약), 실전 Q&A 15, 부록. 자동 트래커 엑셀 5시트(수식 365개·차트 2종·드롭다운 9종): 01_대시보드(KPI 6·카테고리별 막대차트·12개월 누적 선차트), 02_구독료_목록(30행·12카테고리·절감액 자동·카테고리 요약), 03_통신보험_고정비(통신 진단·보험/렌탈/카드 점검·카드 연회비 손익분기 계산기·알뜰폰/결합 참고표), 04_해지_다운그레이드(로그 20행·요약·목표 달성률), 05_연간_절약_시뮬(12개월 복리·10년 FV 표·시나리오 3종). 웹 누수 진단기 fixed_cost_calc.html(PC·스마트폰 320~1200px, 체크박스 12종+슬라이더 7종으로 연간 누수액·10년 복리 기회비용·30일 실행 목표 실시간).",
        "price": "$8.90",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/41963cfc4f"),
            ("Payhip", "https://payhip.com/b/0BMdf"),
            ("네이버 스마트스토어 (12,900원)", "https://smartstore.naver.com/minidata_life/products/13969475731"),
            ("웹 누수 진단기 무료로 써보기", "https://jjm14ggd-max.github.io/shop/fixed_cost_calc.html"),
        ],
        "note": "2026년 12월 22일 확인 기준(각 서비스 공식 요금·도움말과 공개 보도 교차 확인). 엑셀 수식 365개 재계산 오류 0건(기본·빈 양식)·핵심 셀 49항목 독립 검산 일치, 가이드북 A4 32쪽 페이지 넘침 0건, 표지 DOM 실측 겹침 0·중간 줄바꿈 0·이탈 0·잘림 0, 웹 진단기 320~1200px 가로 넘침 0건. 연 100만 원 = 월 83,333원 = 하루 2,740원, 10년 복리(연 5%) 12,577,893원. 일반 정보이며 투자·세무·법률 자문이 아닙니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 파일(ZIP)을 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · MINIDATA FINANCE Vol. 02 · 월급 자동관리 & 통장 쪼개기 올인원 키트 · 가이드북 31쪽 + 자동 계산 엑셀 5시트 + 웹 계산기 · 확인일 2026-12-22",
        "img": "/shop-img/cover-finance-vol02-salary-kit.jpg",
        "title": "월급 자동관리 & 통장 쪼개기 올인원 키트 — MINIDATA FINANCE Vol. 02 (가이드북 31쪽 + 엑셀 5시트 + 웹 계산기) ($8.90)",
        "desc": "월급날, 자동으로 모이는 돈 구조. 가이드북 PDF 31쪽: 월급 자동관리 3원칙, 통장 쪼개기 4칸·6칸 설계, 월급날 자동이체 D-Day 타임라인, 맞벌이·신혼 공동통장 비율 공식 3종(5:5·소득비례·목표저축 우선), 고정비 다이어트 체크리스트 20, 구독료 누수 탐지 5단계, 협상 스크립트 6, 비상금·ISA·연금저축·IRP·주택청약·청년미래적금 우선순위 맵, 실패 없는 3개월 루틴, 실전 Q&A 20. 자동 계산 엑셀 5시트(수식 385개·차트 3종): 01 대시보드, 02 월급날 자동배분, 03 고정비 누수 탐지기, 04 12개월 트래커, 05 비상금·목표 저축 D-Day. 인터랙티브 웹 계산기 salary_split_calc.html(PC·모바일 390px, 월 실수령액만 넣으면 6칸 금액·추천 이체일·연간 저축·연금 세액공제·비상금 D-Day 실시간).",
        "price": "$8.90",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/5d9f608b43"),
            ("Payhip", "https://payhip.com/b/l1Eq6"),
            ("네이버 스마트스토어 (12,900원)", "https://smartstore.naver.com/minidata_life/products/13969395991"),
            ("웹 계산기 무료로 써보기", "https://jjm14ggd-max.github.io/shop/salary_split_calc.html"),
        ],
        "note": "2026년 12월 22일 확인 기준(금융위·재정경제부·금감원·예금보험공사·국세청·법령). 엑셀 수식 385개 재계산 오류 0건(기본·빈 양식)·핵심 셀 117개 독립 검산 일치, 가이드북 A4 31쪽 페이지 넘침 0건, 웹 계산기 모바일 390px 가로 넘침 0건. ISA 연 2,000만원·총 1억원·3년, 연금저축 600 + IRP 합산 900만원, 주택청약 300만원×40%, 청년미래적금 월 50만원·3년·기여금 6~12%, 예금자보호 1억원, 2027.1.1 생산적금융 ISA. 일반 정보이며 투자·세무 자문이 아닙니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 파일을 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · 2027 신년 갓생·머니 플랜 올인원 플래너 · 하이퍼링크 PDF 90쪽 + 자동 집계 엑셀 5시트 · 확인일 2026-12-22",
        "img": "/shop-img/cover-godsaeng-planner-2027.jpg",
        "title": "2027 갓생·머니 플랜 올인원 플래너 — 하이퍼링크 PDF 90쪽 + 자동 집계 엑셀 5시트 ($8.90)",
        "desc": "2027년 1월 1일부터 12월 31일까지 굴러가는 갓생·머니 올인원 팩. <b>하이퍼링크 PDF 90쪽(A4)</b>: 2027 한눈에(12개월 미니 캘린더·설날 2/6·추석 9/15), 갓생 목표 시트, 머니 플랜(통장 쪼개기 4칸), 연간 습관 트래커(8개×12개월), 연간 머니 트래커, 월간 캘린더 1~12월(2027년 날짜·공휴일), 월간 트래커(습관 8×31일·카테고리별 머니 기록·월말 3줄 리뷰), 분기 리뷰 Q1~Q4, 연간 리뷰, <b>주간 플랜 53주</b>(월~일·하루 3칸+지출 한 줄+메모). 내부 링크 507개·북마크 90개. <b>자동 집계 엑셀 5시트</b>(수식 894개·차트 3종·예시 데이터): 01 대시보드(KPI 8·목표 보드·월별 추이·카테고리), 02 월간 예산(12개월 계획 vs 실제·카테고리별 연간 예산 12칸), 03 가계부 입력 400행(드롭다운·필터), 04 갓생 습관(8개×12개월+주간 체크 → 달성률), 05 자산 스냅샷(기초+12개월 → 순자산·전월 대비·연간 증가). 빈양식 엑셀·빠른 시작 가이드 PDF 8쪽·README 2종 포함. 굿노트/노타빌리티/노트쉘프/A4 인쇄 겸용.",
        "price": "$8.90",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/384f05273a"),
            ("Payhip", "https://payhip.com/b/dDJKx"),
            ("Gumroad", "https://minidata.gumroad.com/l/2027-godsaeng-money-planner-goodnotes"),
            ("네이버 스마트스토어 (12,900원)", "https://smartstore.naver.com/minidata_life/products/13968973585"),
        ],
        "note": "2026년 12월 22일 등록. PDF 90쪽·내부 링크 507/507 정상·북마크 90·텍스트 겹침 0건, 엑셀 수식 894개 재계산 오류 0건(예시·빈양식)·독립 기대값 대조 22/22 일치. 예시 숫자(가상): 연 수입 38,400,000·지출 22,000,000·저축 12,000,000·저축률 31.3%·순자산 +16,800,000·습관 평균 83.9%. 기존 '2027 습관 트래커·캘린더'와 별개의 상위 에디션입니다. 일반 기록·정리 도구이며 투자·세무·법률 자문이 아닙니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 파일을 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · 콩이 보송보송 헤이즐넛 크림 아기 다람쥐 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-kongi.jpg",
        "title": "콩이 아기 다람쥐 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "보송보송 헤이즐넛 크림 아기 다람쥐 콩이 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내~·잘자~·축하해!·최고♥) + 무대사 18컷. 헤이즐넛 크림 몸통·크림색 볼·귀 안쪽·커다랗고 말린 꼬리·작은 도토리·네잎클로버 머리핀·도토리·해바라기씨·네잎클로버 잎·별 쿠션 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/6c4bfb1260"),
            ("Payhip", "https://payhip.com/b/tTGib"),
            ("Gumroad", "https://minidata.gumroad.com/l/kongi-hazelnut-cream-baby-squirrel-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13968958420"),
        ],
        "note": "망그러진 곰 화풍 신작. 헤이즐넛 크림 몸통 + 크림색 볼·귀 안쪽, 커다랗고 몽글몽글 말린 꼬리, 작은 도토리·네잎클로버 머리핀, 도토리·해바라기씨·네잎클로버 잎·별 쿠션, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50488616, Kongi the Hazelnut-Cream Squirrel: 24)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 디노 보송보송 파스텔 민트 아기 공룡 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-dino.jpg",
        "title": "디노 아기 공룡 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "보송보송 파스텔 민트 아기 공룡 디노 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내~·잘자~·축하해!·최고♥) + 무대사 18컷. 파스텔 민트 몸통·크림색 배·등·둥근 피치빛 뿔·작은 별·구름 머리핀·공룡알·작은 나뭇잎·별 쿠션·우유컵 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/885a170bfa"),
            ("Payhip", "https://payhip.com/b/rYLmI"),
            ("Gumroad", "https://minidata.gumroad.com/l/dino-pastel-mint-baby-dino-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13968899830"),
        ],
        "note": "망그러진 곰 화풍 신작. 파스텔 민트 몸통 + 크림색 배·등, 둥근 피치빛 뿔, 별·구름 머리핀, 공룡알·작은 나뭇잎·별 쿠션·우유컵, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50487152, Dino the Pastel-Mint Baby Dino: 24)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 커스텀 반려동물·커플 수채화 초상화 주문권 · 투명 PNG + 폰 배경화면 9:16 · 2026-12-22",
        "img": "/shop-img/cover-custom-portrait-2026.jpg",
        "title": "커스텀 반려동물·커플 수채화 초상화 주문권 — 인스타 프사·폰 배경화면 9:16 + 투명 PNG (수정 2회 · 4~5일) ($14.90)",
        "desc": "사진 한 장으로 완성하는 수채화 감성 초상화 주문권. 반려견·반려묘·커플·가족 사진을 2등신 수채화로 그려 <b>투명 PNG(300dpi) + 폰 배경화면 9:16(1080×1920) + 프로필 아이콘</b>으로 보내드립니다. 스타일 6종(A 미니멀 펫 · B 커플 여행 · C 커플 카페 · D 치즈냥 · E 가족 아이콘 · F 친구 아이콘), 수정 2회 포함, 영업일 4~5일. 구매 즉시 <b>주문 가이드 PDF 11쪽 · 사전 입력 체크리스트 2쪽 · 스타일 시트 · 샘플 포트폴리오 6종</b>을 받고, 판매처 메시지로 사진 1~3장을 보내면 제작이 시작됩니다.",
        "price": "$14.90 (스마트스토어 19,000원)",
        "buy": [
            ("Payhip", "https://payhip.com/b/PZk2l"),
            ("Ko-fi", "https://ko-fi.com/s/65e151ac33"),
            ("Gumroad", "https://minidata.gumroad.com/l/custom-pet-couple-watercolor-portrait"),
            ("네이버 스마트스토어 (19,000원)", "https://smartstore.naver.com/minidata_life/products/13968802425"),
        ],
        "note": "1인/1마리 상반신 기본(크몽 STANDARD 15,000원 상당) · 커플·2마리(DELUXE 29,000원) · 가족·풀씬·4K·배경 3종(PREMIUM 49,000원)은 주문 후 업그레이드. 사진은 제작 목적으로만 사용 후 30일 이내 파기. 디지털 주문 제작 상품(실물 배송 없음)이라 구매 직후 받는 파일은 주문 키트 PDF·PNG입니다.",
    },
    {
        "tag": "새 자료 · 탈(脫)-AI 인스타·블로그 콘텐츠 키트 · A4 35쪽 가이드북 + 프롬프트 40선 + 30일 캘린더 엑셀 · 확인일 2026-12-22",
        "img": "/shop-img/cover-human-content-kit.jpg",
        "title": "탈(脫)-AI 인스타·블로그 실전 콘텐츠 키트 — 12패턴·훅 30선·Before/After 16쌍·프롬프트 40선·30일 캘린더 ($8.90)",
        "desc": "AI 티를 지우고 조회수와 저장을 남기는 실전 매뉴얼. A4 35쪽 에디토리얼 매거진 가이드북(PART 1 AI 티 나는 12패턴과 제거 공식·한 장 치트시트, PART 2 릴스 첫 3초 훅 30선(정보형 8·비교형 8·실패담형 7·숫자형 7)+15초 대본 2편, PART 3 블로그 5단 구조+Before/After 16쌍, PART 4 협찬·구매평·제휴 문장 20선+표기 규정 6, PART 5 30일 캘린더+주간 루틴 4시간 5분, 부록 프롬프트 40선 지도) + 프롬프트 라이브러리 40선(검색·필터·복사 HTML 워크북 + MD) + 30일 콘텐츠 캘린더 &amp; 성과 추적 XLSX 6시트(드롭다운 2종·조건부 서식 4규칙·차트 2개·수식 971셀 재계산 오류 0건).",
        "price": "$8.90",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/f5e2afac7c"),
            ("Payhip", "https://payhip.com/b/jc2VK"),
            ("Gumroad", "https://minidata.gumroad.com/l/de-ai-instagram-blog-content-kit"),
            ("네이버 스마트스토어 (12,900원)", "https://smartstore.naver.com/minidata_life/products/13968762774"),
        ],
        "note": "2026년 12월 22일 등록. 가이드북 A4 35쪽(페이지 넘침 0건·본문 충족률 82~100%·PDF 북마크 33항목), HTML 워크북 검색·필터·복사 동작 확인, 엑셀 수식 971셀 재계산 오류 0건·교차 검증 16/16 통과. Vol.02(첫 3초 후킹 문장 100선)·Vol.03(전환 카피 60선)과 함께 쓰면 ‘읽히고 → 멈추고 → 팔리는’ MINIDATA EDITORIAL 3부작이 완성됩니다. 허위 후기·수익 보장 없음. 스마트스토어는 주문 시 판매자센터에서 다운로드 파일을 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · MINIDATA EDITORIAL Vol.02 · 첫 3초 후킹 문장 100선 · A4 32쪽 + HTML 라이브러리 + 엑셀 3시트 · 확인일 2026-12-22",
        "img": "/shop-img/cover-hooks-100.jpg",
        "title": "첫 3초에 멈추게 하는 문장 100 — 후킹 100선·망한 첫 줄 15쌍·채널별 적용 (PDF 32쪽 + HTML 라이브러리 100 + 테스트 로그 엑셀) ($8.90)",
        "desc": "Vol.01이 글 전체의 모양을 다뤘다면, Vol.02는 그 글의 <b>첫 문장</b>만 다룹니다. 상황별 100문장(공감형 20·반전형 20·숫자·손실회피형 20·질문·참여형 20·후기·비교형 20)에 문장마다 ‘왜 걸리나’ 해설과 ‘이어지는 한 줄’을 붙였고, 습관처럼 쓰던 첫 줄 15쌍을 Before/After로 교정합니다. <b>가이드북 A4 32쪽</b>(왜 첫 3초인가·100선 사용법·자기진단 10문항·채널별 길이 기준·7일 실험 플랜) + <b>문장 100 라이브러리 HTML</b>(검색·유형 필터·즐겨찾기·원클릭 복사·다크 모드, 설치·인터넷 불필요) + <b>후킹 테스트 로그 XLSX 3시트</b>(로그·성과 분석·문장 100선, 저장률 자동 계산·차트 2개).",
        "price": "$8.90",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/3063a3768e"),
            ("Payhip", "https://payhip.com/b/tlMG7"),
            ("네이버 스마트스토어 (12,900원)", "https://smartstore.naver.com/minidata_life/products/13969326529"),
        ],
        "note": "2026년 12월 22일 등록. 가이드북 A4 32쪽(페이지 넘침 0건·한글 중간 줄바꿈 0건·PDF 북마크 22항목), HTML 라이브러리 검색·필터·복사·즐겨찾기·다크 모드·모바일 390px 동작 확인, 엑셀 수식 전 셀 재계산 오류 0건. Vol.01(탈-AI 콘텐츠 키트)과 함께 쓰면 ‘첫 줄에서 멈추게 하고 끝까지 읽히게 하는’ 순서가 완성됩니다. Vol.03(전환 카피 60선)까지 더하면 MINIDATA EDITORIAL 3부작이 완성됩니다. 허위 후기·수익 보장 없음. 스마트스토어는 주문 시 판매자센터에서 다운로드 파일을 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · MINIDATA EDITORIAL Vol.03 · 전환 카피 60선 · A4 30쪽 + HTML 라이브러리 + AB 테스트 엑셀 3시트 · 확인일 2026-12-22",
        "img": "/shop-img/cover-copy-60.jpg",
        "title": "결제 버튼을 누르게 하는 문장 60 — 전환 카피 60선·Before/After 12쌍·방어 문장 체크 10 (PDF 30쪽 + HTML 라이브러리 60 + AB 테스트 엑셀) ($8.90)",
        "desc": "Vol.01이 글 전체의 본문을, Vol.02가 첫 문장을 다뤘다면, <b>Vol.03은 결제 직전의 문장</b>을 다룹니다. 프로필 바이오 15 · 상세페이지 블록 20 · 가격표·CTA·마감 15 · DM·댓글 응대 10 — <b>전환 카피 60선</b>에 ‘왜 전환되는가’와 ‘이어지는 한 줄’을 붙였고, 안 팔리는 문장을 팔리는 문장으로 바꾸는 <b>Before/After 12쌍</b>, <b>방어 문장 빼기 체크리스트 10</b>, <b>전환 문장 4공식</b>, <b>1페이지 판매 시트</b>(템플릿·작성 예시), 가격표 3단 설계, 7일 실험 플랜을 담았습니다. <b>가이드북 A4 30쪽</b> + <b>전환 카피 60 라이브러리 HTML</b>(검색·유형 필터·즐겨찾기·원클릭 복사·다크 모드, 탭 3종: 카피 60 · Before/After 12 · 방어 문장 체크 10) + <b>전환 점검·AB 테스트 엑셀 XLSX 3시트</b>(CTR·구매 전환율·버전 비교 자동, 차트 2개).",
        "price": "$8.90",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/98814432dd"),
            ("Payhip", "https://payhip.com/b/CmHit"),
            ("네이버 스마트스토어 (12,900원)", "https://smartstore.naver.com/minidata_life/products/13969412374"),
        ],
        "note": "2026년 12월 22일 등록. 가이드북 A4 30쪽(페이지 넘침 0건·한글 중간 줄바꿈 0건·PDF 북마크 26개), HTML 라이브러리 검색·유형 필터·복사·즐겨찾기·다크 모드·탭 3종·모바일 390px 동작 확인, 엑셀 수식 150셀 재계산 오류 0건·교차 검증 16/16 통과·차트 2개. Vol.01(본문)·Vol.02(첫 줄)와 함께 쓰면 ‘읽히고 → 멈추고 → 팔리는’ 3부작이 완성됩니다. 허위 후기·수익 보장 없음. 스마트스토어는 주문 시 판매자센터에서 다운로드 파일을 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · 2026년 귀속 연말정산 · 가이드북 PDF 38쪽 + 자동 계산 엑셀 6시트 · 확인일 2026-12-22",
        "img": "/shop-img/cover-yearend-tax-2027.jpg",
        "title": "2027 연말정산 · 신혼부부 절세 올인원 팩 — 가이드북 PDF 38쪽 + 자동 계산 엑셀 6시트 ($9.90)",
        "desc": "2026년 귀속(2027년 1~2월 정산) 기준. 혼인세액공제(1인당 50만원), 맞벌이 월세 17%/15%, 출산·입양 세액공제, 주택청약·전세대출·주택담보대출, 신용카드 25% 문턱·2026년 자녀 수 한도, 연금저축·IRP 900만원, 고향사랑기부금 40% 구간, 의료비 3%·난임 30%·산후조리원 200만원, 교육비 2026년 확대, 보험료·표준세액공제까지. 가이드북 A4 38쪽(PART 1~8+부록, 실전 Q&A 20, 놓치기 쉬운 7가지 실수) + 엑셀 6시트(수식 194개·차트 2종: 대시보드 환급 시뮬레이션, 신혼부부 절세체크·맞벌이 몰아주기, 월세·신용카드 계산, 연금·기부·의료비, 서류체크리스트, 세법기준·출처).",
        "price": "$9.90",
        "coupon": "🎟️ LAUNCH30 입력 시 30% OFF → $6.93 (Payhip 결제 화면 Add coupon)",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/c1c0eda208"),
            ("Payhip", "https://payhip.com/b/xkePy"),
            ("Gumroad", "https://minidata.gumroad.com/l/2027-yearend-tax-newlywed-pack"),
            ("네이버 스마트스토어 (14,900원)", "https://smartstore.naver.com/minidata_life/products/13968718708"),
        ],
        "note": "2026년 12월 22일 확인 기준(국세청 연말정산 종합 안내, 2026.12.16 보도자료, 법령 원문). 엑셀은 수식 엔진 재계산 오류 0건(기본 시나리오·빈 양식), 핵심 셀 19개 독립 검산 일치, 의료비 700만원 한도 경계 테스트 통과. 가이드북 A4 38쪽 페이지 넘침 0건. 일반 정보이며 세무 자문이 아닙니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 파일을 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · 바오 보송보송 밀크 크림 아기 판다 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-bao.jpg",
        "title": "바오 아기 판다 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "보송보송 밀크 크림 아기 판다 바오 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내~·잘자~·축하해!·최고♥) + 무대사 18컷. 연한 코코아 브라운 귀·팔·다리·눈가 무늬·작은 대나무 잎사귀 머리핀·대나무 잎·만두·별 쿠션·작은 머그컵 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/80f5de829e"),
            ("Payhip", "https://payhip.com/b/dNIHn"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966311456"),
        ],
        "note": "망그러진 곰 화풍 신작. 밀크 크림 몸통 + 연한 코코아 브라운 무늬·코코아 펜선, 대나무 잎사귀 머리핀, 대나무 잎·만두·별 쿠션·작은 머그컵, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50420114, Bao the Milk-Cream Baby Panda: 24)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 레미 보송보송 캐러멜 크림 아기 레서판다 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-remi.jpg",
        "title": "레미 아기 레서판다 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "보송보송 캐러멜 크림 아기 레서판다 레미 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내~·잘자~·축하해!·최고♥) + 무대사 18컷. 크림색 볼·귀 안쪽·복슬복슬한 갈색 줄무늬 꼬리·작은 도토리·단풍잎 머리핀·도토리·작은 사과·나뭇잎 우산·별 쿠션 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/d0af28eb67"),
            ("Payhip", "https://payhip.com/b/q27yf"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966305629"),
        ],
        "note": "망그러진 곰 화풍 신작. 캐러멜 크림 몸통 + 코코아 펜선, 크림색 볼·귀 안쪽, 복슬복슬한 갈색 줄무늬 꼬리, 작은 도토리·단풍잎 머리핀, 도토리·작은 사과·나뭇잎 우산·별 쿠션, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50419990, Remi the Caramel-Cream Red Panda: 24)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 루미 보송보송 피치 크림 아기 사막여우 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-rumi.jpg",
        "title": "루미 아기 사막여우 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "보송보송 피치 크림 아기 사막여우 루미 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내~·잘자~·축하해!·최고♥) + 무대사 18컷. 커다란 몽글몽글 사막여우 귀·연노랑 별 머리핀·작은 별 쿠션·모래성·반짝이 별·커피컵 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/f7ed5d33a1"),
            ("Payhip", "https://payhip.com/b/8eM1a"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966237304"),
        ],
        "note": "망그러진 곰 화풍 신작. 피치 크림 몸통 + 코코아 펜선, 커다란 사막여우 귀, 연노랑 별 머리핀, 작은 별 쿠션·모래성·반짝이 별·커피컵, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50417285, Rumi the Peach-Cream Baby Fennec Fox: 24)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 코비 보송보송 소프트 그레이 아기 코알라 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-cobi.jpg",
        "title": "코비 아기 코알라 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "보송보송 소프트 그레이 아기 코알라 코비 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내~·잘자~·축하해!·최고♥) + 무대사 18컷. 크고 복슬복슬한 귀·민트 유칼립투스 잎사귀 핀·유칼립투스 가지·나무 베개·작은 가방·별 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/3a4ee7e914"),
            ("Payhip", "https://payhip.com/b/EIvhp"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966236073"),
        ],
        "note": "망그러진 곰 화풍 신작. 소프트 그레이 몸통 + 코코아 펜선, 민트 유칼립투스 잎사귀 핀, 유칼립투스 가지·나무 베개·작은 가방·별, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50417855)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 코지 카페 & 디저트 손그림 다꾸 클립아트 30종 · 투명 PNG 1500px · A4 스티커 시트 + 가이드 PDF",
        "img": "/shop-img/cover-cozy-cafe-30.jpg",
        "title": "코지 카페 & 디저트 손그림 클립아트 30종 + A4 스티커 시트 (투명 PNG) ($4.99)",
        "desc": "몽글몽글 손그림 카페·디저트 다꾸 클립아트 30종. 1500×1500 투명 PNG(300dpi) 30종 + 740px 경량본 30종 + A4 스티커 시트 3종(300/150dpi PNG·PDF) + 미리보기 + 사용 가이드 PDF(3쪽). 음료 8종(아이스 아메리카노·라떼아트·말차 라떼·딸기 라떼·아포가토·레몬 아이스티·핫초코·콜드브루), 디저트·베이커리 12종(크루아상·딸기 케이크·마카롱·푸딩·팬케이크·소금빵·잼 토스트·베이글·도넛·쿠키·시나몬 롤·티라미수), 카페 소품 10종(머그컵·원두·드립포트·핸드드립 세트·영수증·카페 테이블·체크 냅킨·테이크아웃 컵·스푼 세트·카페 간판).",
        "price": "$4.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/7589a67281"),
            ("Payhip", "https://payhip.com/b/qrOwh"),
            ("네이버 스마트스토어 (6,900원)", "https://smartstore.naver.com/minidata_life/products/13966228426"),
        ],
        "note": "망그러진 곰 참고의 몽글몽글 손그림 화풍. 부드러운 코코아 펜선 + 따뜻한 파스텔 톤(밀크티 베이지·크림·카라멜·스트로베리 핑크·마차 그린). 투명 PNG(알파) 30종, 흰 테두리 컷 A4 스티커 시트. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포·AI 학습 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다.",
    },
    {
        "tag": "새 자료 · 달이 보송보송 크림 베이지 아기 해달 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-dari.jpg",
        "title": "달이 아기 해달 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "보송보송 크림 베이지 아기 해달 달이 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내~·잘자~·축하해!·최고♥) + 무대사 18컷. 민트 하늘색 조개 가방·가리비 조개·물방울·별 불사리·폭신 이불 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/cc30abb205"),
            ("Payhip", "https://payhip.com/b/Gf24N"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966185768"),
        ],
        "note": "망그러진 곰 화풍 신작. 크림 베이지 몸통 + 코코아 펜선, 민트 하늘색 조개 가방, 가리비 조개·물방울·별 불사리·폭신 이불, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50415417, Dari the Cream-Beige Baby Otter: 24)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 파카 보송보송 크림 화이트 아기 알파카 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-paka.jpg",
        "title": "파카 아기 알파카 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "보송보송 크림 화이트 아기 알파카 파카 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내~·잘자~·축하해!·최고♥) + 무대사 18컷. 보송한 앞머리 털·연보라 라벤더 스카프·데이지 꽃·폭신한 베개·선물상자 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/d958343292"),
            ("Payhip", "https://payhip.com/b/BaCIW"),
            ("Gumroad", "https://minidata.gumroad.com/l/paka-cream-white-baby-alpaca-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966117022"),
        ],
        "note": "망그러진 곰 화풍 신작. 크림 화이트 몸통 + 코코아 펜선, 보송한 앞머리 털, 연보라 라벤더 니트 스카프, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50413716, Paka the Cream-White Baby Alpaca: 24)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 도치 크림 베이지 아기 고슴도치 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-dochi.jpg",
        "title": "도치 아기 고슴도치 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "크림 베이지 아기 고슴도치 도치 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·화이팅!·배고파~·잘자~·최고♥) + 무대사 18컷. 뭉툭한 캐러멜빛 가시 캡·소프트 민트 목도리·도토리·작은 사과·따뜻한 머그컵 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/621a4ee38d"),
            ("Payhip", "https://payhip.com/b/MBc6o"),
            ("Gumroad", "https://minidata.gumroad.com/l/dochi-creamy-beige-baby-hedgehog-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966089917"),
        ],
        "note": "망그러진 곰 화풍 신작. 크림 베이지 몸통 + 코코아 펜선, 뭉툭한 캐러멜빛 가시 캡, 소프트 민트 목도리, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50412752, Dochi the Creamy Beige Baby Hedgehog: 24)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 펭구 폭신한 하늘빛 아기 펭귄 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-pengu.jpg",
        "title": "펭구 폭신한 하늘빛 아기 펭귄 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "폭신한 하늘빛 아기 펭귄 펭구 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·춥다~·수고해!·잘자~·최고♥) + 무대사 18컷. 크림&연노랑 줄무늬 목도리·눈사람·붕어빵·핫초코 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/fe559b7761"),
            ("Payhip", "https://payhip.com/b/nOXS8"),
            ("Gumroad", "https://minidata.gumroad.com/l/pengu-fluffy-sky-blue-penguin-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966065025"),
        ],
        "note": "망그러진 곰 화풍 신작. 파스텔 아이스블루 몸통 + 코코아 펜선, 크림&연노랑 니트 목도리, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50411839, Pengu the Fluffy Sky-Blue Penguin: 24 · Birds)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 삐요 버터 옐로우 아기 병아리 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-ppiyo.jpg",
        "title": "삐요 버터 옐로우 아기 병아리 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "버터 옐로우 아기 병아리 삐요 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·응원해!·힘내~·잘자~·최고♥) + 무대사 18컷. 연한 핑크 리본·해바라기·구름 쿠션·계란껍질 모자 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/db84a97ba7"),
            ("Payhip", "https://payhip.com/b/cuVN8"),
            ("Gumroad", "https://minidata.gumroad.com/l/ppiyo-butter-yellow-chick-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13966049958"),
        ],
        "note": "망그러진 곰 화풍 신작. 버터 옐로우 파스텔 몸통 + 코코아 펜선, 연한 핑크 리본, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. Gumroad는 3개 ZIP 파트로 제공됩니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50411105, Ppiyo the Butter-Yellow Chick: 24 · Birds)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 뭉치 바닐라 크림 아기 강아지 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-mungchi.jpg",
        "title": "뭉치 바닐라 크림 아기 강아지 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "바닐라 크림 아기 강아지 뭉치 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·칭찬해!·산책가자!·잘자~·최고♥) + 무대사 18컷. 하늘색 니트 스카프·뼈다귀 쿠션·간식 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/816de39155"),
            ("Payhip", "https://payhip.com/b/e6OLy"),
            ("Gumroad", "https://minidata.gumroad.com/l/mungchi-vanilla-cream-puppy-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13964451270"),
        ],
        "note": "망그러진 곰 화풍 신작. 바닐라 크림 파스텔 몸통 + 코코아 펜선, 하늘색 니트 스카프, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. Gumroad는 3개 ZIP 파트로 제공됩니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50367896)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 모찌링 딸기 크림 아기 토끼 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-mochiring.jpg",
        "title": "모찌링 딸기 크림 아기 토끼 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "딸기 크림 아기 토끼 모찌링 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·힘내!·힝..·좋아해♥·럭키!) + 무대사 18컷. 딸기 모자·베리핑크 리본·당근 쿠션·네잎클로버·하트 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/423f7f6f28"),
            ("Payhip", "https://payhip.com/b/56dOg"),
            ("Gumroad", "https://minidata.gumroad.com/l/mochiring-strawberry-cream-bunny-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13964352924"),
        ],
        "note": "망그러진 곰 화풍 신작. 딸기 크림 파스텔 핑크 몸통 + 코코아 펜선, 딸기 모자·베리핑크 리본, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. Gumroad는 3개 ZIP 파트로 제공됩니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50365389)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 치즈 아기 고양이 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-cheez.jpg",
        "title": "치즈 아기 고양이 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "버터 치즈빛 아기 고양이 치즈 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·최고!·배고파·졸려..·냐옹~) + 무대사 18컷. 황금빛 치즈 웨지 모자·생선 쿠션·딸기 우유·복숭아 하트 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/927e3787fe"),
            ("Payhip", "https://payhip.com/b/WmODf"),
            ("Gumroad", "https://minidata.gumroad.com/l/cheez-butter-cheese-cat-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13964286734"),
        ],
        "note": "망그러진 곰 화풍 신작. 버터 크림 옐로 몸통 + 코코아 펜선, 황금빛 치즈 웨지 모자, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. Gumroad는 11개 ZIP 파트로 제공됩니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50364115)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 수채화 보태니컬 클립아트 30종 · 투명 PNG 1500×1500 · 300dpi",
        "img": "/shop-img/cover-watercolor-botanical-30.jpg",
        "title": "수채화 보태니컬 클립아트 30종 — 투명 PNG 1500×1500 상업용 디자인 에셋팩 ($5.99)",
        "desc": "부드러운 손그림 수채화로 그린 꽃·잎·리스·리본·프레임 30종. 꽃 14종(화이트 피오니·블러시 가든 로즈·크림 목련 가지·라벤더 부케·와일드플라워 부케·피오니 봉오리·라넌큘러스·화이트 아네모네·블러시 튤립·피치 포피·크림 수선화·벚꽃 가지·프로테아·수국 클러스터), 잎·가지 9종(유칼립투스 스프릭·올리브 가지·몬스테라 잎·펀 프론드·세이지 잎 가지·베이비브레스·더스티 밀러·팜 리프·핌파스 그래스), 리스·프레임 3종(유칼립투스 리스·플라워 리스·플로럴 아치 프레임), 소품 4종(블러시 리본 보우·코너 플로럴 장식·덩굴 보더·로즈 페탈 스캐터). 모두 1500×1500px RGBA 32-bit 300dpi 투명 PNG — 알파 채널이 살아 있어 흰 종이·크림·세이지·더스티 블루 어디에나 자연스럽게 올라갑니다. 미리보기 시트·파일 목록(KR/EN)·라이선스 포함.",
        "price": "$5.99",
        "buy": [
            ("네이버 스마트스토어 (8,900원)", "https://smartstore.naver.com/minidata_life/products/13964233319"),
        ],
        "note": "상업용 이용 가능(완성 인쇄물·상품·디자인 판매 허용) · 파일 자체 재판매·재배포·스톡 등록·AI 학습 금지. 생성형 AI 수채화 이미지를 배경 제거(누끼)·고해상도 리사이즈 후 검수·가공. Payhip은 업로드 용량 때문에 분할 ZIP(part00~part15)으로 제공됩니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. Ko-fi·스마트스토어에서도 판매 중입니다.",
    },
    {
        "tag": "새 자료 · 몽글이 아기 곰 · 손그림 스티커 24종 · A4 시트 + 가이드 PDF",
        "img": "/shop-img/cover-mongle.jpg",
        "title": "몽글이 아기 곰 굿노트 디지털 스티커 24종 + A4 시트 (투명 PNG) ($3.99)",
        "desc": "몽글몽글 밀크티 아기 곰 몽글이 손그림 리액션 스티커 24종. 1480×1280 투명 PNG(300dpi) + A4 스티커 시트 2종(300/150dpi) + 미리보기 + 굿노트/다꾸 가이드 PDF(3쪽). 대사 6컷(안녕!·고마워!·좋아♥·화이팅!·잘자~·몽글몽글~) + 무대사 18컷. 민트 넥커치프·버터옐로우 별·복숭아 하트·민트 담요 소품. Payhip은 740×640 PNG 24종 구성.",
        "price": "$3.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/e4f5fadf48"),
            ("Payhip", "https://payhip.com/b/WFoMk"),
            ("Gumroad", "https://minidata.gumroad.com/l/mongle-milk-tea-bear-goodnotes-stickers"),
            ("네이버 스마트스토어 (5,900원)", "https://smartstore.naver.com/minidata_life/products/13964182856"),
        ],
        "note": "망그러진 곰 화풍 신작. 밀크티 캐러멜 몸통 + 코코아 펜선, 민트 넥커치프+버터옐로우 별 핀, 탈 AI 손그림. 구매자 개인·상업 프로젝트 사용 가능, 파일 자체 재판매·재배포 금지. Gumroad는 8개 ZIP 파트로 제공됩니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. LINE 이모티콘(#50362038)은 심사 중입니다.",
    },
    {
        "tag": "새 자료 · 심리스 패턴 20종 · 2400×2400 · 300dpi",
        "img": "/shop-img/cover-seamless-pattern-20.jpg",
        "title": "심리스 플랫 패턴 20종 에셋팩 — 2400×2400 고해상도 JPG 4테마 20종 + 미리보기 시트 ($5.99)",
        "desc": "이어 붙여도 이음새가 보이지 않는 심리스(타일) 플랫 패턴 20종. 파스텔 코지 도트·체크 5종(버터크림 하트 도트·민트 깅엄 데이지·블러시 핑크 도트·라벤더 대각선 깅엄·피치 깅엄 스타), 2027 새해 복주머니·양띠 5종(복주머니 크림·버건디·피치, 양띠 아기 양 스카이 블루·민트), 보태니컬 5종(몬스테라·은행잎·튤립 메도우·네이비 브랜치·선인장 테라코타), 모던 기하학·테라조 5종(보호 레인보우 아치·코발트 웨이비 체커·테라조·모던 세미서클·쿼터서클 타일). 모두 2400×2400px(5.76MP)·300dpi·sRGB·JPG 품질 95% 4:4:4. 미리보기 시트·패턴 목록·라이선스 안내(KR/EN) 포함.",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/4bfe7da323"),
            ("Payhip", "https://payhip.com/b/XQH73"),
            ("Gumroad", "https://minidata.gumroad.com/l/seamless-flat-pattern-20-pack"),
            ("네이버 스마트스토어 (7,900원)", "https://smartstore.naver.com/minidata_life/products/13964154216"),
        ],
        "note": "상업용 인쇄·디자인 사용 가능(완성 인쇄물·상품·디자인 판매 허용) · 파일 자체 재판매·재배포·스톡 등록·AI 학습 금지. 생성형 AI 일러스트를 기반으로 타일 보정·고해상도 리사이즈 후 검수·가공. Payhip은 업로드 용량 때문에 5개 분할 ZIP으로, Gumroad에는 7개 분할 ZIP으로 제공됩니다. 크몽은 한도가 풀리는 대로 순차 공개 예정입니다.",
    },
    {
        "tag": "새 자료 · BGM 15트랙 · 3무드 · MP3 192kbps",
        "img": "/shop-img/cover-creator-bgm-vol4.jpg",
        "title": "크리에이터용 릴스·브이로그 BGM Vol.4 — 무저작권 인스트루멘탈 15트랙 ($5.99)",
        "desc": "릴스·쇼츠·틱톡·브이로그에 바로 깔는 20~30초 훅·루프 BGM 15트랙. ① Chill R&B · Beauty 5트랙(01–05: GRWM·스킨케어·OOTD·언박싱) ② Cozy Lo-fi · Study 5트랙(06–10: 스터디윗미·카페 브이로그·독서·랩탑 작업) ③ Upbeat Indie Pop · Vlog 5트랙(11–15: 데일리 브이로그·여행·카페·맛집·언박싱)로 나눴습니다. 전곡 보컬 없는 인스트루멘탈, MP3 192kbps · 48kHz 스테레오 · -14 LUFS / -1.5 dBTP 마스터(총 6분 59초). 유튜브·인스타·틱톡 수익화 영상까지 쓸 수 있는 로열티프리 라이선스(크레딧 선택), 한국어·영어 README, 라이선스 전문, 트랙별 BPM·무드·악기·추천 숏폼을 담은 트랙리스트까지 ZIP 하나로 받습니다.",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/17b619b022"),
            ("Payhip", "https://payhip.com/b/SCLMg"),
            ("Gumroad", "https://minidata.gumroad.com/l/creator-reels-vlog-bgm-vol4"),
            ("네이버 스마트스토어 (7,900원)", "https://smartstore.naver.com/minidata_life/products/13964142090"),
        ],
        "note": "상업적 이용 가능(수익화 포함) · 편집·루프·피치·믹스 가능 · 음원 파일 자체의 재판매·재배포·스톡 업로드·Content ID 등록 금지. 모든 트랙은 AI 생성 음원을 직접 선곡·트림·마스터·편집했습니다. Ko-fi·Gumroad는 ZIP 5개 파트로 나눠 업로드되어 있습니다. 스마트스토어는 주문 시 판매자센터에서 다운로드 링크를 수동 발송합니다. 크몽은 한도가 풀리는 대로 순차 공개 예정입니다.",
    },
    {
        "tag": "새 자료 · PDF 65쪽 · 만다라트 9×9 · 루틴 트래커 29쪽 · 저널 2테마",
        "img": "/shop-img/cover-newyear-mandalart.jpg",
        "title": "2027 만다라트 & 루틴북 — 새해 목표 달성 프린터블 PDF 세트 65쪽 + B5 + 굿노트 하이퍼링크 ($5.99)",
        "desc": "2027년 한 해를 '한 장의 9×9 만다라트'로 시작해 12개월 해빗 트래커·주간 타임블록·월간 회고·독서 노트·감사 일기·100일 챌린지로 완주하는 프린터블 PDF 세트. 01 2027 만다라트 목표 달성 시트 7쪽(메인 9×9 양식, 서브 액션 플랜 2장, 작성 예시 2종 '넉넉한 한 해', 64 실행 목표 진행 체크), 02 연간·월간·주간 루틴 트래커 29쪽(연간 해빗 1, 월간 해빗 1~12월 12장, 주간 타임블록 2종, 월간 회고 1~12월 12장, 연간 회고), 03 독서 노트·감사 일기·100일 챌린지 16쪽(미니멀 그레이 8쪽 + 웜 크림 8쪽 — 독서 노트, 독서 목록 24권, 7일 감사 일기, 한 달 감사 30, 100칸 트래커·주간 점검·완주 인증서), 04 작성법 & 1년 완주 가이드 10쪽(구조, 목표 쪼개기 공식 4단계, 예시, 루틴 설계, 인쇄·굿노트, 12개월 캘린더, FAQ). 2027년 실제 요일·공휴일 24일(월력요항) 반영, A4 65쪽 통합 하이퍼링크 PDF(내부 링크 161개) + 섹션별 A4 PDF 5종 + B5 인쇄용 6종 + README.",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/d6f9391b9c"),
            ("Payhip", "https://payhip.com/b/Ayu6B"),
            ("Gumroad", "https://minidata.gumroad.com/l/2027-mandalart-routine-pdf-pack"),
            ("네이버 스마트스토어 (9,900원)", "https://smartstore.naver.com/minidata_life/products/13963579602"),
        ],
        "note": "모든 문서는 벡터 PDF라 A4/B5 100% 인쇄에도 또렷합니다. 개인·업무용 사용 가능, 재판매·재배포·공유 및 AI 학습 재사용 금지. Gumroad에는 ZIP 8개 파트로 나눠 업로드되어 있습니다. 크몽은 한도가 풀리는 대로 순차 공개 예정입니다(크몽 3단 9,000원·20,000원·29,000원).",
    },
    {
        "tag": "새 자료 · 엑셀 13시트 · 가이드 PDF 18쪽 · 체크리스트 PDF 4쪽 · 노션 템플릿",
        "img": "/shop-img/cover-newlywed-wedding.jpg",
        "title": "신혼·결혼 준비 예산 & 체크리스트 올인원 팩 — 엑셀 대시보드 13시트 + 가이드 PDF 18쪽 + 체크리스트 PDF 4쪽 + 노션 템플릿 ($9.99)",
        "desc": "결혼 준비 예산이 새는 곳을 막는 올인원 팩. 엑셀 13시트(01_대시보드: 총예산 vs 계획·계약·실지출·집행률·잔여 예산·차트 2종, 02~08 항목별 7시트: 예식장·스드메·혼수·가전·신혼집·예물·예단·신혼여행·부대비용, 09_양가분담: 부모 지원금·예상 축의금·부담주체별 분담·정산 요약, 10_타임라인 D-180~D+30 일정 47개 자동 날짜, 11_신고혜택체크 32항목: 혼인신고·전입신고·신혼부부 특공·전세대출·연말정산, 12_기준표), 추가금 함정 41·계약 질문 12·계약서 문구·가전 견적 비교표를 담은 A4 18쪽 가이드 PDF, 인쇄용 체크리스트 PDF 4쪽, 노션 템플릿까지 ZIP 1개로. 예시 데이터와 초기화 양식 2종 포함.",
        "price": "$9.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/c2163c339c"),
            ("Payhip", "https://payhip.com/b/nL5NX"),
            ("Gumroad", "https://minidata.gumroad.com/l/newlywed-wedding-budget-pack"),
            ("네이버 스마트스토어 (12,900원)", "https://smartstore.naver.com/minidata_life/products/13963553809"),
        ],
        "note": "엑셀 수식 엔진 재계산 오류 0건(예시 3,253계산셀·초기화 2,626계산셀, 핵심 셀 72개 교차검증), 가이드 PDF A4 18쪽, 체크리스트 32항목. 기준일 2026-12-19. Gumroad에도 공개했습니다. 크몽은 한도가 풀리는 대로 순차 공개 예정입니다(크몽 3단 9,000원·20,000원·29,000원).",
    },
    {
        "tag": "새 자료 · 배경화면 18종 · 앱 아이콘 53종 · 설치 가이드 PDF 11쪽",
        "img": "/shop-img/cover-mobile-wallpaper-pack.jpg",
        "title": "폰 & 아이패드 배경화면 + 아이콘 세트 — 몽글 파스텔 배경화면 18종 + 앱 아이콘 53종 PNG + 3분 설치 가이드 ($5.99)",
        "desc": "한 번 받아서 사계절 내내 바꿔 끼우는 폰·아이패드 커스터마이징 풀세트. 잠금화면 시계와 아이콘을 방해하지 않도록 여백을 살려 그린 몽글 파스텔 일러스트 배경화면 12종(1170×2532 JPG: 봄·여름·가을·겨울, 윈터, 코지룸, 데스크, 별밤, 핑크 깅엄)과 아이패드 가로형 6종(2400×1800 JPG, 4:3), 같은 파스텔 팔레트와 둥근 실루엣으로 통일한 앱 아이콘 53종(512×512 투명 라운드 PNG — 카톡·문자·인스타·노션·캘린더·유튜브·네이버·배민·당근·무신사·올리브영·토스·은행·카드·주식·음악·게임·지도·날씨·건강 등)이 들어 있습니다. 아이폰·아이패드 배경화면 설정법과 iOS 단축어로 앱 아이콘 바꾸는 방법을 그림으로 담은 3분 설치 가이드 PDF 11쪽, 아이콘·배경화면 목록과 라이선스 안내까지 ZIP 1개로 받습니다. 실물 파일은 JPG·PNG·PDF이며, 아이콘은 각 브랜드 공식 로고가 아닌 미니데이터 오리지널 글리프입니다.",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/0e5cadd351"),
            ("Payhip", "https://payhip.com/b/9M7gN"),
            ("네이버 스마트스토어 (9,900원)", "https://smartstore.naver.com/minidata_life/products/13963515703"),
            ("Gumroad", "https://minidata.gumroad.com/l/monggle-phone-ipad-wallpaper-icon-pack"),
        ],
        "note": "아이폰 iOS 14 이상 · 아이패드 iPadOS 14 이상(아이콘은 단축어 방식). 배경화면 JPG는 안드로이드에서도 사용할 수 있습니다. 개인 기기 사용 전용이며 재배포·재판매·상품 제작·AI 학습 제공은 금지입니다. Gumroad는 가이드 PDF 1개 + ZIP 6개 파트 + README ZIP으로 나눠 업로드되어 있습니다. 크몽은 한도가 풀리는 대로 공개 예정입니다.",
    },
    {
        "tag": "새 자료 · 썸네일 30종 · 투명 에셋 43종 · PDF 19쪽",
        "img": "/shop-img/cover-shorts-thumbnail.jpg",
        "title": "릴스·쇼츠 썸네일 & 자막 템플릿 팩 — 3초 훅 썸네일 30종 + 투명 에셋 43종 + 카피 공식 30선 ($5.99)",
        "desc": "부업·쇼츠 크리에이터와 유튜버가 바로 꺼내 쓰는 고클릭률 썸네일 템플릿. 세로형 3초 훅 썸네일·오프닝 프레임 15종(1080×1920 PNG)과 유튜브 가로형 썸네일 15종(1280×720 PNG)을 재테크·부업·일상브이로그·리뷰·꿀팁·테크·정보 5개 카테고리로 담았습니다. 투명 PNG 에셋 43종(자막 바 8 · 말풍선 6 · 강조 스티커 8 · 화살표 6 · 숫자 배지 10 · 보너스 5)과 3초 훅 카피 공식 30선 & 캡컷·미리캔버스 적용 가이드 PDF 19쪽(안전 영역·권장 글자 크기·A/B 테스트 체크리스트)까지 한 번에 받습니다. ZIP 4개 파트로 나눠 업로드되어 있습니다.",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/b38a7a9826"),
            ("Payhip", "https://payhip.com/b/r6aki"),
            ("네이버 스마트스토어 (9,900원)", "https://smartstore.naver.com/minidata_life/products/13963506737"),
            ("Gumroad", "https://minidata.gumroad.com/l/reels-shorts-thumbnail-subtitle-pack"),
        ],
        "note": "재테크·부업·일상브이로그·리뷰·꿀팁·테크·정보 5개 카테고리. 모든 파일은 미니데이터가 직접 제작했고, 개인·상업 채널(브랜드·기업 포함)에서 사용할 수 있습니다. Gumroad에는 ZIP 4개 파트로 나눠 업로드되어 있습니다. 크몽은 한도가 풀리는 대로 순차 공개 예정입니다.",
    },
    {
        "tag": "새 자료 · 실제 당첨 후기 · PDF 40쪽 · 엑셀 6시트",
        "img": "/shop-img/cover-uiwang-skview.jpg",
        "title": "의왕역 SK VIEW 특공 84m² 실제 당첨 팩 — 신혼부부 특별공급 가이드북 PDF 40쪽 + 자격·눈치싸움·자금조달 엑셀 6시트 ($9.99)",
        "desc": "2026년 7월 의왕역 SK VIEW 신혼부부 특별공급 84m² 실제 당첨 경험(통장납입 + 눈치싸움)에서 출발한 실전 키트. A4 40쪽 가이드북에 실제 당첨 타임라인(07-10 공고 → 07-20 접수 → 07-29 발표 → 08-10~13 계약), 2026 특공 6유형(신혼부부·생애최초·신생아·다자녀·노부모·기관추천)과 소득 3단계, 7개 타입 공급·가격·특공 경쟁률(84A 6.38 : 1 · 84B 3.62 : 1 · 84C 0.88 : 1), 84m² 10.9억 계약금 10%·중도금 60%(이자후불제 40% 알선대출)·잔금 30%와 LTV 40%·DSR 40%·스트레스 3% 계산, 의왕시 입지·개발(GTX-C·인동선·월판선)과 리스크, 부적격 0순위 방지 12함정, Q&A 12, 부록 A~I를 담았습니다. 엑셀 6시트(01 특공자격 판정 · 02 눈치싸움 타입분석 · 03 자금조달 시뮬레이터 · 04 중도금 일정표 · 05 소득·자산 기준표 · 06 부적격 체크리스트 58항목) 수식 169개, 부적격 방지 체크리스트 PDF 6쪽, 노션 템플릿, PREMIUM 실전 워크시트 PDF 5쪽 포함.",
        "price": "$9.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/f52fc7bf52"),
            ("Payhip", "https://payhip.com/b/hOeHG"),
            ("Gumroad", "https://minidata.gumroad.com/l/uiwang-skview-special-supply-winner-pack-2026"),
        ],
        "note": "실제 경험은 신혼부부 특별공급·2026년 혼인신고한 27세 직장인·84m² 당첨·통장납입+눈치싸움까지이며, 동·호수·세부 타입·소득 수치는 싣지 않았습니다. 엑셀 수식 169개 재계산 오류 0건, 가이드북 목차 35/35 일치. 네이버 스마트스토어(12,900원)에도 판매중입니다. 크몽에는 3단(12,000원·24,000원·39,000원)으로 심사 제출(#954306, 2026-12-20, 승인 대기)했습니다. Gumroad에도 공개했습니다.",
    },
    {
        "tag": "새 자료 · 캘리그라피 50종 · 투명 PNG 100파일",
        "img": "/shop-img/cover-calligraphy-50.jpg",
        "title": "감성 캘리그라피 50종 — 투명 PNG 에셋 팩 (한국어 30 + 영문 필기체 20 · $9.99)",
        "desc": "손글씨 감성을 그대로 꺼내 쓰는 고해상도 투명 PNG 50종. 한국어 캘리그라피 30종(붓글씨·펜글씨·감성 손글씨)과 영문 필기체 20종(Copperplate·Modern Script)을 블랙·화이트 2가지 버전 100파일로 담았습니다. 3000×3000 / 2400×1600px RGBA, 알파 채널 100% 투명 배경. 다꾸(굿노트·노타빌리티·프로크리에이트), 인스타 카드뉴스, 유튜브 썸네일, 머그컵·굿즈, 포스터·엽서·청첩장까지. 활용 가이드 PDF(한국어·영문 9쪽) 포함. PREMIUM 구성에는 골드·컬러 바리에이션 100파일과 배경 템플릿 10종, 상업적 라이선스 가이드가 더해집니다.",
        "price": "$9.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/c94319af51"),
            ("Payhip", "https://payhip.com/b/uzHbg"),
            ("Gumroad", "https://minidata.gumroad.com/l/editorial-calligraphy-50"),
        ],
        "note": "블랙·화이트 100 PNG + 활용 가이드 PDF. 한국어 30종은 3000×3000px, 영문 필기체 20종은 2400×1600px RGBA 투명 PNG. 모든 폰트 SIL OFL 상업 이용 가능. 크몽은 한도가 풀리는 대로 순차 공개 예정입니다(크몽 3단 12,000원·24,000원·39,000원).",
    },
    {
        "tag": "새 자료 · 고단가 1호 · 엑셀 6시트 · PDF 48쪽",
        "img": "/shop-img/cover-seller-profit.jpg",
        "title": "셀러·1인사업자 마진·ROAS·부가세/종소세 통합 손익 대시보드 + 절세 실전 팩 ($14.99)",
        "desc": "스마트스토어·쿠팡·오픈마켓·자사몰 1인 셀러의 진짜 순마진을 계산하는 엑셀 6시트(01 대시보드 KPI·차트 4종, 02 상품별 마진계산기(건당 순마진·최저 판매가·목표 마진 판매가·BEP 판매량), 03 광고 ROAS 시뮬레이터(BEP ROAS·목표 ROAS·적자 경보·허용 CPA), 04 월별 매출매입장 500행, 05 부가세·종소세 예측(일반/간이 선택형·2026 누진세율 8단계·월 세금 통장 적립), 06 사용가이드·세율기준)과 A4 48쪽 가이드북(2025.6 스마트스토어 개편·Npay 요율, 쿠팡 VAT 별도 함정, 마진 공식, Before/After 3사례, 절세 10, 체크리스트·FAQ 15), 빠른 시작 PDF 8쪽, 원가수수료 시뮬레이터·부가세/종소세 월별 적립 계산기 엑셀, 세무정산 체크리스트 팩 PDF 13쪽, 노션 CSV를 한 번에 드립니다.",
        "price": "$14.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/f7d4c05639"),
            ("Payhip", "https://payhip.com/b/j1Ybp"),
            ("Gumroad", "https://minidata.gumroad.com/l/seller-profit-roas-tax-pack"),
        ],
        "note": "수식 엔진 재계산 오류 0건(예시 2,324수식·빈양식 포함), 가이드북 A4 48쪽 목차 100개 항목 페이지 번호 100% 일치. 기준일 2026-12-19. 크몽은 한도가 풀리는 대로 순차 공개 예정입니다(크몽 3단 19,000원·39,000원·59,000원).",
    },
    {
        "tag": "새 자료 · PDF 44쪽 · 엑셀 6시트 · 임장 체크리스트",
        "img": "/shop-img/cover-realestate.jpg",
        "title": "2026~2027 부동산 매매·전세·임장 권리분석 & DSR·대출·취득세 자동 계산 올인원 팩 ($14.99)",
        "desc": "등기부등본 갑구·을구 판독과 실전 사례 6개, 전세사기 7대 위험 신호, HUG 전세반환보증 2026 가입 조건(90%·126% 룰), 매매·전세 필수 특약 25선, 잔금·소유권이전등기 타임라인, 임장 동선과 질문 25선을 담은 A4 44쪽 가이드북. 엑셀 6시트(01 자금계획 대시보드 · 02 DSR·대출한도·상환계산기(만기 30/40/50년, 스트레스 DSR) · 03 취득세·중개보수·부대비용(생애최초·다주택·국민주택채권) · 04 전세 안전진단·단지비교 20곳 · 05 임장 체크리스트 42항목 · 06 세율기준). 임장 체크리스트 A4 4쪽, 특약 25선 복붙용, PREMIUM 보너스로 갭투자·월세 수익률 시뮬레이터와 계약·잔금·등기 타임라인 팩 PDF 8쪽이 들어 있습니다.",
        "price": "$14.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/5421521dbc"),
            ("Payhip", "https://payhip.com/b/legF7"),
            ("Gumroad", "https://minidata.gumroad.com/l/korea-real-estate-buyer-jeonse-kit-2026"),
        ],
        "note": "수식 엔진 재계산 오류 0건(샘플·빈 양식), 핵심 셀 121개 교차검증 통과. 가이드북 목차 32개 항목 페이지 번호 본문 일치 32/32. 기준일 2026-12-18. 크몽은 심사 제출 후 공개 예정입니다.",
    },
    {
        "tag": "새 자료 · PDF 74쪽 · 엑셀 라이브러리 5시트",
        "img": "/shop-img/cover-ai-prompts-150.jpg",
        "title": "직장인·프리랜서 AI 실무 프롬프트 150선 & 보고서·메일·엑셀 자동화 치트키 팩 ($5.99)",
        "desc": "업무에서 바로 복붙하는 AI 프롬프트 150선(A4 74쪽 가이드북 PDF, 목차·북마크). 7개 카테고리(보고서·기획서 24, 이메일·메신저 22, 회의록·요약 20, 엑셀·구글시트 26, 데이터 요약·분석 20, 영어 비즈니스 20, 이직·면접·커리어 18)와 Before/After 실전 예시 7종, 프롬프트 잘 쓰는 5가지 규칙, 지시어 30, 검수 체크리스트. 엑셀 프롬프트 라이브러리 5시트(필터·★즐겨찾기·사용횟수·카테고리 통계·변수 치환기·30일 체크리스트), 복붙용 마크다운 150선, 노션 CSV, 보너스로 30일 AI 업무 자동화 체크리스트 PDF 4쪽과 보고서 골격 8종·이메일 템플릿 20선·엑셀 함수 치트시트 30.",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/b3229c6970"),
            ("Payhip", "https://payhip.com/b/yu3tJ"),
            ("Gumroad", "https://minidata.gumroad.com/l/ai-work-prompts-150-pack"),
        ],
        "note": "엑셀 수식 1,465셀 계산 오류 0건, 가이드북 74쪽 목차·150개 코드 일치. 크몽에는 '직장인 AI 실무 프롬프트 150선 자동화 팩'으로 3단 심사 제출(#948457).",
    },
    {
        "tag": "새 자료 · 엑셀 16시트 · 플래너 PDF 32p",
        "img": "/shop-img/cover-habit-tracker-2027.jpg",
        "title": "2027 새해 목표·습관 트래커 & 루틴 대시보드 올인원 팩 ($5.99)",
        "desc": "2027년 1~12월 실제 달력과 공휴일 24일을 반영한 목표·습관 트래커. 엑셀 대시보드(대시보드 KPI 5종·카테고리별 막대 차트·월별 달성률 차트·15개 습관 x 12개월 히트맵, 연간 트래커, 01~12월 월간 시트 12개(체크 드롭다운·COUNTIF 달성률·조건부 서식), 설정, 2027 달력) 16시트와 하이퍼링크 플래너 PDF 32페이지(2027 한눈에, 올해의 목표, 분기 로드맵, 연간 습관 트래커, 월간 12장, 주간 루틴 12장, 분기 리뷰 · 내부 링크 427개), A4 인쇄용 PDF 16페이지, 사용 가이드 PDF 8페이지.",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/cdc05a0fc6"),
            ("Payhip", "https://payhip.com/b/JtlTw"),
            ("Gumroad", "https://minidata.gumroad.com/l/2027-habit-goal-tracker-dashboard"),
        ],
        "note": "빈 템플릿과 예시 버전(체크 1,836개 · 달성률 67.1%) 두 종을 함께 드립니다. 수식 엔진으로 전 셀을 계산해 오류 0건을 확인했습니다. 엑셀 2016 이상 / Microsoft 365 권장.",
    },
    {
        "tag": "새 자료 · 엑셀 시트 5종 · PDF 10쪽",
        "img": "/shop-img/cover-budget-dashboard-2026.jpg",
        "title": "2026 월급·생활비·자산관리 올인원 엑셀 대시보드 (2026년판 · $5.99)",
        "desc": "노란 칸만 입력하면 2026년 1~12월 수입·지출·저축이 자동 집계되는 엑셀 가계부(2026년판). 대시보드(KPI 9종·월별 요약·카테고리별 지출·예산 상태·막대/도넛 차트), 600행 월별 가계부(드롭다운 5종·날짜를 넣으면 월 자동 계산), 고정비·구독 점검표(월 합계·연 환산·해지 절감액), 순자산·목표 트래커(비상금·저축·순자산 달성률·추이 그래프), 설정 시트로 구성. 예시 데이터 버전과 빈 초기화 버전 2종 + A4 10쪽 사용설명서 PDF. 2027년 목표·습관은 별도 상품(2027 트래커)으로 이어집니다.",
        "price": "$5.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/378704c275"),
            ("Payhip", "https://payhip.com/b/IiAck"),
            ("Gumroad", "https://minidata.gumroad.com/l/budget-dashboard-multiyear"),
        ],
        "note": "예시 버전은 가상 인물의 2026년 1~12월 544건 거래 기록입니다. 두 버전 모두 수식 엔진으로 전 셀을 계산해 오류 0건을 확인했습니다. 엑셀 2016 이상 / Microsoft 365 권장. Gumroad에는 연도 선택형(2024~2035) 다년도 판(1,200행·설명서 9쪽)이 $5.99로 공개되어 있습니다.",
    },
    {
        "tag": "새 자료 · PDF 32쪽 · 엑셀 4종",
        "img": "/shop-img/cover-career-jump-2026.jpg",
        "title": "경력직 이직·연봉협상·면접 올인원 키트 (2026판 · $6.99)",
        "desc": "지원 대상 선별부터 퇴사 인수인계까지 4주 실행 키트(2026판). 성과 수치화 공식(B-AAM)과 직군별 Before/After 12선, 면접 빈출 30문항의 90초 답변 프레임, 총보상(TC) 3년 비교와 카운터오퍼 스크립트 4종을 32쪽 PDF에 담았습니다. 지원현황 트래커·오퍼 비교 시뮬레이터·실수령액 계산기·면접 30문항 준비표 엑셀 4시트 포함. 표지·미리보기 2026-12-18 리디자인.",
        "price": "$6.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/865e117ce6"),
            ("Payhip", "https://payhip.com/b/pgnm0"),
        ],
        "note": "4대보험·소득세는 2025~2026년 제도 기준 근사식이고, 본문 오퍼 A·B·C 금액은 계산 예시입니다. 노무·세무 자문이 아닙니다. Payhip은 업로드 용량 때문에 PDF를 1부·2부로 나눠 올렸습니다.",
    },
    {
        "tag": "새 자료 · PDF 33쪽 · 엑셀 4종",
        "img": "/shop-img/cover-salary-defense-2026.jpg",
        "title": "직장인 월급 방어·고정비·연말정산 올인원 실전 키트 ($7.99)",
        "desc": "새는 돈을 막는 고정비 누수 진단 7단계와, 2026년 귀속 연말정산 공제 지도·월세 세액공제 17%/15%·청년월세·근로장려금·숨은 환급금 8곳·부수입 3.3% 원천징수와 5월 종합소득세까지 한 묶음으로 정리한 33쪽 PDF. 현금흐름 대시보드·구독 해지 추적·연말정산 시뮬레이션·부수입 트래커 엑셀 4종(수식 포함)과 30일 체크리스트를 함께 드립니다.",
        "price": "$7.99",
        "buy": [
            ("Payhip", "https://payhip.com/b/cHRV4"),
            ("Ko-fi", "https://ko-fi.com/s/6ca39b74e8"),
            ("Gumroad", "https://minidata.gumroad.com/l/salary-defense-tax-kit-2026"),
        ],
        "note": "세무·법률 자문이 아닙니다. 제도와 수치는 2026년 12월 18일 확인 기준이고, 본문 사례는 일반 직장인 가정 예시입니다.",
    },
    {
        "tag": "새 자료 · PDF 62쪽 · 엑셀 시트",
        "img": "/shop-img/cover-ai-sidework-playbook.jpg",
        "title": "AI 비서와 8일, 무자본 디지털 부업 5개 파이프라인 ($9.99)",
        "desc": "초기 자본 0원에서 8일 동안 실제로 세운 다섯 트랙(이모티콘·다꾸 PNG·로파이 BGM·크몽 전자책·체험단 구매평)의 규격·심사·한도 우회 기록. 본문 62쪽에 LINE 24컷 규격, Payhip 99% 멈춤의 분할 기준, Gumroad 하루 10개·크몽 하루 5건 한도, 크몽 3단 가격 실수령 계산까지. 부록으로 프롬프트 20선, 플랫폼 마스터 시트(CSV·XLSX), 7일 런칭 체크리스트를 함께 드립니다.",
        "price": "$9.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/ec291fcc26"),
            ("Payhip", "https://payhip.com/b/XeSDy"),
            ("Gumroad", "https://minidata.gumroad.com/l/ai-sidework-playbook-2026"),
        ],
        "note": "매출 0원에서 쓴 책이라 수익 인증은 없습니다. 수수료·규격·한도는 2026년 12월 확인 값이고 본문에 확인일을 적었습니다. 크몽 3단(19,000/39,000/59,000원)은 등록 준비 중입니다.",
    },
]

DBA_KITS = [
    {
        "tag": "B안 · DBA 실무",
        "title": "AI SQL 가드레일·평가 키트 ($9.99)",
        "desc": "LLM이 만든 SQL을 운영에 들이기 전에 거르는 규칙 17종, 라벨 54건, 실패사례 12건과 평가 하네스. 테스트 91개.",
        "price": "$9.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/7995483375"),
            ("Payhip", "https://payhip.com/b/K2oik"),
            ("Gumroad", "https://minidata.gumroad.com/l/ai-sql-guardrail-eval-kit"),
        ],
        "note": "",
    },
    {
        "tag": "C안 · DBA 실무",
        "title": "DBA 첫 90일 SOP·인수인계 키트 ($7.99)",
        "desc": "SOP 20종, 야간 런북 12종, 진단 SQL 60개. 새 DB를 넘겨받는 첫 90일을 체크리스트로.",
        "price": "$7.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/54f4ee7d41"),
            ("Payhip", "https://payhip.com/b/Cx9Vj"),
            ("Gumroad", "https://minidata.gumroad.com/l/dba-first-90-days-sop-handover-kit"),
        ],
        "note": "",
    },
    {
        "tag": "Ko-fi · 실습팩",
        "title": "DBA 실습팩 + Oracle 진단 SQL 20선",
        "desc": "실무에서 실제로 돌리는 진단 쿼리 20개와 기대 결과, 실습용 팩. 무료 웹 도구와 같은 기준으로 정리했습니다.",
        "price": "Ko-fi",
        "buy": [
            ("실습팩", "https://ko-fi.com/s/49cace8326"),
            ("진단 SQL 20선", "https://ko-fi.com/s/8dc31f8af8"),
        ],
        "note": "",
    },
    {
        "tag": "Payhip · 노션",
        "title": "DBA 이직·면접 노션 템플릿 ($19.99)",
        "desc": "이직 준비·면접·연봉 협상 트래커를 노션에 그대로 복제하는 템플릿. Payhip 스토어에서 판매 중.",
        "price": "$19.99",
        "buy": [("Payhip 스토어", PAYHIP)],
        "note": "",
    },
]

AUDIO = [
    {
        "tag": "신작 · Ko-fi · Payhip · Gumroad · 네이버 스마트스토어",
        "title": "Midnight Desk — 수면·집중용 로파이 & 앰비언트 루프팩 Vol.1 ($7.90)",
        "desc": "햇살 드는 창가 책상, iced latte, 민트빛 헤드폰. 잠·공부·집중·카페를 위한 따뜻한 인스트루멘탈 6곡(16:34). 전곡 −14 LUFS / −1.5 dBTP 이하 마스터, 0.5초 페이드인 / 2.8초 페이드아웃, MP3 320 kbps·48 kHz 스테레오. 30초 프리뷰 6곡 + 2030 감성 커버 2종 + 트랙리스트·라이선스 가이드(KR/EN PDF).",
        "price": "$7.90 · 9,900원",
        "img": "/shop-img/cover-midnight-desk.jpg",
        "audio": [
            ("01", "Rainy Window Study", "/shop-audio/midnight-desk-01_rainy_window_study.mp3"),
            ("02", "Warm Rhodes 2AM", "/shop-audio/midnight-desk-02_warm_rhodes_2am.mp3"),
            ("03", "Quiet Library Tape", "/shop-audio/midnight-desk-03_quiet_library_tape.mp3"),
            ("04", "Soft Cafe Vinyl", "/shop-audio/midnight-desk-04_soft_cafe_vinyl.mp3"),
            ("05", "Deep Sleep Cloud", "/shop-audio/midnight-desk-05_deep_sleep_cloud.mp3"),
            ("06", "Dawn Espresso", "/shop-audio/midnight-desk-06_dawn_espresso.mp3"),
        ],
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/aed890139e"),
            ("Payhip", "https://payhip.com/b/FwopY"),
            ("Gumroad", "https://minidata.gumroad.com/l/midnight-desk-lofi-ambient-loop-pack-vol1"),
            ("네이버 스마트스토어 9,900원", "https://smartstore.naver.com/minidata_life/products/13968766597"),
        ],
        "note": "MD–001 · 시리즈 Vol.1 — Daylight Café(MD–002)·Rainy Night Library(MD–003)와 3부작 세트 · 로열티프리(개인·상업·수익화 영상 OK) · Payhip·Ko-fi ZIP 4파트, Gumroad ZIP 8파트 · 스마트스토어는 주문 후 판매자센터에서 다운로드 링크 발송",
    },
    {
        "tag": "신작 · 시리즈 Vol.2 · Ko-fi · Payhip · 네이버 스마트스토어",
        "title": "Daylight Café — 아침·브런치·포커스 로파이 루프팩 Vol.2 ($7.90)",
        "desc": "해 드는 창가 브런치 테이블, 크림빛 라떼, 민트 그린 헤드폰. 아침과 브런치, 공부와 딥워크를 위한 인스트루멘탈 6곡(16:21). 전곡 −14 LUFS / −1.5 dBTP 이하 마스터, 0.5초 페이드인 / 2.8초 페이드아웃, MP3 320 kbps·48 kHz 스테레오. 30초 프리뷰 6곡 + 모닝 커버 2종 + 트랙리스트·라이선스 가이드(KR/EN PDF). 시리즈 1탄 Midnight Desk(MD–001)와 세트.",
        "price": "$7.90 · 9,900원",
        "img": "/shop-img/cover-daylight-cafe.jpg",
        "audio": [
            ("01", "Morning Sunlight Latte", "/shop-audio/daylight-cafe-01_morning_sunlight_latte.mp3"),
            ("02", "Bakery Corner Guitar", "/shop-audio/daylight-cafe-02_bakery_corner_guitar.mp3"),
            ("03", "Fresh Linen Desk", "/shop-audio/daylight-cafe-03_fresh_linen_desk.mp3"),
            ("04", "Sunday Brunch Rhodes", "/shop-audio/daylight-cafe-04_sunday_brunch_rhodes.mp3"),
            ("05", "Green Tea Terrace", "/shop-audio/daylight-cafe-05_green_tea_terrace.mp3"),
            ("06", "Afternoon Flow State", "/shop-audio/daylight-cafe-06_afternoon_flow_state.mp3"),
        ],
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/b233ee1386"),
            ("Payhip", "https://payhip.com/b/7dMJx"),
            ("네이버 스마트스토어 9,900원", "https://smartstore.naver.com/minidata_life/products/13969351338"),
        ],
        "note": "MD–002 · 아침 햇살 브런치 카페 무드(세이지 민트 + 버터 옐로우) · 시리즈 Vol.1 Midnight Desk · 완결 Vol.3 Rainy Night Library와 3부작 세트 · 로열티프리(개인·상업·수익화 영상 OK) · Payhip ZIP 4파트 / Ko-fi ZIP 8파트 · 스마트스토어는 주문 후 판매자센터에서 다운로드 링크 발송",
    },
    {
        "tag": "신작 · 시리즈 완결 Vol.3 · Ko-fi · Payhip · 네이버 스마트스토어",
        "title": "Rainy Night Library — 비 오는 밤 도서관·딥포커스 로파이 루프팩 Vol.3 ($7.90)",
        "desc": "비 내리는 밤 도서관, 호박빛 스탠드 조명, 펼친 책과 머그컵. 독서·몰입·야근·수면을 위한 인스트루멘탈 6곡(16:11). 전곡 −14 LUFS / −1.5 dBTP 이하 마스터, 0.5초 페이드인 / 2.8초 페이드아웃, MP3 320 kbps·48 kHz 스테레오. 30초 프리뷰 6곡 + 나이트 커버 3종 + 트랙리스트·라이선스 가이드(KR/EN PDF). 시리즈 1탄 Midnight Desk(MD–001)·2탄 Daylight Café(MD–002)와 3부작 세트.",
        "price": "$7.90 · 9,900원",
        "img": "/shop-img/cover-rainy-night-library.jpg",
        "audio": [
            ("01", "Rainy Night Library", "/shop-audio/rainy-night-library-01_rainy_night_library.mp3"),
            ("02", "Amber Reading Lamp", "/shop-audio/rainy-night-library-02_amber_reading_lamp.mp3"),
            ("03", "Stacks After Midnight", "/shop-audio/rainy-night-library-03_stacks_after_midnight.mp3"),
            ("04", "Wet Pavement Pages", "/shop-audio/rainy-night-library-04_wet_pavement_pages.mp3"),
            ("05", "Paper Moon Lullaby", "/shop-audio/rainy-night-library-05_paper_moon_lullaby.mp3"),
            ("06", "Closing Time Study Hall", "/shop-audio/rainy-night-library-06_closing_time_study_hall.mp3"),
        ],
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/b4c5bac941"),
            ("Payhip", "https://payhip.com/b/56wVI"),
            ("네이버 스마트스토어 9,900원", "https://smartstore.naver.com/minidata_life/products/13969491194"),
        ],
        "note": "MD–003 · 시리즈 완결 Vol.3 — 비 오는 밤 도서관 무드(스모키 블루 + 미드나잇 인디고 + 웜 앰버) · 시리즈 Vol.1 Midnight Desk · Vol.2 Daylight Café와 3부작 세트 · 로열티프리(개인·상업·수익화 영상 OK) · Payhip ZIP 4파트 / Ko-fi ZIP 8파트 · 스마트스토어는 주문 후 판매자센터에서 다운로드 링크 발송",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad · 번들",
        "title": "로파이 BGM 3팩 번들 Vol.1+2+3 — 22곡 ($9.99)",
        "desc": "Vol.1 나이트 데스크 6곡 + Vol.2 비 오는 밤 6곡 + Vol.3 겨울 벽난로 10곡, 총 22곡(44분). 세 팩을 한 번에 받는 로열티프리 MP3 번들 — 커버·곡목록·라이선스 README 포함.",
        "price": "$9.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/6c57d457b1"),
            ("Payhip", "https://payhip.com/b/xlC2b"),
            ("Gumroad", "https://minidata.gumroad.com/l/lofi-bgm-bundle-vol1-2-3"),
        ],
        "note": "따로 사면 $14.97 — 번들로 $4.98 절약. Vol.3 1시간 루프 영상 → https://youtu.be/VwdcSx9I690",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "겨울 벽난로 로파이 BGM Vol.3 — 10곡 ($4.99)",
        "desc": "벽난로와 눈 내리는 카페의 겨울 로파이 10곡(약 20분). 보컬 없는 인스트루멘탈·로열티프리 MP3 ZIP — 공부·코딩·작업 배경음용.",
        "price": "$4.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/9d753b33c7"),
            ("Payhip", "https://payhip.com/b/awDql"),
            ("Gumroad", "https://minidata.gumroad.com/l/cozy-winter-fireplace-lofi-bgm-pack"),
        ],
        "note": "유튜브 1시간 루프 영상 → https://youtu.be/VwdcSx9I690",
    },
    {
        "tag": "Ko-fi · Payhip · Gumroad",
        "title": "비 오는 밤 로파이 BGM Vol.2 — 6곡 ($4.99)",
        "desc": "빗소리 카페 창가의 로파이 6곡(약 12분). 보컬 없는 인스트루멘탈·로열티프리 MP3 ZIP — 집중·공부·야간 작업용.",
        "price": "$4.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/08e12acc5f"),
            ("Payhip", "https://payhip.com/b/ZgxB1"),
            ("Gumroad", "https://minidata.gumroad.com/l/rainy-night-lofi-bgm-pack"),
        ],
        "note": "유튜브 1시간 루프 영상 → https://youtu.be/-CADV2GXwcA",
    },
    {
        "tag": "Ko-fi · Payhip",
        "title": "로파이 코딩 BGM 팩 ($4.99)",
        "desc": "보컬 없는 인스트루멘탈 6곡 + 밤 코딩 커버. 작업용 배경음으로 바로 쓰는 WAV/MP3 팩.",
        "price": "$4.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/0e07501ef7"),
            ("Payhip", "https://payhip.com/b/lgnev"),
        ],
        "note": "유튜브에 1시간 루프 영상도 올려 두었습니다 → https://youtu.be/mCdLJpcQ8Bo",
    },
    {
        "tag": "Ko-fi · Payhip · 번들",
        "title": "로파이 BGM 번들 Vol.1 + Vol.2 — 12곡 ($7.99)",
        "desc": "Vol.1 코딩 BGM 6곡 + Vol.2 비 오는 밤 6곡, 총 12곡(약 24분). 두 팩을 한 번에 받는 로열티프리 번들.",
        "price": "$7.99",
        "buy": [
            ("Ko-fi", "https://ko-fi.com/s/b805fb49ab"),
            ("Payhip", "https://payhip.com/b/K7IcX"),
        ],
        "note": "Vol.1·Vol.2를 따로 사면 $9.98 — 번들로 $2 절약.",
    },
]
# MD series trilogy — Vol.1 Midnight Desk · Vol.2 Daylight Café · Vol.3 Rainy Night Library
LOFI_SERIES = [AUDIO[0], AUDIO[1], AUDIO[2]]
AUDIO_OTHER = AUDIO[3:]


FREE = [
    {
        "tag": "무료 · $0 · 2027 체험판",
        "title": "2027 무료 체험판 3종 — 캘린더 1월·습관 트래커·미니 가계부",
        "desc": "2027년 1월 아기자기 몽글 캘린더(A4 1p, 실제 2027 달력·신정·음력) + 무료 전용 목표 스티커 4종 PNG + 1월 습관 트래커 XLSX(8습관·달성률 자동) + 미니 가계부 XLSX(1월 50행·수입/지출/이체/환불·저축률 자동). 각 파일에 유료판 비교표와 구매 링크 포함.",
        "price": "$0",
        "img": "/shop-img/cover-free-samples-2027.jpg",
        "buy": [
            ("Ko-fi에서 받기", "https://ko-fi.com/s/82ee2e4316"),
            ("Payhip에서 받기", "https://payhip.com/b/oGqBR"),
        ],
        "note": "가입 없이 내려받습니다. 유료 풀버전(각 $5.99)은 파일 안 링크와 Payhip 30% 쿠폰 LAUNCH30으로 이어집니다. 캘린더 캐릭터는 AI 생성 이미지를 기반으로 직접 편집·조판했습니다.",
    },
    {
        "tag": "무료 · $0",
        "title": "PostgreSQL VACUUM 미니 랩 (무료 ZIP)",
        "desc": "docker compose up 한 번으로 PostgreSQL 16.2를 띄우고, 20만 행에 12패스 UPDATE를 돌려 진짜 bloat를 만든 뒤 기본·튜닝 autovacuum을 같은 부하로 비교합니다. 원자료 CSV·로그·차트 스크립트·참조 실행 결과까지 ZIP 하나에.",
        "price": "$0",
        "buy": [
            ("Ko-fi에서 받기", "https://ko-fi.com/s/d5a2a67d9c"),
            ("Payhip에서 받기", "https://payhip.com/b/Maopr"),
            ("Gumroad에서 받기", "https://minidata.gumroad.com/l/free-postgresql-vacuum-mini-lab"),
        ],
        "note": "가입 없이 내려받습니다. 자료 본문은 한국어, 코드·SQL·CLI는 영문입니다.",
    },
    {
        "tag": "무료",
        "title": "DBA 웹 미니툴 7종",
        "desc": "SQL 위험 패턴 진단기 · 테이블·인덱스 용량 계산기 · 개인정보 마스킹 테스트기 · 복합 인덱스 컬럼 순서 추천기 · PostgreSQL 실행계획 병목 분석기 · autovacuum·bloat 계산기 · 락·데드락 대기 체인 진단기. 설치 없이 브라우저에서만 돌아갑니다.",
        "price": "무료",
        "buy": [("/tools/ 열기", "/tools/")],
        "note": "서버로 아무것도 보내지 않습니다.",
    },
    {
        "tag": "무료",
        "title": "부업 PDF 2종 (22쪽)",
        "desc": "직장인 AI 부업 프롬프트 10선(14쪽) + 무자본 부수입 실행 체크리스트(8쪽). 가입 없이 바로 다운로드.",
        "price": "무료",
        "buy": [("/lead/ 열기", "/lead/")],
        "note": "",
    },
]

# LINE 판매 중 캐릭터 쇼케이스 (2026-12-18 작가 페이지 기준 44세트 중 대표 15종)
SHOWCASE = [
    ("popo", "포포", "더스티 블루 아기 펭귄"),
    ("dalkong", "달콩이", "연샌드빛 아기 수달"),
    ("ttotto", "또또", "찹쌀떡 아기 판다"),
    ("moongsil", "뭉실이", "몽글 아기 토끼"),
    ("mallangi", "말랑이", "버터크림 아기 고양이"),
    ("bokdol", "복돌이", "리액션 24컷"),
    ("chapssal", "찹쌀이", "병맛 무표정 펜낙서"),
    ("dotnyang", "도트냥", "레트로 픽셀 고양이"),
    ("siru", "시루", "말랑 시바견"),
    ("mungchi", "뭉치", "낙서강아지 리액션"),
    ("jelly", "젤리", "직장인 젤리곰"),
    ("pogi", "포근이", "폭신폭신 아기양"),
    ("bamtol", "밤톨이", "도토리 아기 고슴도치"),
    ("dotori", "도토리", "아기 다람쥐"),
    ("pengu", "펭구", "포동포동 아기펭귄"),
]

CHANNELS = [
    ("인스타그램", "@minidata_life", "카드뉴스·릴스로 부업 기록", INSTA),
    ("유튜브", "@eirynic", "로파이·믹스 음악 채널", YOUTUBE),
    ("GitHub", "@jjm14ggd-max", "db-doctor 등 공개 랩 3종", GITHUB),
    ("피클", "초대 링크", "이 채널을 굴리는 AI 비서", PICKLE),
]

CSS = """
<style>
  .shop-hero{padding:34px 0 8px}
  .shop-hero h1{margin:0 0 12px; font-size:clamp(30px,7.2vw,46px); line-height:1.16; letter-spacing:-.03em; font-weight:900}
  .shop-hero h1 em{font-style:normal; color:var(--accent, #ffd21e)}
  .shop-hero p{margin:0 0 18px; color:var(--muted); font-size:15.5px; line-height:1.75; max-width:44em}
  .quick{display:flex; flex-wrap:wrap; gap:8px; margin:0 0 8px; padding:0; list-style:none}
  .quick a{display:inline-flex; align-items:center; gap:6px; font-size:12.5px; font-weight:800; text-decoration:none;
    padding:8px 12px; border-radius:99px; border:1px solid var(--line, #2a2d34); background:var(--surface, #15171b); color:var(--fg)}
  .quick a b{color:var(--accent, #ffd21e); font-weight:900}
  .shop-sec{padding:26px 0 4px}
  .shop-sec > h2{font-size:19px; letter-spacing:-.02em; margin:0 0 4px; font-weight:900}
  .shop-sec > p.sec-sub{margin:0 0 14px; color:var(--muted); font-size:13.5px}
  .pgrid{display:grid; grid-template-columns:1fr; gap:12px}
  @media(min-width:720px){.pgrid{grid-template-columns:1fr 1fr}}
  .pcard{display:flex; flex-direction:column; gap:9px; padding:16px 16px 14px; border-radius:16px;
    border:1px solid var(--line, #2a2d34); background:var(--surface, #15171b);
    transition:transform .22s ease, border-color .22s ease, box-shadow .22s ease}
  @media (hover:hover){.pcard:hover{transform:translateY(-3px); border-color:var(--accent-line, #2a2d34);
    box-shadow:0 18px 40px -24px rgba(0,0,0,.5)}}
  .pcard.has-cover{padding-top:0; overflow:hidden}
  .pcard .pcover{display:block; margin:0 -16px 4px; aspect-ratio:16/9; overflow:hidden;
    background:#0b1020; border-bottom:1px solid var(--line, #2a2d34)}
  .pcard .pcover img{display:block; width:100%; height:100%; object-fit:cover;
    transition:transform .5s cubic-bezier(.2,.7,.2,1)}
  @media (hover:hover){.pcard:hover .pcover img{transform:scale(1.035)}}
  .pcard .ptag{font-size:11px; font-weight:900; letter-spacing:.06em; color:var(--accent, #ffd21e); text-transform:uppercase}
  .pcard h3{margin:0; font-size:16.5px; line-height:1.35; letter-spacing:-.02em; font-weight:800}
  .pcard p.d{margin:0; font-size:13.5px; line-height:1.65; color:var(--muted)}
  .pcard .price{font-size:13px; font-weight:900; color:var(--fg)}
  .pcard .buys{display:flex; flex-wrap:wrap; gap:7px; margin-top:2px}
  .pcard .buys a{display:inline-flex; align-items:center; justify-content:center; gap:5px; font-size:12.5px; font-weight:800; text-decoration:none;
    min-height:44px; padding:10px 14px; border-radius:10px; background:var(--accent, #ffd21e); color:#14140f}
  .pcard .buys a.ghost{background:transparent; color:var(--fg); border:1px solid var(--line, #2a2d34)}
  .pcard .note{margin:0; font-size:12px; line-height:1.6; color:var(--muted); opacity:.9}
  .pcard .paudio{display:grid; gap:5px; margin:2px 0 0; padding:10px 11px; border-radius:12px; border:1px solid var(--line, #2a2d34); background:rgba(255,255,255,.03)}
  .pcard .paudio .pa-h{margin:0 0 2px; font-size:11px; font-weight:900; letter-spacing:.04em; color:var(--accent, #ffd21e)}
  .pcard .pa-row{display:grid; grid-template-columns:22px 1fr auto; align-items:center; gap:7px}
  .pcard .pa-row .pa-n{font-size:11px; font-weight:800; color:var(--muted)}
  .pcard .pa-row .pa-t{font-size:11.5px; font-weight:700; color:var(--fg); white-space:nowrap; overflow:hidden; text-overflow:ellipsis}
  .pcard .pa-row audio{height:32px; width:170px; max-width:46vw}
  @media(max-width:520px){.pcard .pa-row{grid-template-columns:22px 1fr; row-gap:2px}.pcard .pa-row audio{grid-column:2 / -1; width:100%; max-width:100%; height:40px}}
  .chans{display:grid; grid-template-columns:1fr 1fr; gap:10px; padding:0; margin:0; list-style:none}
  @media(min-width:720px){.chans{grid-template-columns:repeat(4,1fr)}}
  .chans a{display:block; padding:13px 14px; border-radius:14px; border:1px solid var(--line, #2a2d34);
    background:var(--surface, #15171b); text-decoration:none}
  .chans a strong{display:block; font-size:13.5px; font-weight:900}
  .chans a span{display:block; font-size:12px; color:var(--muted); margin-top:2px; line-height:1.5}
  .invite{display:grid; gap:10px; grid-template-columns:1fr; margin-top:12px}
  @media(min-width:720px){.invite{grid-template-columns:1fr 1fr}}
  .invite div{padding:14px 15px; border-radius:14px; border:1px dashed var(--line, #2a2d34); background:transparent}
  .invite strong{display:block; font-size:13.5px; font-weight:900; margin-bottom:3px}
  .invite p{margin:0 0 8px; font-size:12.5px; color:var(--muted); line-height:1.6}
  .invite a{font-size:12.5px; font-weight:800}
  .show{display:grid; grid-template-columns:repeat(2,1fr); gap:10px; margin:14px 0 0; padding:0; list-style:none}
  @media(min-width:560px){.show{grid-template-columns:repeat(3,1fr)}}
  @media(min-width:860px){.show{grid-template-columns:repeat(5,1fr)}}
  .show li{margin:0}
  .show a{display:block; text-decoration:none; border-radius:16px; overflow:hidden;
    border:1px solid var(--line, #2a2d34); background:var(--surface, #15171b)}
  .show img{display:block; width:100%; aspect-ratio:1/1; object-fit:cover; background:#fffaf2}
  .show strong{display:block; font-size:13px; font-weight:900; padding:9px 10px 1px; color:var(--fg)}
  .show span{display:block; font-size:11.5px; color:var(--muted); padding:0 10px 10px; line-height:1.45}
  .show-foot{display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin:14px 0 0}
  .show-foot a{display:inline-flex; align-items:center; gap:6px; font-size:13px; font-weight:900; text-decoration:none;
    padding:11px 16px; border-radius:12px; background:var(--accent, #ffd21e); color:#14140f}
  .show-foot a.ghost{background:transparent; color:var(--fg); border:1px solid var(--line, #2a2d34)}
  .fine{margin:22px 0 0; font-size:11.5px; color:var(--muted); line-height:1.7}
  .start{display:grid; grid-template-columns:1fr; gap:10px; margin:10px 0 0}
  @media(min-width:640px){.start{grid-template-columns:repeat(2,1fr)}}
  @media(min-width:1000px){.start{grid-template-columns:repeat(4,1fr)}}
  .start a{display:block; padding:14px 15px 13px; border-radius:16px; text-decoration:none;
    border:1px solid var(--line, #2a2d34); background:var(--surface, #15171b); transition:transform .22s ease, border-color .22s ease}
  @media (hover:hover){.start a:hover{transform:translateY(-2px); border-color:var(--accent-line, #2a2d34)}}
  .start .k{display:inline-block; font-size:10.5px; font-weight:900; letter-spacing:.06em; text-transform:uppercase;
    color:var(--accent, #ffd21e); margin-bottom:6px}
  .start strong{display:block; font-size:14.5px; font-weight:900; line-height:1.35; color:var(--fg)}
  .start .p{display:block; font-size:12.5px; font-weight:800; color:var(--fg); margin-top:6px}
  .start .n{display:block; font-size:11.5px; color:var(--muted); margin-top:3px; line-height:1.5}
  .feature{display:grid; grid-template-columns:1fr; gap:14px; margin:16px 0 0}
  @media(min-width:760px){.feature{grid-template-columns:1.08fr .92fr}}
  .fbanner{display:flex; flex-direction:column; overflow:hidden; border-radius:20px;
    border:1px solid var(--line, #2a2d34); background:var(--surface, #15171b);
    transition:transform .22s ease, border-color .22s ease, box-shadow .22s ease}
  @media (hover:hover){.fbanner:hover{transform:translateY(-3px); border-color:var(--accent-line, #2a2d34);
    box-shadow:0 18px 40px -24px rgba(0,0,0,.5)}}
  .fbanner .fb-img{display:block; aspect-ratio:16/9; overflow:hidden; border-bottom:1px solid var(--line, #2a2d34); background:#0b1020}
  .fbanner .fb-img img{display:block; width:100%; height:100%; object-fit:cover}
  .fbanner .fb-body{padding:15px 17px 17px; display:flex; flex-direction:column; gap:7px}
  .fbanner .fb-k{font-size:11.5px; font-weight:900; letter-spacing:.05em; color:var(--accent, #ffd21e); text-transform:uppercase}
  .fbanner h3{margin:0; font-size:19px; line-height:1.35; letter-spacing:-.02em; font-weight:900}
  .fbanner p{margin:0; font-size:13.5px; line-height:1.65; color:var(--muted)}
  .fbanner .fb-price{display:flex; align-items:baseline; gap:8px; flex-wrap:wrap; margin-top:2px}
  .fbanner .fb-price strong{font-size:23px; font-weight:900; color:var(--fg)}
  .fbanner .fb-price s{font-size:12.5px; color:var(--muted)}
  .fbanner .fb-cta{align-self:flex-start; margin-top:4px; display:inline-flex; align-items:center; gap:6px;
    font-size:13.5px; font-weight:900; text-decoration:none; padding:10px 14px; border-radius:11px;
    background:var(--accent, #ffd21e); color:#14140f}
  .fbanner .fb-note{font-size:12px; color:var(--muted)}

  /* ── 2030 / MZ 에디토리얼 라이트 톤 (샵 전용 · 오프화이트 #F8F9FA) ── */
  .shop2030{
    --bg:#F8F9FA; --bg-soft:#F1F3F5; --surface:#FFFFFF; --surface-2:#F2F4F6;
    --line:#E5E8EB; --line-soft:#EDF0F3; --text:#191F28; --text-soft:#4E5968;
    --muted:#6B7684; --fg:#191F28; --accent:#3182F6; --accent-2:#1B64DA;
    --accent-soft:rgba(49,130,246,.10); --accent-line:rgba(49,130,246,.35);
    background:#F8F9FA; color:#191F28; word-break:keep-all;
    font-family:"Pretendard Variable", Pretendard, var(--sans);
    padding-bottom:40px;
  }
  .shop2030 .shop-hero-2030{padding:38px 0 6px}
  .shop2030 .shop-hero-2030 .eyebrow{margin:0 0 10px; font-size:12px; font-weight:800; letter-spacing:.14em; color:#3182F6; text-transform:uppercase}
  .shop2030 .shop-hero-2030 h1{margin:0 0 12px; font-size:clamp(32px,6.6vw,54px); line-height:1.12; letter-spacing:-.045em; font-weight:800; color:#191F28}
  .shop2030 .shop-hero-2030 h1 em{font-style:normal; color:#3182F6}
  .shop2030 .shop-hero-2030 .hero-lead{margin:0 0 14px; max-width:46em; color:#4E5968; font-size:15.5px; line-height:1.72}
  /* ── LAUNCH30 30% 쿠폰 안내 스트립 (2026-12-23) ── */
  .shop2030 .l30{margin:0 0 16px; padding:13px 15px 12px; border-radius:16px; background:#F1F7FF; border:1px solid #CFE2FF; display:flex; flex-direction:column; gap:6px}
  .shop2030 .l30 .l30-t{margin:0; font-size:13.5px; line-height:1.8; color:#191F28; font-weight:600; word-break:keep-all}
  .shop2030 .l30 .l30-chip{display:inline-block; margin-right:6px; padding:3px 10px; border-radius:999px; background:#3182F6; color:#FFFFFF; font-size:11.5px; font-weight:900; letter-spacing:.02em; white-space:nowrap; vertical-align:1px}
  .shop2030 .l30 .l30-t b{font-weight:900; color:#1B64DA}
  .shop2030 .l30 .l30-t s{color:#8B95A1; font-size:12px}
  .shop2030 .l30 .l30-t strong{color:#1B64DA; font-weight:900; font-size:14.5px}
  .shop2030 .l30 .l30-n{margin:0; font-size:12.5px; line-height:1.5; color:#4E5968; font-weight:600; word-break:keep-all}
  @media(max-width:420px){.shop2030 .l30{padding:12px 13px}.shop2030 .l30 .l30-t{font-size:12.5px}.shop2030 .l30 .l30-n{font-size:12px}}
  .bcard .bcoupon{margin:0; padding:5px 8px; border-radius:9px; background:#F1F7FF; border:1px solid #CFE2FF; font-size:12px; font-weight:800; line-height:1.5; color:#1B64DA; word-break:keep-all}
  .bcard .bcoupon strong{font-size:14px; font-weight:900; color:#1B64DA}
  .finbanner .finb-coupon{margin:2px 0 0; padding:6px 10px; border-radius:10px; background:#EBF3FF; border:1px solid #C6DCFF; font-size:12.5px; font-weight:800; line-height:1.55; color:#1B64DA; word-break:keep-all}
  .finbanner .finb-coupon strong{font-size:15px; font-weight:900; color:#1B64DA}
  .edibanner .edib-coupon{margin:2px 0 0; padding:6px 10px; border-radius:10px; background:#FFEDE6; border:1px solid #FFD2C2; font-size:12.5px; font-weight:800; line-height:1.55; color:#C23A1E; word-break:keep-all}
  .edibanner .edib-coupon strong{font-size:15px; font-weight:900; color:#C23A1E}
  .shop2030 .pcard .pcoupon{margin:4px 0 0; padding:5px 8px; border-radius:9px; background:#F1F7FF; border:1px solid #CFE2FF; font-size:12px; font-weight:800; line-height:1.5; color:#1B64DA; word-break:keep-all}
  .bgrid{display:grid; grid-template-columns:1fr; gap:14px}
  @media(min-width:620px){.bgrid{grid-template-columns:1fr 1fr}}
  @media(min-width:1020px){.bgrid{grid-template-columns:repeat(3,1fr); gap:14px}}
  @media(min-width:1180px){
    .bgrid{grid-template-columns:repeat(5,1fr); gap:12px}
    .bcard .bbody{padding:12px 12px 13px; gap:5px}
    .bcard h3{font-size:15px}
    .bcard .bbenefit{font-size:12px; line-height:1.55}
    .bcard .bprice strong{font-size:18px}
    .bcard .bprice span{font-size:11px}
    .bcard .bbtn{font-size:11px; min-height:32px; padding:6px 6px}
    .bcard .blabel{width:34px; font-size:10px}
  }
  .bcard{display:flex; flex-direction:column; background:#FFFFFF; border:1px solid #E5E8EB; border-radius:20px; overflow:hidden;
    box-shadow:0 1px 2px rgba(16,30,48,.04), 0 10px 28px -18px rgba(16,30,48,.18);
    transition:transform .22s ease, box-shadow .22s ease, border-color .22s ease}
  @media(hover:hover){.bcard:hover{transform:translateY(-4px); border-color:#C9D6E8; box-shadow:0 22px 44px -22px rgba(16,30,48,.28)}}
  .bcard .bcover{position:relative; display:block; aspect-ratio:16/9; overflow:hidden; background:#EEF1F5; border-bottom:1px solid #EDF0F3}
  .bcard .bcover img{display:block; width:100%; height:100%; object-fit:cover; transition:transform .5s cubic-bezier(.2,.7,.2,1)}
  @media(hover:hover){.bcard:hover .bcover img{transform:scale(1.04)}}
  .bcard .bbadge{display:inline-block; padding:3px 8px; border-radius:99px; background:#EEF1F5; color:#4E5968; font-size:10px; font-weight:800; letter-spacing:.05em; line-height:1.35}
  .bcard .bbadge.best1{background:#3182F6; color:#FFFFFF}
  .bcard .bbody{display:flex; flex-direction:column; gap:6px; padding:14px 15px 15px; flex:1}
  .bcard .bhead{display:flex; align-items:center; gap:6px; flex-wrap:wrap}
  .bcard .bk{margin:0; font-size:11.5px; font-weight:800; letter-spacing:.01em; color:#3182F6}
  .bcard h3{margin:0; font-size:16.5px; line-height:1.32; letter-spacing:-.025em; font-weight:800; color:#191F28}
  .bcard .bbenefit{margin:0; font-size:12.5px; line-height:1.6; color:#4E5968}
  .bcard .bprice{display:flex; align-items:baseline; flex-wrap:wrap; gap:6px; margin-top:2px}
  .bcard .bprice strong{font-size:20px; font-weight:800; letter-spacing:-.02em; color:#191F28}
  .bcard .bprice span{font-size:11.5px; font-weight:600; color:#6B7684}
  .bcard .bpreview{border:1px solid #E5E8EB; border-radius:12px; background:#F8F9FA; padding:7px 9px; margin-top:2px}
  .bcard .bpreview summary{cursor:pointer; font-size:11.5px; font-weight:800; color:#191F28; list-style:none; display:flex; align-items:center; gap:5px}
  .bcard .bpreview summary::-webkit-details-marker{display:none}
  .bcard .bpreview summary::after{content:"＋"; margin-left:auto; color:#3182F6; font-weight:800}
  .bcard .bpreview[open] summary::after{content:"－"}
  .bcard .bpreview .paudio{display:grid; gap:5px; margin:6px 0 0; padding:8px; border-radius:10px; border:1px solid #E5E8EB; background:#FFFFFF}
  .bcard .bpreview .pa-row{display:grid; grid-template-columns:20px 1fr; gap:2px 6px; align-items:center}
  .bcard .bpreview .pa-n{font-size:10.5px; font-weight:800; color:#6B7684}
  .bcard .bpreview .pa-t{font-size:11.5px; font-weight:700; color:#191F28; white-space:nowrap; overflow:hidden; text-overflow:ellipsis}
  .bcard .bpreview audio{grid-column:2 / -1; width:100%; height:28px}
  .bcard .bbuy{display:flex; flex-direction:column; gap:6px; margin-top:auto; padding-top:8px}
  .bcard .brow{display:flex; align-items:center; gap:6px}
  .bcard .blabel{flex:0 0 auto; display:inline-flex; align-items:center; justify-content:center; width:38px; padding:4px 0; border-radius:7px; font-size:10.5px; font-weight:800; letter-spacing:.02em}
  .bcard .blabel.kr{background:#E8F8EE; color:#0A7A3E}
  .bcard .blabel.gl{background:#EAF2FE; color:#1B64DA}
  .bcard .bbtn{flex:1; display:inline-flex; align-items:center; justify-content:center; min-height:34px; padding:7px 8px; border-radius:10px; font-size:12px; font-weight:800; text-decoration:none; line-height:1.2; white-space:nowrap}
  .bcard .bbtn.kr{background:#191F28; color:#FFFFFF}
  .bcard .bbtn.pp{background:#3182F6; color:#FFFFFF}
  .bcard .bbtn.kf{background:#FFFFFF; border:1px solid #E5E8EB; color:#191F28}
  .bcard .bbtn.gr{background:#FF90E8; color:#191F28}
  @media(hover:hover){.bcard .bbtn:hover{text-decoration:none; filter:brightness(.96)}}
  @media(max-width:400px){.bcard .bbtn{font-size:11.5px}}

  /* 라이트 톤에 맞춘 기존 섹션 오버라이드 */
  .shop2030 .quick{margin-top:18px}
  .shop2030 .quick a{background:#FFFFFF; border-color:#E5E8EB; color:#4E5968}
  .shop2030 .quick a b{color:#3182F6}
  .shop2030 .shop-sec > h2{color:#191F28; letter-spacing:-.03em}
  .shop2030 .shop-sec > p.sec-sub{color:#6B7684}
  .shop2030 .pcard{border-color:#E5E8EB; background:#FFFFFF; box-shadow:0 1px 2px rgba(16,30,48,.03)}
  .shop2030 .pcard .pcover{background:#EEF1F5}
  .shop2030 .pcard .ptag{color:#3182F6; text-transform:none; letter-spacing:.01em}
  .shop2030 .pcard h3{color:#191F28}
  .shop2030 .pcard p.d{color:#4E5968}
  .shop2030 .pcard .price{color:#191F28}
  .shop2030 .pcard .buys a{background:#3182F6; color:#FFFFFF}
  .shop2030 .pcard .buys a.ghost{background:#FFFFFF; color:#191F28; border-color:#E5E8EB}
  .shop2030 .pcard .paudio{background:#F8F9FA; border-color:#E5E8EB}
  .shop2030 .pcard .paudio .pa-h{color:#3182F6}
  .shop2030 .pcard .paudio .pa-t{color:#191F28}
  .shop2030 .fbanner{background:#FFFFFF; border-color:#E5E8EB; box-shadow:0 1px 2px rgba(16,30,48,.03)}
  .shop2030 .fbanner .fb-img{background:#EEF1F5}
  .shop2030 .fbanner .fb-k{color:#3182F6; text-transform:none; letter-spacing:.02em}
  .shop2030 .fbanner h3{color:#191F28}
  .shop2030 .fbanner .fb-price strong{color:#191F28}
  .shop2030 .fbanner .fb-cta{background:#3182F6; color:#FFFFFF}
  .shop2030 .show a{background:#FFFFFF; border-color:#E5E8EB}
  .shop2030 .show img{background:#F2F4F6}
  .shop2030 .show strong{color:#191F28}
  .shop2030 .show-foot a{background:#3182F6; color:#FFFFFF}
  .shop2030 .show-foot a.ghost{background:#FFFFFF; color:#191F28; border-color:#E5E8EB}
  .shop2030 .start a{background:#FFFFFF; border-color:#E5E8EB}
  .shop2030 .start .k{color:#3182F6}
  .shop2030 .start strong{color:#191F28}
  .shop2030 .start .p{color:#191F28}
  .shop2030 .chans a{background:#FFFFFF; border-color:#E5E8EB}
  .shop2030 .chans a strong{color:#191F28}
  .shop2030 .invite div{border-color:#D5DAE0}
  .shop2030 .fine{color:#6B7684}
  @media(min-width:1040px){.shop2030 .pgrid{grid-template-columns:repeat(3,1fr); gap:16px}}

  /* ── FINANCE 3부작 올인원 번들 히어로 배너 ── */
  .finbanner{display:grid; grid-template-columns:1fr; gap:0; margin:14px 0 18px; overflow:hidden;
    border-radius:22px; border:1px solid #D7E6FB; background:#FFFFFF;
    box-shadow:0 20px 44px -30px rgba(27,100,218,.45), 0 2px 6px rgba(25,31,40,.04)}
  @media(min-width:820px){.finbanner{grid-template-columns:minmax(0,1.02fr) minmax(0,1fr)}}
  .finbanner .finb-img{display:block; aspect-ratio:16/9; overflow:hidden; background:#EBF3FF}
  .finbanner .finb-img img{display:block; width:100%; height:100%; object-fit:cover}
  .finbanner .finb-body{padding:18px 20px 20px; display:flex; flex-direction:column; gap:8px; justify-content:center}
  .finbanner .finb-k{margin:0; font-size:11.5px; font-weight:900; letter-spacing:.03em; color:#059669}
  .finbanner h3{margin:0; font-size:clamp(20px,2.4vw,26px); line-height:1.3; letter-spacing:-.03em; font-weight:900; color:#191F28}
  .finbanner .finb-d{margin:0; font-size:13.5px; line-height:1.65; color:#4E5968}
  .finbanner .finb-price{margin:2px 0 0; display:flex; align-items:baseline; flex-wrap:wrap; gap:8px; font-size:13px; color:#4E5968}
  .finbanner .finb-price .off{display:inline-block; align-self:center; background:linear-gradient(135deg,#00C48C 0%,#059669 100%); color:#FFFFFF; border-radius:999px; padding:5px 11px; font-size:12px; font-weight:900}
  .finbanner .finb-price s{font-size:14px; color:#8B95A1}
  .finbanner .finb-price strong{font-size:27px; font-weight:900; letter-spacing:-.03em; color:#1B64DA}
  .finbanner .finb-price em{font-style:normal; font-size:12.5px; color:#4E5968; font-weight:700}
  .finbanner .finb-buys{display:flex; flex-wrap:wrap; gap:8px; margin-top:4px}
  .finbanner .finb-buys a{display:inline-flex; align-items:center; justify-content:center; min-height:40px; padding:9px 14px; border-radius:11px;
    font-size:13px; font-weight:900; text-decoration:none; line-height:1.2;
    background:#FFFFFF; color:#191F28; border:1px solid #E5E8EB}
  .finbanner .finb-buys a.pri{background:#3182F6; color:#FFFFFF; border-color:#3182F6}
  .finbanner .finb-buys a.ghost{background:#EBF3FF; color:#1B64DA; border-color:#C6DCFF}
  @media(max-width:420px){.finbanner .finb-buys a{font-size:12px; padding:9px 11px}}
  /* ── EDITORIAL 3부작 올인원 번들 히어로 배너 ── */
  .edibanner{display:grid; grid-template-columns:1fr; gap:0; margin:14px 0 18px; overflow:hidden;
    border-radius:22px; border:1px solid #F4DED4; background:#FFFFFF;
    box-shadow:0 20px 44px -30px rgba(240,80,48,.42), 0 2px 6px rgba(26,29,33,.04)}
  @media(min-width:820px){.edibanner{grid-template-columns:minmax(0,1.02fr) minmax(0,1fr)}}
  .edibanner .edib-img{display:block; aspect-ratio:16/9; overflow:hidden; background:#FCFBF7}
  .edibanner .edib-img img{display:block; width:100%; height:100%; object-fit:cover}
  .edibanner .edib-body{padding:18px 20px 20px; display:flex; flex-direction:column; gap:8px; justify-content:center}
  .edibanner .edib-k{margin:0; font-size:11.5px; font-weight:900; letter-spacing:.03em; color:#6C4DF6}
  .edibanner h3{margin:0; font-size:clamp(20px,2.4vw,26px); line-height:1.3; letter-spacing:-.03em; font-weight:900; color:#1A1D21}
  .edibanner .edib-d{margin:0; font-size:13.5px; line-height:1.65; color:#4B5160}
  .edibanner .edib-price{margin:2px 0 0; display:flex; align-items:baseline; flex-wrap:wrap; gap:8px; font-size:13px; color:#4B5160}
  .edibanner .edib-price .off{display:inline-block; align-self:center; background:linear-gradient(135deg,#FF6A45 0%,#E23E1A 100%); color:#FFFFFF; border-radius:999px; padding:5px 11px; font-size:12px; font-weight:900}
  .edibanner .edib-price s{font-size:14px; color:#8A8F9C}
  .edibanner .edib-price strong{font-size:27px; font-weight:900; letter-spacing:-.03em; color:#F05030}
  .edibanner .edib-price em{font-style:normal; font-size:12.5px; color:#4B5160; font-weight:700}
  .edibanner .edib-buys{display:flex; flex-wrap:wrap; gap:8px; margin-top:4px}
  .edibanner .edib-buys a{display:inline-flex; align-items:center; justify-content:center; min-height:40px; padding:9px 14px; border-radius:11px;
    font-size:13px; font-weight:900; text-decoration:none; line-height:1.2;
    background:#FFFFFF; color:#1A1D21; border:1px solid #E7E3DA}
  .edibanner .edib-buys a.pri{background:#F05030; color:#FFFFFF; border-color:#F05030}
  .edibanner .edib-buys a.ghost{background:#FFEDE6; color:#C23A1E; border-color:#FFD2C2}
  @media(max-width:420px){.edibanner .edib-buys a{font-size:12px; padding:9px 11px}}
</style>
"""


def _finance_bundle_banner():
    return (
        '<article class="finbanner" id="finance-bundle">'
        f'<a class="finb-img" href="{FINANCE_BUNDLE_PAYHIP}" target="_blank" rel="noopener" tabindex="-1">'
        '<img src="/shop-img/cover-finance-trilogy-bundle.jpg" '
        'alt="MINIDATA FINANCE 3부작 올인원 번들 — 연말정산부터 고정비까지, 월급 관리 3권 한 번에 (가이드북 3권 101쪽 + 엑셀 16시트 + 웹 계산기 2종) $14.90 · 19,900원" '
        'width="960" height="540"></a>'
        '<div class="finb-body">'
        '<p class="finb-k">🔥 BEST VALUE · FINANCE 3부작 올인원 번들 · 46% OFF</p>'
        '<h3>연말정산부터 고정비까지,<br>월급 관리 3권 한 번에</h3>'
        '<p class="finb-d">2027 연말정산·신혼 절세(Vol.01) + 월급 자동관리 &amp; 통장 쪼개기(Vol.02) + 고정비·구독료 누수 다이어트(Vol.03) — '
        '가이드북 PDF 3권 101쪽 + 자동 계산 엑셀 16시트(수식 944개) + 웹 계산기 2종을 한 번에.</p>'
        '<p class="finb-price"><span class="off">46% OFF</span><s>$27.70</s><strong>$14.90</strong>'
        '<em>스마트스토어 19,900원 · 정가 40,700원 → 51% OFF</em></p>'
        '<p class="finb-coupon">🎟️ Payhip 결제 화면 <b>Add coupon</b>에 <b>LAUNCH30</b> 입력 시 30% 추가 할인 → <strong>$10.43</strong></p>'
        '<div class="finb-buys">'
        f'<a class="pri" href="{FINANCE_BUNDLE_PAYHIP}" target="_blank" rel="noopener">Payhip에서 $14.90에 받기 →</a>'
        f'<a href="{FINANCE_BUNDLE_KOFI}" target="_blank" rel="noopener">Ko-fi ($14.90)</a>'
        f'<a href="{FINANCE_BUNDLE_STORE}" target="_blank" rel="noopener">네이버 스마트스토어 (19,900원)</a>'
        '<a class="ghost" href="/shop/salary_split_calc.html" target="_blank" rel="noopener">월급 자동배분 계산기 무료 →</a>'
        '<a class="ghost" href="/shop/fixed_cost_calc.html" target="_blank" rel="noopener">고정비 누수 진단기 무료 →</a>'
        '</div>'
        '</div></article>'
    )


def _editorial_bundle_banner():
    return (
        '<article class="edibanner" id="editorial-bundle">'
        f'<a class="edib-img" href="{EDITORIAL_BUNDLE_PAYHIP}" target="_blank" rel="noopener" tabindex="-1">'
        '<img src="/shop-img/cover-editorial-bundle.jpg" '
        'alt="MINIDATA EDITORIAL 3부작 올인원 번들 — 첫 줄·본문·결제 문장까지, 탈-AI 콘텐츠 3권 한 번에 (가이드북 3권 97쪽 + HTML 라이브러리 3종 + 엑셀 12시트) $14.90 · 19,900원" '
        'width="960" height="540"></a>'
        '<div class="edib-body">'
        '<p class="edib-k">✍️ BEST VALUE · EDITORIAL 3부작 올인원 번들 · 44% OFF</p>'
        '<h3>첫 줄·본문·결제 문장까지,<br>탈-AI 콘텐츠 3권 한 번에</h3>'
        '<p class="edib-d">탈(脫)-AI 인스타·블로그 콘텐츠 키트(Vol.01) + 첫 3초 후킹 100선(Vol.02) + 전환 카피 60선(Vol.03) — '
        '가이드북 PDF 3권 97쪽 + HTML 라이브러리 3종 + 엑셀 3종 12시트를 한 번에.</p>'
        '<p class="edib-price"><span class="off">44% OFF</span><s>$26.70</s><strong>$14.90</strong>'
        '<em>스마트스토어 19,900원 · 정가 38,700원 → 49% OFF</em></p>'
        '<p class="edib-coupon">🎟️ Payhip 결제 화면 <b>Add coupon</b>에 <b>LAUNCH30</b> 입력 시 30% 추가 할인 → <strong>$10.43</strong></p>'
        '<div class="edib-buys">'
        f'<a class="pri" href="{EDITORIAL_BUNDLE_PAYHIP}" target="_blank" rel="noopener">Payhip에서 $14.90에 받기 →</a>'
        f'<a href="{EDITORIAL_BUNDLE_KOFI}" target="_blank" rel="noopener">Ko-fi ($14.90)</a>'
        f'<a href="{EDITORIAL_BUNDLE_STORE}" target="_blank" rel="noopener">네이버 스마트스토어 (19,900원)</a>'
        '</div>'
        '</div></article>'
    )


EDITORIAL_SERIES = [x for x in PLAYBOOK if ("탈(脫)-AI 인스타·블로그 실전 콘텐츠 키트" in x["title"]
    or "첫 3초에 멈추게 하는 문장 100" in x["title"] or "결제 버튼을 누르게 하는 문장 60" in x["title"])][:3]


FINANCE_SERIES = [x for x in PLAYBOOK if "MINIDATA FINANCE Vol. 03" in x["title"]][:1] + [x for x in PLAYBOOK if ("MINIDATA FINANCE Vol. 02" in x["title"] or "연말정산 · 신혼부부 절세 올인원 팩" in x["title"])][:2]

LIFE_SERIES = [x for x in PLAYBOOK if "새해 인사 SNS 카드 템플릿 30종" in x["title"]][:1] + [x for x in PLAYBOOK if "MINIDATA LIFE Vol. 02" in x["title"]][:1]


def _buy_links(buys, primary_count=1):
    out = []
    for i, (label, url) in enumerate(buys):
        cls = "" if i < primary_count else " class=\"ghost\""
        out.append(f'<a{cls} href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{html.escape(label)} →</a>')
    return "".join(out)


def _desc_html(text):
    """PLAYBOOK desc의 의도된 <b>만 살리고 나머지는 이스케이프한다."""
    return html.escape(text).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")


def _cards(items, url_path):
    cards = []
    for it in items:
        note = f'<p class="note">{html.escape(it["note"])}</p>' if it.get("note") else ""
        img = it.get("img")
        if img:
            buy_url = it["buy"][0][1] if it.get("buy") else "#"
            cover = (
                f'<a class="pcover" href="{html.escape(buy_url, quote=True)}" target="_blank" rel="noopener" tabindex="-1">'
                f'<img src="{html.escape(img, quote=True)}" alt="{html.escape(it["title"])} 표지" loading="lazy" width="960" height="540">'
                "</a>"
            )
            cls = "pcard has-cover"
        else:
            cover = ""
            cls = "pcard"
        if it.get("audio"):
            pa_rows = "".join(
                f'<div class="pa-row"><span class="pa-n">{html.escape(n)}</span>'
                f'<span class="pa-t">{html.escape(t)}</span>'
                f'<audio controls preload="none" src="{html.escape(u, quote=True)}"></audio></div>'
                for n, t, u in it["audio"]
            )
            audio_html = f'<div class="paudio"><p class="pa-h">🎧 30초 미리듣기 — 실제 마스터 음원</p>{pa_rows}</div>'
        else:
            audio_html = ""
        cards.append(
            f'<article class="{cls}">'
            f'{cover}'
            f'<p class="ptag">{html.escape(it["tag"])}</p>'
            f'<h3>{html.escape(it["title"])}</h3>'
            f'<p class="d">{_desc_html(it["desc"])}</p>'
            f'<p class="price">{html.escape(it["price"])}</p>'
            + (f'<p class="pcoupon">{html.escape(it["coupon"])}</p>' if it.get("coupon") else "")
            + f'{audio_html}'
            f'<div class="buys">{_buy_links(it["buy"])}</div>'
            f'{note}'
            "</article>"
        )
    return '<div class="pgrid">' + "".join(cards) + "</div>"


def _showcase(free_url):
    lis = "".join(
        f'<li><a href="{LINE_AUTHOR}" target="_blank" rel="noopener">'
        f'<img src="/shop-img/{k}.png" alt="{html.escape(n)} 이모티콘 24컷" loading="lazy" width="360" height="360">'
        f'<strong>{html.escape(n)}</strong><span>{html.escape(d)}</span></a></li>'
        for k, n, d in SHOWCASE
    )
    return ('<ul class="show">' + lis + '</ul>'
            '<div class="show-foot">'
            f'<a href="{LINE_AUTHOR}" target="_blank" rel="noopener">LINE에서 68세트 전체 보기 →</a>'
            '<a class="ghost" href="/tools/">무료 DBA 도구 7종</a>'
            f'<a class="ghost" href="{free_url}">무료 $0 랩 받기</a>'
            '</div>'
            '<p class="sec-sub" style="margin-top:12px">위 캐릭터는 전부 직접 그린 24컷 세트입니다. '
            '카톡에서 쓰는 건 LINE 스토어, 굿노트·다꾸에 붙이는 건 Ko-fi·Payhip의 PNG 팩($3.99)입니다.</p>')


START_ITEMS = [
    ("입문 1위", "아기 북극곰 '솜이' 굿노트 스티커 24종 + A4 시트", "$3.99 · 즉시 다운로드", "투명 PNG 24종 + A4 시트 2종", "https://ko-fi.com/s/1e26280d81"),
    ("베스트", "2026 월급·생활비·자산관리 자동 가계부 엑셀 대시보드", "$5.99 · 즉시 다운로드", "엑셀 5시트 + 사용설명 PDF 10쪽", "https://ko-fi.com/s/378704c275"),
    ("신작", "AI 실무 프롬프트 150선 + 엑셀 라이브러리", "$5.99 · 즉시 다운로드", "PDF 74쪽 + 엑셀 5시트 + 노션 CSV", "https://ko-fi.com/s/b3229c6970"),
    ("할인 번들", "로파이 BGM 3팩 번들 Vol.1+2+3 — 22곡", "$9.99 · 따로 사면 $14.97", "$4.98 절약 · 44분 로열티프리", "https://ko-fi.com/s/6c57d457b1"),
    ("무료 체험", "부업 PDF 2종 (22쪽) 무료 다운로드", "무료 · 가입 없이", "AI 부업 프롬프트 10선 + 실행 체크리스트", "/lead/"),
    ("무료 도구", "DBA 웹 미니툴 7종 — 브라우저에서 바로", "무료", "SQL 진단·용량·bloat·락 진단기", "/tools/"),
    ("무료 체험판", "2027 무료 체험판 3종 — 가계부·캘린더·습관 트래커", "$0 · 즉시 다운로드", "PDF 1p + XLSX 2종 + 스티커 PNG 4종", "https://ko-fi.com/s/82ee2e4316"),
    ("무료 $0", "PostgreSQL VACUUM 미니 랩 (무료 ZIP)", "$0 · 즉시 다운로드", "docker compose로 16.2에서 바로 재현", "https://ko-fi.com/s/d5a2a67d9c"),
]


def _start_strip():
    cards = []
    for kind, title, price, note, url in START_ITEMS:
        ext = ' target="_blank" rel="noopener"' if url.startswith("http") else ""
        cards.append(
            f'<a href="{html.escape(url, quote=True)}"{ext}>'
            f'<span class="k">{html.escape(kind)}</span>'
            f'<strong>{html.escape(title)}</strong>'
            f'<span class="p">{html.escape(price)}</span>'
            f'<span class="n">{html.escape(note)}</span>'
            "</a>"
        )
    return '<div class="start">' + "".join(cards) + "</div>"


# ---------------------------------------------------------------- 2030 히어로: 주력 4종
HERO_ITEMS = [
    {
        "rank": "BEST 01",
        "kicker": "2027 연말정산 · 신혼부부 절세",
        "title": "2027 연말정산·신혼부부 절세 올인원 팩",
        "benefit": "혼인세액공제·맞벌이 월세 17%·연금저축 900만원까지 — 예상 환급액 자동 계산 엑셀 6시트 + 가이드북 38쪽.",
        "price": "$9.90",
        "coupon": "$6.93",
        "kr": "스마트스토어 14,900원",
        "img": "/shop-img/cover-yearend-tax-2027.jpg",
        "alt": "2027 연말정산·신혼부부 절세 올인원 팩 표지",
        "smartstore": "https://smartstore.naver.com/minidata_life/products/13968718708",
        "payhip": "https://payhip.com/b/xkePy",
        "kofi": "https://ko-fi.com/s/c1c0eda208",
        "gumroad": "https://minidata.gumroad.com/l/2027-yearend-tax-newlywed-pack",
    },
    {
        "rank": "BEST 02",
        "kicker": "탈(脫)-AI 인스타 · 블로그 콘텐츠",
        "title": "탈(脫)-AI 인스타·블로그 실전 콘텐츠 키트",
        "benefit": "AI 티 나는 12패턴 제거 공식 + 릴스 훅 30선 + Before/After 16쌍 + 30일 캘린더. 가이드북 35쪽·프롬프트 40선·엑셀 6시트.",
        "price": "$8.90",
        "kr": "스마트스토어 12,900원",
        "img": "/shop-img/cover-human-content-kit.jpg",
        "alt": "탈(脫)-AI 인스타·블로그 실전 콘텐츠 키트 표지",
        "smartstore": "https://smartstore.naver.com/minidata_life/products/13968762774",
        "payhip": "https://payhip.com/b/jc2VK",
        "kofi": "https://ko-fi.com/s/f5e2afac7c",
        "gumroad": "https://minidata.gumroad.com/l/de-ai-instagram-blog-content-kit",
    },
    {
        "rank": "BEST 03",
        "kicker": "Midnight Desk — LO-FI & AMBIENT VOL.1",
        "title": "Midnight Desk 로파이 & 앰비언트 루프팩 Vol.1",
        "benefit": "공부·집중·수면·카페용 따뜻한 인스트루멘탈 6곡(16:34) · MP3 320kbps · 로열티프리(개인·상업·수익화 영상 OK).",
        "price": "$7.90",
        "kr": "스마트스토어 9,900원",
        "img": "/shop-img/cover-midnight-desk.jpg",
        "alt": "Midnight Desk 로파이 & 앰비언트 루프팩 Vol.1 표지",
        "smartstore": "https://smartstore.naver.com/minidata_life/products/13968766597",
        "payhip": "https://payhip.com/b/FwopY",
        "kofi": "https://ko-fi.com/s/aed890139e",
        "gumroad": "https://minidata.gumroad.com/l/midnight-desk-lofi-ambient-loop-pack-vol1",
        "audio": AUDIO[0]["audio"],
    },
    {
        "rank": "BEST 04",
        "kicker": "커스텀 반려동물 · 커플 수채화 초상화",
        "title": "커스텀 반려동물·커플 수채화 초상화 주문권",
        "benefit": "사진 한 장이 인스타 프사·폰 배경화면 9:16 수채화로 — 스타일 6종 · 수정 2회 · 영업일 4~5일.",
        "price": "$14.90",
        "kr": "스마트스토어 19,000원",
        "img": "/shop-img/cover-custom-portrait-2026.jpg",
        "alt": "커스텀 반려동물·커플 수채화 초상화 주문권 표지",
        "smartstore": "https://smartstore.naver.com/minidata_life/products/13968802425",
        "payhip": "https://payhip.com/b/PZk2l",
        "kofi": "https://ko-fi.com/s/65e151ac33",
        "gumroad": "https://minidata.gumroad.com/l/custom-pet-couple-watercolor-portrait",
    },
    {
        "rank": "BEST 05",
        "kicker": "2027 신년 갓생 · 머니 플랜",
        "title": "2027 갓생·머니 플랜 올인원 플래너",
        "benefit": "하이퍼링크 PDF 90쪽(53주 주간 플랜·12개월 캘린더·습관 트래커) + 자동 집계 엑셀 5시트(수식 894개·차트 3종) + 빈양식·빠른 시작 가이드 8쪽.",
        "price": "$8.90",
        "kr": "스마트스토어 12,900원",
        "img": "/shop-img/cover-godsaeng-planner-2027.jpg",
        "alt": "2027 갓생·머니 플랜 올인원 플래너 표지",
        "smartstore": "https://smartstore.naver.com/minidata_life/products/13968973585",
        "payhip": "https://payhip.com/b/dDJKx",
        "kofi": "https://ko-fi.com/s/384f05273a",
        "gumroad": "https://minidata.gumroad.com/l/2027-godsaeng-money-planner-goodnotes",
    },
]


def _hero_2030():
    cards = []
    for it in HERO_ITEMS:
        audio = ""
        if it.get("audio"):
            rows = "".join(
                f'<div class="pa-row"><span class="pa-n">{html.escape(n)}</span>'
                f'<span class="pa-t">{html.escape(t)}</span>'
                f'<audio controls preload="none" src="{html.escape(u, quote=True)}"></audio></div>'
                for n, t, u in it["audio"]
            )
            audio = (
                '<details class="bpreview">'
                '<summary>🎧 30초 미리듣기 — 6곡</summary>'
                f'<div class="paudio">{rows}</div>'
                '</details>'
            )
        badge_cls = "bbadge best1" if it["rank"] == "BEST 01" else "bbadge"
        cards.append(
            '<article class="bcard">'
            f'<a class="bcover" href="{html.escape(it["payhip"], quote=True)}" target="_blank" rel="noopener" tabindex="-1">'
            f'<img src="{html.escape(it["img"], quote=True)}" alt="{html.escape(it["alt"])}" width="1280" height="720" loading="eager" fetchpriority="high"></a>'
            '<div class="bbody">'
            f'<div class="bhead"><span class="{badge_cls}">{html.escape(it["rank"])}</span>'
            f'<p class="bk">{html.escape(it["kicker"])}</p></div>'
            f'<h3>{html.escape(it["title"])}</h3>'
            f'<p class="bbenefit">{html.escape(it["benefit"])}</p>'
            f'<p class="bprice"><strong>{html.escape(it["price"])}</strong><span>{html.escape(it["kr"])}</span></p>'
            + (f'<p class="bcoupon">🎟️ <b>LAUNCH30</b> 입력 시 30% OFF → <strong>${html.escape(it["coupon"])}</strong></p>' if it.get("coupon") else "")
            + f'{audio}'
            '<div class="bbuy">'
            '<div class="brow"><span class="blabel kr">국내</span>'
            f'<a class="bbtn kr" href="{html.escape(it["smartstore"], quote=True)}" target="_blank" rel="noopener">스마트스토어</a></div>'
            '<div class="brow"><span class="blabel gl">해외</span>'
            f'<a class="bbtn pp" href="{html.escape(it["payhip"], quote=True)}" target="_blank" rel="noopener">Payhip</a>'
            f'<a class="bbtn kf" href="{html.escape(it["kofi"], quote=True)}" target="_blank" rel="noopener">Ko-fi</a>'
            + (f'<a class="bbtn gr" href="{html.escape(it["gumroad"], quote=True)}" target="_blank" rel="noopener">Gumroad</a>' if it.get("gumroad") else "")
            + '</div>'
            '</div>'
            '</div></article>'
        )
    return (
        '<section class="shop-hero shop-hero-2030" id="bestsellers">'
        '<p class="eyebrow">MINIDATA SHOP · 2030 BESTSELLER</p>'
        '<h1>지금 가장 많이 찾는<br><em>주력 5종</em></h1>'
        '<p class="hero-lead">20·30대가 실제로 담아 가는 5가지. 표지를 누르면 해외 Payhip 페이지로 열리고, '
        '아래 버튼에서 <b>국내 스마트스토어</b>와 <b>해외 Payhip·Ko-fi·Gumroad</b>를 나눠 바로 구매할 수 있어요.</p>'
        '<div class="l30" role="note">'
        '<p class="l30-t"><span class="l30-chip">🎟️ LAUNCH30 · 30% OFF</span>'
        'Payhip 결제 화면 <b>Add coupon</b>에 <b>LAUNCH30</b> 입력 → '
        '연말정산 팩 <s>$9.90</s> <strong>$6.93</strong> · FINANCE 번들 <s>$14.90</s> <strong>$10.43</strong> · EDITORIAL 번들 <s>$14.90</s> <strong>$10.43</strong></p>'
        '<p class="l30-t"><span class="l30-chip" style="background:#0E9F6E">🎁 무료 이벤트</span>'
        '<a href="/posts/2026-12-23-sticker-free-sample-free20-line66-catalog/" style="color:inherit"><b>손그림 스티커 8종 192컷(jXiGP) 선착순 10명 한정 무료(FREE20)</b></a> + '
        '마감 후에도 <a href="https://payhip.com/b/zmFWw" target="_blank" rel="noopener" style="color:inherit"><b>달이 8컷 무료 샘플(zmFWw)</b></a> 상시 무료 →</p>'
        '<p class="l30-n">📱 모바일은 PayPal 권장 · 카드 결제는 PC 브라우저에서도 가능</p>'
        '</div>'
        '<div class="bgrid">' + "".join(cards) + '</div>'
        '</section>'
    )


FEATURE = [
    {
        "kicker": "🎁 FREE · $0 · 먼저 써 보기",
        "title": "달이 아기 해달 무료 샘플 8컷 (Free Sample · $0)",
        "desc": "보송보송 크림 베이지 아기 해달 달이의 24컷 중 표정 좋은 8컷을 무료로. 740×640 투명 PNG · 가입 없이 바로 다운로드. 파일 안에 올인원 번들 링크가 들어 있습니다.",
        "price": "$0",
        "compare": "무료 · 즉시 다운로드",
        "img": "/shop-img/cover-free-sample-dari.jpg",
        "url": FREE_SAMPLE_URL,
        "cta": "Payhip에서 무료로 받기 →",
        "note": "대사 6컷 + 리액션 2컷 · READ_ME_FIRST.html + GUIDE.txt 포함",
    },
    {
        "kicker": "🔥 70% OFF · FIRST 10 BUYERS ONLY",
        "title": "올인원 카와이 스티커 번들 — 8 Packs · 192 Stickers ($9.90)",
        "desc": "뭉치·삐요·펭구·도치·파카·달이·루미·코비 8종 × 24컷 = 192장 투명 PNG(740×640). 낱개 8종을 따로 사면 $31.92 → 번들 $9.90 (70% OFF, 첫 10건 한정). Payhip 첫 10건에 실제 판매 한도를 걸어 두었습니다.",
        "price": "$9.90",
        "compare": "정가 $31.92 (8 × $3.99)",
        "img": "/shop-img/cover-bundle-allinone.jpg",
        "url": BUNDLE_URL,
        "cta": "Payhip에서 $9.90에 받기 →",
        "note": "8 ZIP · 캐릭터별 24 PNG(740×640) + START_HERE 가이드 · 즉시 다운로드",
    },
]


def _feature():
    cards = []
    for it in FEATURE:
        cards.append(
            '<article class="fbanner">'
            f'<a class="fb-img" href="{html.escape(it["url"], quote=True)}" target="_blank" rel="noopener" tabindex="-1">'
            f'<img src="{html.escape(it["img"], quote=True)}" alt="{html.escape(it["title"])}" width="960" height="540"></a>'
            '<div class="fb-body">'
            f'<p class="fb-k">{html.escape(it["kicker"])}</p>'
            f'<h3>{html.escape(it["title"])}</h3>'
            f'<p>{html.escape(it["desc"])}</p>'
            f'<p class="fb-price"><strong>{html.escape(it["price"])}</strong><s>{html.escape(it["compare"])}</s></p>'
            f'<a class="fb-cta" href="{html.escape(it["url"], quote=True)}" target="_blank" rel="noopener">{html.escape(it["cta"])}</a>'
            f'<p class="fb-note">{html.escape(it["note"])}</p>'
            '</div></article>'
        )
    return '<div class="feature">' + "".join(cards) + '</div>'


def render_shop(page, url_path):
    title = "샵 — 지금 가장 많이 찾는 주력 5종 | 미니데이터"
    desc = ("2027 새해 인사 SNS 카드 템플릿 30종(MINIDATA LIFE Vol.01, 10 레이아웃 × 3 팔레트 · PPTX 30장 + PNG 30장 + 스토리 12장 + 투명 PNG 20종), 할인 쿠폰 & 이벤트 카드 템플릿 20종(MINIDATA LIFE Vol.02), 월급 자동관리·통장 쪼개기 올인원 키트(MINIDATA FINANCE Vol.02), 2027 연말정산·신혼부부 절세 올인원 팩, 탈(脫)-AI 인스타·블로그 실전 콘텐츠 키트, "
            "Midnight Desk 로파이 6곡, 커스텀 반려동물·커플 수채화 초상화, 2027 갓생·머니 플랜 올인원 플래너 — 20·30대가 가장 많이 찾는 주력 5종과 "
            "68세트 캐릭터 스티커·다꾸·문서 템플릿·무료 도구를 한 페이지에서. 국내 스마트스토어·해외 Payhip·Ko-fi.")
    url = "https://jjm14ggd-max.github.io/shop/"

    chans = "".join(
        f'<li><a href="{html.escape(u, quote=True)}" target="_blank" rel="noopener">'
        f'<strong>{html.escape(name)}</strong><span>{html.escape(handle)}<br>{html.escape(why)}</span></a></li>'
        for name, handle, why, u in CHANNELS
    )

    hero = _hero_2030()
    show = _showcase("https://payhip.com/b/Maopr")
    start = _start_strip()
    feature = _feature()
    content = f"""
<div class="shop2030">
<div class="wrap">
  {hero}

  <section class="shop-sec" style="padding-top:14px">
    <ul class="quick">
      <li><a href="{NEWYEAR_TEMPLATE_FREE}" target="_blank" rel="noopener">2027 새해 카드 무료 샘플 <b>3장 · $0</b></a></li>
      <li><a href="{NEWYEAR_TEMPLATE_PAYHIP}" target="_blank" rel="noopener">신작 SNS 템플릿 <b>$5.99 · 30종</b></a></li>
      <li><a href="{FREE_SAMPLE_URL}" target="_blank" rel="noopener">무료 샘플 <b>8컷 · $0</b></a></li>
      <li><a href="{BUNDLE_URL}" target="_blank" rel="noopener">올인원 번들 <b>$9.90 · 70% OFF</b></a></li>
      <li><a href="{EDITORIAL_BUNDLE_PAYHIP}" target="_blank" rel="noopener">EDITORIAL 3부작 번들 <b>$14.90 · 44% OFF</b></a></li>
      <li><a href="{SMARTSTORE}" target="_blank" rel="noopener">스마트스토어 <b>미니데이터</b></a></li>
      <li><a href="{KMONG_SQL}" target="_blank" rel="noopener">크몽 <b>승인 4종</b></a></li>
      <li><a href="{LINE_AUTHOR}" target="_blank" rel="noopener">LINE 이모티콘 <b>68세트</b></a></li>
      <li><a href="{MARPPLE}" target="_blank" rel="noopener">마플샵 굿즈 <b>6종</b></a></li>
      <li><a href="{KO_FI}" target="_blank" rel="noopener">Ko-fi <b>스티커·키트</b></a></li>
      <li><a href="{PAYHIP}" target="_blank" rel="noopener">Payhip <b>스토어</b></a></li>
      <li><a href="{GUMROAD}" target="_blank" rel="noopener">Gumroad <b>글로벌</b></a></li>
      <li><a href="/lead/" target="_blank" rel="noopener">무료 PDF <b>2종</b></a></li>
      <li><a href="https://ko-fi.com/s/82ee2e4316" target="_blank" rel="noopener">2027 무료 체험판 <b>3종</b></a></li>
      <li><a href="/shop/fixed_cost_calc.html" target="_blank" rel="noopener">고정비 누수 진단기 <b>무료</b></a></li>
      <li><a href="/tools/" target="_blank" rel="noopener">무료 도구 <b>7종</b></a></li>
    </ul>
  </section>

  <section class="shop-sec" id="editorial-series">
    <h2>MINIDATA EDITORIAL — 첫 줄·본문·결제 문장 3부작 (Vol.01 · Vol.02 · Vol.03)</h2>
    <p class="sec-sub">Vol.01 <b>탈(脫)-AI 인스타·블로그 콘텐츠 키트</b>(본문), Vol.02 <b>첫 3초 후킹 문장 100선</b>(첫 줄), Vol.03 <b>전환 카피 60선</b>(결제 문장) — 가이드북 PDF 3권 97쪽 + HTML 라이브러리 3종 + 엑셀 12시트, 2026.12.22 확인 기준. 3권을 한 번에 받는 <b>올인원 번들($14.90 · 19,900원)</b>이 시리즈 맨 위에 있습니다.</p>
    {_editorial_bundle_banner()}
    {_cards(EDITORIAL_SERIES, url_path)}
  </section>

  <section class="shop-sec" id="finance-series">
    <h2>MINIDATA FINANCE — 월급·세금·고정비 올인원 시리즈 (Vol.03 · Vol.02 · Vol.01)</h2>
    <p class="sec-sub">Vol.03 <b>고정비·구독료 누수 다이어트</b>, Vol.02 <b>월급 자동관리 &amp; 통장 쪼개기</b>, Vol.01 <b>연말정산·신혼부부 절세</b> 3부작을 나란히. 가이드북 PDF + 자동 계산 엑셀 + 웹 진단기·계산기, 2026.12.22 확인 기준, 같은 브랜드 시리즈입니다. 3권을 한 번에 받는 <b>올인원 번들($14.90 · 19,900원)</b>이 시리즈 맨 위에 있습니다.</p>
    {_finance_bundle_banner()}
    {_cards(FINANCE_SERIES, url_path)}
  </section>

  <section class="shop-sec" id="life-series">
    <h2>MINIDATA LIFE — 2027 새해 인사 SNS 카드 템플릿 (Vol.01) · 할인 쿠폰 카드 (Vol.02)</h2>
    <p class="sec-sub"><b>2027 새해 인사 SNS 카드 템플릿 30종</b>(10 레이아웃 × 3 팔레트 · PPTX 편집본 30장 + 완성 PNG 30장 + 스토리 12장 + 투명 PNG 20종 + 가이드 12쪽, $5.99 · 9,900원 · 무료 샘플 3장 $0)과 광원 1개·티켓 노치 카드·4가지 톤 팔레트의 <b>할인 쿠폰 &amp; 이벤트 카드 20종</b>을 나란히. 두 세트 모두 문구만 바꿔 바로 내 채널에 올릴 수 있습니다.</p>
    {_cards(LIFE_SERIES, url_path)}
  </section>

  <section class="shop-sec" id="feature">
    <h2>🎁 무료 샘플 $0 → 대표 8종 올인원 번들 $9.90 (10건 한정)</h2>
    <p class="sec-sub">달이 아기 해달 <b>무료 샘플 8컷($0)</b>으로 먼저 써보고, 마음에 들면 8종 192컷 <b>올인원 번들 $9.90</b>(정가 $31.92 · 70% OFF · 첫 10건 한정)로 담으세요. <a href="/posts/2026-12-23-sticker-free-sample-free20-line66-catalog/"><b>🎁 선착순 10명 한정 무료 쿠폰 FREE20 이벤트 안내 →</b></a></p>
    {feature}
  </section>

  <section class="shop-sec">
    <h2>빠른 시작 — 입문·베스트·할인·무료 체험</h2>
    <p class="sec-sub">처음 오셨다면 위에서부터: $3.99 입문 스티커 → $5.99 베스트 템플릿 → 번들 할인 → 무료 체험판·무료 도구.</p>
    {start}
  </section>

  <section class="shop-sec">
    <h2>새 자료 — 캐릭터 스티커·다꾸·문서 템플릿 전체 보기</h2>
    <p class="sec-sub">전부 직접 만들고 실측한 자료입니다. 2027 새해 인사 SNS 카드 템플릿 30종(MINIDATA LIFE Vol.01, 10 레이아웃 × 3 팔레트 · PPTX 30장 + PNG 30장 + 스토리 12장 + 투명 PNG 20종 · 가이드 12쪽), 할인 쿠폰 &amp; 이벤트 카드 템플릿 20종(MINIDATA LIFE Vol.02, PPTX 20장 + PNG 20장 + 스토리 8장 + 가이드 10쪽), 고정비·구독료 누수 다이어트 키트(MINIDATA FINANCE Vol.03, 가이드북 PDF 32쪽 + 자동 트래커 엑셀 5시트·수식 365개·차트 2종 + 웹 누수 진단기 /shop/fixed_cost_calc.html), 월급 자동관리 &amp; 통장 쪼개기 올인원 키트(MINIDATA FINANCE Vol.02, 가이드북 PDF 31쪽 + 자동 계산 엑셀 5시트·수식 385개·차트 3종 + 인터랙티브 웹 계산기 /shop/salary_split_calc.html), 커스텀 반려동물·커플 수채화 초상화 주문권(사진 한 장 → 인스타 프사·폰 배경화면 9:16 완성, 스타일 6종·수정 2회·4~5일, 투명 PNG 300dpi + 배경화면 + 프로필 아이콘), 탈(脫)-AI 인스타·블로그 실전 콘텐츠 키트(AI 티 나는 12패턴과 제거 공식·릴스 3초 훅 30선·Before/After 16쌍·협찬 문장 20선·30일 캘린더, 가이드북 PDF 35쪽 + 프롬프트 40선 HTML·MD + 엑셀 6시트 수식 971셀 오류 0건), 2027 연말정산 · 신혼부부 절세 올인원 팩(2026년 귀속 기준, 혼인세액공제·맞벌이 월세·고향사랑 40%까지 반영, 가이드북 PDF 38쪽 + 자동 계산 엑셀 6시트·수식 194개 차트 2종, 오류 0건 검산), 신혼·결혼 준비 예산 &amp; 체크리스트 올인원 팩(엑셀 13시트 + 가이드 PDF 18쪽 + 체크리스트 PDF 4쪽 + 노션 템플릿), 폰 &amp; 아이패드 배경화면 + 아이콘 세트(배경 18종 + 아이콘 53종 + 3분 가이드), 릴스·쇼츠 썸네일 &amp; 자막 템플릿 팩(썸네일 30종 + 투명 에셋 43종 + 카피 공식 30선 PDF 19쪽), 의왕역 SK VIEW 특공 84m² 실제 당첨 팩, 부동산 매매·전세·임장 올인원 팩, AI 실무 프롬프트 150선, 2027 새해 목표·습관 트래커, 2026 가계부 대시보드, 경력직 이직 키트, 월급 방어·연말정산 키트, 부업 파이프라인 기록.</p>
    {_cards(PLAYBOOK, url_path)}
  </section>

  <section class="shop-sec">
    <h2>크몽에서 막 판매를 시작했습니다 (승인 4종)</h2>
    <p class="sec-sub">2026년 12월 17일자로 크몽 심사를 통과해 판매중입니다. 아래 버튼은 각 상품의 실제 크몽 판매 페이지로 바로 갑니다. 크몽은 3단 구성(STANDARD·DELUXE·PREMIUM)으로 열려 있고, 표시된 가격은 가장 낮은 단계 기준입니다.</p>
    {_cards(KMONG_KITS, url_path)}
  </section>

  <section class="shop-sec">
    <h2>지금 팔리는 캐릭터</h2>
    <p class="sec-sub">LINE 스토어에 공개된 68세트 중 대표 15종. 신작은 맨 앞에 있습니다. 눌러서 실제 스티커를 보세요. 미리캔버스(디자인허브)에도 배경·패턴·프레임 7종이 승인·판매 중입니다.</p>
    {show}
  </section>

  <section class="shop-sec">
    <h2>캐릭터 이모티콘 · 다꾸 스티커</h2>
    <p class="sec-sub">복돌이·말랑판다 포포·찹쌀이·도트냥까지. 메신저에 쓰는 이모티콘과, 굿노트에 붙이는 디지털 스티커. 맨 앞은 신작 보송보송 헤이즐넛 크림 아기 다람쥐 '콩이' 굿노트 스티커 24종, 그다음은 보송보송 파스텔 민트 아기 공룡 '디노'·보송보송 밀크 크림 아기 판다 '바오'·보송보송 캐러멜 크림 아기 레서판다 '레미'· 보송보송 피치 크림 아기 사막여우 '루미'·보송보송 소프트 그레이 아기 코알라 '코비'·보송보송 크림 베이지 아기 해달 '달이'· 보송보송 크림 화이트 아기 알파카 '파카'·크림 베이지 아기 고슴도치 '도치'·폭신한 하늘빛 아기 펭귄 '펭구'·버터 옐로우 아기 병아리 '삐요'·바닐라 크림 아기 강아지 '뭉치'·딸기 크림 아기 토끼 '모찌링'·치즈 아기 고양이 '치즈'·몽글 아기 곰 '몽글이' 스티커 24종·2027 아기자기 몽글 캘린더 & 연초 목표 세트와 2026 신년 하이퍼링크 플래너입니다.</p>
    {_cards(STICKER_PACKS, url_path)}
  </section>

  <section class="shop-sec">
    <h2>DBA 실무 키트</h2>
    <p class="sec-sub">현직 DBA가 직접 재현·측정해서 만든 키트. PostgreSQL 16.2·MySQL 8.0.43에서 돌려 본 것만 넣었습니다.</p>
    {_cards(DBA_KITS, url_path)}
  </section>

  <section class="shop-sec" id="md-series">
    <h2>minidata recordings — 로파이 MD 3부작 시리즈 (Vol.1 · Vol.2 · Vol.3)</h2>
    <p class="sec-sub">같은 레이블로 이어지는 로파이 3부작이 <b>Vol.3 Rainy Night Library</b>로 완성됐습니다. 아침 <b>Daylight Café(MD–002)</b>, 작업 <b>Midnight Desk(MD–001)</b>, 밤 <b>Rainy Night Library(MD–003)</b> — 각 6곡 × 3 = <b>18곡 · 약 49분</b>, 전권 MP3 320 kbps · −14 LUFS · 로열티프리. 각 카드에서 30초 미리듣기 6곡을 바로 재생할 수 있습니다.</p>
    {_cards(LOFI_SERIES, url_path)}
  </section>

  <section class="shop-sec">
    <h2>작업용 음악</h2>
    <p class="sec-sub">로파이·코딩 BGM. 보컬 없는 인스트루멘탈이라 방송·작업 배경음으로 쓰기 좋습니다.</p>
    {_cards(AUDIO_OTHER, url_path)}
  </section>

  <section class="shop-sec">
    <h2>먼저 써 보고 싶다면 (무료)</h2>
    <p class="sec-sub">돈을 내기 전에 결과물의 수준부터 확인하세요.</p>
    {_cards(FREE, url_path)}
  </section>

  <section class="shop-sec">
    <h2>채널</h2>
    <p class="sec-sub">새 상품과 할인은 이 채널들에서 먼저 알립니다.</p>
    <ul class="chans">{chans}</ul>
    <div class="invite">
      <div>
        <strong>피클 초대 링크</strong>
        <p>이 블로그·샵·이모티콘 제작을 밤사이 돌리는 AI 비서입니다. 초대 링크로 가입을 마치면 양쪽에 한도 초기화 티켓이 들어옵니다.</p>
        <a href="{PICKLE}" target="_blank" rel="noopener">pickle.com/i/8558R5LFKW5W →</a>
      </div>
      <div>
        <strong>Muse 초대 코드 {MUSE_CODE}</strong>
        <p>메타의 개인 AI 에이전트. 가입 48시간 안에 설정에서 코드를 넣으면 양쪽에 토큰 10억 개가 들어옵니다.</p>
        <a href="{MUSE}" target="_blank" rel="noopener">muse.ai/join →</a>
      </div>
    </div>
    <p class="fine">
      가격·재고·배송은 각 판매처 표시가 기준입니다. 마플샵 실물 굿즈와 LINE 신작 일부는 판매 심사가 끝난 뒤 주문이 열립니다.
      모든 상품은 미니데이터가 직접 만든 파일이며, 본명·연락처 같은 개인정보는 상품에 넣지 않습니다.
    </p>
  </section>
</div>
</div>
"""
    return page(title, desc, url, content, "website",
                og_image="https://jjm14ggd-max.github.io/shop-img/cover-yearend-tax-2027.jpg",
                extra_head=PRETENDARD_LINK + CSS)
