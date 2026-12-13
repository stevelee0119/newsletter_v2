"""임시 탐색 스크립트(PR 병합 전 삭제)."""
import re, html as H
import requests
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "ko-KR,ko;q=0.9"}
def naver(code, ymd):
    h = requests.get(f"https://news.naver.com/main/list.naver?mode=LPOD&mid=sec&oid={code}&listType=paper&date={ymd}", headers=UA, timeout=15).text
    m = re.search(r'<h4 class="paper_h4">\s*A?1면\s*</h4>(.*?)(?:<h4 class="paper_h4">|$)', h, re.S)
    heads = re.findall(r'<h4 class="paper_h4">(.*?)</h4>', h)
    if not m: return f"A1없음 heads={heads[:3]} len={len(h)}"
    return [H.unescape(re.sub(r"<[^>]+>", "", t)).strip() for t in re.findall(r'<dt>\s*<a href="[^"]+"[^>]*>(.*?)</a>', m.group(1), re.S)]
def mk(ymd):
    h = requests.get(f"https://www.mk.co.kr/today-paper?date={ymd}&section=A", headers=UA, timeout=15).text
    m = re.search(r'<h2 class="ttl">1면</h2>(.*?)(?:<h2 class="ttl">|$)', h, re.S)
    if not m: return "1면없음"
    return [H.unescape(re.sub(r"<[^>]+>", "", t)).strip() for t in re.findall(r'<h3 class="news_ttl">(.*?)<span', m.group(1), re.S)]
for ymd in ["20261207", "20261208", "20261209", "20261210", "20261211", "20261212", "20261213"]:
    print("=" * 60, ymd)
    print("  MK own :", mk(ymd))
    print("  MK nav :", naver("009", ymd))
    print("  조선 nav:", naver("023", ymd))
    print("  한겨레 nav:", naver("028", ymd))
