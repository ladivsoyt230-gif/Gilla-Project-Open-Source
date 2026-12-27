// GillaEconomy.cs
public static partial class GillaEconomy
{
    // Синхронизация с сервером
    public static void Sync()
    {
        if (!Active) return;
        
        // Вызываем CloudScript для получения данных
        GillaCloud.Run("Economy", new { action = "get" }, (result) =>
        {
            var data = JsonUtility.FromJson<EconomyResponse>(result);
            if (data.success)
            {
                Coins.Adopt(data.coins, data.ownedItems, data.bolts);
                ModMenuAccess.Adopt(data.ownedItems);
                NameTitles.Adopt(data.ownedItems);
                MonsterChoice.Adopt(data.ownedItems);
                Synced = true;
            }
        });
    }

    // Покупка предмета
    public static void Purchase(string itemId, Action<bool> done)
    {
        if (!CanBuy) 
        {
            LastError = "Не авторизован или нет подключения";
            done(false);
            return;
        }

        GillaCloud.Run("Purchase", new { itemId = itemId }, (result) =>
        {
            var response = JsonUtility.FromJson<PurchaseResponse>(result);
            if (response.success)
            {
                Sync(); // Обновляем данные
                done(true);
            }
            else
            {
                LastError = response.error ?? "Неизвестная ошибка";
                done(false);
            }
        });
    }

    // Добавление валюты
    public static void AddCurrency(string code, int amount)
    {
        if (!Active || amount <= 0) return;
        
        GillaCloud.Run("Economy", new 
        { 
            action = "earn", 
            code = code, 
            amount = amount 
        }, (result) => { });
    }

    // Списание валюты
    public static void SubtractCurrency(string code, int amount)
    {
        if (!Active || amount <= 0) return;
        
        GillaCloud.Run("Economy", new 
        { 
            action = "spend", 
            code = code, 
            amount = amount 
        }, (result) => { });
    }
}

// Вспомогательные классы для десериализации ответов
[System.Serializable]
public class EconomyResponse
{
    public bool success;
    public int coins;
    public int bolts;
    public string[] ownedItems;
}

[System.Serializable]
public class PurchaseResponse
{
    public bool success;
    public string error;
}
