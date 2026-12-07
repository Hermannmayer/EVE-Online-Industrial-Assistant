using Eve.Application;
using Eve.Domain;
using Eve.Presentation;
using NetArchTest.Rules;
using Xunit;

namespace Eve.Architecture.Tests;

/// <summary>
/// 架构文档 §7.4：引用方向靠编译期与这些测试共同守住。
/// </summary>
public class LayeringTests
{
    [Fact]
    public void Presentation_must_not_reference_avalonia()
    {
        var result = Types.InAssembly(typeof(ViewModelBase).Assembly)
            .ShouldNot()
            .HaveDependencyOnAny("Avalonia")
            .GetResult();

        Assert.True(result.IsSuccessful, Describe("Presentation 引用了 Avalonia", result));
    }

    [Fact]
    public void Domain_must_not_reference_io_or_data_access()
    {
        var result = Types.InAssembly(typeof(Rounding).Assembly)
            .ShouldNot()
            .HaveDependencyOnAny(
                "Microsoft.Data.Sqlite",
                "System.Net.Http",
                "Microsoft.Extensions.DependencyInjection",
                "Avalonia")
            .GetResult();

        Assert.True(result.IsSuccessful, Describe("Domain 引用了基础设施", result));
    }

    [Fact]
    public void Application_must_not_reference_infrastructure_or_avalonia()
    {
        var result = Types.InAssembly(typeof(IChangeFeed).Assembly)
            .ShouldNot()
            .HaveDependencyOnAny("Eve.Infrastructure", "Avalonia")
            .GetResult();

        Assert.True(result.IsSuccessful, Describe("Application 反向依赖", result));
    }

    private static string Describe(string headline, NetArchTest.Rules.TestResult result)
    {
        var offenders = result.FailingTypeNames is null
            ? "(无明细)"
            : string.Join(", ", result.FailingTypeNames);
        return $"{headline}：{offenders}";
    }
}
