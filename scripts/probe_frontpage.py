"""임시 탐색 스크립트(PR 병합 전 삭제): 러너에서 1면 출처 후보 URL을 조회해 구조를 로그로 남긴다."""
import re, html as H
from datetime import datetime, timedelta, timezone
import requests

KST = timezone(timedelta(hours=9))
d = datetime.now(KST)
ymd = d.strftime("%Y%m%d")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "ko-KR,ko;q=0.9"}
CODES = {"조선": "023", "중앙": "025", "동아": "020", "매경": "009", "한경": "015",
         "국민": "005", "한겨레": "028", "서울": "081", "경향": "032", "세계": "022"}

def get(u):
    r = requests.get(u, headers=UA, timeout=15)
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    return r

# 1) 구형 네이버 목록: A1면 블록 파싱
for name, c in CODES.items():
    u = f"https://news.naver.com/main/list.naver?mode=LPOD&mid=sec&oid={c}&listType=paper&date={ymd}"
    r = get(u); h = r.text
    m = re.search(r'<h4 class="paper_h4">\s*A?1면\s*</h4>(.*?)(?:<h4 class="paper_h4">|$)', h, re.S)
    print("=" * 80); print("OLD", name, r.status_code, len(h), "A1블록" if m else "A1없음")
    if m:
        for a in re.findall(r'<dt>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', m.group(1), re.S):
            print("   ", a[0].rsplit("/", 1)[-1], H.unescape(re.sub(r"<[^>]+>", "", a[1])).strip())
    else:
        heads = re.findall(r'<h4 class="paper_h4">(.*?)</h4>', h)
        print("   heads:", heads[:6])

# 2) 신형 네이버 페이지 구조 덤프(조선)
h = get(f"https://media.naver.com/press/023/newspaper?date={ymd}").text
i = h.find("종부세")
print("=" * 80); print("NEW html around first A1 article:"); print(h[max(0, i-3000): i+1500])

# 3) 동아 PDF 페이지
h = get(f"https://www.donga.com/news/Pdf?ymd={ymd}").text
t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S); t = re.sub(r"<[^>]+>", " ", t); t = re.sub(r"\s+", " ", t)
print("=" * 80); print("DONGA text:", t[:2500])
