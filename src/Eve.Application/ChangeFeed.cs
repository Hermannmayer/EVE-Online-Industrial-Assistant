namespace Eve.Application;

/// <summary>变更主题。窗口按主题订阅，收到通知后自己重查（架构文档 §4.2）。</summary>
public enum ChangeTopic
{
    Inventory,
    Plans,
    Prices,
    Characters,
    Settings,
}

/// <summary>只说明「该重查了」，不携带数据。</summary>
public readonly record struct ChangeNotification(ChangeTopic Topic, IReadOnlyCollection<string> Keys);

/// <summary>命令提交成功后发布主题；实现放在 Infrastructure。</summary>
public interface IChangeFeed
{
    void Publish(ChangeTopic topic, IReadOnlyCollection<string>? keys = null);

    IDisposable Subscribe(ChangeTopic topic, Action<ChangeNotification> handler);
}
