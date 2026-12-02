import requests

urls = ["https://ctext.org/analects/zhs", "https://ctext.org/analects/xue-er/zhs"]
uas = {
    "research": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 ctext-corpus-research/1.0",
    "browser": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
}
for name, ua in uas.items():
    for u in urls:
        r = requests.get(u, headers={"User-Agent": ua, "Accept-Language": "zh-CN,zh;q=0.9"}, timeout=30)
        r.encoding = "utf-8"
        print(name, u, r.status_code, r.url, len(r.text), "ctext_td=", r.text.count('<td class="ctext"'))
        i = r.text.find("<title>")
        print("   ", r.text[i:i+90].replace("\n", " "))
