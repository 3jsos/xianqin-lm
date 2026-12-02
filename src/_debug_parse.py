import glob
from bs4 import BeautifulSoup

files = glob.glob("data/cache/ctext/*.html")
print(len(files), "cached")
for f in files[:3]:
    h = open(f, encoding="utf-8").read()
    print("---", f, "len", len(h), "count td.ctext", h.count('<td class="ctext"'))
    soup = BeautifulSoup(h, "lxml")
    tds = soup.select("td.ctext")
    print("bs4 tds", len(tds))
    for td in tds[:3]:
        print("CLS", td.get("class"), "|", td.get_text("", strip=True)[:80])
    for td in soup.find_all("td")[:5]:
        print("TD", td.get("class"), "|", td.get_text("", strip=True)[:60])
