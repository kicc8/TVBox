import asyncio
import aiohttp
from bs4 import BeautifulSoup
import pandas as pd
from typing import List, Dict

class NetAggregator:
    def __init__(self, concurrency=10):
        self.semaphore = asyncio.Semaphore(concurrency)
        self.results = []
        # 模拟不同源的配置，实际需替换为真实目标URL和解析规则
        self.sources = [
            {"name": "SourceA", "url": "https://caiji.mgzyapi.com/api.php/provide/vod", "parser": self._parse_source_a},
        ]

    async def fetch(self, session: aiohttp.ClientSession, url: str) -> str:
        """异步获取页面内容"""
        async with self.semaphore:
            try:
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                }
                async with session.get(url, headers=headers, timeout=10) as response:
                    response.raise_for_status()
                    return await response.text()
            except Exception as e:
                print(f"Fetch error for {url}: {e}")
                return None

    def _parse_source_a(self, html: str) -> List[Dict]:
        """解析源A的数据，需根据实际HTML结构调整选择器"""
        items = []
        if not html: return items
        soup = BeautifulSoup(html, 'lxml')
        # 示例：假设标题在 h2.title 中，链接在 a.href 中
        for item in soup.select('div.news-item'):
            title_tag = item.select_one('h2.title')
            link_tag = item.select_one('a')
            if title_tag and link_tag:
                items.append({
                    "source": "SourceA",
                    "title": title_tag.get_text(strip=True),
                    "url": link_tag.get('href', ''),
                    "timestamp": "" # 实际需提取时间
                })
        return items

    def _parse_source_b(self, html: str) -> List[Dict]:
        """解析源B的数据"""
        items = []
        if not html: return items
        soup = BeautifulSoup(html, 'lxml')
        # 示例：假设数据在 article 标签中
        for article in soup.select('article'):
            title_tag = article.select_one('h3')
            if title_tag:
                items.append({
                    "source": "SourceB",
                    "title": title_tag.get_text(strip=True),
                    "url": article.select_one('a').get('href', '') if article.select_one('a') else '',
                    "timestamp": ""
                })
        return items

    async def process_source(self, session: aiohttp.ClientSession, source_config: Dict):
        """处理单个数据源"""
        html = await self.fetch(session, source_config['url'])
        if html:
            parsed_data = source_config['parser'](html)
            self.results.extend(parsed_data)

    async def run(self):
        """启动聚合任务"""
        async with aiohttp.ClientSession() as session:
            tasks = [self.process_source(session, src) for src in self.sources]
            await asyncio.gather(*tasks)
        
        # 去重处理（基于标题）
        df = pd.DataFrame(self.results)
        if not df.empty:
            df.drop_duplicates(subset=['title'], inplace=True)
            print(df.to_markdown(index=False))
        else:
            print("No data collected.")

if __name__ == "__main__":
    aggregator = NetAggregator(concurrency=5)
    asyncio.run(aggregator.run())
