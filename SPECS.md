# Duckcat CLI-first DuckLake Knowledge Pack Codex Plugin 설계 문서

## 1. 목적

이 문서는 기존 Knowledge Catalog enrichment 아이디어를 **Codex plugin**으로
옮기는 설계다. 대상 plugin 이름은 `ducklake-knowledge-pack`이다.

이 plugin의 목적은 단순히 이미 존재하는 DuckLake를 문서화하는 것이 아니다.
목표는 **coding agent가 DuckDB CLI로 DuckLake 기반 datalake를 구축하고
변경하는 동안, 관련 지식도 동시에 파일 기반 knowledge pack으로 축적하게
만드는 것**이다.

이 설계의 중심 제품은 MCP server가 아니라 **`duckcat` CLI**다. Codex plugin은
`duckcat`을 대체하지 않고, Codex가 언제 어떤 `duckcat` command를 실행하고 실행
전후 무엇을 검증해야 하는지 알려주는 얇은 adapter 역할을 한다.

핵심 아이디어는 다음 한 문장이다.

> 데이터 자산을 중심축으로 삼고, schema, 문서, SQL, 코드, 사용량, 피드백,
> build decision을 자산별로 정렬해서, 사람이 검토 가능한 파일 기반 지식
> 그래프로 바꾸는 build + enrichment pipeline.

Codex plugin 형태로 만들면 사용자는 Codex 대화 안에서 다음 흐름을 이어갈 수
있다.

```text
lake 구축 계획 수립
  -> DuckDB CLI로 DuckLake 생성/수정
  -> table/view/file metadata 읽기
  -> 각 자산의 목적, grain, lineage, query, decision 기록
  -> catalog/ 지식팩 갱신
  -> eval/refine
```

즉, 이 프로젝트의 핵심은 **DuckLake builder CLI + Codex adapter**다.
`catalog/`는 나중에 따로 만드는 문서가 아니라, lake를 만드는 작업의 산출물 중
하나다.

## 2. Plugin이 하는 일

정확히 말하면 `ducklake-knowledge-pack` plugin은 Codex에 새 내장 명령을
추가하는 것이 아니라, **설치 가능한 plugin bundle 안에 skill, `duckcat` CLI
구현, asset을 넣어 Codex가 같은 workflow를 반복 수행하게 만드는 것**이다.

Codex plugin에서 실제로 가능한 일은 다음 범위다.

- Skill을 묶어 배포한다. Codex는 사용자의 명시적 `$skill` 호출 또는 skill
  description과 맞는 요청을 보고 `SKILL.md`를 읽은 뒤 그 지침을 따른다.
- Skill 안에서 `duckcat` CLI와 reference/asset을 사용하게 할 수 있다. 단,
  CLI 구현은 자동으로 Codex의 native command가 되는 것이 아니라 Codex가 shell로
  호출하는 repo/plugin 파일이다.
- 설치된 소비 프로젝트에서 Codex가 이해해야 하는 contract는 해당 프로젝트의
  `AGENTS.md`가 아니라 plugin metadata와
  `skills/ducklake-knowledge-pack/SKILL.md`에 있어야 한다. 소비 프로젝트의
  `AGENTS.md`는 필요할 때 이 skill과 `duckcat` CLI로 routing하는 짧은 hint만
  추가한다.
- Plugin은 app integration과 MCP server 설정도 함께 배포할 수 있다. 하지만 이
  프로젝트의 기본 제품 경로는 MCP가 아니라 재현 가능한 CLI다.
- Plugin은 marketplace를 통해 설치, 제거, 업데이트된다. CLI 기준으로는
  `codex plugin marketplace add/list/upgrade/remove`, `codex plugin add/list/remove`
  흐름을 사용한다.
- Plugin 설치 후에도 기존 Codex approval, sandbox, trust, authentication 정책이
  그대로 적용된다.

이 설계는 **CLI-first plugin**이다. DuckDB CLI를 실행한다는 말은 plugin이
권한을 우회해 자동 실행한다는 뜻이 아니다. Codex가 skill 지침에 따라 build
plan을 세우고, 사용자의 요청 범위 안에서 shell로 `duckcat` 또는
`scripts/duckcat/cli.py`를 호출한다는 뜻이다.

기본 구현에서 의도적으로 하지 않는 일:

- `plugin.json`만으로 DuckLake 전용 native command를 등록하지 않는다.
- `.mcp.json` 없는 상태에서 MCP tool을 제공한다고 주장하지 않는다.
- `.app.json` 없는 상태에서 OpenAI API, Google Drive, Slack 같은 외부 app 연결을
  제공한다고 주장하지 않는다.
- 설치만으로 workspace 파일이나 DuckLake를 자동 변경하지 않는다.
- 현재 scaffold/validator 기준에서는 `hooks` manifest field를 기본 구현에 넣지
  않는다.

이 범위를 전제로 `ducklake-knowledge-pack` plugin은 Codex에게 다음 workflow를
제공한다.

- 사용자의 자연어 목표를 DuckLake build plan으로 바꾼다.
- DuckDB CLI 또는 DuckDB Python API로 `INSTALL ducklake`, `ATTACH`,
  `CREATE TABLE`, `COPY`, `INSERT`, `CREATE VIEW`, `ALTER TABLE` 같은 작업을
  실행한다.
- raw CSV/Parquet/JSON file, SQL, dbt artifact, Python code를 읽어 어떤
  table/view를 만들지 결정한다.
- DuckLake catalog를 attach하고 target snapshot을 결정한다.
- `ducklake_schema`, `ducklake_table`, `ducklake_view`, `ducklake_column`,
  `ducklake_data_file`, `ducklake_delete_file`, stats/partition/tag metadata를
  읽는다.
- build step마다 왜 그런 table/view/schema를 만들었는지 decision record를
  남긴다.
- 각 table/view에 관련 context만 routing한다.
- `catalog/` 아래에 Codex가 읽기 쉬운 Markdown+YAML 지식팩을 생성/갱신한다.
- `trajectory.json`, `build-log.md`, `decisions/*.md`에 실행 내역과 근거를
  기록한다.
- 이후 Codex가 특정 table 문서를 refine하거나 `eval`로 구조/근거를 검증한다.

기본 원칙:

- DuckLake metadata는 source-of-truth fact layer다.
- DuckDB CLI로 lake를 변경하는 작업은 사용자의 명시적 build 요청이 있을 때만
  수행한다.
- 문서와 decision log는 lake 변경과 같은 commit 단위로 갱신한다.
- 생성된 지식팩은 사람이 review 가능한 파일이어야 한다.

## 3. 사용 흐름

예: 이커머스 주문 datalake를 새로 구축하는 경우.

```text
사용자 요청
  "raw CSV들로 이커머스 주문 DuckLake를 만들고,
   Codex가 이해할 수 있는 catalog도 같이 만들어줘"
        |
        v
Codex plugin skill 실행
        |
        +-- raw/orders.csv, raw/order_items.csv, raw/refunds.csv 탐색
        +-- docs/revenue_metrics.md, docs/refund_policy.md 읽기
        +-- sql/monthly_revenue.sql 읽기
        |
        v
build plan 생성
        |
        +-- DuckLake attach: ducklake:ecommerce.ducklake
        +-- table: orders, order_items, refunds, customers, products
        +-- view: view_monthly_net_revenue
        +-- grain/joins/metric caveat 초안
        |
        v
DuckDB CLI 실행
        |
        +-- INSTALL ducklake
        +-- ATTACH 'ducklake:ecommerce.ducklake' AS lake
        +-- CREATE TABLE orders AS FROM 'raw/orders.csv'
        +-- CREATE TABLE refunds AS FROM 'raw/refunds.csv'
        +-- CREATE VIEW view_monthly_net_revenue AS ...
        |
        v
DuckLake metadata 재읽기
        |
        +-- snapshot id
        +-- columns
        +-- data/delete files
        +-- row/file stats
        |
        v
table/view별 지식 누적
        |
        +-- catalog/assets/orders.md
        +-- catalog/files/orders.md
        +-- catalog/lineage/orders.md
        +-- catalog/queries/orders.md
        +-- catalog/decisions/create-orders.md
        +-- catalog/build-log.md
        +-- catalog/trajectory.json
```

이 흐름에서 중요한 점은 `orders.md`가 사후 보고서가 아니라는 것이다. Codex가
`orders`를 만들 때 사용한 source file, SQL, 문서, 판단 근거가 바로 그 시점에
함께 기록된다.

## 4. Plugin 구조

Scaffold 기준 구조:

```text
ducklake-knowledge-pack/
  .codex-plugin/
    plugin.json
  skills/
    ducklake-knowledge-pack/
      SKILL.md
  scripts/
    duckcat/
      __init__.py
      cli.py
      build.py
      duckdb_cli.py
      discovery/
      sources/
      routing.py
      lineage.py
      generation.py
      pack.py
      decisions.py
      refine.py
      eval.py
      trajectory.py
  assets/
    example-catalog-layout.md
    ecommerce-build-flow.md
```

기본 구조는 `skills/`, `scripts/`, `assets/`만 사용한다. `duckcat` CLI가 핵심
실행 표면이고, Codex plugin은 이 CLI를 호출하는 방법과 검증 절차를 skill로
제공한다. 따라서 기본 `plugin.json`에는 `mcpServers`나 `apps`를 넣지 않는다.

Hooks는 Codex 문서상 plugin-bundled lifecycle config로 확장 가능하지만, 이
기본 구현에서는 제외한다. 이후 hook을 도입할 때는 그 시점의 Codex manifest
schema와 plugin-creator validator로 다시 검증한다.

나중에 실제 scaffold를 만들 때는 plugin-creator skill root에서 다음 명령을
사용한다.

```bash
python3 scripts/create_basic_plugin.py ducklake-knowledge-pack \
  --with-skills --with-scripts --with-assets --with-marketplace
```

Repo/team marketplace가 필요하면 그때만 `--path`와 `--marketplace-path`를
명시한다. 기본 개인 marketplace는 `~/.agents/plugins/marketplace.json`이다.

## 5. Plugin Manifest

`.codex-plugin/plugin.json` 예시:

```json
{
  "name": "ducklake-knowledge-pack",
  "version": "0.1.0",
  "description": "Build DuckLake datalakes and maintain Codex-readable knowledge packs alongside them.",
  "author": {
    "name": "Local Data Platform Team"
  },
  "license": "Apache-2.0",
  "keywords": ["ducklake", "duckdb", "datalake", "catalog", "lineage", "codex"],
  "skills": "./skills/",
  "interface": {
    "displayName": "DuckLake Knowledge Pack",
    "shortDescription": "Build DuckLake lakes while accumulating table knowledge.",
    "longDescription": "Helps Codex build DuckLake datalakes with DuckDB CLI, then records schema, lineage, file manifests, decisions, queries, trajectory, refinement, and evaluation as Markdown knowledge packs.",
    "developerName": "Local Data Platform Team",
    "category": "Productivity",
    "capabilities": ["Write", "Data Analysis"],
    "defaultPrompt": [
      "Build a DuckLake from these files.",
      "Add a revenue view and update catalog.",
      "Evaluate my DuckLake knowledge pack."
    ],
    "brandColor": "#0F766E"
  }
}
```

규칙:

- folder name과 `plugin.json.name`은 항상 `ducklake-knowledge-pack`으로 맞춘다.
- version은 strict semver를 사용한다.
- `mcpServers`는 `.mcp.json`을 실제로 만들 때만 추가한다.
- `apps`는 `.app.json`을 실제로 만들 때만 추가한다.
- `hooks`는 기본 manifest에 넣지 않는다.
- unsupported field는 넣지 않는다.
- manifest에는 `[TODO: ...]` placeholder를 남기지 않는다.

Marketplace entry 예시:

```json
{
  "name": "ducklake-knowledge-pack",
  "source": {
    "source": "local",
    "path": "./plugins/ducklake-knowledge-pack"
  },
  "policy": {
    "installation": "AVAILABLE",
    "authentication": "ON_INSTALL"
  },
  "category": "Productivity"
}
```

## 6. Skill 설계

`skills/ducklake-knowledge-pack/SKILL.md`는 Codex가 사용자의 요청을 plugin
workflow로 해석하게 만드는 진입점이다.

설치된 다른 Codex project에서도 이 파일이 DuckLake knowledge-pack 작업의
project-facing contract다. Codex는 skill description 또는 사용자의 명시적 skill
호출을 통해 이 파일을 읽고, 여기 적힌 대로 `duckcat` CLI를 shell에서 실행해야
한다. 소비 project의 `AGENTS.md`는 선택 사항이며, 사용한다면 workflow를 다시
정의하지 말고 이 skill과 `duckcat`으로 routing하는 역할만 한다.

Trigger 예시:

- "이 CSV들로 DuckLake 만들어줘"
- "raw 폴더를 DuckLake로 ingest하고 catalog도 같이 만들어줘"
- "orders/refunds로 net revenue view 만들고 지식팩 갱신해줘"
- "DuckDB CLI로 lake 구축하면서 decision log 남겨줘"
- "DuckLake snapshot 바뀐 것만 반영해줘"
- "orders table 문서 refine해줘"
- "catalog/ 지식팩 eval해줘"

Skill의 동작 원칙:

- 먼저 workspace에서 raw data, DuckLake URI, `catalog/`, `docs/`, `sql/`,
  `dbt/`, source code 위치를 찾는다.
- 설치된 plugin의 skill은 workflow 지침을 제공하고, 실제 deterministic 작업은
  shell에서 `duckcat` CLI를 호출해 수행한다.
- `duckcat` executable이 없으면 plugin root의
  `scripts/duckcat/cli.py`를 fallback entrypoint로 사용한다.
- 사용자가 build를 요청하면 실행 전 build plan을 제시하고, 어떤 DuckDB SQL을
  실행할지 짧게 설명한다.
- DuckDB CLI/DuckLake mutation은 사용자가 요청한 build 범위 안에서만 수행한다.
- 기존 DuckLake 입력이 있으면 metadata를 우선 읽고, 없는 경우 새 DuckLake 생성
  또는 raw file ingest 계획을 세운다.
- build step이 끝날 때마다 해당 table/view의 knowledge artifact를 갱신한다.
- 사용자가 명시하지 않으면 기존 `catalog/`의 수동 편집을 보존한다.
- 생성 후 `trajectory.json`, `build-log.md`, decision record, `duckcat eval`
  결과를 요약한다.

Skill이 실행할 대표 command:

```bash
duckcat build \
  --ducklake ducklake:ecommerce.ducklake \
  --raw ./raw \
  --docs ./docs \
  --sql ./sql \
  --repo . \
  --out ./catalog
```

## 7. Script/CLI 설계

핵심 구현체 이름은 `duckcat`이다. 사람, Codex, CI가 모두 같은 command를 실행할
수 있어야 하며, Codex skill은 이 CLI를 shell command로 호출한다.

권장 실행 표면은 전역 또는 project-local executable인 `duckcat`이다.

```bash
duckcat <subcommand> ...
```

plugin 개발 초기나 packaging 전에는 다음 fallback을 허용한다.

```bash
python3 <plugin-root>/scripts/duckcat/cli.py <subcommand> ...
```

중요한 원칙은 entrypoint가 무엇이든 CLI contract가 같아야 한다는 것이다.
`duckcat`의 stdout/stderr, exit code, output file, `trajectory.json` 기록 방식은
Codex plugin 밖에서도 동일하게 동작해야 한다.

### 7.1 `plan`

```bash
duckcat plan \
  --raw ./raw \
  --docs ./docs \
  --sql ./sql \
  --out ./catalog/build-plan.md
```

역할:

- source file, SQL, docs를 inspect한다.
- 만들 table/view 후보를 제안한다.
- 예상 grain, join key, partition 후보, 위험한 ambiguity를 기록한다.
- 실행할 DuckDB SQL 초안을 `catalog/build-plan.md`에 쓴다.

### 7.2 `create-lake`

```bash
duckcat create-lake \
  --ducklake ducklake:ecommerce.ducklake \
  --data-path ./ecommerce.ducklake.files
```

역할:

- `INSTALL ducklake`를 보장한다.
- DuckLake를 `ATTACH`한다.
- 필요하면 data path를 생성하거나 검증한다.
- `catalog/ducklake.md`와 `catalog/build-log.md`를 초기화한다.

### 7.3 `ingest`

```bash
duckcat ingest \
  --ducklake ducklake:ecommerce.ducklake \
  --raw ./raw \
  --out ./catalog
```

역할:

- CSV/Parquet/JSON file을 DuckLake table로 ingest한다.
- 실행 SQL을 `build-log.md`와 `trajectory.json`에 기록한다.
- 생성된 table의 schema/file stats를 다시 읽는다.
- `assets/*.md`, `files/*.md`, `decisions/*.md`를 갱신한다.

### 7.4 `model`

```bash
duckcat model \
  --ducklake ducklake:ecommerce.ducklake \
  --sql ./sql/monthly_revenue.sql \
  --out ./catalog
```

역할:

- view/table transformation SQL을 실행한다.
- view SQL 또는 transformation SQL에서 lineage를 추출한다.
- 관련 asset 문서와 query 문서를 갱신한다.

### 7.5 `enrich`

```bash
duckcat enrich \
  --ducklake ducklake:ecommerce.ducklake \
  --docs ./docs \
  --sql ./sql \
  --repo . \
  --out ./catalog
```

역할:

- 이미 존재하는 DuckLake metadata와 보조 source를 수집한다.
- table/view별 context routing을 수행한다.
- asset/file/lineage/query 문서를 생성하거나 갱신한다.
- `trajectory.json`과 `refine_session.json`을 쓴다.

### 7.6 `build`

```bash
duckcat build \
  --ducklake ducklake:ecommerce.ducklake \
  --raw ./raw \
  --docs ./docs \
  --sql ./sql \
  --repo . \
  --out ./catalog
```

역할:

- `plan`, `create-lake`, `ingest`, `model`, `enrich`, `eval`을 하나의 workflow로
  묶는다.
- 각 단계의 실행 SQL, 결과 snapshot, 생성/수정 파일을 기록한다.
- 실패 시 어느 build step에서 멈췄는지 `build-log.md`와 `trajectory.json`에
  남긴다.

### 7.7 `refine`

```bash
duckcat refine \
  --catalog ./catalog \
  --instruction "orders table의 refund caveat를 더 명확히 써줘"
```

역할:

- `refine_session.json`을 읽는다.
- lake를 다시 attach하지 않고 저장된 grounding context로 target 문서를 갱신한다.
- snapshot-sensitive fact 변경이 필요하면 rediscovery가 필요하다고 답한다.

### 7.8 `eval`

```bash
duckcat eval --catalog ./catalog
```

역할:

- frontmatter parse.
- required section check.
- internal link check.
- snapshot id consistency check.
- schema/file count consistency check.
- decision/build log consistency check.
- lineage reference check.
- `trajectory.json` 존재와 route 기록 확인.

## 8. 지식팩 출력

기본 출력:

```text
catalog/
  index.md
  ducklake.md
  snapshots.md
  build-plan.md
  build-log.md
  assets/
    orders.md
    order_items.md
    refunds.md
  files/
    orders.md
    refunds.md
  lineage/
    orders.md
    refunds.md
  queries/
    orders.md
    refunds.md
  decisions/
    create-orders.md
    create-refunds.md
    create-view-monthly-net-revenue.md
  trajectory.json
  refine_session.json
```

`decisions/create-orders.md` 예시:

```markdown
---
id: create-orders
asset_id: main_orders
operation: create_table
snapshot_id: 2
status: applied
---

# Decision: create orders

## Why
`raw/orders.csv`는 주문 header 정보를 담고 있고 `order_id`가 row-level 주문
식별자로 보인다.

## SQL Applied
```sql
CREATE TABLE orders AS
FROM 'raw/orders.csv';
```

## Assumptions
- 1 row는 주문 1건이다.
- 상품 단위 분석은 `order_items`를 사용한다.

## Evidence
- `raw/orders.csv`
- `docs/order_lifecycle.md`
```

`assets/orders.md` 예시:

```markdown
---
id: main_orders
type: table
catalog_kind: ducklake
schema_name: main
name: orders
relation: main.orders
snapshot_id: 2
schema_hash: sha256:...
confidence: high
created_by_decision: create-orders
---

# orders

## Purpose
주문 header table이다.

## Snapshot
DuckLake snapshot 2 기준 문서다.

## Build Decision
이 table은 `decisions/create-orders.md`의 build decision으로 생성되었다.

## Schema
- `order_id`
- `customer_id`
- `created_at`
- `total_amount`

## Grain
1 row는 주문 1건이다. 상품 단위는 `order_items`를 사용한다.

## Files and Statistics
자세한 file manifest는 `../files/orders.md`를 본다.

## Lineage
`checkout_service.py`와 revenue SQL에서 사용된다.

## Usage Notes
net revenue 계산에는 `refunds` join이 필요하다.

## Source Evidence
- `docs/revenue_metrics.md`
- `sql/refund_adjusted_revenue.sql`
- `src/services/checkout_service.py`
```

## 9. DuckDB CLI 실행 기준

DuckDB CLI execution은 build plugin의 핵심이다.

원칙:

- 모든 실행 SQL은 `build-log.md`와 `trajectory.json`에 기록한다.
- 실패한 SQL도 error와 함께 기록한다.
- destructive operation은 사용자가 명시적으로 요청한 경우에만 실행한다.
- `DROP`, overwrite성 `CREATE OR REPLACE`, bulk delete/update는 plan에 별도
  위험 표시를 한다.
- 실행 후 DuckLake metadata를 다시 읽어 실제 반영 상태를 확인한다.

대표 SQL:

```sql
INSTALL ducklake;
ATTACH 'ducklake:ecommerce.ducklake' AS lake;
USE lake;

CREATE TABLE orders AS
FROM 'raw/orders.csv';

CREATE VIEW view_monthly_net_revenue AS
SELECT date_trunc('month', o.created_at) AS month,
       sum(o.total_amount) - coalesce(sum(r.refund_amount), 0) AS net_revenue
FROM orders o
LEFT JOIN refunds r ON o.order_id = r.order_id
GROUP BY 1;
```

## 10. DuckLake Discovery 기준

DuckLake 입력이 있으면 다음 metadata table을 우선 읽는다.

- `ducklake_metadata`: `data_path`, operational setting.
- `ducklake_snapshot`, `ducklake_snapshot_changes`: snapshot/time/change log.
- `ducklake_schema`, `ducklake_table`, `ducklake_view`, `ducklake_column`:
  schema/table/view/column.
- `ducklake_data_file`, `ducklake_delete_file`: active data/delete file.
- `ducklake_table_stats`, `ducklake_table_column_stats`,
  `ducklake_file_column_stats`, `ducklake_file_variant_stats`: row/file/column
  statistics.
- `ducklake_partition_info`, `ducklake_partition_column`,
  `ducklake_file_partition_value`: partitioning.
- `ducklake_sort_info`, `ducklake_sort_expression`: sort order.
- `ducklake_tag`, `ducklake_column_tag`: local term/tag.

Target snapshot 결정:

- build step 직후에는 새로 생긴 latest snapshot을 사용한다.
- `--snapshot-version`이 있으면 해당 snapshot id를 사용한다.
- `--snapshot-time`이 있으면 해당 시점 snapshot을 사용한다.
- 둘 다 없으면 `ducklake_snapshot`의 `max(snapshot_id)`를 사용한다.

Snapshot visibility predicate:

```sql
<snapshot_id> >= begin_snapshot
AND (<snapshot_id> < end_snapshot OR end_snapshot IS NULL)
```

## 11. Routing/Generation 기준

Routing은 LLM 호출 전에 deterministic signal을 먼저 사용한다.

- `1.0`: build decision source, DuckLake metadata source, exact
  `table_id`/`view_id`, direct SQL read/write reference.
- `0.9`: DuckLake view SQL에서 직접 참조.
- `0.8`: data/delete file path 또는 filename match.
- `0.6`: strong column overlap 또는 tag match.
- `0.4`: weak textual mention.
- `<0.4`: LLM routing이 명시적으로 promote하지 않으면 제외.

Generation 제약:

- DuckLake record count, file size, min/max stat은 metadata fact로만 사용한다.
- business meaning은 source 문서/SQL/코드/decision 근거가 있을 때만 쓴다.
- build decision의 assumption은 fact가 아니라 assumption으로 표시한다.
- DuckLake delete file은 update/delete lifecycle evidence이지 upstream asset이
  아니다.
- DuckLake format-level index/primary key/foreign key/unique/check constraint가
  없다는 점을 잘못된 data quality claim으로 바꾸지 않는다.
- 수동 편집 section은 가능한 한 보존한다.

## 12. Eval 기준

`duckcat eval`은 지식팩이 실제 lake build 상태와 맞는지 확인한다.

Deterministic checks:

- `catalog/build-log.md`가 존재한다.
- `catalog/trajectory.json`에 executed SQL, snapshot, generated files가 있다.
- 각 `decisions/*.md`가 관련 asset 문서에 연결되어 있다.
- 각 asset의 `snapshot_id`가 target snapshot과 일치한다.
- schema hash가 DuckLake metadata와 일치한다.
- `files/*.md`의 data/delete file count가 DuckLake metadata와 일치한다.
- lineage reference가 known asset 또는 external source를 가리킨다.
- 내부 Markdown link가 깨지지 않는다.

Optional judge checks:

- build decision의 assumption과 asset 문서의 fact가 구분되어 있는가?
- table grain 설명이 source evidence와 일치하는가?
- SQL/view lineage가 실제 SQL과 일치하는가?
- metric caveat가 query example에 반영되어 있는가?

## 13. 선택적 Adapter 확장

이 프로젝트의 기본 방향은 MCP-first가 아니라 CLI-first다. `duckcat` CLI contract가
항상 단일 source of truth이고, 다른 통합 표면은 이 CLI를 감싸는 adapter로만
취급한다.

MCP server를 추가하더라도 새 core logic을 만들지 않는다. MCP tool은 아래처럼
`duckcat` subcommand를 얇게 감싸야 한다.

- `ducklake_plan_build` -> `duckcat plan`
- `ducklake_execute_sql` -> `duckcat create-lake`, `duckcat ingest`,
  `duckcat model`, `duckcat build`
- `ducklake_list_assets` -> `duckcat enrich` 또는 `duckcat eval`의 discovery
  결과 읽기
- `ducklake_generate_pack` -> `duckcat enrich`
- `ducklake_eval_pack` -> `duckcat eval`
- `ducklake_refine_asset` -> `duckcat refine`

따라서 MCP는 다음 조건이 생길 때만 추가한다.

- shell command 실행보다 typed tool schema가 실제로 더 안전하거나 편하다.
- 원격 Codex 환경에서 `duckcat` CLI 설치/경로 관리가 어렵다.
- 다른 app integration이 Codex tool 형태를 요구한다.
- 여러 agent가 같은 long-running DuckLake 작업 상태를 공유해야 한다.

그 조건이 없으면 MCP를 만들지 않는다. CLI가 더 단순하고, 사람도 실행할 수 있고,
CI에서도 같은 명령으로 재현 가능하기 때문이다.

MCP를 실제로 추가하는 경우에만 plugin root에 `.mcp.json`을 추가하고,
`plugin.json`에 `"mcpServers": "./.mcp.json"`을 넣는다.

App integration도 마찬가지다. `.app.json`이 실제로 있을 때만 `plugin.json`에
`"apps": "./.app.json"`을 넣는다.

Hook 기반 자동 검사는 선택적 safety adapter로만 둔다. 예를 들어 `PostToolUse`에서
DuckDB 실행 후 `duckcat eval`을 자동 제안하거나, `Stop`에서 build-log 누락을
검사할 수 있다. 단, hook은 trust review와 현재 manifest schema 검증을 통과해야
하므로 기본 성공 조건으로 삼지 않는다.

## 14. Validation/Release 절차

Plugin scaffold 후 검증:

```bash
python3 /home/infomax/.codex/skills/.system/plugin-creator/scripts/validate_plugin.py \
  ~/plugins/ducklake-knowledge-pack
```

Repo/team marketplace를 별도로 쓰는 경우에는 marketplace root를 Codex에 먼저
등록한다.

```bash
codex plugin marketplace add ./path/to/marketplace-root
codex plugin marketplace list
codex plugin list --available --json
codex plugin add ducklake-knowledge-pack@<marketplace-name>
```

개발 중 plugin을 갱신해 Codex가 새 버전을 보게 하려면 marketplace 파일을 직접
수정하지 않는다. helper로 cachebuster를 갱신한다.

```bash
python3 /home/infomax/.codex/skills/.system/plugin-creator/scripts/update_plugin_cachebuster.py \
  ~/plugins/ducklake-knowledge-pack
```

그 다음 personal marketplace name을 읽고 reinstall한다.

```bash
python3 /home/infomax/.codex/skills/.system/plugin-creator/scripts/read_marketplace_name.py
codex plugin add ducklake-knowledge-pack@<marketplace-name>
```

업데이트를 테스트할 때는 새 thread를 시작해야 Codex가 새 skill/tool을 안전하게
pick up한다.

## 15. CLI-first 구현 순서

1. `duckcat` CLI contract를 먼저 정한다.
2. Plugin scaffold와 `plugin.json` manifest를 만든다.
3. `skills/ducklake-knowledge-pack/SKILL.md`에 `duckcat` 실행 workflow 지침을
   작성한다.
4. `duckcat plan`으로 raw file/docs/sql inspection과 build plan 생성을
   구현한다.
5. `duckcat create-lake`로 DuckLake attach/data path 초기화를 구현한다.
6. `duckcat ingest`로 raw file -> DuckLake table 생성을 구현한다.
7. `duckcat model`로 view/transformation SQL 실행과 lineage extraction을
   구현한다.
8. `ducklake_schema/table/view/column` 기반 asset discovery를 구현한다.
9. `ducklake_data_file/delete_file/stats/partition` 기반 file manifest를
   구현한다.
10. `catalog/index.md`, `ducklake.md`, `snapshots.md`, `build-log.md`,
   `decisions/*.md`, `assets/*.md`, `files/*.md` writer를 구현한다.
11. Routing/generation과 optional LLM provider adapter를 추가한다.
12. `refine_session.json`, `refine`, `eval`을 추가한다.
13. 필요성이 검증된 경우에만 MCP/App/Hook adapter를 추가한다.

이 순서는 LLM 없이도 DuckDB CLI로 DuckLake를 만들고, 그 과정의 지식을 같이
축적하는 첫 working CLI가 유용하도록 만든다. Codex plugin은 이 CLI를 안정적으로
사용하게 만드는 배포 계층이다.
