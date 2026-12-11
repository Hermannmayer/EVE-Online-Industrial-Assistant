using System.Globalization;

namespace Eve.Presentation.Services;

/// <summary>
/// 12 lightweight standard dialog helpers built strictly on top of
/// <see cref="IDialogService"/>'s 4 generic windows (zero new XAML windows).
/// </summary>
public static class StandardDialogs
{
    /// <summary>1. Prompts for a positive integer quantity.</summary>
    public static async Task<long?> PromptQuantityAsync(
        this IDialogService dialogs,
        string itemName,
        long currentQuantity,
        CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(dialogs);
        _ = cancellationToken;

        var raw = await dialogs.PromptTextAsync(
            title: "修改数量",
            label: $"请输入「{itemName}」的新数量：",
            initialValue: currentQuantity.ToString(CultureInfo.InvariantCulture),
            placeholder: "正整数").ConfigureAwait(true);

        if (string.IsNullOrWhiteSpace(raw))
        {
            return null;
        }

        return long.TryParse(raw.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed) && parsed > 0
            ? parsed
            : null;
    }

    /// <summary>2. Prompts for a single-line or short note text.</summary>
    public static Task<string?> PromptNoteAsync(
        this IDialogService dialogs,
        string targetLabel,
        string? currentNote = null)
    {
        ArgumentNullException.ThrowIfNull(dialogs);
        return dialogs.PromptTextAsync(
            title: "修改备注",
            label: $"为「{targetLabel}」填写备注：",
            initialValue: currentNote ?? string.Empty,
            placeholder: "输入备注（留空可清除）");
    }

    /// <summary>3. Prompts for batch ME / TE levels on selected blueprints.</summary>
    public static async Task<(int Me, int Te)?> PromptBatchMeTeAsync(
        this IDialogService dialogs,
        int selectedCount,
        int defaultMe = 10,
        int defaultTe = 20)
    {
        ArgumentNullException.ThrowIfNull(dialogs);

        var values = await dialogs.ShowFormAsync(
            title: $"批量修改 ME / TE（{selectedCount} 项）",
            fields:
            [
                new FormFieldSpec("me", "材料等级 (ME, 0-10)", FormFieldKind.Integer, defaultMe.ToString(CultureInfo.InvariantCulture), IsRequired: true),
                new FormFieldSpec("te", "时间等级 (TE, 0-20)", FormFieldKind.Integer, defaultTe.ToString(CultureInfo.InvariantCulture), IsRequired: true),
            ],
            confirmText: "应用").ConfigureAwait(true);

        if (values is null)
        {
            return null;
        }

        if (!int.TryParse(values.GetValueOrDefault("me"), NumberStyles.Integer, CultureInfo.InvariantCulture, out var me) ||
            !int.TryParse(values.GetValueOrDefault("te"), NumberStyles.Integer, CultureInfo.InvariantCulture, out var te))
        {
            return null;
        }

        me = Math.Clamp(me, 0, 10);
        te = Math.Clamp(te, 0, 20);
        return (me, te);
    }

    /// <summary>4. Prompts to batch-move selected items or blueprints to a target hangar.</summary>
    public static async Task<string?> PromptBatchMoveHangarAsync(
        this IDialogService dialogs,
        int selectedCount,
        IReadOnlyList<string> hangarNames)
    {
        ArgumentNullException.ThrowIfNull(dialogs);
        ArgumentNullException.ThrowIfNull(hangarNames);

        var options = hangarNames
            .Where(static n => !string.IsNullOrWhiteSpace(n) && n != "全部机库")
            .Select(static n => new PickerOption(n, n))
            .ToList();

        var picked = await dialogs.PickFromListAsync(
            title: $"批量移动机库（已选 {selectedCount} 项）",
            options: options,
            searchPlaceholder: "搜索目标机库...").ConfigureAwait(true);

        return picked?.Id;
    }

    /// <summary>5. Confirms deletion of inventory items, blueprints, or production plans.</summary>
    public static Task<bool> ConfirmDeleteAsync(
        this IDialogService dialogs,
        string entityKind,
        string targetDescription,
        int count = 1)
    {
        ArgumentNullException.ThrowIfNull(dialogs);
        var scope = count > 1 ? $"这 {count} 条{entityKind}" : $"「{targetDescription}」";
        return dialogs.ConfirmAsync(
            title: $"确认删除{entityKind}",
            message: $"确定要删除{scope}吗？此操作不可撤销。",
            confirmText: "删除",
            cancelText: "取消",
            isDestructive: true);
    }

    /// <summary>6. Prompts for watchlist buy/sell alert price thresholds.</summary>
    public static async Task<(decimal? BuyAlert, decimal? SellAlert)?> PromptWatchlistAlertAsync(
        this IDialogService dialogs,
        string itemName,
        decimal? currentBuyAlert = null,
        decimal? currentSellAlert = null)
    {
        ArgumentNullException.ThrowIfNull(dialogs);

        var values = await dialogs.ShowFormAsync(
            title: $"设置预警价 · {itemName}",
            fields:
            [
                new FormFieldSpec("buy", "低价买入预警 (ISK)", FormFieldKind.Decimal, currentBuyAlert?.ToString("0.##", CultureInfo.InvariantCulture) ?? string.Empty, Placeholder: "留空表示不启用"),
                new FormFieldSpec("sell", "高价卖出预警 (ISK)", FormFieldKind.Decimal, currentSellAlert?.ToString("0.##", CultureInfo.InvariantCulture) ?? string.Empty, Placeholder: "留空表示不启用"),
            ],
            confirmText: "保存预警").ConfigureAwait(true);

        if (values is null)
        {
            return null;
        }

        decimal? buy = decimal.TryParse(values.GetValueOrDefault("buy"), NumberStyles.Number, CultureInfo.InvariantCulture, out var b) && b > 0 ? b : null;
        decimal? sell = decimal.TryParse(values.GetValueOrDefault("sell"), NumberStyles.Number, CultureInfo.InvariantCulture, out var s) && s > 0 ? s : null;
        return (buy, sell);
    }

    /// <summary>7. Prompts to create or rename a hangar.</summary>
    public static Task<string?> PromptHangarNameAsync(
        this IDialogService dialogs,
        string? currentName = null)
    {
        ArgumentNullException.ThrowIfNull(dialogs);
        var isRename = !string.IsNullOrWhiteSpace(currentName);
        return dialogs.PromptTextAsync(
            title: isRename ? "重命名机库" : "新建机库",
            label: isRename ? $"将机库「{currentName}」重命名为：" : "请输入新机库名称：",
            initialValue: currentName ?? string.Empty,
            placeholder: "例如：吉他制造主库");
    }

    /// <summary>8. Prompts for multi-line pasted text for inventory, blueprints, or appraisal.</summary>
    public static Task<string?> PromptPasteImportAsync(
        this IDialogService dialogs,
        string title = "粘贴导入文本",
        string label = "请从游戏内 Ctrl+C 复制后粘贴到下方：",
        string? placeholder = null)
    {
        ArgumentNullException.ThrowIfNull(dialogs);
        return dialogs.PromptTextAsync(
            title: title,
            label: label,
            initialValue: string.Empty,
            placeholder: placeholder ?? "支持物品清单、合约或蓝图文本...",
            multiline: true);
    }

    /// <summary>9. Picks a character from a list.</summary>
    public static Task<PickerOption?> PickCharacterAsync(
        this IDialogService dialogs,
        IReadOnlyList<PickerOption> characters,
        string title = "选择人物")
    {
        ArgumentNullException.ThrowIfNull(dialogs);
        ArgumentNullException.ThrowIfNull(characters);
        return dialogs.PickFromListAsync(title, characters, "搜索角色名称...");
    }

    /// <summary>10. Picks a single target hangar.</summary>
    public static async Task<string?> PickTargetHangarAsync(
        this IDialogService dialogs,
        IReadOnlyList<string> hangarNames,
        string title = "选择目标机库")
    {
        ArgumentNullException.ThrowIfNull(dialogs);
        ArgumentNullException.ThrowIfNull(hangarNames);

        var options = hangarNames
            .Where(static n => !string.IsNullOrWhiteSpace(n) && n != "全部机库")
            .Select(static n => new PickerOption(n, n))
            .ToList();

        var picked = await dialogs.PickFromListAsync(title, options, "搜索机库...").ConfigureAwait(true);
        return picked?.Id;
    }

    /// <summary>11. Picks a copy / export format.</summary>
    public static async Task<string?> PickExportFormatAsync(
        this IDialogService dialogs,
        string title = "选择复制 / 导出格式")
    {
        ArgumentNullException.ThrowIfNull(dialogs);

        var options = new PickerOption[]
        {
            new("tsv", "制表符分隔 (TSV / Excel)", "适合直接粘贴到 Excel 或 Google Sheets"),
            new("csv", "逗号分隔 (CSV)", "标准逗号分隔文本"),
            new("ingame", "游戏内多买格式 (Multibuy)", "物品名 + 数量，可直接粘贴到游戏多买窗口"),
            new("json", "JSON 结构化数据", "完整字段 JSON"),
        };

        var picked = await dialogs.PickFromListAsync(title, options, "筛选格式...").ConfigureAwait(true);
        return picked?.Id;
    }

    /// <summary>12. Prompts for price discount and tax rate adjustments.</summary>
    public static async Task<(decimal DiscountPct, decimal TaxPct)?> PromptDiscountAndTaxAsync(
        this IDialogService dialogs,
        decimal currentDiscountPct = 0m,
        decimal currentTaxPct = 3.6m)
    {
        ArgumentNullException.ThrowIfNull(dialogs);

        var values = await dialogs.ShowFormAsync(
            title: "价格折扣 / 税率微调",
            fields:
            [
                new FormFieldSpec("discount", "价格折扣 (%)", FormFieldKind.Decimal, currentDiscountPct.ToString("0.##", CultureInfo.InvariantCulture)),
                new FormFieldSpec("tax", "交易税率 (%)", FormFieldKind.Decimal, currentTaxPct.ToString("0.##", CultureInfo.InvariantCulture)),
            ],
            confirmText: "应用").ConfigureAwait(true);

        if (values is null)
        {
            return null;
        }

        var discount = decimal.TryParse(values.GetValueOrDefault("discount"), NumberStyles.Number, CultureInfo.InvariantCulture, out var d) ? d : currentDiscountPct;
        var tax = decimal.TryParse(values.GetValueOrDefault("tax"), NumberStyles.Number, CultureInfo.InvariantCulture, out var t) ? t : currentTaxPct;
        return (discount, tax);
    }
}
