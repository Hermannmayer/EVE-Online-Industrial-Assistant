using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Items;

/// <summary>物品查询页：按名称搜索物品，展示分组与体积。</summary>
/// <remarks>
/// 只读页面。所有数据来自 <see cref="IItemQuery"/>，本类不直接访问数据库；
/// 数据库不存在或查询失败时把原因写进 <see cref="StatusText"/>，不让界面崩溃。
/// </remarks>
public sealed partial class ItemBrowserViewModel : ViewModelBase
{
    private const int PageSize = 200;

    private readonly IItemQuery? _query;

    /// <summary>创建页面。</summary>
    /// <param name="query">物品查询；null 表示数据库不可用（页面显示提示而不是崩溃）。</param>
    public ItemBrowserViewModel(IItemQuery? query)
    {
        _query = query;
        StatusText = query is null
            ? "数据库不可用：请检查数据目录下的 reference.db"
            : "输入关键字开始搜索；留空显示前 " + PageSize.ToString(CultureInfo.InvariantCulture) + " 项";

        // **构造时不查库**：Navigation.Build 会一次性 new 出全部页面，
        // 每个页面都在构造时 Reload 的话，启动就要串行跑完所有页面的查询 ——
        // 用户看到的是「双击图标后窗口迟迟不出来」。改为首次显示时由 View 调 EnsureLoaded。
    }

    /// <summary>是否已做过首次加载。</summary>
    /// <remarks>纯状态标记，无副作用。</remarks>
    private bool _loaded;

    /// <summary>首次显示时加载（幂等）。</summary>
    /// <remarks>副作用：读 ref 库。多次调用只生效一次。</remarks>
    public void EnsureLoaded()
    {
        if (_loaded || _query is null)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>当前结果集。</summary>
    public ObservableCollection<ItemRowViewModel> Results { get; } = [];

    /// <summary>搜索框内容。</summary>
    [ObservableProperty]
    public partial string Keyword { get; set; } = string.Empty;

    /// <summary>状态栏文本。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>判断异常是否来自数据访问层。</summary>
    /// <param name="exception">捕获到的异常。</param>
    /// <returns>来自数据库驱动时返回 true。</returns>
    /// <remarks>
    /// 按命名空间判断而不是直接 catch <c>SqliteException</c>：Presentation 不引用 Sqlite 包（分层铁律）。
    /// 这不是「裸 catch」—— 异常类型是明确限定的，且只在这一处、只为把原因显示给用户。
    /// 纯函数，无副作用。
    /// </remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;

    /// <summary>执行搜索并刷新列表。</summary>
    /// <remarks>副作用：清空并重建 <see cref="Results"/>，改写 <see cref="StatusText"/>。</remarks>
    [RelayCommand]
    public void Reload()
    {
        if (_query is null)
        {
            return;
        }

        try
        {
            var rows = _query.SearchByName(Keyword, PageSize);

            Results.Clear();
            foreach (var item in rows)
            {
                Results.Add(new ItemRowViewModel(item));
            }

            StatusText = rows.Count == 0
                ? $"没有匹配「{Keyword}」的物品"
                : string.Create(CultureInfo.InvariantCulture, $"共 {rows.Count} 条（上限 {PageSize}）");
        }
        catch (InvalidOperationException ex)
        {
            // Presentation 层不引用 Microsoft.Data.Sqlite（分层铁律），所以这里捕不到
            // SqliteException 这种具体类型；异常由 Infrastructure 的实现决定，
            // 页面只要能显示原因即可，不需要知道驱动是谁。
            Results.Clear();
            StatusText = "查询失败：" + ex.Message;
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            Results.Clear();
            StatusText = "数据库查询失败：" + ex.Message;
        }
    }
}

/// <summary>物品查询结果的一行。</summary>
public sealed class ItemRowViewModel
{
    /// <summary>从查询结果构造一行。</summary>
    /// <param name="item">物品摘要。</param>
    public ItemRowViewModel(ItemSummary item)
    {
        ArgumentNullException.ThrowIfNull(item);

        TypeId = item.TypeId;
        Name = item.ZhName ?? item.EnName ?? "(无名)";
        EnglishName = item.EnName ?? string.Empty;
        GroupName = item.ZhGroupName ?? string.Empty;
        VolumeText = item.Volume is null
            ? "—"
            : item.Volume.Value.ToString("#,##0.###", CultureInfo.InvariantCulture) + " m³";
    }

    /// <summary>类型 ID。</summary>
    public int TypeId { get; }

    /// <summary>中文名（缺失时回退英文名）。</summary>
    public string Name { get; }

    /// <summary>英文名。</summary>
    public string EnglishName { get; }

    /// <summary>分组名。
    /// </summary>
    /// <remarks>取自 item.zh_group_name：本机 category 表 47 行名称全为空串，不能用它。</remarks>
    public string GroupName { get; }

    /// <summary>体积展示文本；缺失显示为破折号而不是 0。</summary>
    public string VolumeText { get; }
}
