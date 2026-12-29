// ORIGINAL PROJECT ATTRIBUTION
// Please preserve the original developer credits and attribution.
// This project contains substantial restoration, development,
// optimization, and implementation work by the credited developer.
// Future modifications and contributions should retain existing
// attribution and acknowledge the original work.

// A public room with places for a party (NetworkBootstrap.PartyJoin): a short Photon connection of its
// own per Fusion app id (shard), like the online count's, into the lobby's room list; the fullest open
// public room of the game with places enough across all shards. None: a code for a new room on the
// least loaded shard we could read.
using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using Fusion.Photon.Realtime;

public partial class GillaOnline
{
    private const float FindGiveUp = 8f;

    private sealed class RoomList : Photon.Realtime.ILobbyCallbacks
    {
        public List<Photon.Realtime.RoomInfo> rooms;
        public bool joined;

        public void OnJoinedLobby() { joined = true; }
        public void OnLeftLobby() { }
        public void OnRoomListUpdate(List<Photon.Realtime.RoomInfo> roomList)
        {
            if (rooms == null) rooms = new List<Photon.Realtime.RoomInfo>();
            foreach (Photon.Realtime.RoomInfo r in roomList)
            {
                rooms.RemoveAll(x => x.Name == r.Name);
                if (!r.RemovedFromList) rooms.Add(r);
            }
        }
        public void OnLobbyStatisticsUpdate(List<Photon.Realtime.TypedLobbyInfo> lobbyStatistics) { }
    }

    private sealed class ShardResult
    {
        public List<Photon.Realtime.RoomInfo> rooms;
        public string why;
        public bool done;
    }

    // The code of the fullest public room in lobby (rooms named prefix + code) with need places free.
    // Searches every Fusion app id (shard); if none has room, suggests a new code for the least loaded shard,
    // so the party's leader can create a public room there.
    public void FindRoomFor(string lobby, string prefix, int need, string region, Action<string, string> done)
    {
        if (done == null) return;
        StartCoroutine(Find(lobby, prefix, need, region, done));
    }

    private IEnumerator FindShard(string lobby, string region, int shard, ShardResult result)
    {
        FusionAppSettings config = GillaFusionShards.SettingsFor(shard);
        Photon.Realtime.AppSettings settings = ToRealtimeSettings(config);
        if (!string.IsNullOrEmpty(region))
        {
            settings.FixedRegion = region;
        }
        Photon.Realtime.LoadBalancingClient c = new Photon.Realtime.LoadBalancingClient(settings.Protocol);
        RoomList list = new RoomList();
        c.AddCallbackTarget(list);
        if (!c.ConnectUsingSettings(settings))
        {
            result.why = "couldn't connect for the room list";
            result.done = true;
            yield break;
        }
        float until = Time.realtimeSinceStartup + FindGiveUp;
        bool asked = false;
        while (Time.realtimeSinceStartup < until && c.State != Photon.Realtime.ClientState.Disconnected && list.rooms == null)
        {
            c.Service();
            if (!asked && c.State == Photon.Realtime.ClientState.ConnectedToMasterServer)
            {
                asked = c.OpJoinLobby(new Photon.Realtime.TypedLobby(lobby, Photon.Realtime.LobbyType.Default));
            }
            yield return null;
        }
        // a moment more for the rest of the list
        float more = Time.realtimeSinceStartup + 0.5f;
        while (list.rooms != null && Time.realtimeSinceStartup < more && c.State != Photon.Realtime.ClientState.Disconnected)
        {
            c.Service();
            yield return null;
        }
        if (list.rooms == null)
        {
            result.why = asked ? "no room list in time" : "never on the master server: " + c.DisconnectedCause;
        }
        c.RemoveCallbackTarget(list);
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
        c.LoadBalancingPeer.StopThread();
        if (list.rooms != null)
        {
            result.rooms = list.rooms;
        }
        result.done = true;
    }

    private IEnumerator Find(string lobby, string prefix, int need, string region, Action<string, string> done)
    {
        if (NetworkBootstrap.ShiftAuthNeeded)
        {
            done(null, "no list without a ticket");
            yield break;
        }
        int count = GillaFusionShards.Count;
        if (count < 1) count = 1;
        ShardResult[] results = new ShardResult[count];
        for (int i = 0; i < count; i++)
        {
            results[i] = new ShardResult();
            StartCoroutine(FindShard(lobby, region, i, results[i]));
        }
        // All shards are asked at once, so five app ids take about as long as one.
        while (true)
        {
            bool allDone = true;
            for (int i = 0; i < count; i++)
            {
                if (!results[i].done)
                {
                    allDone = false;
                    break;
                }
            }
            if (allDone) break;
            yield return null;
        }
        Photon.Realtime.RoomInfo best = null;
        string bestCode = null;
        int[] players = new int[count];
        bool[] listed = new bool[count];
        for (int shard = 0; shard < count; shard++)
        {
            List<Photon.Realtime.RoomInfo> rooms = results[shard].rooms;
            if (rooms == null) continue;
            listed[shard] = true;
            foreach (Photon.Realtime.RoomInfo r in rooms)
            {
                if (r == null) continue;
                players[shard] += Mathf.Max(0, r.PlayerCount);
                if (!r.IsOpen || !r.IsVisible || r.Name == null) continue;
                if (!r.Name.StartsWith(prefix, StringComparison.Ordinal) || !NetworkBootstrap.IsGamesPublicRoom(r.Name)) continue;
                if (GillaModeration.KeptOut != null && GillaModeration.KeptOut(r.Name)) continue;
                string roomCode = r.Name.Substring(prefix.Length);
                // A room belongs to the shard its code hashes to (older single-app rooms are ignored).
                if (GillaFusionShards.ShardFor(prefix + roomCode) != shard) continue;
                int free = NetworkBootstrap.Places(r.MaxPlayers) - r.PlayerCount;
                if (free < need) continue;
                if (best == null || r.PlayerCount > best.PlayerCount)
                {
                    best = r;
                    bestCode = roomCode;
                }
            }
        }
        if (best != null)
        {
            done(bestCode, best.PlayerCount + " of " + NetworkBootstrap.Places(best.MaxPlayers) + " there");
            yield break;
        }
        // No open room with room for the party: make a code for the least loaded shard we could read.
        int chosen = -1;
        int minPlayers = int.MaxValue;
        for (int shard = 0; shard < count; shard++)
        {
            if (listed[shard] && players[shard] < minPlayers)
            {
                minPlayers = players[shard];
                chosen = shard;
            }
        }
        if (chosen < 0) chosen = 0;
        string candidate = null;
        for (int tries = 0; tries < 500; tries++)
        {
            string c = NetworkBootstrap.NewPublicCode();
            if (GillaFusionShards.ShardFor(prefix + c) == chosen)
            {
                candidate = c;
                break;
            }
        }
        if (candidate == null) candidate = NetworkBootstrap.NewPublicCode();
        done(candidate, "no open room with " + need + " places; new room on Fusion app #" + chosen);
    }
}
