"""임시 탐색 스크립트(PR 병합 전 삭제)."""
import re
import requests
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "ko-KR,ko;q=0.9"}
ids = ["009/0005777232", "009/0005777233", "009/0005777235", "023/0004015162", "023/0004015161", "020/0003769469", "020/0003769496"]
for i in ids:
    for u in [f"https://n.news.naver.com/article/newspaper/{i}?date=20261214", f"https://n.news.naver.com/mnews/article/{i}"]:
        r = requests.get(u, headers=UA, timeout=15); h = r.text
        print("=" * 80); print(u, r.status_code, len(h))
        for m in re.finditer(r"(TOP|[0-9]단|A1면|1면)", h):
            s = h[max(0, m.start()-250): m.end()+150].replace("\n", " ")
            print("   >>", re.sub(r"\s+", " ", s)); 
        break
