import urllib.request
import re
import ssl

def test_scrape():
    url = "http://www.moa.gov.cn/xw/zwdt/"
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
    context = ssl._create_unverified_context()
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, context=context, timeout=10) as response:
            html = response.read().decode('utf-8')
            # Look for links like <li><a href="./202405/t20240510_6455432.htm" title="标题">标题</a><span>2024-05-10</span></li>
            pattern = r'<li><a href="(\./\d+/t\d+\.htm)" title="([^"]+)">'
            matches = re.findall(pattern, html)
            for link, title in matches[:5]:
                full_url = "http://www.moa.gov.cn/xw/zwdt/" + link.lstrip('./')
                print(f"Title: {title}")
                print(f"Link: {full_url}")
                print("-" * 20)
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    test_scrape()
