using Eve.Infrastructure.Commands;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

var src = @"C:\Users\Nightwatchman\Desktop\EVE-Online-Industrial-Assistant\database\user.db";
var work = Path.Combine(Path.GetTempPath(), "reuse_" + Guid.NewGuid().ToString("N") + ".db");
File.Copy(src, work, overwrite: true);

var paths = new EveDatabasePaths(
    Ref: @"C:\Users\Nightwatchman\Desktop\EVE-Online-Industrial-Assistant\database\reference.db",
    Market: @"C:\Users\Nightwatchman\Desktop\EVE-Online-Industrial-Assistant\database\market.db",
    User: work,
    Blueprint: @"C:\Users\Nightwatchman\Desktop\EVE-Online-Industrial-Assistant\database\blueprint.db");

// **每次查询都开新连接，但强制 checkpoint 后再读**：
// WAL 模式下独立连接可能读到旧快照，这是前面误判的根源。
string Q(string sql)
{
    using var c = new SqliteConnection("Data Source=" + work);
    c.Open();
    using (var wal = c.CreateCommand()) { wal.CommandText = "PRAGMA wal_checkpoint(TRUNCATE)"; try { wal.ExecuteNonQuery(); } catch (SqliteException) { } }
    using var cmd = c.CreateCommand();
    cmd.CommandText = sql;
    var v = cmd.ExecuteScalar();
    c.Close();
    return v?.ToString() ?? "(null)";
}

void Run(string sql)
{
    using var c = new SqliteConnection("Data Source=" + work);
    c.Open();
    using var cmd = c.CreateCommand();
    cmd.CommandText = sql;
    cmd.ExecuteNonQuery();
    c.Close();
}

int pass = 0, fail = 0;
void Check(string name, bool ok, string? detail = null)
{
    Console.WriteLine($"  [{(ok ? "PASS" : "FAIL")}] {name}{(detail is null ? "" : "  " + detail)}");
    if (ok) pass++; else fail++;
}

Run("INSERT INTO production_plans "
    + "(id, product_type_id, product_name, runs, parallels, status, started_at, completed_at, "
    + "deposited, material_short, deducted_materials, material_cost_snapshot, "
    + "actual_output_runs, bp_attempt_short, assigned_blueprint_id) VALUES "
    + "(9002, 34, 'test', 10, 2, 'completed', '2026-12-01 10:00:00', '2026-12-02 10:00:00', "
    + "1, 'short', 'deducted', 'snapshot', 10, 'bpshort', 555)");

Console.WriteLine("=== 复用前");
Console.WriteLine("  started_at=" + Q("SELECT started_at FROM production_plans WHERE id=9002"));

using var db = new EveDatabase(paths);
var cmd2 = new SqlitePlanExecutionCommand(db);
var r = cmd2.ResetForReuse(9002);

Console.WriteLine($"\n=== 结果 Ok={r.Ok} Code={r.Code}");
Console.WriteLine("\n=== 字段检查（每次查询前 force checkpoint）");
Check("status → pending", Q("SELECT status FROM production_plans WHERE id=9002") == "pending", Q("SELECT status FROM production_plans WHERE id=9002"));
Check("started_at → NULL", Q("SELECT started_at FROM production_plans WHERE id=9002") == "(null)", Q("SELECT started_at FROM production_plans WHERE id=9002"));
Check("completed_at → NULL", Q("SELECT completed_at FROM production_plans WHERE id=9002") == "(null)", Q("SELECT completed_at FROM production_plans WHERE id=9002"));
Check("deposited → 0", Q("SELECT deposited FROM production_plans WHERE id=9002") == "0");
Check("material_short → 空", Q("SELECT material_short FROM production_plans WHERE id=9002") == "");
Check("deducted_materials → 空", Q("SELECT deducted_materials FROM production_plans WHERE id=9002") == "");
Check("material_cost_snapshot → 空", Q("SELECT material_cost_snapshot FROM production_plans WHERE id=9002") == "");
Check("actual_output_runs → NULL", Q("SELECT actual_output_runs FROM production_plans WHERE id=9002") == "(null)", Q("SELECT actual_output_runs FROM production_plans WHERE id=9002"));
Check("bp_attempt_short → NULL", Q("SELECT bp_attempt_short FROM production_plans WHERE id=9002") == "(null)", Q("SELECT bp_attempt_short FROM production_plans WHERE id=9002"));
Check("assigned_blueprint_id → NULL", Q("SELECT assigned_blueprint_id FROM production_plans WHERE id=9002") == "(null)");

try { File.Delete(work); } catch (IOException) { }
Console.WriteLine($"\n=== {pass} 通过 / {fail} 失败");
