import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

u = "https://ctext.org/analects/zhs"
r = requests.get(u, timeout=30)
r.encoding = "utf-8"
soup = BeautifulSoup(r.text, "lxml")
print("title:", soup.select_one("div.subtitle").get_text(strip=True) if soup.select_one("div.subtitle") else "?")
links = []
for a in soup.select("a[href]"):
    h = a["href"]
    if h.endswith("/zhs") and not h.startswith(("http", "//", "#")):
        links.append((h, a.get_text(strip=True), urljoin(u, h)))
print("zhs links:", len(links))
for l in links[:15]:
    print(l)
print("--- sample of all hrefs ---")
for a in soup.select("a[href]")[:25]:
    print(a["href"], "|", a.get_text(strip=True)[:20])
