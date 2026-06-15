from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
import json
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "ducklake-knowledge-pack" / "scripts" / "duckcat" / "cli.py"
sys.path.insert(0, str((ROOT / "ducklake-knowledge-pack" / "scripts").resolve()))


class DuckcatCliTests(unittest.TestCase):
    def run_cli(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=cwd or ROOT,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_plan_enrich_refine_eval_without_duckdb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            raw = tmp / "raw"
            docs = tmp / "docs"
            sql = tmp / "sql"
            catalog = tmp / "catalog"
            raw.mkdir()
            docs.mkdir()
            sql.mkdir()
            (raw / "orders.csv").write_text("order_id,customer_id,total_amount\n1,c1,25.00\n", encoding="utf-8")
            (docs / "revenue.md").write_text("# Revenue\nOrders support revenue reporting.\n", encoding="utf-8")
            (sql / "monthly_revenue.sql").write_text(
                "CREATE VIEW monthly_revenue AS "
                "SELECT customer_id, sum(total_amount) AS revenue FROM orders GROUP BY 1;\n",
                encoding="utf-8",
            )

            plan = self.run_cli(
                "plan",
                "--raw",
                str(raw),
                "--docs",
                str(docs),
                "--sql",
                str(sql),
                "--repo",
                str(tmp),
                "--out",
                str(catalog / "build-plan.md"),
            )
            self.assertEqual(plan.returncode, 0, plan.stderr)

            enrich = self.run_cli(
                "enrich",
                "--raw",
                str(raw),
                "--docs",
                str(docs),
                "--sql",
                str(sql),
                "--repo",
                str(tmp),
                "--out",
                str(catalog),
            )
            self.assertEqual(enrich.returncode, 0, enrich.stderr)

            refine = self.run_cli(
                "refine",
                "--catalog",
                str(catalog),
                "--instruction",
                "Clarify revenue caveat",
                "--target",
                "assets/orders.md",
            )
            self.assertEqual(refine.returncode, 0, refine.stderr)

            eval_result = self.run_cli("eval", "--catalog", str(catalog))
            self.assertEqual(eval_result.returncode, 0, eval_result.stdout + eval_result.stderr)
            self.assertIn("PASS", eval_result.stdout)

            expected = [
                "index.md",
                "ducklake.md",
                "snapshots.md",
                "build-plan.md",
                "build-log.md",
                "trajectory.json",
                "refine_session.json",
                "assets/orders.md",
                "files/orders.md",
                "lineage/orders.md",
                "queries/orders.md",
                "decisions/create-table-orders.md",
            ]
            for rel in expected:
                self.assertTrue((catalog / rel).exists(), rel)
            trajectory = json.loads((catalog / "trajectory.json").read_text(encoding="utf-8"))
            self.assertIn("orders", trajectory.get("routes", {}))
            self.assertTrue(trajectory["routes"]["orders"])
            refine_session = json.loads((catalog / "refine_session.json").read_text(encoding="utf-8"))
            event = refine_session["events"][-1]
            self.assertEqual(event["target_asset"], "orders")
            self.assertTrue(event["grounding_routes"])
            self.assertIn("Grounding:", (catalog / "assets" / "orders.md").read_text(encoding="utf-8"))

    def test_model_expands_sql_directory(self) -> None:
        from duckcat import build as build_module

        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            sql_dir = tmp / "sql"
            catalog = tmp / "catalog"
            sql_dir.mkdir()
            (sql_dir / "view_orders.sql").write_text("CREATE VIEW v_orders AS SELECT 1 AS order_id;\n", encoding="utf-8")

            runner = mock.Mock()
            with mock.patch.object(build_module, "DuckDBRunner", return_value=runner), mock.patch.object(
                build_module, "discover_ducklake", return_value=build_module.DuckLakeMetadata(snapshot_id=1)
            ):
                build_module.model("ducklake:test.ducklake", [sql_dir], catalog)

            runner.execute.assert_called_once_with("CREATE VIEW v_orders AS SELECT 1 AS order_id;")
            self.assertTrue((catalog / "build-log.md").exists())

    def test_model_materializes_dbt_sql_as_view(self) -> None:
        from duckcat import build as build_module

        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            dbt = tmp / "target"
            models = dbt / "models"
            catalog = tmp / "catalog"
            models.mkdir(parents=True)
            (models / "fct_orders.sql").write_text("SELECT order_id, customer_id FROM orders;\n", encoding="utf-8")
            (dbt / "manifest.json").write_text(
                json.dumps(
                    {
                        "nodes": {
                            "model.pkg.fct_orders": {
                                "resource_type": "model",
                                "name": "fct_orders",
                                "alias": "fct_orders",
                                "relation_name": "main.fct_orders",
                                "original_file_path": "models/fct_orders.sql",
                                "columns": {"order_id": {}, "customer_id": {}},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            runner = mock.Mock()
            with mock.patch.object(build_module, "DuckDBRunner", return_value=runner), mock.patch.object(
                build_module, "discover_ducklake", return_value=build_module.DuckLakeMetadata(snapshot_id=1)
            ):
                build_module.model("ducklake:test.ducklake", [], catalog, dbt=[dbt], materialize_dbt=True)

            runner.execute.assert_called_once()
            executed = runner.execute.call_args.args[0]
            self.assertIn('CREATE VIEW IF NOT EXISTS "fct_orders" AS', executed)
            self.assertIn("SELECT order_id, customer_id FROM orders", executed)

    def test_enrich_passes_snapshot_options_to_discovery(self) -> None:
        from duckcat import build as build_module

        with tempfile.TemporaryDirectory() as tmp_name:
            catalog = Path(tmp_name) / "catalog"
            with mock.patch.object(build_module, "discover_ducklake", return_value=build_module.DuckLakeMetadata(snapshot_id=7)) as discover:
                build_module.enrich(
                    "ducklake:test.ducklake",
                    docs=[],
                    sql=[],
                    repo=None,
                    out=catalog,
                    snapshot_version=7,
                    snapshot_time="2026-06-15T00:00:00Z",
                )

            discover.assert_called_once_with(
                "ducklake:test.ducklake",
                snapshot_version=7,
                snapshot_time="2026-06-15T00:00:00Z",
            )
            trajectory = json.loads((catalog / "trajectory.json").read_text(encoding="utf-8"))
            self.assertEqual(trajectory["snapshot_id"], 7)

    def test_plan_reports_dbt_models_risks_and_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            raw = tmp / "raw"
            dbt = tmp / "target"
            sql = tmp / "sql"
            catalog = tmp / "catalog"
            raw.mkdir()
            dbt.mkdir()
            sql.mkdir()
            (raw / "orders.csv").write_text(
                "order_id,customer_id,created_at,total_amount\n1,c1,2026-06-15,25.00\n",
                encoding="utf-8",
            )
            (raw / "customers.csv").write_text("customer_id,email\nc1,a@example.com\n", encoding="utf-8")
            (sql / "danger.sql").write_text("CREATE OR REPLACE VIEW risky AS SELECT * FROM orders;\n", encoding="utf-8")
            (dbt / "manifest.json").write_text(
                json.dumps(
                    {
                        "nodes": {
                            "model.pkg.fct_orders": {
                                "resource_type": "model",
                                "name": "fct_orders",
                                "alias": "fct_orders",
                                "relation_name": "main.fct_orders",
                                "original_file_path": "models/fct_orders.sql",
                                "columns": {"order_id": {}, "customer_id": {}, "created_at": {}},
                                "depends_on": {"nodes": ["model.pkg.stg_orders"]},
                                "description": "Orders fact table",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            plan = self.run_cli(
                "plan",
                "--raw",
                str(raw),
                "--sql",
                str(sql),
                "--dbt",
                str(dbt),
                "--out",
                str(catalog / "build-plan.md"),
            )
            self.assertEqual(plan.returncode, 0, plan.stderr)
            text = (catalog / "build-plan.md").read_text(encoding="utf-8")
            self.assertIn("## dbt Models", text)
            self.assertIn("`fct_orders`", text)
            self.assertIn("`customers` <-> `orders` on `customer_id`", text)
            self.assertIn("`orders`: `order_id`", text)
            self.assertIn("`orders`: `created_at`", text)
            self.assertIn("create or replace", text.lower())

    def test_routing_uses_strong_column_overlap(self) -> None:
        from duckcat.routing import route_context

        with tempfile.TemporaryDirectory() as tmp_name:
            doc = Path(tmp_name) / "metrics.md"
            doc.write_text("Revenue is grouped by order_id and customer_id before refunds.", encoding="utf-8")
            routes = route_context(
                "orders",
                [doc],
                {},
                asset_columns=["order_id", "customer_id", "total_amount"],
            )

            self.assertEqual(routes[0]["score"], 0.6)
            self.assertIn("strong column overlap", str(routes[0]["reason"]))

    def test_sql_lineage_handles_ctes_quoted_names_and_writes(self) -> None:
        from duckcat.lineage import extract_sql_lineage

        sql = """
        -- FROM ignored_comment
        CREATE OR REPLACE VIEW "analytics"."net revenue" AS
        WITH refunds_by_order AS (
          SELECT order_id, sum(amount) AS refund_amount
          FROM raw.refunds
          GROUP BY 1
        ),
        orders AS (
          SELECT * FROM raw.orders
        )
        SELECT o.order_id, r.refund_amount
        FROM orders o
        LEFT JOIN refunds_by_order r ON o.order_id = r.order_id;

        INSERT INTO mart.monthly_revenue
        SELECT * FROM "analytics"."net revenue";

        UPDATE mart.customer_summary SET touched = true FROM raw.customers;
        """

        lineage = extract_sql_lineage(sql)

        self.assertEqual(lineage["outputs"], ["analytics.net revenue", "mart.customer_summary", "mart.monthly_revenue"])
        self.assertEqual(lineage["inputs"], ["raw.customers", "raw.orders", "raw.refunds"])

    def test_eval_fails_on_live_schema_mismatch(self) -> None:
        from duckcat import eval as eval_module

        with tempfile.TemporaryDirectory() as tmp_name:
            catalog = Path(tmp_name) / "catalog"
            (catalog / "assets").mkdir(parents=True)
            (catalog / "files").mkdir()
            (catalog / "lineage").mkdir()
            (catalog / "queries").mkdir()
            (catalog / "decisions").mkdir()
            (catalog / "index.md").write_text("# Index\n", encoding="utf-8")
            (catalog / "ducklake.md").write_text("---\nid: ducklake\nsnapshot_id: 2\n---\n# DuckLake\n", encoding="utf-8")
            (catalog / "snapshots.md").write_text("---\nid: snapshots\ntarget_snapshot_id: 2\n---\n# Snapshots\n", encoding="utf-8")
            (catalog / "build-log.md").write_text("# Build Log\n", encoding="utf-8")
            (catalog / "trajectory.json").write_text(
                json.dumps({"snapshot_id": 2, "executed_sql": [], "generated_files": ["assets/orders.md"], "routes": {"orders": [{"path": "docs/orders.md"}]}}),
                encoding="utf-8",
            )
            (catalog / "assets" / "orders.md").write_text(
                "---\n"
                "id: main_orders\n"
                "type: table\n"
                "name: orders\n"
                "snapshot_id: 2\n"
                "schema_hash: sha256:6ab9f29c585c387816de71ad42f5da74c318a316a9bf9bbeb486d2e5acecde89\n"
                "created_by_decision: create-table-orders\n"
                "---\n"
                "# orders\n\n"
                "## Purpose\nx\n\n## Snapshot\nx\n\n## Build Decision\nx\n\n"
                "## Schema\n- `order_id`\n- `customer_id`\n- `total_amount`\n\n"
                "## Grain\nx\n\n## Files and Statistics\nx\n\n## Lineage\nx\n\n## Usage Notes\nx\n\n## Source Evidence\nx\n",
                encoding="utf-8",
            )
            (catalog / "files" / "orders.md").write_text(
                "---\nid: files_orders\nasset_id: main_orders\ndata_file_count: 0\ndelete_file_count: 0\n---\n# Files\n",
                encoding="utf-8",
            )
            (catalog / "lineage" / "orders.md").write_text("---\nid: lineage_orders\nasset_id: main_orders\n---\n# Lineage\n", encoding="utf-8")
            (catalog / "queries" / "orders.md").write_text("---\nid: queries_orders\nasset_id: main_orders\n---\n# Queries\n", encoding="utf-8")
            (catalog / "decisions" / "create-table-orders.md").write_text(
                "---\nid: create-table-orders\nasset_id: main_orders\n---\n# Decision\n",
                encoding="utf-8",
            )
            metadata = eval_module.DuckLakeMetadata(
                snapshot_id=2,
                tables=[{"table_name": "orders"}],
                columns=[
                    {"table_name": "orders", "column_name": "order_id"},
                    {"table_name": "orders", "column_name": "customer_id"},
                ],
            )
            with mock.patch.object(eval_module, "discover_ducklake", return_value=metadata):
                result = eval_module.evaluate_catalog(catalog, ducklake="ducklake:test.ducklake")

            self.assertFalse(result.ok)
            self.assertTrue(any(check["name"] == "live-schema:orders.md" and check["status"] == "fail" for check in result.checks))

    def test_enrich_generates_dbt_external_asset(self) -> None:
        from duckcat import eval as eval_module

        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            dbt = tmp / "target"
            sql_models = dbt / "models"
            catalog = tmp / "catalog"
            dbt.mkdir()
            sql_models.mkdir()
            (sql_models / "fct_orders.sql").write_text(
                "SELECT order_id, customer_id, created_at FROM orders\n",
                encoding="utf-8",
            )
            (dbt / "manifest.json").write_text(
                json.dumps(
                    {
                        "nodes": {
                            "model.pkg.fct_orders": {
                                "resource_type": "model",
                                "name": "fct_orders",
                                "alias": "fct_orders",
                                "relation_name": "analytics.fct_orders",
                                "original_file_path": "models/fct_orders.sql",
                                "columns": {"order_id": {}, "customer_id": {}, "created_at": {}},
                                "depends_on": {"nodes": ["model.pkg.orders"]},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            enrich = self.run_cli("enrich", "--dbt", str(dbt), "--out", str(catalog))
            self.assertEqual(enrich.returncode, 0, enrich.stderr)
            asset = catalog / "assets" / "fct_orders.md"
            self.assertTrue(asset.exists())
            text = asset.read_text(encoding="utf-8")
            self.assertIn('catalog_kind: "dbt"', text)
            self.assertIn('relation: "analytics.fct_orders"', text)
            self.assertIn("snapshot_id: null", text)
            self.assertTrue((catalog / "queries" / "fct_orders.md").exists())

            metadata = eval_module.DuckLakeMetadata(snapshot_id=1, tables=[{"table_name": "orders"}])
            with mock.patch.object(eval_module, "discover_ducklake", return_value=metadata):
                result = eval_module.evaluate_catalog(catalog, ducklake="ducklake:test.ducklake")

            self.assertTrue(result.ok)
            self.assertTrue(
                any(
                    check["name"] == "live-asset:fct_orders.md"
                    and "skipped non-DuckLake asset" in check["detail"]
                    for check in result.checks
                )
            )


if __name__ == "__main__":
    unittest.main()
