using System.Collections.Concurrent;
using Eve.Application;

namespace Eve.Infrastructure;

/// <summary>进程内主题变更广播（架构文档 §4.2）。</summary>
public sealed class ChangeFeed : IChangeFeed
{
    private readonly ConcurrentDictionary<ChangeTopic, List<Action<ChangeNotification>>> _handlers = new();
    private readonly object _gate = new();

    /// <inheritdoc />
    public void Publish(ChangeTopic topic, IReadOnlyCollection<string>? keys = null)
    {
        Action<ChangeNotification>[] snapshot;
        lock (_gate)
        {
            if (!_handlers.TryGetValue(topic, out var list) || list.Count == 0)
            {
                return;
            }

            snapshot = [.. list];
        }

        var notification = new ChangeNotification(topic, keys ?? []);
        foreach (var handler in snapshot)
        {
            handler(notification);
        }
    }

    /// <inheritdoc />
    public IDisposable Subscribe(ChangeTopic topic, Action<ChangeNotification> handler)
    {
        ArgumentNullException.ThrowIfNull(handler);

        lock (_gate)
        {
            var list = _handlers.GetOrAdd(topic, _ => []);
            list.Add(handler);
        }

        return new Subscription(this, topic, handler);
    }

    private void Unsubscribe(ChangeTopic topic, Action<ChangeNotification> handler)
    {
        lock (_gate)
        {
            if (_handlers.TryGetValue(topic, out var list))
            {
                list.Remove(handler);
            }
        }
    }

    private sealed class Subscription(ChangeFeed owner, ChangeTopic topic, Action<ChangeNotification> handler) : IDisposable
    {
        private int _disposed;

        public void Dispose()
        {
            if (Interlocked.Exchange(ref _disposed, 1) == 0)
            {
                owner.Unsubscribe(topic, handler);
            }
        }
    }
}
