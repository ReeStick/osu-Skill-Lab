using System.Text.Json;
using osu.Framework.Platform;
using osu.Game.Collections;
using osu.Game.Database;

// Test the actual published lazer importer against isolated folders and a fresh Realm.
internal static class CollectionProbe
{
    public static async Task Run(string realmDirectory, string[] sourceDirectories)
    {
        using var realm = new RealmAccess(new NativeStorage(realmDirectory), "collection-probe.realm");
        var manager = new LegacyImportManager();
        var importer = new LegacyCollectionImporter(realm);
        var counts = new List<int>();
        foreach (string directory in sourceDirectories)
        {
            if (!manager.IsUsableForStableImport(new DirectoryInfo(directory), out var stableRoot))
                throw new ArgumentException("Folder is not eligible for stable import");
            var source = new NativeStorage(stableRoot.FullName);
            counts.Add(await importer.GetAvailableCount(source));
            await importer.ImportFromStorage(source);
        }
        var collections = realm.Run(r => r.All<BeatmapCollection>().ToArray()
            .OrderBy(c => c.Name).Select(c => new { name = c.Name, hashes = c.BeatmapMD5Hashes.ToArray() }).ToArray());
        Console.WriteLine(JsonSerializer.Serialize(new { counts, collections }));
    }
}
