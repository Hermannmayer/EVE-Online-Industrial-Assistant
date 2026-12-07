// 系统剪贴板读写端口：所有复制与粘贴都从这里出入，视图不直接触达框架剪贴板 API。

namespace Eve.Presentation.Services;

/// <summary>
/// 系统剪贴板读写端口（架构文档 §4.4、§5.4）。只用 BCL 类型，实现放在 Desktop。
/// </summary>
public interface IClipboardService
{
    /// <summary>读取系统剪贴板当前文本。</summary>
    /// <param name="cancellationToken">取消标记，剪贴板被其他进程占用时用于放弃等待。</param>
    /// <returns>剪贴板中的文本；剪贴板为空或内容不是文本时为 null（与「空字符串」区分）。</returns>
    /// <remarks>副作用：无，只读系统剪贴板。</remarks>
    Task<string?> GetTextAsync(CancellationToken cancellationToken);

    /// <summary>把文本写入系统剪贴板，覆盖原有内容。</summary>
    /// <param name="text">要写入的文本；传 null 表示清空剪贴板。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>写入完成的任务；被取消时以 <see cref="OperationCanceledException"/> 结束。</returns>
    /// <remarks>副作用：覆盖系统剪贴板内容，影响其他进程后续的粘贴。</remarks>
    Task SetTextAsync(string? text, CancellationToken cancellationToken);
}
