# tvbox-sources

TVBox 配置源自动爬取仓库：收集候选地址 → 抓取校验 → 去重 → 去失效 → 输出 `sources.json`。

- `sources.json`：校验通过的配置源清单（name / url / type / sites / sub）
- `seed_sources.json`：初始候选地址
- `tvbox_crawler.py`：爬虫脚本
- `.github/workflows/update.yml`：每天北京时间 10:23 自动更新，也可手动在 Actions 里点 Run workflow

页面直接读取：

```
https://raw.githubusercontent.com/ysuhjf/tvbox-sources/main/sources.json
```
