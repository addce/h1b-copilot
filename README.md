# H-1B Job Copilot · 第 1 周：数据层

这一周把美国劳工部（DOL）公开的 LCA 数据清洗干净，导进 Postgres，为第 2 周的 text-to-SQL agent 打底。

## 目录

```
etl/normalize.py        单个字段的清洗规则（工资换算、公司名归一化、SOC、州名...），纯函数
etl/transform.py        原始 .xlsx/.csv -> 干净的 CSV（流式读取，内存约 300 MB）
db/01_schema.sql        lca_cases 宽表 + 索引 + 给 LLM 看的列注释
db/02_views.sql         h1b_filings 视图、employer_year_stats 物化视图
db/03_readonly_role.sql agent 专用只读账号（只读 + 5 秒查询超时）
db/load.sql             COPY 到临时表 -> upsert，一个文件一个事务
data/employer_aliases.csv  公司名 -> 母品牌的映射（起步版，需要你自己扩充）
eval/seed_questions.yaml   评测集种子：5 题示例，你再写 15 题
tests/                  pytest 单元测试
```

## 快速开始

需要：Python 3.11+、Docker（含 docker compose）、make。Windows 用 WSL。

**1. 下载数据**

打开 DOL OFLC 的 Performance Data 页面：https://www.dol.gov/agencies/eta/foreign-labor/performance
→ Disclosure Data → LCA Programs (H-1B, H-1B1, E-3)。

**每个财年要下 Q1–Q4 四个文件。** 页面说明写着文件是全年累计的，但实测不是：
`LCA_Disclosure_Data_FY2025_Q4.xlsx` 里只有 2025-07-01 到 2025-09-30 的决定，约 12 万行，就是一个季度。
FY2024、FY2026 的 Q4 文件也一样。建议下载 FY2024、FY2025、FY2026 各四个季度，共 12 个文件。
FY2026 的文件名在页面上拼成了 `Dislclosure`，不用改。

只把 `LCA_Disclosure_Data_...`（主数据文件）放进 `data/raw/`。
**不要**把 `LCA_Appendix_A_...` 或 `LCA_Worksites_...` 放进去：脚本会把文件夹里所有 .xlsx 当主文件读，读到它们会报缺列。
Record Layout PDF（字段说明）放别处参考即可。

文件名里要保留 `FY2025` 这样的字样，脚本靠它识别财年；改过文件名的话，手动运行时加 `--fiscal-year 2025`。
也不要用 Excel 打开后另存，Excel 会改动邮编和日期。

**2. 配置并运行**

```bash
cp .env.example .env          # 改掉里面两个密码（只用字母和数字）
python3 -m venv .venv && source .venv/bin/activate
make install
make test                     # 先确认清洗规则的测试全过
make load-data                # 启动 Postgres -> 建表 -> 清洗 -> 导入 -> 建只读账号
```

一个季度文件约 12 万行。实测在一台 2 核的云主机上，清洗每个文件约 50 秒、内存约 300 MB；
3 个文件（36 万行）导入 Postgres 约 12 秒。结束时会输出一份数据质量报告：
丢了多少行、为什么丢、工资标记分布、没匹配到母公司的比例、Top 10 雇主；
最后还有一张覆盖范围表（每个财年的最早、最晚决定日期），用来确认四个季度都齐了。

重复运行是安全的：同一个 case_number 会被更新而不是重复插入。文件导入的先后顺序也无所谓，
决定日期更新的那条记录总会胜出。

**3. 打开 SQL 控制台**

```bash
make psql
```

## 导入后先跑这几条

```sql
-- 数据质量：工资标记分布
SELECT wage_flag, count(*) FROM lca_cases GROUP BY 1 ORDER BY 2 DESC;

-- 还没映射到母公司的大雇主：挑出属于同一品牌的，往 data/employer_aliases.csv 里加规则
SELECT employer_key, count(*) AS n
FROM h1b_filings WHERE parent_company IS NULL
GROUP BY 1 ORDER BY n DESC LIMIT 40;

-- 抽查 unit_mismatch：确认规则抓到的确实是录入错误
SELECT employer_name_raw, job_title, wage_from, wage_unit
FROM lca_cases WHERE wage_flag = 'unit_mismatch' LIMIT 20;
```

改了 `employer_aliases.csv` 之后，重新跑 `make transform load` 即可。

## 第 1 周作业（验收标准）

- [ ] `make load-data` 一条命令跑通，`make test` 全绿
- [ ] 把未映射的前 40 大雇主过一遍，补充 alias 规则，并给新规则加测试（`tests/test_normalize.py`）
- [ ] 在 `eval/seed_questions.yaml` 里再写 15 题，每题跑一遍 SQL，把真实结果填进 `expected`
- [ ] 在笔记里记下：你发现了哪些脏数据、怎么处理的、为什么这么处理

## 设计取舍（面试时可以讲）

- **先在 Python 清洗，再用 COPY 批量导入。** 清洗规则是纯函数，好写单元测试；导入用 Postgres COPY，比逐行 INSERT 快一两个数量级。
- **流式读 Excel。** 一次性读入全年文件要好几 GB 内存；按 10 万行一批流式处理，内存稳定在约 300 MB。
- **临时表 + upsert，一个文件一个事务。** 文件有问题时整批回滚，不会留下一半数据；重复导入同一文件结果不变（幂等）。
- **一张宽表，而不是很多张小表。** text-to-SQL 时 join 越少，模型越不容易写错。列注释（COMMENT ON COLUMN）下周直接塞进 prompt。
- **工资不偷偷"修正"，而是打标记。** 原始金额、单位、年化金额、`wage_flag` 都保留；做统计时只用 `wage_flag = 'ok'`。
- **两层公司名归一化。** `employer_key` 只合并同一法人实体的不同写法（Google LLC / GOOGLE, L.L.C.）；`parent_company` 用一张可审查的规则表把多个法人归到品牌（Amazon.com Services 和 Amazon Web Services 都算 Amazon）。规则表不靠模型猜。
- **只读账号是第一道防线。** 即使 LLM 生成了 `DROP TABLE`，这个账号也只有 SELECT 权限；会话默认只读，查询 5 秒超时。

## 在真实数据上看到的情况（FY2024–FY2026，12 个季度文件）

- **规模：** 清洗后共 171 万行，按案号去重后 168 万行，其中已认证的 H-1B LCA 约 151 万。
  三个财年分别是 54.4 万、58.3 万、55.4 万行，每年的决定日期都从 10 月 1 日覆盖到次年 9 月 30 日。
- **速度：** Q3 文件最大，约 22–24 万行，对应 4–6 月，也就是 H-1B 抽签之后的提交高峰。在 2 核云主机上，`make load-data` 顺序清洗 12 个文件约 10–12 分钟，导入约 1 分钟。
- **工资：** 4,152 行 `unit_mismatch`，大多是年薪填成了按小时、按周或按月，比如 110000 / Month。
  175 行 `out_of_range`，多数是小数点丢了，比如 140213006 / Year。
- `pw_wage_level` 为空约 9%（雇主用了 OES 以外的工资来源）。
- **重复案号：** 约 3 万个案号出现在不止一个文件里，几乎都是"先认证、后撤回"。导入后保留的是最新的那次决定。
- **雇主名：** 起步版 alias 表只覆盖约 23% 的行。没覆盖的大雇主包括 Capgemini、Citibank、LTIMindtree、Ford、PwC 等，
  这正是本周作业：按上面"未映射的大雇主"那条 SQL 去补。
- **一个值得深挖的现象：** Software Developers（15-1252）的 LCA 里，Level I 的占比从 FY2024 的 15.1% 降到 FY2026 的 13.4%，
  Level III–IV 从 34.6% 升到 41.6%。这和加权抽签的方向一致，但光凭这些数据证明不了因果。

## 已知限制

- 只用了每份 LCA 的**第一个工作地点**；额外工作地点在 DOL 另一个文件里，没导入。
- 同一个案子出现在多个文件里时，只保留决定日期最新的那条，并且算在那条记录所在的财年。
  比如 FY2024 认证、FY2025 撤回的案子，会算作 FY2025 的 `certified_withdrawn`。
- 年薪超过 100 万美元一律标为 `out_of_range`。其中少数是真实的高薪 offer，做统计时会被排除，需要的话人工看。
- `pw_wage_level` 只在雇主用 OES 工资数据时才有；用其他工资来源（行业调查、工会协议等）时为空。
- LCA 不等于 H-1B 批准：一个职位可能提交多份 LCA，LCA 获批也不代表抽中签。回答问题时要这样措辞。
- alias 表是起步版，覆盖不到的公司会按清洗后的原名显示。

## 下周预告（第 2 周会用到）

agent 用 `agent_ro` 账号连接数据库。后端还要再加一道检查：**每次只允许执行一条 SELECT 语句**。
因为这个账号能在会话里自己改 `statement_timeout`，所以不能把多条语句原样交给数据库执行。
