"""임시 탐색 스크립트(PR 병합 전 삭제): 러너에서 1면 출처 후보 URL을 조회해 구조를 로그로 남긴다."""
import re, sys
from datetime import datetime, timedelta, timezone
import requests

KST = timezone(timedelta(hours=9))
d = datetime.now(KST)
ymd = d.strftime("%Y%m%d"); ymd_dash = d.strftime("%Y-%m-%d")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "ko-KR,ko;q=0.9"}
CODES = {"조선": "023", "중앙": "025", "동아": "020", "매경": "009", "한경": "015",
         "국민": "005", "한겨레": "028", "서울": "081", "경향": "032", "세계": "022"}
urls = []
for name, c in CODES.items():
    urls.append((f"naver-new {name}", f"https://media.naver.com/press/{c}/newspaper?date={ymd}"))
urls += [(f"naver-old 조선", f"https://news.naver.com/main/list.naver?mode=LPOD&mid=sec&oid=023&listType=paper&date={ymd}")]
urls += [
    ("mk", f"https://www.mk.co.kr/today-paper?date={ymd}&section=A"),
    ("chosun1", "https://www.chosun.com/todaypaper/"),
    ("chosun2", f"https://pdf.chosun.com/"),
    ("joongang1", "https://www.joongang.co.kr/paper"),
    ("donga1", f"https://www.donga.com/news/Pdf?ymd={ymd}"),
    ("hankyung1", f"https://www.hankyung.com/newspaper/A?date={ymd_dash}"),
    ("hankyung2", "https://www.hankyung.com/newspaper"),
    ("kmib1", "https://www.kmib.co.kr/news/paper.html"),
    ("hani1", "https://www.hani.co.kr/arti/PRINT"),
    ("seoul1", "https://www.seoul.co.kr/newsList/paper"),
    ("khan1", "https://www.khan.co.kr/print"),
    ("segye1", "https://www.segye.com/paper"),
]
only = sys.argv[1] if len(sys.argv) > 1 else None
for label, u in urls:
    if only and only not in label:
        continue
    print("=" * 100); print(label, u)
    try:
        r = requests.get(u, headers=UA, timeout=15)
    except Exception as e:
        print("ERR", repr(e)); continue
    r.encoding = r.apparent_encoding if not r.encoding or r.encoding.lower() == "iso-8859-1" else r.encoding
    h = r.text
    print("status", r.status_code, "final", r.url, "len", len(h))
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t); t = re.sub(r"\s+", " ", t)
    for kw in ["A1면", "1면", "TOP", "톱"]:
        i = t.find(kw)
        if i >= 0:
            print(f"--- text@{kw}:", t[max(0, i-300): i+900]); break
    else:
        print("--- text head:", t[:800])
    for kw in ["A1면", "1면", "TOP"]:
        i = h.find(kw)
        if i >= 0:
            print(f"--- html@{kw}:", h[max(0, i-1500): i+1500]); break
