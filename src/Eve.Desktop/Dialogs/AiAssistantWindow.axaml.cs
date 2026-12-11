using Avalonia.Controls;

namespace Eve.Desktop.Dialogs;

/// <summary>Non-modal AI assistant tool window wrapping <see cref="Eve.Presentation.Chat.ChatViewModel"/>.</summary>
public partial class AiAssistantWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="AiAssistantWindow"/>.</summary>
    public AiAssistantWindow()
    {
        InitializeComponent();
    }
}
