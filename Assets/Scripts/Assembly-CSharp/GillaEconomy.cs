// ORIGINAL PROJECT ATTRIBUTION
// Please preserve the original developer credits and attribution.
// This project contains substantial restoration, development,
// optimization, and implementation work by the credited developer.
// Future modifications and contributions should retain existing
// attribution and acknowledge the original work.

// GillaEconomy on the game's own CloudScript: coins, bolts and owned items live in the player's internal
// data on the PlayFab server (key "Gilla.Economy"), written only by the CloudScript. The client reads and
// changes it through the handlers Economy (get / start / earn / spend) and Purchase. Neither PlayFab's
// legacy economy nor Economy v2 is called at all, so the title needs no catalog, no currencies and no
// payment instrument. Coins keeps a local copy so the screens update at once; if the server refuses,
// the next sync puts it back.
using System;
using System.Collections.Generic;
using PlayFab;
using UnityEngine;

public static partial class GillaEconomy
{
    private static GillaEconomySettings settings;
    private static bool syncing;
    private static bool syncAgain;
    private static int pending;
    private static float nextSync;
    private static bool startAsked;
    private static Runner runner;

    public static GillaEconomySettings Settings
    {
        get
        {
            if (settings == null)
            {
                settings = Resources.Load<GillaEconomySettings>("GillaEconomySettings");
                if (settings == null) settings = ScriptableObject.CreateInstance<GillaEconomySettings>();
            }
            return settings;
        }
    }

    public static bool Active { get { return Settings.usePlayFabEconomy; } }
    public static string CoinCode { get { return Settings.coinCurrency; } }
    public static string BoltCode { get { return Settings.boltCurrency; } }
    /// <summary>The inventory has been read from the server at least once this session.</summary>
    public static bool Synced { get; private set; }
    public static bool SignedIn { get { return PlayFabClientAPI.IsClientLoggedIn(); } }
    /// <summary>Purchases need a signed-in, synced account: there's no buying offline.</summary>
    public static bool CanBuy { get { return Active && SignedIn && Synced; } }
    public static string LastError { get; private set; } = "";
    public static event Action Refused;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.SubsystemRegistration)]
    private static void Forget()
    {
        settings = null;
        syncing = false;
        syncAgain = false;
        pending = 0;
        nextSync = 0f;
        startAsked = false;
        runner = null;
        Synced = false;
        LastError = "";
        Owned = new string[0];
        owed.Clear();
        flushing = false;
        flushAt = 0f;
        said.Clear();
        ForgetV2();
    }

    /// <summary>GillaCloud calls this once PlayFab sign-in succeeds.</summary>
    public static void OnSignedIn()
    {
        if (!Active) return;
        if (runner == null)
        {
            var go = new GameObject("GillaEconomy");
            UnityEngine.Object.DontDestroyOnLoad(go);
            runner = go.AddComponent<Runner>();
        }
        ForgetOtherAccount();
        Sync();
    }

    // The coins and items kept on the headset belong to the account (and title) they were read from: signed in to
    // another one, they're dropped until this one's are read, so nothing shows that this account doesn't own.
    private const string AccountKey = "Gilla.Economy.Account";

    private static void ForgetOtherAccount()
    {
        string title = PlayFabSettings.staticSettings != null ? PlayFabSettings.staticSettings.TitleId : "";
        string player = PlayFabSettings.staticPlayer != null ? PlayFabSettings.staticPlayer.PlayFabId : "";
        if (string.IsNullOrEmpty(player)) return;
        string who = title + "/" + player;
        string was = PlayerPrefs.GetString(AccountKey, "");
        if (was == who) return;
        if (!string.IsNullOrEmpty(was)) Debug.Log("[GillaEconomy] signed in to another account than last time: its coins and items are read afresh");
        Coins.Adopt(0, new string[0], 0);
        Synced = false;
        PlayerPrefs.SetString(AccountKey, who);
        PlayerPrefs.Save();
    }

    // ------------------------------------------------------------------ reading

    /// <summary>Reads balances and inventory from the CloudScript into Coins / ModMenuAccess / NameTitles.</summary>
    public static void Sync()
    {
        if (!Active || !SignedIn) return;
        if (syncing) { syncAgain = true; return; }
        syncing = true;
        nextSync = Time.unscaledTime + Mathf.Max(10f, Settings.resyncEvery);
        GillaCloud.Run("Economy", new Dictionary<string, object> { { "action", "get" } }, json =>
        {
            EconomyState st = ParseState(json);
            if (st == null)
            {
                syncing = false;
                Warn("the server didn't answer the economy read", null);
                return;
            }
            syncing = false;
            if (pending > 0) syncAgain = true;      // a purchase is still on its way: read again afterwards
            else ApplyState(st);
            if (syncAgain) { syncAgain = false; Sync(); }
        }, why =>
        {
            syncing = false;
            Warn("couldn't read the account's coins and items (" + why + ")", null);
        });
    }

    private class EconomyState
    {
        public int CO;
        public int BO;
        public readonly List<string> Items = new List<string>();
    }

    private static EconomyState ParseState(string json)
    {
        if (string.IsNullOrEmpty(json)) return null;
        var map = PlayFab.Json.PlayFabSimpleJson.DeserializeObject(json) as IDictionary<string, object>;
        if (map == null) return null;
        EconomyState st = new EconomyState();
        object v;
        if (map.TryGetValue("CO", out v)) st.CO = ToInt(v);
        if (map.TryGetValue("BO", out v)) st.BO = ToInt(v);
        if (map.TryGetValue("Items", out v) && v != null && !(v is string))
        {
            System.Collections.IEnumerable list = v as System.Collections.IEnumerable;
            if (list != null) foreach (object o in list) if (o != null) st.Items.Add(o.ToString());
        }
        return st;
    }

    private static int ToInt(object v)
    {
        if (v is int) return (int)v;
        int i;
        return int.TryParse(v == null ? "" : v.ToString(), out i) ? i : 0;
    }

    // The "refused" of a CloudScript answer (null: none, it went through).
    private static string RefusedIn(string json)
    {
        if (string.IsNullOrEmpty(json)) return null;
        try
        {
            var map = PlayFab.Json.PlayFabSimpleJson.DeserializeObject(json) as IDictionary<string, object>;
            object refused;
            if (map != null && map.TryGetValue("refused", out refused) && refused != null && refused.ToString().Length > 0) return refused.ToString();
        }
        catch (Exception)
        {
        }
        return null;
    }

    private static void ApplyState(EconomyState st)
    {
        var names = new HashSet<string>(st.Items);
        if (!startAsked && st.CO <= 0 && st.BO <= 0 && names.Count == 0) AskStartingCoins();
        AdoptOwned(st.CO, st.BO, names);
    }

    // The starting coins come from the server, once per account.
    private static void AskStartingCoins()
    {
        startAsked = true;
        GillaCloud.Run("Economy", new Dictionary<string, object> { { "action", "start" } }, json =>
        {
            string refused = RefusedIn(json);
            if (refused != null)
            {
                Warn("the server didn't give the starting coins: " + refused, null);
                return;
            }
            Sync();
        }, why => Warn("the server didn't give the starting coins (" + why + ")", null));
    }

    /// <summary>The names the account owns, as last read (with the bundles' old store add-ons).</summary>
    public static string[] Owned { get; private set; } = new string[0];

    // What was read from the server: the coins, the bolts and the item ids owned.
    private static void AdoptOwned(int coins, int bolts, HashSet<string> names)
    {
        // A bundle bought here also counts as its old store add-on (the game checks Coins.OwnsName(sku)).
        for (int i = 0; i < CosmeticCatalog.BundleCount; i++)
        {
            CosmeticCatalog.Bundle b = CosmeticCatalog.BundleAt(i);
            if (b != null && names.Contains(b.name) && !string.IsNullOrEmpty(b.sku)) names.Add(b.sku);
        }
        string[] owned = new string[names.Count];
        names.CopyTo(owned);
        Owned = owned;
        Coins.Adopt(coins, owned, bolts);
        ModMenuAccess.Adopt(owned);
        NameTitles.Adopt(owned);
        MonsterChoice.Adopt(owned);
        Synced = true;
        Cosmetics.TakeOffUnowned();
        GillaCloud.PublishIfChanged(owned);   // the server publishes it for other players to check
    }

    private static int Amount(Dictionary<string, int> currencies, string code)
    {
        int v;
        return currencies != null && currencies.TryGetValue(code, out v) ? Mathf.Max(v, 0) : 0;
    }

    // ------------------------------------------------------------------ prices

    /// <summary>The price of a bundle in coins (the shop shows it; the server has the same price and decides).</summary>
    public static int BundlePrice(CosmeticCatalog.Bundle b)
    {
        if (b == null) return 0;
        if (b.realMoney && !string.IsNullOrEmpty(b.sku))
        {
            int coins = GillaPurchases.CoinPrice(b.sku);
            if (coins > 0) return coins;
        }
        return Mathf.Max(b.price, 0);
    }

    /// <summary>Server item id of a bundle (its name).</summary>
    public static string BundleItem(CosmeticCatalog.Bundle b) { return b.name; }

    // ------------------------------------------------------------------ buying

    /// <summary>Buys one item with a virtual currency. The price and the balance are checked by the server:
    /// price and currency here are only what the shop showed, the server has the last word.</summary>
    public static void Purchase(string itemId, int price, string currency, Action<bool> done)
    {
        if (!CanBuy)
        {
            LastError = SignedIn ? "your account hasn't loaded yet" : "not signed in to PlayFab";
            Debug.LogWarning("[GillaEconomy] can't buy " + itemId + ": " + LastError);
            if (done != null) done(false);
            return;
        }
        pending++;
        GillaCloud.Run("Purchase", new Dictionary<string, object> { { "itemId", itemId } }, json =>
        {
            pending--;
            string refused = RefusedIn(json);
            if (refused != null)
            {
                LastError = refused;
                Debug.LogWarning("[GillaEconomy] the shop refused " + itemId + " (" + price + " " + currency + "): " + refused);
                if (Refused != null) Refused();
                if (done != null) done(false);
                Sync();      // puts back what was applied locally
                return;
            }
            Debug.Log("[GillaEconomy] bought " + itemId + " for " + price + " " + currency);
            if (done != null) done(true);
            Sync();
        }, why =>
        {
            pending--;
            LastError = why;
            Debug.LogWarning("[GillaEconomy] couldn't buy " + itemId + ": " + why);
            if (Refused != null) Refused();
            if (done != null) done(false);
            Sync();
        });
    }

    /// <summary>Buys several items one after another; done(true) only if all went through.</summary>
    public static void PurchaseAll(List<KeyValuePair<string, int>> items, string currency, Action<bool> done)
    {
        Next(items, 0, currency, true, done);
    }

    private static void Next(List<KeyValuePair<string, int>> items, int i, string currency, bool allOk, Action<bool> done)
    {
        if (i >= items.Count) { if (done != null) done(allOk); return; }
        Purchase(items[i].Key, items[i].Value, currency, ok => Next(items, i + 1, currency, allOk && ok, done));
    }

    /// <summary>The add-ons and bundles the game used to sell through Meta's store, bought with coins.</summary>
    public static void BuySku(string sku, Action<bool> done)
    {
        CosmeticCatalog.Bundle b = CosmeticCatalog.BundleWithSku(sku);
        if (b != null)
        {
            Purchase(BundleItem(b), BundlePrice(b), CoinCode, done);
            return;
        }
        // A monster from the stands: its catalog item is MonsterChoice.ItemFor(name) ("MonsterRobot"...).
        string monster = MonsterChoice.ForSku(sku);
        if (monster != null)
        {
            string monsterItem = MonsterChoice.ItemFor(monster);
            int monsterPrice = GillaPurchases.CoinPrice(sku);
            if (monsterPrice <= 0 || Coins.Balance < monsterPrice) { if (done != null) done(false); return; }
            Purchase(monsterItem, monsterPrice, CoinCode, ok =>
            {
                if (ok) MonsterChoice.Adopt(new[] { monsterItem });
                if (done != null) done(ok);
            });
            return;
        }
        string item = ModMenuAccess.ItemOf(sku);
        int price = GillaPurchases.CoinPrice(sku);
        if (string.IsNullOrEmpty(item) || price <= 0)
        {
            Debug.LogWarning("[GillaEconomy] nothing in the catalog for " + sku);
            if (done != null) done(false);
            return;
        }
        if (Coins.Balance < price) { if (done != null) done(false); return; }
        Purchase(item, price, CoinCode, done);
    }

    // ------------------------------------------------------------------ earning / spending currencies

    private const float FlushEvery = 4f;     // coins/bolts earned in play are sent at most this often
    private static readonly Dictionary<string, int> owed = new Dictionary<string, int>();
    private static bool flushing;
    private static float flushAt;
    private static bool Flushing { get { return flushing || owed.Count > 0; } }

    public static void AddCurrency(string code, int amount)
    {
        if (!Active || amount <= 0 || !SignedIn) return;
        Owe(code, amount);
    }

    public static void SubtractCurrency(string code, int amount)
    {
        if (!Active || amount <= 0 || !SignedIn) return;
        Owe(code, -amount);
    }

    private static void Owe(string code, int amount)
    {
        if (string.IsNullOrEmpty(code) || amount == 0) return;
        int n;
        owed.TryGetValue(code, out n);
        n += amount;
        if (n == 0) owed.Remove(code);
        else owed[code] = n;
        if (flushAt <= 0f) flushAt = Time.unscaledTime + FlushEvery;
    }

    // Sends what's owed, one currency at a time (GillaEconomy.Runner).
    private static void FlushOwed()
    {
        if (flushing || owed.Count == 0 || Time.unscaledTime < flushAt) return;
        string code = null;
        int amount = 0;
        foreach (KeyValuePair<string, int> kv in owed) { code = kv.Key; amount = kv.Value; break; }
        owed.Remove(code);
        flushing = true;
        ChangeEconomy(code, amount, () =>
        {
            flushing = false;
            flushAt = owed.Count > 0 ? Time.unscaledTime + 1f : 0f;
        });
    }

    private static void ChangeEconomy(string code, int amount, Action after)
    {
        var args = new Dictionary<string, object>
        {
            { "action", amount > 0 ? "earn" : "spend" },
            { "code", code },
            { "amount", Math.Abs(amount) },
        };
        GillaCloud.Run("Economy", args, json =>
        {
            string refused = RefusedIn(json);
            if (refused == null) { after(); return; }
            Warn("the server refused " + (amount > 0 ? "earning " : "spending ") + Math.Abs(amount) + " " + code + ": " + refused, null);
            after();
            Sync();
        }, why =>
        {
            Warn("couldn't " + (amount > 0 ? "add " : "take ") + Math.Abs(amount) + " " + code + ": " + why, null);
            after();
            Sync();
        });
    }

    private static void Warn(string what, PlayFabError error)
    {
        LastError = error != null ? error.ErrorMessage : what;
        if (!said.Add(what)) return;
        Debug.LogWarning("[GillaEconomy] " + what + (error != null ? ": " + error.GenerateErrorReport() : ""));
    }

    private static readonly HashSet<string> said = new HashSet<string>();

    private class Runner : MonoBehaviour
    {
        private void Update()
        {
            if (!Active || !SignedIn) return;
            FlushOwed();
            if (!syncing && pending == 0 && !Flushing && Time.unscaledTime >= nextSync) Sync();
        }
    }
}
