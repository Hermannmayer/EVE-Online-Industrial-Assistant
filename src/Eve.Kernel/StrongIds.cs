using System.Globalization;

namespace Eve.Kernel;

// 架构文档 §4.1：强类型标识，杜绝 int 混用。

public readonly record struct TypeId(int Value)
{
    public override string ToString() => Value.ToString(CultureInfo.InvariantCulture);
}

public readonly record struct RegionId(int Value)
{
    public override string ToString() => Value.ToString(CultureInfo.InvariantCulture);
}

public readonly record struct SystemId(int Value)
{
    public override string ToString() => Value.ToString(CultureInfo.InvariantCulture);
}

public readonly record struct CharacterId(int Value)
{
    public override string ToString() => Value.ToString(CultureInfo.InvariantCulture);
}

public readonly record struct HangarId(long Value)
{
    public override string ToString() => Value.ToString(CultureInfo.InvariantCulture);
}

public readonly record struct PlanId(long Value)
{
    public override string ToString() => Value.ToString(CultureInfo.InvariantCulture);
}
