using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;

namespace Eve.Presentation.Spike;

/// <summary>spike 用计划行：20 列，其中数量、人物、备注三列可编辑。</summary>
public sealed partial class PlanRowViewModel : ObservableObject
{
    private static readonly string[] ItemNames =
    [
        "Tritanium", "Pyerite", "Mexallon", "Isogen", "Nocxium", "Zydrine",
        "Megacyte", "Morphite", "Construction Blocks", "Capital Armor Plates",
    ];

    private static readonly string[] Categories = ["基础材料", "精炼产物", "组件", "旗舰件"];

    private static readonly string[] Characters = ["Tester A", "Tester B", "Tester C"];

    private static readonly string[] Facilities = ["Raitaru", "Sotiyo", "Athanor", "工程复合体"];

    private static readonly string[] Systems = ["Jita", "Amarr", "Dodixie", "Rens", "1DQ1-A"];

    public int Id { get; init; }

    public string Item { get; init; } = string.Empty;

    public string Category { get; init; } = string.Empty;

    public string Facility { get; init; } = string.Empty;

    public string System { get; init; } = string.Empty;

    public decimal UnitPrice { get; set; }

    public decimal MaterialCost { get; set; }

    public decimal InstallCost { get; set; }

    public decimal Tax { get; set; }

    public int Days { get; init; }

    public string Risk { get; init; } = string.Empty;

    [ObservableProperty]
    public partial int Quantity { get; set; }

    [ObservableProperty]
    public partial string Character { get; set; } = string.Empty;

    [ObservableProperty]
    public partial string Note { get; set; } = string.Empty;

    public decimal UnitCost => MaterialCost + InstallCost + Tax;

    public decimal UnitSell => UnitPrice;

    public decimal UnitProfit => UnitSell - UnitCost;

    public decimal Margin => UnitCost <= 0m ? 0m : UnitProfit / UnitCost;

    public decimal TotalValue => UnitSell * Quantity;

    /// <summary>状态文本：默认按盈亏推导，可被行内操作（如标记已购买）覆盖。</summary>
    [ObservableProperty]
    public partial string Status { get; set; } = string.Empty;

    /// <summary>重新按盈亏推导状态；仅在未被人工覆盖时生效。</summary>
    /// <remarks>副作用：改写 Status。</remarks>
    public void RefreshDerivedStatus()
    {
        if (!IsStatusOverridden)
        {
            Status = UnitProfit > 0m ? "可制造" : "亏损";
        }
    }

    /// <summary>状态是否已被人工覆盖（例如标记已购买）。</summary>
    public bool IsStatusOverridden { get; private set; }

    /// <summary>把状态标记为人工指定的值。</summary>
    /// <param name="status">新状态文本。</param>
    /// <remarks>副作用：改写 Status 并置 IsStatusOverridden。</remarks>
    public void OverrideStatus(string status)
    {
        Status = status;
        IsStatusOverridden = true;
    }

    public string UnitPriceText => UnitPrice.ToString("#,##0.00", CultureInfo.InvariantCulture);

    public string MaterialCostText => MaterialCost.ToString("#,##0.00", CultureInfo.InvariantCulture);

    public string InstallCostText => InstallCost.ToString("#,##0.00", CultureInfo.InvariantCulture);

    public string TaxText => Tax.ToString("#,##0.00", CultureInfo.InvariantCulture);

    public string UnitCostText => UnitCost.ToString("#,##0.00", CultureInfo.InvariantCulture);

    public string UnitSellText => UnitSell.ToString("#,##0.00", CultureInfo.InvariantCulture);

    public string UnitProfitText => UnitProfit.ToString("#,##0.00", CultureInfo.InvariantCulture);

    public string MarginText => (Margin * 100m).ToString("0.0", CultureInfo.InvariantCulture) + "%";

    public string TotalValueText => TotalValue.ToString("#,##0", CultureInfo.InvariantCulture);

    public string DaysText => Days.ToString(CultureInfo.InvariantCulture) + " 天";

    /// <summary>用新数据覆盖可变列；只触发属性通知，不换对象。</summary>
    public void ApplyFrom(PlanRowViewModel fresh)
    {
        UnitPrice = fresh.UnitPrice;
        MaterialCost = fresh.MaterialCost;
        InstallCost = fresh.InstallCost;
        Tax = fresh.Tax;

        OnPropertyChanged(nameof(UnitPriceText));
        OnPropertyChanged(nameof(MaterialCostText));
        OnPropertyChanged(nameof(InstallCostText));
        OnPropertyChanged(nameof(TaxText));
        OnPropertyChanged(nameof(UnitCost));
        OnPropertyChanged(nameof(UnitCostText));
        OnPropertyChanged(nameof(UnitSell));
        OnPropertyChanged(nameof(UnitSellText));
        OnPropertyChanged(nameof(UnitProfit));
        OnPropertyChanged(nameof(UnitProfitText));
        OnPropertyChanged(nameof(Margin));
        OnPropertyChanged(nameof(MarginText));
        OnPropertyChanged(nameof(TotalValue));
        OnPropertyChanged(nameof(TotalValueText));
        OnPropertyChanged(nameof(Status));
    }

    public static PlanRowViewModel Create(int id, int seed)
    {
        var material = 100m + (seed * 7919 % 9000);
        var install = 20m + (seed * 104_729 % 900);
        var tax = (material + install) * 0.02m;
        var cost = material + install + tax;
        var marginFactor = 0.86m + (seed * 31 % 40) / 100m;

        return new PlanRowViewModel
        {
            Id = id,
            Item = ItemNames[seed % ItemNames.Length],
            Category = Categories[seed % Categories.Length],
            Facility = Facilities[seed % Facilities.Length],
            System = Systems[seed % Systems.Length],
            Days = 1 + (seed % 21),
            Risk = seed % 7 == 0 ? "高" : seed % 3 == 0 ? "中" : "低",
            UnitPrice = Math.Round(cost * marginFactor, 2),
            MaterialCost = material,
            InstallCost = install,
            Tax = Math.Round(tax, 2),
            Quantity = 1 + (seed % 500),
            Character = Characters[seed % Characters.Length],
            Note = "spike 行 " + id.ToString(CultureInfo.InvariantCulture),
            Status = cost <= 0m || Math.Round(cost * marginFactor, 2) - cost > 0m ? "可制造" : "亏损",
        };
    }
}
