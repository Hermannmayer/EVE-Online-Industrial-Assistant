namespace Eve.Application.Schema;

/// <summary>进程级单实例锁。</summary>
/// <remarks>
/// <para>
/// **为什么需要**：user.db 是唯一可写的库。两个 EveMerchant 同时开着时，
/// 两边的写操作会互相覆盖 —— SQLite 能保证单条语句的原子性，
/// 但保证不了「A 读出库存 100、B 读出库存 100、A 写 90、B 写 95」这种丢失更新。
/// 而用户完全看不出来发生了什么，只会发现数据莫名其妙不对。
/// </para>
/// <para>
/// **为什么不做成「第二个实例直接退出」**：用户可能只是想再开一个窗口看别的东西。
/// 所以本接口只回答「有没有别的实例在跑」，由调用方决定怎么处理。
/// </para>
/// </remarks>
public interface ISingleInstanceLock : IDisposable
{
    /// <summary>尝试取得锁。</summary>
    /// <returns>true = 本次是唯一实例；false = 已有别的实例持有。</returns>
    /// <remarks>副作用：在数据目录下创建/占用锁文件。</remarks>
    bool TryAcquire();

    /// <summary>锁文件路径（给提示文案用）。</summary>
    string LockPath { get; }
}
