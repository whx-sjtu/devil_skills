# Plan: <talk title>

One row per page, in talk order. Write the titles first and read them top to bottom: they must tell the story on
their own. Keep `ORDER` in merge.py in step with this table; when a page is dropped or moved to the backup, keep
its row here with the date and the reason.

Status: `todo` · `sample` (sets the style, built first) · `built` · `reviewed` · `dropped <date>: <reason>`

| # | id | Title (the takeaway, ≤ 60 chars) | Layout | Visual | Number + source | Notes | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | p01_cover | <talk title> | 封面 | AMD cover image | – | outline | sample |
| 2 | p02_agenda | <the arc in one line> | 议程 | 4 rows + icons | – | | todo |
| 3 | p03_steps | <what one example session does> | 点击分步 | steps, one per click | | | sample |
| 4 | p04_screenshot | <what the public benchmark is> | 截图 + 读图卡 | capture + 3 cards | URL, capture date | | todo |
| 5 | p05_arch | Where the optimizations live | 分层架构 | lit / dim stack | – | | todo |
| 6 | p06_principle | <technique: what it changes> | 原理页 | before / after | <stat, source> | | sample |
| 7 | p07_chart | Up to <N> <unit>: <model> on <GPU> | 结果曲线 | native XY chart | <run URL> | | sample |
| 8 | p08_summary | From <workload> to <result> | 总结 | 3 columns + result | numbers from p3–p7 | | sample |
| A | a00_appendix | The main talk ends here; these pages back up Q&A | 附录目录 | B / A index | – | | todo |
| B1 | b01_detail | <technique, token by token> | 备份页 | detail diagram | | | todo |

## Open decisions

| Decision | Options (recommended first) | Ruling, date |
| --- | --- | --- |
| | | |
