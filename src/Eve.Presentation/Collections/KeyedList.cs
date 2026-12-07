using System.Collections.ObjectModel;

namespace Eve.Presentation.Collections;

/// <summary>
/// 键控对账：就地更新行对象，只做插入、移动、删除的最小操作，
/// 不替换集合实例，从而保住滚动位置、选中行与编辑状态（架构文档 §5.3）。
/// </summary>
public static class KeyedList
{
    public static void Reconcile<T, TKey>(
        ObservableCollection<T> target,
        IReadOnlyList<T> incoming,
        Func<T, TKey> keySelector,
        Action<T, T> update)
        where TKey : notnull
    {
        ArgumentNullException.ThrowIfNull(target);
        ArgumentNullException.ThrowIfNull(incoming);
        ArgumentNullException.ThrowIfNull(keySelector);
        ArgumentNullException.ThrowIfNull(update);

        var positions = new Dictionary<TKey, int>(target.Count);
        for (var i = 0; i < target.Count; i++)
        {
            positions[keySelector(target[i])] = i;
        }

        var ordered = new List<T>(incoming.Count);
        var incomingKeys = new HashSet<TKey>(incoming.Count);
        foreach (var item in incoming)
        {
            var key = keySelector(item);
            incomingKeys.Add(key);

            if (positions.TryGetValue(key, out var position))
            {
                var existing = target[position];
                update(existing, item);
                ordered.Add(existing);
            }
            else
            {
                ordered.Add(item);
            }
        }

        for (var i = target.Count - 1; i >= 0; i--)
        {
            if (!incomingKeys.Contains(keySelector(target[i])))
            {
                target.RemoveAt(i);
            }
        }

        for (var i = 0; i < ordered.Count; i++)
        {
            var item = ordered[i];
            if (i < target.Count && ReferenceEquals(target[i], item))
            {
                continue;
            }

            var current = target.IndexOf(item);
            if (current >= 0)
            {
                target.Move(current, i);
            }
            else
            {
                target.Insert(i, item);
            }
        }

        while (target.Count > ordered.Count)
        {
            target.RemoveAt(target.Count - 1);
        }
    }
}
