namespace Eve.Application.Schema;

/// <summary>Creates missing tables and columns in the writable user and market databases.</summary>
public interface ISchemaInitializer
{
    /// <summary>Idempotently bring the user and market schemas up to date.</summary>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>A task that completes when the schema is ready.</returns>
    Task EnsureInitializedAsync(CancellationToken ct = default);
}
