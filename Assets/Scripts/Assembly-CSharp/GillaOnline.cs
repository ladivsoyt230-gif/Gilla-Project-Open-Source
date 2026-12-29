// ORIGINAL PROJECT ATTRIBUTION
// Please preserve the original developer credits and attribution.
// This project contains substantial restoration, development,
// optimization, and implementation work by the credited developer.
// Future modifications and contributions should retain existing
// attribution and acknowledge the original work.

using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;
using Fusion;
using Fusion.Photon.Realtime;
using ExitGames.Client.Photon;
using Photon.Realtime;

public partial class GillaOnline : MonoBehaviour
{
    public const string Property = "online";
    public const float Every = 60;
    public const float Soonest = 15;
    private const float GiveUp = 15;
    private float nextLook;
    private float lastLook = -999f;
    private bool looking;
    private NetworkRunner roomOf;
    private Photon.Realtime.LoadBalancingClient client; /* ? */
    private const float Fresh = 120;
    private static int lastCount = -1;
    private static float lastCountAt = -999f;
    private static readonly FieldInfo CloudField = typeof(NetworkRunner).GetField("_cloudServices", BindingFlags.Instance | BindingFlags.NonPublic);
    private static readonly FieldInfo BootRunnerField = typeof(NetworkBootstrap).GetField("runner", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic); /* ? */

    public static string LastLook { get; private set; } = "";
    public static string TellReply { get; private set; } = "";

    private static NetworkRunner BootRunner(NetworkBootstrap boot) /* ? */
    {
        if (boot == null || BootRunnerField == null)
        {
            return null;
        }
        return BootRunnerField.GetValue(boot) as NetworkRunner;
    }

    public static int Total
    {
        get
        {
            NetworkRunner runner = null;
            if (NetworkBootstrap.Instance != null)
            {
                runner = BootRunner(NetworkBootstrap.Instance); /* ? */
            }
            bool stale;
            if (lastCount < 0)
            {
                stale = true;
            }
            else
            {
                stale = 120f <= Time.unscaledTime - lastCountAt;
            }
            if (!(runner == null))
            {
                if (runner.IsRunning && runner.SessionInfo != null)
                {
                    int players = runner.SessionInfo.PlayerCount;
                    int told = Told(runner);
                    if (told >= 0)
                    {
                        lastCount = told;
                        lastCountAt = Time.unscaledTime;
                        return Mathf.Max(told, players);
                    }
                    if (stale)
                    {
                        return players;
                    }
                    if (players < lastCount)
                    {
                        return lastCount;
                    }
                    return players;
                }
            }
            return stale ? 0 : lastCount;
        }
    }

    [RuntimeInitializeOnLoadMethod((RuntimeInitializeLoadType)4)]
    private static void Forget()
    {
        lastCount = -1;
        lastCountAt = -999f;
    }

    public static int Told(NetworkRunner runner)
    {
        SessionProperty value = null;
        if (runner != null)
        {
            if (runner.SessionInfo != null && runner.SessionInfo.Properties != null
                && runner.SessionInfo.Properties.TryGetValue("online", out value)
                && value != null && value.IsInt)
            {
                return (int)value;
            }
        }
        return -1;
    }

    private void Update()
    {
        NetworkBootstrap boot = NetworkBootstrap.Instance;
        NetworkRunner runner = null;
        if (boot != null)
        {
            runner = BootRunner(boot); /* ? */
        }
        if (!looking)
        {
            if (!(runner == null))
            {
                if (runner.IsRunning)
                {
                    if (boot.Settled && runner.IsSharedModeMasterClient)
                    {
                        if (runner != roomOf)
                        {
                            roomOf = runner;
                            nextLook = Mathf.Min(nextLook, lastLook + 15f);
                        }
                        if (nextLook <= Time.unscaledTime)
                        {
                            nextLook = Time.unscaledTime + 60f;
                            StartCoroutine(Look(runner));
                            return;
                        }
                    }
                }
            }
        }
    }

    private static Photon.Realtime.AppSettings ToRealtimeSettings(FusionAppSettings config) /* ? */
    {
        Photon.Realtime.AppSettings s = new Photon.Realtime.AppSettings();
        // Fusion's rooms live under the Fusion App ID (the Realtime one is usually empty in a Fusion project).
        s.AppIdRealtime = !string.IsNullOrEmpty(config.AppIdFusion) ? config.AppIdFusion : config.AppIdRealtime;
        s.AppVersion = config.AppVersion;
        s.FixedRegion = config.FixedRegion;
        s.Server = config.Server;
        s.Port = config.Port;
        s.UseNameServer = config.UseNameServer;
        s.Protocol = (ExitGames.Client.Photon.ConnectionProtocol)(int)config.Protocol;
        s.EnableLobbyStatistics = config.EnableLobbyStatistics;
        return s;
    }

    private static Photon.Realtime.AuthenticationValues ToRealtimeAuth(Fusion.Photon.Realtime.AuthenticationValues auth) /* ? */
    {
        if (auth == null)
        {
            return null;
        }
        Photon.Realtime.AuthenticationValues a = new Photon.Realtime.AuthenticationValues(auth.UserId);
        a.AuthType = (Photon.Realtime.CustomAuthenticationType)(int)auth.AuthType;
        a.AuthGetParameters = auth.AuthGetParameters;
        if (auth.AuthPostData != null)
        {
            a.SetAuthPostData(auth.AuthPostData as string);
        }
        return a;
    }

    private IEnumerator Look(NetworkRunner runner)
    {
        int shards = Mathf.Max(1, GillaFusionShards.Count);
        looking = true;
        lastLook = Time.unscaledTime;
        float began = Time.realtimeSinceStartup;
        Fusion.Photon.Realtime.AuthenticationValues auth = null;
        if (NetworkBootstrap.ShiftAuthNeeded)
        {
            string ticket = null;
            yield return ShiftAuth.RefreshPhotonTicket((bool ok, string fresh) => { ticket = ok ? fresh : null; });
            if (string.IsNullOrEmpty(ticket))
            {
                Finish("no ShiftAuth ticket, so not this time");
                yield break;
            }
            auth = NetworkBootstrap.TicketAuth(ticket);
        }

        int total = 0;
        bool any = false;
        int totalLobbies = 0;
        int totalLobbyCount = 0;
        int appStatsSum = 0;
        bool anyApp = false;
        float onMasterSum = 0f;
        int masters = 0;
        string fail = null;
        for (int shard = 0; shard < shards; shard++)
        {
            float shardBegan = Time.realtimeSinceStartup;
            FusionAppSettings config = GillaFusionShards.SettingsFor(shard);
            Photon.Realtime.AppSettings settings = ToRealtimeSettings(config); /* ? */
            Photon.Realtime.LoadBalancingClient c = new Photon.Realtime.LoadBalancingClient(settings.Protocol); /* ? */
            client = c;
            c.AuthValues = ToRealtimeAuth(auth); /* ? */
            string refused = null;
            int lobbies = -1;
            int lobbyCount = 0;
            int appStats = -1;
            c.OpResponseReceived += (OperationResponse response) =>
            {
                if (response.OperationCode == 221)
                {
                    if (response.ReturnCode != 0)
                    {
                        refused = response.ReturnCode.ToString() + " " + response.DebugMessage;
                        return;
                    }
                    int[] counts = response[229] as int[];
                    if (counts == null)
                    {
                        lobbies = 0;
                    }
                    else
                    {
                        int sum = 0;
                        for (int i = 0; i < counts.Length; i++)
                        {
                            sum += counts[i];
                        }
                        lobbies = sum;
                        lobbyCount = counts.Length;
                    }
                }
            };
            c.EventReceived += (EventData e) =>
            {
                if (e.Code == 226)
                {
                    appStats = c.PlayersInRoomsCount;
                }
            };
            if (!c.ConnectUsingSettings(settings))
            {
                if (client == c) client = null;
                if (fail == null) fail = "shard " + shard + ": couldn't start a connection";
                continue;
            }

            float until = Time.realtimeSinceStartup + 10f;
            float onMaster = -1f;
            bool asked = false;
            float onMasterAt = -1f;
            while (lobbies < 0 && Time.realtimeSinceStartup < until && c.State != Photon.Realtime.ClientState.Disconnected)
            {
                c.Service();
                if (!asked && c.State == Photon.Realtime.ClientState.ConnectedToMasterServer)
                {
                    onMasterAt = Time.realtimeSinceStartup - shardBegan;
                    asked = c.LoadBalancingPeer.SendOperation(221, new Dictionary<byte, object>(), SendOptions.SendReliable); /* ? */
                }
                if (refused != null && appStats >= 0)
                {
                    break;
                }
                yield return null;
            }
            if (onMasterAt >= 0f)
            {
                onMaster = onMasterAt;
            }

            Photon.Realtime.DisconnectCause cause = c.DisconnectedCause;
            if (c.State != Photon.Realtime.ClientState.Disconnected)
            {
                c.Disconnect();
            }
            float bye = Time.realtimeSinceStartup + 2f;
            while (c.State != Photon.Realtime.ClientState.Disconnected && Time.realtimeSinceStartup < bye)
            {
                c.Service();
                yield return null;
            }
            // Realtime 4's LoadBalancingClient has no Handler; no ConnectionHandler is created for a manually serviced client.
            c.LoadBalancingPeer.StopThread(); /* ? */
            if (client == c) client = null;

            int got = lobbies >= 0 ? lobbies : appStats;
            if (got >= 0)
            {
                total += got;
                any = true;
                if (lobbies >= 0)
                {
                    totalLobbies += lobbies;
                    totalLobbyCount += lobbyCount;
                }
                if (appStats >= 0)
                {
                    appStatsSum += appStats;
                    anyApp = true;
                }
                if (onMaster >= 0f)
                {
                    onMasterSum += onMaster;
                    masters++;
                }
            }
            else if (fail == null)
            {
                string why = refused != null ? "lobby stats refused: " + refused
                    : (!asked ? "never on the master server: " + cause.ToString() : "no count in time");
                fail = "shard " + shard + ": " + why;
            }
        }

        if (!any)
        {
            Finish("no count across " + shards + " app id(s)" + (fail != null ? " (" + fail + ")" : ""));
            yield break;
        }

        lastCount = total;
        lastCountAt = Time.unscaledTime;

        string timing = string.Format("{0:0.0} s", Time.realtimeSinceStartup - began);
        if (masters > 0)
        {
            timing += string.Format(", on the master server at {0:0.0} s avg", onMasterSum / masters);
        }
        string note;
        if (runner != null && runner.IsRunning && runner.IsSharedModeMasterClient && runner.SessionInfo != null
            && NetworkBootstrap.Instance != null && BootRunner(NetworkBootstrap.Instance) == runner)
        {
            if (Told(runner) == total)
            {
                note = ", as the room was told already";
            }
            else
            {
                note = Tell(runner, total) ? "" : ", not told: no way to the room's Photon client";
            }
        }
        else
        {
            note = ", not told: the room's been left or has a new master";
        }
        string lobbyText = totalLobbies + " in " + totalLobbyCount + " lobbies";
        string appText = anyApp ? appStatsSum.ToString() : "none yet";
        Finish(string.Format("{0} in rooms across {1} app id(s) (lobby stats: {2}, app stats: {3}; {4}){5}",
            total, shards, lobbyText, appText, timing, note));
    }

    private static bool Tell(NetworkRunner runner, int count)
    {
        Photon.Realtime.LoadBalancingClient client = RoomClient(runner); /* ? */
        if (client == null || client.CurrentRoom /* ? */ == null)
        {
            return false;
        }
        Photon.Realtime.Room room = client.CurrentRoom; /* ? */
        Action<OperationResponse> answer = null;
        answer = (OperationResponse r) =>
        {
            if (r.OperationCode != 252)
            {
                return;
            }
            client.OpResponseReceived -= answer;
            string reply = "accepted";
            if (r.ReturnCode != 0)
            {
                reply = r.ReturnCode.ToString() + " " + r.DebugMessage;
            }
            TellReply = reply;
        };
        client.OpResponseReceived += answer;
        TellReply = "sent";
        ExitGames.Client.Photon.Hashtable props = new ExitGames.Client.Photon.Hashtable();
        props.Add("online", count);
        if (room.SetCustomProperties(props) /* ? */)
        {
            return true;
        }
        client.OpResponseReceived -= answer;
        TellReply = "not sent";
        return false;
    }

    private static Photon.Realtime.LoadBalancingClient RoomClient(NetworkRunner runner)
    {
        if (CloudField != null)
        {
            if (runner != null)
            {
                object cloud = CloudField.GetValue(runner);
                if (cloud != null)
                {
                    PropertyInfo communicatorProp = cloud.GetType().GetProperty("Communicator", BindingFlags.Instance | BindingFlags.Public);
                    if (communicatorProp == null)
                    {
                        return null;
                    }
                    object communicator = communicatorProp.GetValue(cloud);
                    if (communicator != null)
                    {
                        PropertyInfo clientProp = communicator.GetType().GetProperty("Client", BindingFlags.Instance | BindingFlags.Public);
                        if (clientProp == null)
                        {
                            return null;
                        }
                        return clientProp.GetValue(communicator) as Photon.Realtime.LoadBalancingClient; /* ? */
                    }
                }
            }
        }
        return null;
    }

    private void Finish(string what)
    {
        bool changed = what != LastLook;
        LastLook = what;
        looking = false;
        if (changed)
        {
            Debug.Log("[Online] " + what);
            return;
        }
    }

    private void OnDestroy()
    {
        if (client == null)
        {
            return;
        }
        if (client.IsConnected)
        {
            client.Disconnect();
        }
        // Realtime 4's LoadBalancingClient has no Handler; stop the peer's background thread instead.
        client.LoadBalancingPeer.StopThread(); /* ? */
        client = null;
    }
}
