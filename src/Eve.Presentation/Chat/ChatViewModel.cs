using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Ai;
using Eve.Application.Settings;

namespace Eve.Presentation.Chat;

/// <summary>AI 对话页。</summary>
/// <remarks>
/// <para>
/// 这里的每一句话都由模型生成，但**每个数字都来自本地工具**。
/// 界面要如实显示「调用了哪些工具、快照是什么时候的」，
/// 否则用户无法判断答案是否基于真实数据。
/// </para>
/// </remarks>
public sealed partial class ChatViewModel : ViewModelBase
{
    private readonly IAiChatService? _chat;
    private readonly IAppSettingsStore? _settings;
    private readonly List<AiMessage> _history = [];

    /// <summary>创建页面。</summary>
    /// <param name="chat">对话服务。</param>
    /// <param name="settings">设置（判断 AI 是否已配置）。</param>
    public ChatViewModel(IAiChatService? chat = null, IAppSettingsStore? settings = null)
    {
        _chat = chat;
        _settings = settings;
        RefreshReadiness();
    }

    /// <summary>输入框。</summary>
    [ObservableProperty]
    public partial string InputText { get; set; } = string.Empty;

    /// <summary>状态栏。</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>是否正在等模型。</summary>
    [ObservableProperty]
    public partial bool IsBusy { get; set; }

    /// <summary>对话气泡。</summary>
    public ObservableCollection<ChatBubble> Bubbles { get; } = [];

    /// <summary>刷新可用状态。</summary>
    /// <remarks>纯读取，无副作用。</remarks>
    [RelayCommand]
    public void RefreshReadiness()
    {
        if (_chat is null)
        {
            StatusText = "AI 不可用：缺少组件。";
            return;
        }

        var settings = _settings?.Load();
        if (settings is null || !settings.IsAiConfigured)
        {
            // 说清「去哪儿配」，而不是只说「未配置」。
            StatusText = "还没配置 AI。请到「设置」页填写端点、模型与 API Key。";
            return;
        }

        StatusText = $"就绪（{settings.AiModel}）。数字全部来自本地数据，不会凭空编。";
    }

    /// <summary>发送。</summary>
    /// <remarks>副作用：调模型服务、经工具读本地库。</remarks>
    [RelayCommand]
    public async Task SendAsync()
    {
        if (IsBusy)
        {
            return;
        }

        var text = InputText?.Trim();
        if (string.IsNullOrEmpty(text))
        {
            return;
        }

        if (_chat is null)
        {
            StatusText = "AI 不可用：缺少组件。";
            return;
        }

        Bubbles.Add(ChatBubble.User(text));
        InputText = string.Empty;
        IsBusy = true;
        StatusText = "思考中…";

        var usedTools = new List<string>();
        try
        {
            var progress = new Progress<string>(name =>
            {
                usedTools.Add(name);
                StatusText = $"调用工具 {name}…";
            });

            var turn = await _chat.AskAsync(_history, text, progress).ConfigureAwait(true);

            _history.Add(AiMessage.User(text));
            if (!string.IsNullOrWhiteSpace(turn.Answer))
            {
                _history.Add(new AiMessage("assistant", turn.Answer!));
                Bubbles.Add(ChatBubble.Assistant(turn.Answer!, usedTools));
            }
            else
            {
                // 「模型没返回内容」是一个真实且常见的结果（预算耗尽 / 只调了工具），
                // 要说清是哪种，而不是显示一个空气泡。
                Bubbles.Add(ChatBubble.System($"模型没有返回正文（调用了 {turn.ToolCalls} 次工具）。"));
            }

            var tokens = turn.PromptTokens + turn.CompletionTokens;
            StatusText = turn.Interrupted
                ? $"已达工具调用轮次上限，答案可能不完整（{turn.ToolCalls} 次调用 · {tokens} tokens）。"
                : $"完成（{turn.ToolCalls} 次工具调用 · {tokens} tokens）。";
        }
        catch (HttpRequestException ex)
        {
            StatusText = "调用模型失败（网络）：" + ex.Message;
            Bubbles.Add(ChatBubble.System("网络错误，未得到回答。"));
        }
        catch (InvalidOperationException ex)
        {
            StatusText = "调用模型失败：" + ex.Message;
            Bubbles.Add(ChatBubble.System("配置或服务端问题，未得到回答。"));
        }
        catch (TaskCanceledException)
        {
            StatusText = "已取消。";
        }
        finally
        {
            IsBusy = false;
        }
    }

    /// <summary>清空对话。</summary>
    /// <remarks>只清界面与内存历史，不写库。</remarks>
    [RelayCommand]
    public void Clear()
    {
        Bubbles.Clear();
        _history.Clear();
        StatusText = "已清空对话。";
    }
}

/// <summary>一个对话气泡。</summary>
public sealed class ChatBubble
{
    private ChatBubble(string role, string text, IReadOnlyList<string> tools)
    {
        Role = role;
        Text = text;
        // 显示用一句话概括用了哪些工具：用户据此知道答案有没有查数据。
        ToolSummary = tools.Count == 0
            ? string.Empty
            : "调用了：" + string.Join("、", tools.Distinct());
    }

    /// <summary>角色：user / assistant / system。</summary>
    public string Role { get; }

    /// <summary>正文。</summary>
    public string Text { get; }

    /// <summary>用到的工具摘要。</summary>
    public string ToolSummary { get; }

    /// <summary>是否用户发言（决定气泡对齐）。</summary>
    public bool IsUser => Role == "user";

    /// <summary>造一条用户气泡。</summary>
    /// <param name="text">内容。</param>
    /// <returns>气泡。</returns>
    public static ChatBubble User(string text) => new("user", text, []);

    /// <summary>造一条助手气泡。</summary>
    /// <param name="text">内容。</param>
    /// <param name="tools">用到的工具。</param>
    /// <returns>气泡。</returns>
    public static ChatBubble Assistant(string text, IReadOnlyList<string> tools)
        => new("assistant", text, tools);

    /// <summary>造一条系统提示气泡。</summary>
    /// <param name="text">内容。</param>
    /// <returns>气泡。</returns>
    public static ChatBubble System(string text) => new("system", text, []);
}
