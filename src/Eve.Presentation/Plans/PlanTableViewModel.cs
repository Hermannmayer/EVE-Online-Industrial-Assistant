using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;
using Eve.Application.Queries;
using Eve.Application.Settings;
using Eve.Presentation.Tables;

namespace Eve.Presentation.Plans;

/// <summary>工业计划页：展示 v1 的 20 列生产计划表，支持备注/人物/设施/轮数行内编辑。</summary>
/// <remarks>
/// 读走 <see cref="IPlanQuery"/>，写走 <see cref="IPlanRepository"/>，本类不直接碰数据库。
/// 列定义见 <see cref="PlanTableColumns"/>——顺序与键名照搬 v1 的 plan_table_constants.py。
/// </remarks>
public sealed partial class PlanTableViewModel : ViewModelBase
{
    /// <summary>本表在设置文件里的分区键。</summary>
    /// <remarks>用物理表名而不是页面类名：同一张表将来在多个页面出现时共用一份布局。</remarks>
    public const string TableId = "production_plans";

    private readonly IPlanQuery? _query;
    private readonly IPlanRepository? _repository;
    private readonly ITableLayoutStore? _layoutStore;

    /// <summary>创建页面。</summary>
    /// <param name="query">计划查询；null 表示数据库不可用。</param>
    /// <param name="repository">计划写入；null 表示只读模式（编辑会被拒绝并提示）。</param>
    /// <param name="layoutStore">列宽/显隐/排序的持久化；null 表示不持久化（仅本次会话有效）。</param>
    public PlanTableViewModel(
        IPlanQuery? query,
        IPlanRepository? repository,
        ITableLayoutStore? layoutStore = null)
    {
        _query = query;
        _repository = repository;
        _layoutStore = layoutStore;

        Layout = new TableState(TableId, PlanTableColumnDefinitions.Build());

        // 恢复上次的布局。读失败不抛：布局是舒适度，不该挡住页面打开。
        if (_layoutStore is not null)
        {
            try
            {
                TableStatePersistence.Apply(Layout, _layoutStore.Load(TableId));
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                // 布局读不出来 → 用默认布局继续。
            }
        }

        if (query is null)
        {
            StatusText = "数据库不可用：请检查数据目录下的 user.db";
        }
        else
        {
            StatusText = "就绪";
        }
    }

    /// <summary>是否已做过首次加载。</summary>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 user 库。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>计划行。</summary>
    public ObservableCollection<PlanRowViewModel> Rows { get; } = [];

    /// <summary>列状态与排序；由视图双向绑定。</summary>
    public TableState Layout { get; }

    /// <summary>把当前布局写回设置文件。</summary>
    /// <remarks>
    /// 副作用：写设置文件。**失败静默** —— 布局存不下是小事，
    /// 不该因为磁盘只读或文件被占就把「点了保存」变成报错弹窗。
    /// </remarks>
    public void PersistLayout()
    {
        if (_layoutStore is null)
        {
            return;
        }

        try
        {
            _layoutStore.Save(TableId, TableStatePersistence.ToSnapshot(Layout));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            // 见 remarks。
        }
    }

    /// <summary>状态栏文本。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>重新载入全部计划。</summary>
    /// <remarks>副作用：清空并重建 <see cref="Rows"/>，改写 <see cref="StatusText"/>。</remarks>
    [RelayCommand]
    public void Reload()
    {
        if (_query is null)
        {
            return;
        }

        try
        {
            var rows = _query.ListAll();
            Rows.Clear();
            foreach (var row in rows)
            {
                Rows.Add(new PlanRowViewModel(row));
            }

            StatusText = string.Create(CultureInfo.InvariantCulture, $"共 {rows.Count} 条计划（20 列）");
        }
        catch (InvalidOperationException ex)
        {
            Rows.Clear();
            StatusText = "载入失败：" + ex.Message;
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            Rows.Clear();
            StatusText = "数据库查询失败：" + ex.Message;
        }
    }

    /// <summary>把某一列的行内编辑写回数据库。</summary>
    /// <param name="row">被编辑的行。</param>
    /// <param name="columnKey">列键名，必须在 <see cref="PlanTableColumns.Editable"/> 里。</param>
    /// <param name="value">新值（字符串形式，按列类型解析）。</param>
    /// <returns>写入成功返回 true。</returns>
    /// <remarks>副作用：更新 user.production_plans 的一列。</remarks>
    public bool CommitEdit(PlanRowViewModel row, string columnKey, string value)
    {
        ArgumentNullException.ThrowIfNull(row);

        if (_repository is null)
        {
            StatusText = "只读模式：数据库不可用，改动未保存";
            return false;
        }

        if (!PlanTableColumns.Editable.Contains(columnKey))
        {
            StatusText = $"该列不可编辑：{columnKey}";
            return false;
        }

        var fields = new Dictionary<string, object?>(StringComparer.Ordinal);
        switch (columnKey)
        {
            case PlanTableColumns.Notes:
                fields["notes"] = value;
                break;
            case PlanTableColumns.CharacterName:
                fields["char_name"] = value;
                break;
            case PlanTableColumns.Facility:
                fields["facility"] = value;
                break;
            case PlanTableColumns.Runs:
                // 轮数非法时保留原值：静默改成 1 会让用户以为自己改成功了。
                if (!int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var runs) || runs < 1)
                {
                    StatusText = "轮数必须是大于 0 的整数，已保留原值";
                    return false;
                }

                fields["runs"] = runs;
                break;
            default:
                StatusText = $"该列暂不支持编辑：{columnKey}";
                return false;
        }

        try
        {
            var ok = _repository.Update(row.Id, fields);
            StatusText = ok ? $"已保存 row {row.Id} 的 {columnKey}" : $"未找到 row {row.Id}";
            return ok;
        }
        catch (ArgumentException ex)
        {
            StatusText = "保存被拒绝：" + ex.Message;
            return false;
        }
    }

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}
