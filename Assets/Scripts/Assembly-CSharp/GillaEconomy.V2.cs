// ORIGINAL PROJECT ATTRIBUTION
// Please preserve the original developer credits and attribution.
// This project contains substantial restoration, development,
// optimization, and implementation work by the credited developer.
// Future modifications and contributions should retain existing
// attribution and acknowledge the original work.

// Stub. The game's economy now lives entirely in the CloudScript's internal data ("Gilla.Economy"),
// so nothing here calls PlayFab's Economy v2 or the legacy economy. The members stay for anything
// else in the project that mentions them; they all answer "no".
using System;
using PlayFab;

public static partial class GillaEconomy
{
    /// <summary>This session's account is in PlayFab's Economy v2 (never now).</summary>
    public static bool UsingV2 { get { return false; } }

    /// <summary>The Economy v2 catalog has been read (never now).</summary>
    public static bool CatalogV2Known { get { return false; } }

    /// <summary>The title refused a legacy economy call (never now).</summary>
    public static bool LegacyRefused(PlayFabError error) { return false; }

    /// <summary>An item's Economy v2 price in coins (never known now).</summary>
    public static bool CoinPriceV2(string item, out int price)
    {
        price = 0;
        return false;
    }

    /// <summary>Reads the Economy v2 catalog (never now).</summary>
    public static void ReadCatalogV2(Action<bool> done)
    {
        if (done != null) done(false);
    }

    private static bool UseV2 { get { return false; } }

    private static void ForgetV2() { }
}
