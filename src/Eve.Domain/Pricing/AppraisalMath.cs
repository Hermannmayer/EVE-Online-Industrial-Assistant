using System.Globalization;

namespace Eve.Domain.Pricing;

/// <summary>Arithmetic the appraisal page applies on top of the raw prices.</summary>
/// <remarks>
/// <para>
/// Pure functions so the discount and the exported text can be checked without a window.
/// A discount applied in the view model would be untestable by policy (only domain and
/// architecture tests are kept), and "totals off by a discount" is exactly the kind of
/// error a user cannot spot by looking at one number.
/// </para>
/// <para>
/// The percentage is the amount **kept**, not the amount removed: 100 keeps everything,
/// 95 keeps 95%. That matches the way v1 labels the field and the way traders say it
/// ("I value this at 95%"), and picking the other convention would silently inflate or
/// deflate every total by the discount.
/// </para>
/// </remarks>
public static class AppraisalMath
{
    /// <summary>Apply a keep-percentage to an amount.</summary>
    /// <param name="amount">Raw amount; negatives are passed through.</param>
    /// <param name="keepPercent">Percentage kept, 0-100; values outside are clamped.</param>
    /// <returns>The discounted amount.</returns>
    /// <remarks>
    /// Clamped rather than rejected: a user typing 150 means "no discount", and a user
    /// typing -5 means "free". Throwing would make the page unusable mid-typing, when
    /// the text box legitimately holds partial input.
    /// </remarks>
    public static double ApplyDiscount(double amount, double keepPercent)
    {
        var clamped = Math.Clamp(keepPercent, 0, 100);
        return amount * clamped / 100.0;
    }

    /// <summary>Format a price list for pasting back into the game's contract window.</summary>
    /// <param name="rows">Name, quantity and unit price.</param>
    /// <param name="keepPercent">Percentage kept, applied to the unit price.</param>
    /// <returns>One line per row: name, tab, unit price.</returns>
    /// <remarks>
    /// <para>
    /// The game reads name-tab-price, the same shape this app parses when pasting in. It
    /// deliberately carries no quantity: the contract window takes quantities from the
    /// items themselves, and a stray number would be read as part of the price.
    /// </para>
    /// <para>
    /// Rows without a price are skipped rather than written as 0: pasting "0" into a
    /// contract would offer the item for free.
    /// </para>
    /// </remarks>
    public static string FormatPriceList(
        IEnumerable<(string Name, long Quantity, double? UnitPrice)> rows,
        double keepPercent = 100)
    {
        ArgumentNullException.ThrowIfNull(rows);

        var builder = new System.Text.StringBuilder();
        foreach (var (name, quantity, unitPrice) in rows)
        {
            if (string.IsNullOrWhiteSpace(name) || unitPrice is not > 0)
            {
                continue;
            }

            var price = ApplyDiscount(unitPrice.Value, keepPercent);
            builder.Append(name)
                .Append('\t')
                .Append(Math.Round(price, 2).ToString("0.##", CultureInfo.InvariantCulture))
                .Append('\n');
        }

        return builder.ToString();
    }
}