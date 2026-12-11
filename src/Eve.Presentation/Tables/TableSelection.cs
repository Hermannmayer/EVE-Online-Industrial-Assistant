// 表格选择集合：以行主键记录选中项，不持有行对象，也不引用任何视图类型。
namespace Eve.Presentation.Tables;

/// <summary>
/// 表格选中行的主键集合。只保存主键，行数据刷新或重建后选择仍然有效。
/// 集合实例在表格生命周期内不变，所有操作就地更新；内容真正变化时触发一次 <see cref="Changed"/>。
/// </summary>
/// <typeparam name="TKey">行主键类型，须可作字典键。</typeparam>
public sealed class TableSelection<TKey>
    where TKey : notnull
{
    private readonly List<TKey> _keys = [];
    private readonly HashSet<TKey> _keySet = [];

    /// <summary>选中集合内容变化时触发，参数为当前实例与 <see cref="EventArgs.Empty"/>。</summary>
    public event EventHandler? Changed;

    /// <summary>按选择顺序排列的选中主键。返回只读视图而非副本，内容随后续选择操作变化。</summary>
    public IReadOnlyList<TKey> Keys => _keys;

    /// <summary>选中项数量。</summary>
    public int Count => _keys.Count;

    /// <summary>是否没有选中项。</summary>
    public bool IsEmpty => _keys.Count == 0;

    /// <summary>
    /// 单选时选中的主键。
    /// </summary>
    /// <value>恰好一项时返回该主键；空选或多选时返回 <c>default</c>（引用类型主键为 null，值类型主键为默认值）。
    /// 需要区分「未选中」与「选中了默认值」时改用 <see cref="TryGetPrimaryKey"/>。</value>
    public TKey? PrimaryKey => _keys.Count == 1 ? _keys[0] : default;

    /// <summary>取单选时的主键，并区分「未选中」与「选中了默认值」。</summary>
    /// <param name="key">恰好选中一项时写入该主键，否则写入 <c>default</c>。</param>
    /// <returns>是否恰好选中一项。</returns>
    public bool TryGetPrimaryKey(out TKey? key)
    {
        if (_keys.Count == 1)
        {
            key = _keys[0];
            return true;
        }

        key = default;
        return false;
    }

    /// <summary>清空后仅选中指定行。</summary>
    /// <param name="key">要选中的行主键。</param>
    /// <remarks>该行已是唯一选中项时内容不变，不触发 <see cref="Changed"/>。</remarks>
    /// <exception cref="ArgumentNullException"><paramref name="key"/> 为 null。</exception>
    public void SelectSingle(TKey key)
    {
        ArgumentNullException.ThrowIfNull(key);

        if (_keys.Count == 1 && EqualityComparer<TKey>.Default.Equals(_keys[0], key))
        {
            return;
        }

        _keys.Clear();
        _keySet.Clear();
        _keys.Add(key);
        _keySet.Add(key);

        RaiseChanged();
    }

    /// <summary>把一组行加入选择，保留已有选中项，重复主键只计一次。</summary>
    /// <param name="keys">要加入的行主键；序列本身不被修改。</param>
    /// <returns>本次新加入的选中项数量；全部已选中时为 0。</returns>
    /// <remarks>先校验再写入：序列中含 null 时抛出异常且选择不变。有任何新增时才触发一次 <see cref="Changed"/>。</remarks>
    /// <exception cref="ArgumentNullException"><paramref name="keys"/> 为 null，或其中包含 null 项。</exception>
    public int SelectMany(IEnumerable<TKey> keys)
    {
        ArgumentNullException.ThrowIfNull(keys);

        var incoming = keys.ToList();
        foreach (var key in incoming)
        {
            ArgumentNullException.ThrowIfNull(key, nameof(keys));
        }

        var added = 0;
        foreach (var key in incoming)
        {
            if (_keySet.Add(key))
            {
                _keys.Add(key);
                added++;
            }
        }

        if (added > 0)
        {
            RaiseChanged();
        }

        return added;
    }

    /// <summary>切换单个选中项：未选中则加入，已选中则移除。</summary>
    /// <param name="key">要切换的行主键。</param>
    /// <returns>调用后该行是否处于选中状态。</returns>
    /// <remarks>选择内容必然变化，每次调用触发一次 <see cref="Changed"/>。</remarks>
    /// <exception cref="ArgumentNullException"><paramref name="key"/> 为 null。</exception>
    public bool Toggle(TKey key)
    {
        ArgumentNullException.ThrowIfNull(key);

        if (_keySet.Remove(key))
        {
            _keys.Remove(key);
            RaiseChanged();
            return false;
        }

        _keySet.Add(key);
        _keys.Add(key);
        RaiseChanged();
        return true;
    }

    /// <summary>移除单个选中项。</summary>
    /// <param name="key">要取消选中的行主键。</param>
    /// <returns>该行原本是否处于选中状态；未选中时选择不变且不触发 <see cref="Changed"/>。</returns>
    /// <exception cref="ArgumentNullException"><paramref name="key"/> 为 null。</exception>
    public bool Deselect(TKey key)
    {
        ArgumentNullException.ThrowIfNull(key);

        if (!_keySet.Remove(key))
        {
            return false;
        }

        _keys.Remove(key);
        RaiseChanged();
        return true;
    }

    /// <summary>清空全部选中项，实例保持不变。</summary>
    /// <returns>被移除的选中项数量；本来就是空选时返回 0 且不触发 <see cref="Changed"/>。</returns>
    public int Clear()
    {
        if (_keys.Count == 0)
        {
            return 0;
        }

        var removed = _keys.Count;
        _keys.Clear();
        _keySet.Clear();

        RaiseChanged();
        return removed;
    }

    /// <summary>判断某行是否被选中。</summary>
    /// <param name="key">行主键。</param>
    /// <returns>是否在选中集合中。</returns>
    /// <exception cref="ArgumentNullException"><paramref name="key"/> 为 null。</exception>
    public bool Contains(TKey key)
    {
        ArgumentNullException.ThrowIfNull(key);

        return _keySet.Contains(key);
    }

    /// <summary>锚点行主键（用于 Shift+左键区间多选）。</summary>
    public TKey? AnchorKey { get; private set; }

    /// <summary>当前是否存在有效锚点。</summary>
    public bool HasAnchor { get; private set; }

    /// <summary>按 Ctrl / Shift 锚点规则处理左键点击。</summary>
    public void ClickRow(TKey key, bool ctrl, bool shift, IReadOnlyList<TKey> orderedKeys)
    {
        ArgumentNullException.ThrowIfNull(key);
        ArgumentNullException.ThrowIfNull(orderedKeys);

        if (shift && HasAnchor && AnchorKey is { } anchor)
        {
            var anchorIdx = IndexOfKey(orderedKeys, anchor);
            var targetIdx = IndexOfKey(orderedKeys, key);
            if (anchorIdx >= 0 && targetIdx >= 0)
            {
                var start = Math.Min(anchorIdx, targetIdx);
                var end = Math.Max(anchorIdx, targetIdx);
                _keys.Clear();
                _keySet.Clear();
                for (var i = start; i <= end; i++)
                {
                    var k = orderedKeys[i];
                    if (_keySet.Add(k))
                    {
                        _keys.Add(k);
                    }
                }

                RaiseChanged();
                return;
            }
        }

        if (ctrl && !shift)
        {
            Toggle(key);
            AnchorKey = key;
            HasAnchor = true;
            return;
        }

        SelectSingle(key);
        AnchorKey = key;
        HasAnchor = true;
    }

    /// <summary>右键保护：若命中行已在多选中则保留全部选中，否则切为单选。</summary>
    public void RightClickRow(TKey key)
    {
        ArgumentNullException.ThrowIfNull(key);
        if (Contains(key))
        {
            return;
        }

        SelectSingle(key);
        AnchorKey = key;
        HasAnchor = true;
    }

    /// <summary>跨 Reset / 排序后按主键集合保留仍在当前数据集中的选中项并更新锚点。</summary>
    public IReadOnlyList<TRow> PreserveSelectionByKey<TRow>(IEnumerable<TRow> newRows, Func<TRow, TKey> keySelector)
    {
        ArgumentNullException.ThrowIfNull(newRows);
        ArgumentNullException.ThrowIfNull(keySelector);

        var matchedRows = new List<TRow>();
        var survivingKeys = new List<TKey>();

        foreach (var row in newRows)
        {
            var key = keySelector(row);
            if (_keySet.Contains(key))
            {
                matchedRows.Add(row);
                survivingKeys.Add(key);
            }
        }

        _keys.Clear();
        _keySet.Clear();
        foreach (var key in survivingKeys)
        {
            if (_keySet.Add(key))
            {
                _keys.Add(key);
            }
        }

        if (HasAnchor && AnchorKey is { } anchor && !_keySet.Contains(anchor))
        {
            HasAnchor = _keys.Count > 0;
            AnchorKey = _keys.Count > 0 ? _keys[0] : default;
        }

        RaiseChanged();
        return matchedRows;
    }

    private static int IndexOfKey(IReadOnlyList<TKey> orderedKeys, TKey target)
    {
        var cmp = EqualityComparer<TKey>.Default;
        for (var i = 0; i < orderedKeys.Count; i++)
        {
            if (cmp.Equals(orderedKeys[i], target))
            {
                return i;
            }
        }

        return -1;
    }

    private void RaiseChanged() => Changed?.Invoke(this, EventArgs.Empty);
}
